"""Kernel ontology per REBUILD_THESIS_V1.

TaskRequest is the universal root. An Outcome is a *TaskMode*, not an
entity — an exploratory task (chat, research) is a first-class task too.
"""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field, replace
from decimal import Decimal
from enum import Enum
from typing import TYPE_CHECKING

from .errors import InvalidTransition

if TYPE_CHECKING:
    from .evidence import EvidenceBundle, ExecutionReceipt, StateCheck


class TaskMode(Enum):
    """How much governance the task runs under — agentic-ness is a dial."""

    EXPLORATORY = "exploratory"  # research/Q&A — no governed outcome
    GOVERNED_WORKFLOW = "governed_workflow"  # run a defined workflow
    GOVERNED_OUTCOME = "governed_outcome"  # must produce a verified outcome


class TaskStatus(Enum):
    RECEIVED = "received"
    RUNNING = "running"
    AWAITING_APPROVAL = "awaiting_approval"
    AWAITING_INPUT = "awaiting_input"  # paused for user-provided input
    CANDIDATE_COMPLETE = "candidate_complete"  # attempt says done — not verified
    VERIFIED = "verified"
    FAILED = "failed"
    CANCELLED = "cancelled"
    # orphaned by a process restart and resumable per spec.on_crash — a
    # restart is not a verdict, so it is not terminal (founder Q3 pins
    # terminality only for VERIFIED/FAILED/CANCELLED)
    INTERRUPTED = "interrupted"


TERMINAL_STATUSES = frozenset(
    {TaskStatus.VERIFIED, TaskStatus.FAILED, TaskStatus.CANCELLED}
)


class AttemptStatus(Enum):
    """Attempt-level vocabulary — deliberately *not* TaskStatus.

    An attempt can never be VERIFIED: verification is a run-level act
    (the sealed manifest), so VERIFIED does not exist here. CRASHED is
    the honest terminal for an attempt orphaned by a process restart —
    the executor died with it, that is not "the work failed".
    """

    RUNNING = "running"
    CANDIDATE_COMPLETE = "candidate_complete"
    FAILED = "failed"
    CRASHED = "crashed"


@dataclass(frozen=True)
class TaskRequest:
    """Root entity: a user's request for work, whatever the mode."""

    intent: str
    mode: TaskMode = TaskMode.EXPLORATORY
    outcome_type: str | None = None  # registry key; only for GOVERNED_* modes
    tenant_id: str = "default"  # partition key for locks/grants/audit (Q4)
    context: dict = field(default_factory=dict)
    task_id: str = field(default_factory=lambda: f"task-{uuid.uuid4().hex[:12]}")

    def __post_init__(self) -> None:
        if self.mode is TaskMode.GOVERNED_OUTCOME and not self.outcome_type:
            raise ValueError("GOVERNED_OUTCOME requires outcome_type from registry")
        if not self.tenant_id:
            raise ValueError("tenant_id must be non-empty")


@dataclass
class Attempt:
    """One execution try inside a WorkRun. Retries are new attempts.

    The attempt owns its evidence: `deliverables` (this attempt's
    declared outputs — v1/v2/v3 of a correction chain), `receipt` (the
    kernel-authored log of *this* dispatch), `findings` (state checks
    measured against this attempt's outputs at close). A WorkRun keeps
    the full lineage — resume() must never clear it.
    """

    attempt_id: str
    seq: int
    status: AttemptStatus = AttemptStatus.RUNNING
    deliverables: list["Deliverable"] = field(default_factory=list)
    receipt: "ExecutionReceipt | None" = None
    findings: list["StateCheck"] = field(default_factory=list)


