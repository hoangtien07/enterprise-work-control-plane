"""Kernel ontology per REBUILD_THESIS_V1.

TaskRequest is the universal root. An Outcome is a *TaskMode*, not an
entity — an exploratory task (chat, research) is a first-class task too.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from enum import Enum

from .errors import InvalidTransition


class TaskMode(Enum):
    """How much governance the task runs under — agentic-ness is a dial."""

    EXPLORATORY = "exploratory"  # research/Q&A — no governed outcome
    GOVERNED_WORKFLOW = "governed_workflow"  # run a defined workflow
    GOVERNED_OUTCOME = "governed_outcome"  # must produce a verified outcome


class TaskStatus(Enum):
    RECEIVED = "received"
    RUNNING = "running"
    AWAITING_APPROVAL = "awaiting_approval"
    CANDIDATE_COMPLETE = "candidate_complete"  # attempt says done — not verified
    VERIFIED = "verified"
    FAILED = "failed"
    CANCELLED = "cancelled"


TERMINAL_STATUSES = frozenset(
    {TaskStatus.VERIFIED, TaskStatus.FAILED, TaskStatus.CANCELLED}
)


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
    """One execution try inside a WorkRun. Retries are new attempts."""

    attempt_id: str
    seq: int
    status: TaskStatus = TaskStatus.RUNNING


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

    @property
    def status(self) -> TaskStatus:
        return self._status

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
