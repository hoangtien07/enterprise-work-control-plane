"""Kernel-boundary invariants — tests-first codification of the
exec-agent-council review fixes (docs/reviews/exec-agent-council-2026-10/
01-repo-review.md §"Một số lỗi cụ thể trong code hiện tại").

Each group pins one precondition the general-agent slice needs:

 1. Grant identity binds (workrun_id, attempt_id, tenant_id) — task_id
    is NOT the grant identity; the kernel mints the attempt's grant,
    never the caller/executor.
 2. AttemptStatus is its own vocabulary — an attempt can never be
    VERIFIED; only the WorkRun seals.
 3. resume() keeps lineage — deliverables/receipt live on the Attempt,
    so N correction attempts can recount v1..vN.
 4. reconcile marks an orphaned attempt CRASHED; the run then FAILED
    (spec.on_crash="fail", default) or INTERRUPTED (resumable).
 5. decided_by derives from the authenticated principal — a request
    body cannot name its own approver (declared name kept as label).
 6. BudgetGuard reserves the worst-case cost BEFORE the provider call
    (precheck+reserve, reconcile after — founder Q8 fail-closed).
"""

from __future__ import annotations

import time
from decimal import Decimal

import pytest

from ewcp.kernel.errors import BudgetExceeded, CapabilityDenied
from ewcp.kernel.evidence import CheckResult, StateCheck
from ewcp.kernel.gateway import CapabilityGateway, GrantIssuer
from ewcp.kernel.models import (
    TERMINAL_STATUSES,
    AttemptStatus,
    Deliverable,
    TaskMode,
    TaskRequest,
    TaskStatus,
    WorkRun,
)
from ewcp.kernel.outcome import OutcomeRegistry, OutcomeSpec
from ewcp.kernel.persistence import SqliteStore
from ewcp.kernel.run import WorkRunEngine
from ewcp.kernel.strategy import (
    ExecutionContext,
    ExecutionStrategy,
    ExecutorRegistry,
)
from ewcp.runtime.deterministic import DeterministicExecutor
from ewcp.runtime.llm_gateway import BudgetGuard, LLMGateway


def _engine(executor=None, outcomes=None, store=None):
    registry = ExecutorRegistry()
    if executor is not None:
        registry.register(ExecutionStrategy.DETERMINISTIC, executor)
    return WorkRunEngine(registry, outcomes=outcomes, store=store)


def _ctx(**over):
    base = dict(
        workrun_id="wr-1",
        attempt_id="att-1",
        tenant_id="t-a",
        seq=1,
        grant=None,
    )
    base.update(over)
    return ExecutionContext(**base)


class _CapStep:
    """Deterministic step requiring a capability at the gateway."""

    def __init__(self, requires, ran=None):
        self.name = "cap_step"
        self.requires = requires
        self._ran = ran if ran is not None else []

    def run(self, task):
        self._ran.append(self.name)


class _Signalling:
    """Executor that signals candidate completion, no work."""

    def execute(self, ctx, task, complete):
        complete()
        return TaskStatus.CANDIDATE_COMPLETE


# -- 1. capability identity ---------------------------------------------------


def test_grant_binds_attempt_and_tenant_not_just_workrun():
    """A grant minted for attempt N must not authorize attempt N+1 or
    another tenant — identity is (workrun, attempt, tenant), and the
    binding check must not be silently skippable."""
    step = _CapStep(("write", "inv/1"), ran=[])
    ex = DeterministicExecutor([step], CapabilityGateway())
    grant = GrantIssuer().issue(
        "wr-1",
        attempt_id="att-1",
        tenant_id="t-a",
        scopes={("write", "inv/1")},
        ttl_s=60,
    )
    ex.execute(
        _ctx(grant=grant), TaskRequest(intent="x", tenant_id="t-a"), lambda: None
    )
    # same run, next attempt — denied
    with pytest.raises(CapabilityDenied):
        ex.execute(
            _ctx(attempt_id="att-2", grant=grant),
            TaskRequest(intent="x", tenant_id="t-a"),
            lambda: None,
        )
    # same ids, different tenant — denied
    with pytest.raises(CapabilityDenied):
        ex.execute(
            _ctx(tenant_id="t-b", grant=grant),
            TaskRequest(intent="x", tenant_id="t-b"),
            lambda: None,
        )
    # unbound caller context (no attempt) — denied
    with pytest.raises(CapabilityDenied):
        ex.execute(
            _ctx(attempt_id=None, grant=grant),
            TaskRequest(intent="x", tenant_id="t-a"),
            lambda: None,
        )