@dataclass
class WorkRun:
    """Canonical execution container for a TaskRequest across attempts.

    Status is private: the only writers are kernel transition methods
    (invariant — status cannot be forged from outside the kernel).
    Terminal states are sticky (founder Q3): VERIFIED/FAILED/CANCELLED
    admit no further attempts or transitions.
    """

    task: TaskRequest
    workrun_id: str = field(default_factory=lambda: f"wr-{uuid.uuid4().hex[:12]}")
    _status: TaskStatus = TaskStatus.RECEIVED
    attempts: list[Attempt] = field(default_factory=list)
    bundle: "EvidenceBundle | None" = None
    # run birth — construction time in memory, first-persist time after
    # a reload (the durable anchor run-level deadlines hang off)
    created_at: float = field(default_factory=time.time)
    # pre-attempt staging: only rows persisted before per-attempt
    # lineage existed (or a direct assignment before start_attempt)
    # land here; normal writes go through the current attempt
    _staged_deliverables: list["Deliverable"] = field(default_factory=list)
    _staged_receipt: "ExecutionReceipt | None" = None

    @property
    def status(self) -> TaskStatus:
        return self._status

    @property
    def current_attempt(self) -> Attempt | None:
        return self.attempts[-1] if self.attempts else None

    @property
    def deliverables(self) -> list["Deliverable"]:
        """Every declared output across all attempts — the run keeps
        full lineage (v1/v2/v3 recountable). The candidate under
        review is `current_attempt.deliverables`."""
        return [
            *self._staged_deliverables,
            *[d for a in self.attempts for d in a.deliverables],
        ]

    @deliverables.setter
    def deliverables(self, value) -> None:
        att = self.current_attempt
        if att is None:
            self._staged_deliverables = list(value)
        else:
            att.deliverables = list(value)

    @property
    def receipt(self) -> "ExecutionReceipt | None":
        """The current attempt's receipt — per-attempt evidence, never
        overwritten across attempts."""
        att = self.current_attempt
        return att.receipt if att is not None else self._staged_receipt

    @receipt.setter
    def receipt(self, value) -> None:
        att = self.current_attempt
        if att is None:
            self._staged_receipt = value
        else:
            att.receipt = value

    def start_attempt(self) -> Attempt:
        if self._status in TERMINAL_STATUSES:
            raise InvalidTransition(
                f"cannot start attempt on {self._status.value} run — "
                "terminal states are final; retry means a new WorkRun"
            )
        attempt = Attempt(
            attempt_id=f"att-{uuid.uuid4().hex[:12]}",
            seq=len(self.attempts) + 1,
        )
        self.attempts.append(attempt)
        self._status = TaskStatus.RUNNING
        return attempt

    def mark_awaiting_input(self) -> None:
        """Pause for user-provided input — the next attempt resumes the
        same run once inputs land (ask-back, not terminal)."""
        self._transition(TaskStatus.AWAITING_INPUT)

    def mark_awaiting_approval(self) -> None:
        """Pause on a human authority decision — A5b: a governed write
        parks here until its ProposedAction approval binds; dispatch is
        a separate act (`execute`), never part of the ask."""
        self._transition(TaskStatus.AWAITING_APPROVAL)

    def _transition(self, to: TaskStatus) -> None:
        if self._status in TERMINAL_STATUSES:
            raise InvalidTransition(
                f"run is {self._status.value} — terminal, cannot move to {to.value}"
            )
        if to is TaskStatus.VERIFIED and self._status is not TaskStatus.CANDIDATE_COMPLETE:
            raise InvalidTransition(
                "VERIFIED requires CANDIDATE_COMPLETE — an executor can "
                "signal done, only a sealed manifest closes the run"
            )
        self._status = to


@dataclass(frozen=True)
class Deliverable:
    """Content-addressed artifact produced by an attempt."""

    deliverable_id: str
    sha256: str
    kind: str  # e.g. "document", "record_change", "report"
    uri: str | None = None


class DecisionStatus(Enum):
    PENDING = "pending"
    DECIDED = "decided"
    EXPIRED = "expired"


@dataclass(frozen=True)
class SpendEntry:
    """One accounted charge — the ledger is the audit trail for spend.

    Kernel-side entity so persistence can record it without an import
    boundary violation; `runtime.llm_gateway` re-exports it.
    """

    workrun_id: str
    model: str
    tokens: int
    usd: Decimal
    at: float = field(default_factory=time.time)
    # M-EA3: the WorkRun-scoped virtual key the charge was made under —
    # empty for entries that predate keyed sessions or bypass the broker
    virtual_key: str = ""


class OptionAction(str, Enum):
    """The closed dispatch vocabulary for DecisionOption.action — API
    dispatch keys on this, never on display text. Extending the
    vocabulary is a kernel change: a value outside the enum fails
    construction instead of stringly-typing past the registry
    (council §5.1 #12).

      RECORD          — store the answer only (default)
      AWAIT_INPUT     — pause the run + open a missing_input question
                        carrying `follow_up_prompt`
      SET_CONTEXT     — merge `context_patch` into task.context
      EXCLUDE_RERUN   — patch task.context via the spec's
                        exclusion_context() and re-run
      APPROVE_CONTRACT — bind the proposed AcceptanceContract and
                        resume (general lane, spec 005 §7.4)
      RESUME_RUN      — re-drive an INTERRUPTED run from checkpoint
                        (M-EA4)
    """

    RECORD = "record"
    AWAIT_INPUT = "await_input"
    SET_CONTEXT = "set_context"
    EXCLUDE_RERUN = "exclude_rerun"
    APPROVE_CONTRACT = "approve_contract"
    RESUME_RUN = "resume_run"


