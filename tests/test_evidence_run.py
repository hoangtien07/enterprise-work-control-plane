"""Invariants 3, 8: self-report can't close a run; failed checks can't seal;
FOUNDATION_AGENT seam exists but stays unregistered until pulled."""

import pytest

from ewcp.kernel.errors import (
    CandidateCompletionOnly,
    UnregisteredStrategy,
    VerificationFailed,
)
from ewcp.kernel.evidence import CheckResult, StateCheck, VerificationManifest
from ewcp.kernel.models import TaskMode, TaskRequest, TaskStatus
from ewcp.kernel.run import ExecutionStrategy, ExecutorRegistry, WorkRunEngine


def test_manifest_wont_seal_on_failed_check():
    checks = [StateCheck("ledger_balances", CheckResult.FAIL)]
    with pytest.raises(VerificationFailed, match="ledger_balances"):
        VerificationManifest.create("wr-1", checks)


def test_manifest_seal_is_deterministic():
    checks = [StateCheck("ok", CheckResult.PASS, "n=10")]
    m1 = VerificationManifest.create("wr-1", checks)
    m2 = VerificationManifest.create("wr-1", checks)
    assert m1.manifest_hash == m2.manifest_hash


def test_self_report_cannot_close_run():
    engine = WorkRunEngine(ExecutorRegistry())
    run = engine_run(engine, TaskRequest(intent="x"))
    # executor never signaled completion — run stays RUNNING, not a candidate
    with pytest.raises(CandidateCompletionOnly):
        engine.close(run, [StateCheck("ok", CheckResult.PASS)])


def test_run_closes_only_via_manifest():
    engine = WorkRunEngine(ExecutorRegistry())
    registry = engine._registry
    registry.register(ExecutionStrategy.DETERMINISTIC, _NoopExecutor())
    run = engine.run(
        TaskRequest(intent="x", mode=TaskMode.GOVERNED_WORKFLOW),
        ExecutionStrategy.DETERMINISTIC,
    )
    assert run.status is TaskStatus.CANDIDATE_COMPLETE
    manifest = engine.close(run, [StateCheck("state_ok", CheckResult.PASS)])
    assert run.status is TaskStatus.VERIFIED
    assert manifest.workrun_id == run.workrun_id


def test_foundation_agent_unregistered_fails_loud():
    engine = WorkRunEngine(ExecutorRegistry())
    with pytest.raises(UnregisteredStrategy, match="foundation_agent"):
        engine.run(TaskRequest(intent="x"), ExecutionStrategy.FOUNDATION_AGENT)


class _NoopExecutor:
    def execute(self, ctx, task, complete):
        complete()
        return TaskStatus.CANDIDATE_COMPLETE


def engine_run(engine, task):
    """Helper: a WorkRun that ran but never got a completion signal."""
    from ewcp.kernel.models import WorkRun
    run = WorkRun(task=task)
    run.start_attempt()
    return run