def test_task_id_bound_grant_denied_on_workrun():
    """Review row 1: a grant minted on task.task_id must NOT authorize a
    workrun's attempt — the old DeterministicExecutor bound grants to
    task_id and checked against task_id, so identity never touched the
    WorkRun."""
    step = _CapStep(("write", "inv/1"))
    ex = DeterministicExecutor([step], CapabilityGateway())
    task = TaskRequest(intent="x", tenant_id="t")
    task_bound = GrantIssuer().issue(
        task.task_id, scopes={("write", "inv/1")}, ttl_s=60
    )
    with pytest.raises(CapabilityDenied):
        ex.execute(_ctx(grant=task_bound), task, lambda: None)


def test_engine_mints_grant_per_attempt():
    """The kernel mints the attempt's grant from the executor's declared
    required_scopes — recorded on the attempt's receipt, bound to
    (workrun_id, attempt_id, tenant_id)."""
    step = _CapStep(("write", "inv/1"), ran=[])
    engine = _engine(DeterministicExecutor([step], CapabilityGateway()))
    run = engine.run(
        TaskRequest(intent="x", tenant_id="t-a"), ExecutionStrategy.DETERMINISTIC
    )
    att = run.attempts[-1]
    grants = [e for e in att.receipt.events if e["type"] == "grant_issued"]
    assert len(grants) == 1
    assert grants[0]["workrun_id"] == run.workrun_id
    assert grants[0]["attempt_id"] == att.attempt_id
    assert grants[0]["tenant_id"] == "t-a"
    # the minted grant actually authorized the step — the run reached
    # candidate instead of dying at the gateway
    assert att.status is AttemptStatus.CANDIDATE_COMPLETE
    assert step._ran == ["cap_step"]


def test_engine_denied_when_scopes_uncovered():
    """Fail-closed end-to-end: a step outside the executor's declared
    scopes is denied by the kernel-minted grant."""
    good = _CapStep(("write", "inv/1"))
    bad = _CapStep(("write", "ledger/9"))  # never declared
    ex = DeterministicExecutor([good, bad], CapabilityGateway())

    # the executor's scope declaration covers only what its steps ask for
    scopes = ex.required_scopes(TaskRequest(intent="x"))
    assert ("write", "inv/1") in scopes and ("write", "ledger/9") in scopes

    # now strip it: a caller that could mint its own grant would just
    # leave the bad step out of required_scopes — simulate by monkey-
    # patching the declaration, the minted grant then denies the step
    ex.required_scopes = lambda task: {("write", "inv/1")}
    engine = _engine(ex)
    with pytest.raises(CapabilityDenied):
        engine.run(TaskRequest(intent="x"), ExecutionStrategy.DETERMINISTIC)


# -- 2. AttemptStatus ---------------------------------------------------------


def test_attempt_status_is_not_task_status():
    assert not hasattr(AttemptStatus, "VERIFIED")
    with pytest.raises(ValueError):
        AttemptStatus("verified")
    # every attempt-reachable state exists
    for v in ("running", "candidate_complete", "failed", "crashed"):
        assert AttemptStatus(v)


def test_attempt_never_verified_end_to_end():
    """The run seals VERIFIED via the manifest; its attempt stays a
    candidate — self-report can never become verification."""
    engine = _engine(_Signalling())
    run = engine.run(
        TaskRequest(intent="x", mode=TaskMode.GOVERNED_WORKFLOW),
        ExecutionStrategy.DETERMINISTIC,
    )
    engine.close(run, [StateCheck("c", CheckResult.PASS)])
    assert run.status is TaskStatus.VERIFIED
    assert run.attempts[-1].status is AttemptStatus.CANDIDATE_COMPLETE


def test_attempt_status_survives_persistence(tmp_path):
    """Stringly migration: attempts.status stays TEXT; the enum is the
    only reader — a roundtrip keeps AttemptStatus members, and the
    store never coerces them to TaskStatus."""
    store = SqliteStore(tmp_path / "r.db")
    engine = _engine(_Signalling(), store=store)
    run = engine.run(
        TaskRequest(intent="x"), ExecutionStrategy.DETERMINISTIC
    )
    got = store.load_run(run.workrun_id)
    assert all(isinstance(a.status, AttemptStatus) for a in got.attempts)
    assert got.attempts[-1].status is AttemptStatus.CANDIDATE_COMPLETE
    store.close()


# -- 3+4. attempt lineage -----------------------------------------------------