class DecisionKind(str, Enum):
    """What a HumanDecision gates. Pinned vocabulary:
      APPROVAL            — closes a run (default)
      MISSING_INPUT       — a file/input the run needs to continue
      ANOMALY_CONFIRM     — a flagged value needs confirmation
      OPTION_CHOICE       — pick a resolution path for exceptions
      CONTRACT_APPROVAL   — the general lane's AcceptanceContract
      RESUME_INTERRUPTED  — offer to re-drive an INTERRUPTED run
    """

    APPROVAL = "approval"
    MISSING_INPUT = "missing_input"
    ANOMALY_CONFIRM = "anomaly_confirm"
    OPTION_CHOICE = "option_choice"
    CONTRACT_APPROVAL = "contract_approval"
    RESUME_INTERRUPTED = "resume_interrupted"


@dataclass(frozen=True)
class DecisionOption:
    """One choice of a HumanDecision — stable `id` is the dispatch key
    (and what decide() stores as the answer); `label` is display text
    the pane renders and old clients may post back verbatim.

    `action` is an OptionAction — the registry validates at
    construction, so an option naming a foreign action cannot exist.
    """

    id: str
    label: str
    action: str = "record"
    follow_up_prompt: str = ""
    context_patch: dict = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "action", OptionAction(self.action))


def _as_option(raw) -> DecisionOption:
    """Coerce a stored/declared option: DecisionOption passes through;
    a bare string is a legacy label used as its own id."""
    if isinstance(raw, DecisionOption):
        return raw
    if isinstance(raw, str):
        return DecisionOption(id=raw, label=raw)
    if isinstance(raw, dict):
        return DecisionOption(
            id=raw["id"],
            label=raw.get("label", raw["id"]),
            action=raw.get("action", "record"),
            follow_up_prompt=raw.get("follow_up_prompt", ""),
            context_patch=dict(raw.get("context_patch") or {}),
        )
    raise TypeError(f"cannot coerce {type(raw).__name__} to DecisionOption")


@dataclass(frozen=True)
class HumanDecision:
    """A decision reserved for a human — approval, exception resolution.

    Performance ≠ authority: agents recommend, humans decide. Frozen;
    `decide()` returns a new instance (immutable audit trail).
    """

    workrun_id: str
    prompt: str
    options: tuple[DecisionOption, ...] = ()
    # what the decision gates — a DecisionKind; the registry validates
    # at construction so a foreign kind cannot be stored or answered
    kind: str = "approval"
    decision_id: str = field(default_factory=lambda: f"hd-{uuid.uuid4().hex[:12]}")
    status: DecisionStatus = DecisionStatus.PENDING
    decided_by: str | None = None
    # authenticated principal recorded by the API — the request body's
    # self-declared name is kept as `decider_label` (display text,
    # never the audit identity)
    decider_label: str | None = None
    # A5b write-approval binding: the ProposedAction payload_hash this
    # decision covers — NULL on every non-write decision; the execute
    # gate recomputes the stored payload and compares against it
    payload_hash: str | None = None
    answer: str | None = None
    created_at: float = field(default_factory=time.time)
    decided_at: float | None = None

    def __post_init__(self) -> None:
        # options accept plain strings (legacy callers/tests) — every
        # option is a DecisionOption once constructed
        object.__setattr__(self, "kind", DecisionKind(self.kind))
        object.__setattr__(
            self, "options", tuple(_as_option(o) for o in self.options)
        )

    def resolve_option(self, answer: str) -> DecisionOption | None:
        """Answer -> declared option: an option id wins; a display label
        is the legacy wire form panes post back verbatim."""
        for o in self.options:
            if answer == o.id:
                return o
        for o in self.options:
            if answer == o.label:
                return o
        return None

    def decide(
        self, by: str, answer: str, label: str | None = None
    ) -> "HumanDecision":
        if self.status is not DecisionStatus.PENDING:
            raise InvalidTransition(
                f"decision is {self.status.value} — only PENDING can be decided"
            )
        opt = self.resolve_option(answer)
        if self.options and opt is None:
            raise ValueError(
                f"answer {answer!r} not in declared options "
                f"{[o.id for o in self.options]}"
            )
        return replace(
            self,
            status=DecisionStatus.DECIDED,
            decided_by=by,
            decider_label=label,
            answer=opt.id if opt is not None else answer,
            decided_at=time.time(),
        )
