"""NEXT.md item 12 — evidence tiers get producers.

Engine records an ExecutionReceipt per attempt (kernel-observed events,
not executor self-report); executors declare Deliverables via the
completion signal; close() assembles the EvidenceBundle (receipt +
deliverable ids + manifest trace). All persisted/recoverable.
"""

import pytest

from ewcp.kernel.evidence import CheckResult, EvidenceBundle, StateCheck
from ewcp.kernel.models import (
    Deliverable,
    TaskMode,
    TaskRequest,
    TaskStatus,
)
from ewcp.kernel.persistence import SqliteStore
from ewcp.kernel.run import ExecutionStrategy, ExecutorRegistry, WorkRunEngine


class _Producing:
    def execute(self, ctx, task, complete):
        complete(
            deliverables=[
                Deliverable(
                    deliverable_id="del-1",
                    sha256="a" * 64,
                    kind="report",
                )
            ]
        )
        return TaskStatus.CANDIDATE_COMPLETE


class _Failing:
    def execute(self, ctx, task, complete):
        complete()
        return TaskStatus.FAILED


class _Boom:
    def execute(self, ctx, task, complete):
        raise RuntimeError("kaput")


def _engine(store=None):
    return WorkRunEngine(ExecutorRegistry(), store=store)


def _task():
    return TaskRequest(intent="x", mode=TaskMode.GOVERNED_WORKFLOW)


def _run(engine, executor):
    engine._registry.register(ExecutionStrategy.DETERMINISTIC, executor)
    return engine.run(_task(), ExecutionStrategy.DETERMINISTIC)


def test_receipt_records_dispatch_and_signal():
    run = _run(_engine(), _Producing())
    types = [e["type"] for e in run.receipt.events]
    assert "dispatch" in types
    assert "candidate_signal" in types
    assert "terminal" in types
    assert run.receipt.attempt_id == run.attempts[0].attempt_id


def test_terminal_failure_recorded_in_receipt():
    run = _run(_engine(), _Failing())
    assert run.status is TaskStatus.FAILED
    events = run.receipt.events
    assert events[-1]["type"] == "terminal"
    assert events[-1]["status"] == "failed"


def test_executor_throw_recorded_in_receipt():
    engine = _engine()
    engine._registry.register(ExecutionStrategy.DETERMINISTIC, _Boom())
    with pytest.raises(RuntimeError):
        engine.run(_task(), ExecutionStrategy.DETERMINISTIC)
    run = engine.runs()[-1]
    types = [e["type"] for e in run.receipt.events]
    assert "throw" in types
    assert "terminal" in types


def test_deliverables_wired_into_run():
    run = _run(_engine(), _Producing())
    assert len(run.deliverables) == 1
    assert run.deliverables[0].sha256 == "a" * 64


def test_close_builds_evidence_bundle():
    engine = _engine()
    run = _run(engine, _Producing())
    manifest = engine.close(run, [StateCheck("ok", CheckResult.PASS)])
    bundle = run.bundle
    assert isinstance(bundle, EvidenceBundle)
    assert bundle.receipt.attempt_id == run.receipt.attempt_id
    assert bundle.deliverable_ids == ["del-1"]
    assert manifest.manifest_hash in bundle.traces


def test_no_bundle_before_close():
    run = _run(_engine(), _Producing())
    assert run.bundle is None


def test_evidence_recoverable(tmp_path):
    store = SqliteStore(tmp_path / "ewcp.db")
    engine = _engine(store=store)
    run = _run(engine, _Producing())
    engine.close(run, [StateCheck("ok", CheckResult.PASS)])

    engine2 = _engine(store=SqliteStore(tmp_path / "ewcp.db"))
    recovered = engine2.recover(run.workrun_id)
    assert recovered.receipt.attempt_id == run.receipt.attempt_id
    assert [e["type"] for e in recovered.receipt.events] == [
        e["type"] for e in run.receipt.events
    ]
    assert recovered.deliverables[0].deliverable_id == "del-1"

    bundle = store.load_bundle(run.workrun_id)
    assert bundle.deliverable_ids == ["del-1"]
    assert bundle.receipt.attempt_id == recovered.receipt.attempt_id


def test_failed_run_receipt_recoverable(tmp_path):
    store = SqliteStore(tmp_path / "ewcp.db")
    engine = _engine(store=store)
    run = _run(engine, _Failing())
    recovered = _engine(SqliteStore(tmp_path / "ewcp.db")).recover(
        run.workrun_id
    )
    assert recovered.status is TaskStatus.FAILED
    assert recovered.receipt.events[-1]["status"] == "failed"