class _Versioned:
    """Each attempt produces deliverable del-v<seq> — the v1/v2/v3 of a
    correction chain."""

    def execute(self, ctx, task, complete):
        complete(
            deliverables=(
                Deliverable(f"del-v{ctx.seq}", "0" * 64, "report"),
            )
        )
        return TaskStatus.CANDIDATE_COMPLETE


def test_resume_keeps_per_attempt_lineage():
    """Review rows 3+4: resume() must not clear deliverables or
    overwrite the receipt — WorkRun keeps every attempt's artifacts."""
    engine = _engine(_Versioned())
    run = engine.run(
        TaskRequest(intent="x"), ExecutionStrategy.DETERMINISTIC
    )
    engine.resume(run, ExecutionStrategy.DETERMINISTIC)
    engine.resume(run, ExecutionStrategy.DETERMINISTIC)
    assert len(run.attempts) == 3
    a1, a2, a3 = run.attempts
    # per-attempt artifacts recount v1/v2/v3
    assert [d.deliverable_id for d in a1.deliverables] == ["del-v1"]
    assert [d.deliverable_id for d in a2.deliverables] == ["del-v2"]
    assert [d.deliverable_id for d in a3.deliverables] == ["del-v3"]
    # the run view still resolves "the outputs" — aggregate lineage
    assert [d.deliverable_id for d in run.deliverables] == [
        "del-v1",
        "del-v2",
        "del-v3",
    ]
    # receipts are per-attempt, never overwritten
    assert a1.receipt is not a2.receipt is not a3.receipt
    assert a1.receipt.attempt_id == a1.attempt_id
    assert a2.receipt.attempt_id == a2.attempt_id
    assert any(
        e["type"] == "dispatch" and e["seq"] == 1 for e in a1.receipt.events
    )
    # run.receipt reads as the current attempt's
    assert run.receipt is a3.receipt


def test_lineage_persisted_roundtrip(tmp_path):
    store = SqliteStore(tmp_path / "r.db")
    engine = _engine(_Versioned(), store=store)
    run = engine.run(
        TaskRequest(intent="x"), ExecutionStrategy.DETERMINISTIC
    )
    engine.resume(run, ExecutionStrategy.DETERMINISTIC)
    got = store.load_run(run.workrun_id)
    assert [a.seq for a in got.attempts] == [1, 2]
    assert [d.deliverable_id for d in got.attempts[0].deliverables] == [
        "del-v1"
    ]
    assert [d.deliverable_id for d in got.attempts[1].deliverables] == [
        "del-v2"
    ]
    assert got.attempts[0].receipt.attempt_id == got.attempts[0].attempt_id
    assert got.attempts[1].receipt.attempt_id == got.attempts[1].attempt_id
    store.close()


def test_close_seals_current_attempt_only(tmp_path):
    """The manifest binds the attempt under review — a prior attempt's
    stale deliverable must not leak into the seal."""
    engine = _engine(_Versioned())
    run = engine.run(
        TaskRequest(intent="x", mode=TaskMode.GOVERNED_WORKFLOW),
        ExecutionStrategy.DETERMINISTIC,
    )
    engine.resume(run, ExecutionStrategy.DETERMINISTIC)
    manifest = engine.close(run, [StateCheck("c", CheckResult.PASS)])
    sealed_ids = {d["deliverable_id"] for d in manifest.deliverables}
    assert sealed_ids == {"del-v2"}
    # the sealed bundle's receipt is the sealed attempt's
    assert run.bundle.receipt.attempt_id == run.attempts[-1].attempt_id


# -- 5. INTERRUPTED -----------------------------------------------------------


def _persisted_running_run(store, task) -> WorkRun:
    run = WorkRun(task=task)
    run.start_attempt()
    store.save_run(run)  # persisted mid-attempt, as a crash leaves it
    return run


def test_reconcile_crashes_attempt_and_fails_run_by_default(tmp_path):
    """Founder Q3 + council policy default: an orphaned RUNNING attempt
    is CRASHED (the executor died with the process — the attempt's own
    verdict is 'crash', not 'the work failed'), and the run closes
    FAILED honestly (deterministic packs: spec.on_crash defaults to
    'fail')."""
    store = SqliteStore(tmp_path / "r.db")
    _persisted_running_run(store, TaskRequest(intent="x", tenant_id="t"))
    engine = _engine(store=store)
    (run,) = engine.reconcile_interrupted()
    assert run.status is TaskStatus.FAILED
    att = run.attempts[-1]
    assert att.status is AttemptStatus.CRASHED
    assert any(
        "restart" in e.get("error", "") for e in att.receipt.events
    )
    store.close()


def test_reconcile_interrupts_when_spec_allows(tmp_path):
    """spec.on_crash="interrupt": the run pauses INTERRUPTED — a
    resumable, non-terminal state the general-agent slice needs (a
    restart is not a verdict)."""
    outcomes = OutcomeRegistry()
    outcomes.register(
        OutcomeSpec(outcome_type="resumable_pack", on_crash="interrupt")
    )
    store = SqliteStore(tmp_path / "r.db")
    _persisted_running_run(
        store,
        TaskRequest(
            intent="x",
            mode=TaskMode.GOVERNED_OUTCOME,
            outcome_type="resumable_pack",
            tenant_id="t",
        ),
    )
    engine = _engine(outcomes=outcomes, store=store)
    (run,) = engine.reconcile_interrupted()
    assert run.status is TaskStatus.INTERRUPTED
    assert TaskStatus.INTERRUPTED not in TERMINAL_STATUSES
    # resumable: the same run starts a fresh attempt — the crashed one
    # stays on the lineage
    a2 = run.start_attempt()
    assert a2.seq == 2
    assert run.attempts[0].status is AttemptStatus.CRASHED
    store.close()


def test_interrupted_is_not_terminal_not_verified(tmp_path):
    assert TaskStatus.INTERRUPTED not in TERMINAL_STATUSES
    # and INTERRUPTED cannot be sealed — a crashed run never becomes
    # verified without a new candidate attempt
    run = WorkRun(task=TaskRequest(intent="x", mode=TaskMode.GOVERNED_WORKFLOW))
    run.start_attempt()
    run._transition(TaskStatus.INTERRUPTED)
    engine = _engine()
    with pytest.raises(Exception):
        engine.close(run, [StateCheck("c", CheckResult.PASS)])


# -- 7. budget reserve --------------------------------------------------------


class _SpyClient:
    def __init__(self, tokens=1000):
        self.calls = 0
        self._tokens = tokens

    def complete(self, model, messages, **kwargs):
        self.calls += 1
        return {"text": "ok", "usage": {"total_tokens": self._tokens}}


def test_budget_reserves_worst_case_before_call():
    """Q8 hard-cap: a call whose worst-case cost exceeds the cap is
    denied BEFORE the provider runs — the client is never invoked."""
    client = _SpyClient()
    gw = LLMGateway(client, price_per_1k_tokens_usd=Decimal("0.01"))
    guard = BudgetGuard(workrun_id="wr-1", cap_usd=Decimal("0.05"))
    # prompt ~100 chars -> ~50 tokens worst-case + 6000 max out = ~$0.06 > cap
    with pytest.raises(BudgetExceeded):
        gw.complete(
            guard,
            "m",
            [{"role": "user", "content": "x" * 100}],
            max_output_tokens=6000,
        )
    assert client.calls == 0
    assert guard.spent_usd == 0


def test_reserved_budget_released_after_call():
    """After the call, only the metered cost stands — the reservation
    is released, so a second call is judged on actual spend."""
    client = _SpyClient(tokens=1000)  # actual: $0.01
    gw = LLMGateway(client, price_per_1k_tokens_usd=Decimal("0.01"))
    guard = BudgetGuard(workrun_id="wr-1", cap_usd=Decimal("0.05"))
    gw.complete(
        guard,
        "m",
        [{"role": "user", "content": "short"}],
        max_output_tokens=3000,  # reserve ~$0.035 < cap — allowed
    )
    assert client.calls == 1
    # reservation released: spent reflects the metered charge only
    assert guard.reserved_usd == 0
    assert guard.spent_usd == Decimal("0.01")


def test_concurrent_reservations_accounted():
    """Two in-flight calls on the same guard reserve together — the
    second's worst-case stacks on the first's reservation."""
    client = _SpyClient()
    gw = LLMGateway(client, price_per_1k_tokens_usd=Decimal("0.01"))
    guard = BudgetGuard(workrun_id="wr-1", cap_usd=Decimal("0.05"))
    guard.reserve(Decimal("0.04"))
    with pytest.raises(BudgetExceeded):
        gw.complete(
            guard,
            "m",
            [{"role": "user", "content": "x" * 100}],
            max_output_tokens=4000,  # would push worst-case to $0.08
        )
    assert client.calls == 0
    guard.release(Decimal("0.04"))
    assert guard.reserved_usd == 0
