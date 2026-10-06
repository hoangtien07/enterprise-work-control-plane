"""NEXT.md item 9 — persistence: SQLite entities + FS CAS.

WorkRun/Attempt/manifest/ledger/HumanDecision recoverable sau restart;
tenant_id là partition key cho mọi query + CAS path.
"""

from decimal import Decimal

import pytest

from ewcp.kernel.errors import CapabilityDenied, KernelError
from ewcp.kernel.evidence import CheckResult, StateCheck
from ewcp.kernel.models import (
    HumanDecision,
    TaskMode,
    TaskRequest,
    TaskStatus,
)
from ewcp.kernel.persistence import FileCAS, SqliteStore
from ewcp.kernel.run import ExecutionStrategy, ExecutorRegistry, WorkRunEngine
from ewcp.runtime.llm_gateway import SpendEntry


class _Completing:
    def execute(self, ctx, task, complete):
        complete()
        return TaskStatus.CANDIDATE_COMPLETE


class _Boom:
    def execute(self, ctx, task, complete):
        raise RuntimeError("executor exploded")


def _store(tmp_path):
    return SqliteStore(tmp_path / "ewcp.db")


def _engine(store):
    reg = ExecutorRegistry()
    return WorkRunEngine(reg, store=store)


def _governed(tenant="acme"):
    return TaskRequest(
        intent="x", mode=TaskMode.GOVERNED_WORKFLOW, tenant_id=tenant
    )


def test_run_recoverable_after_restart(tmp_path):
    store = _store(tmp_path)
    engine = _engine(store)
    engine._registry.register(ExecutionStrategy.DETERMINISTIC, _Completing())
    run = engine.run(_governed(), ExecutionStrategy.DETERMINISTIC)
    engine.close(run, [StateCheck("ok", CheckResult.PASS)])
    assert run.status is TaskStatus.VERIFIED

    recovered = _engine(_store(tmp_path)).recover(run.workrun_id)
    assert recovered.status is TaskStatus.VERIFIED
    assert recovered.task.intent == "x"
    assert recovered.task.tenant_id == "acme"
    assert len(recovered.attempts) == 1


def test_failed_run_recoverable(tmp_path):
    store = _store(tmp_path)
    engine = _engine(store)
    engine._registry.register(ExecutionStrategy.DETERMINISTIC, _Boom())
    with pytest.raises(RuntimeError):
        engine.run(_governed(), ExecutionStrategy.DETERMINISTIC)
    (run,) = engine.runs()

    recovered = _engine(_store(tmp_path)).recover(run.workrun_id)
    assert recovered.status is TaskStatus.FAILED


def test_manifest_recoverable(tmp_path):
    store = _store(tmp_path)
    engine = _engine(store)
    engine._registry.register(ExecutionStrategy.DETERMINISTIC, _Completing())
    run = engine.run(_governed(), ExecutionStrategy.DETERMINISTIC)
    m = engine.close(
        run,
        [StateCheck("totals", CheckResult.PASS, validator_ref="recon:v1",
                    evidence_hash="abc123")],
    )

    m2 = _store(tmp_path).load_manifest(run.workrun_id)
    assert m2.manifest_hash == m.manifest_hash
    assert m2.checks[0].validator_ref == "recon:v1"
    assert m2.checks[0].evidence_hash == "abc123"


def test_ledger_recoverable(tmp_path):
    store = _store(tmp_path)
    store.save_spend(
        SpendEntry(workrun_id="wr-1", model="m", tokens=100, usd=Decimal("0.1"))
    )
    store.save_spend(
        SpendEntry(workrun_id="wr-1", model="m", tokens=50, usd=Decimal("0.05"))
    )
    store.save_spend(
        SpendEntry(workrun_id="wr-2", model="m", tokens=1, usd=Decimal("0.01"))
    )

    ledger = _store(tmp_path).load_ledger("wr-1")
    assert len(ledger) == 2
    assert sum(e.usd for e in ledger) == Decimal("0.15")
    assert ledger[0].tokens == 100


def test_ledger_virtual_key_roundtrip(tmp_path):
    """M-EA3: spend charged under a WorkRun virtual key keeps the key in
    the ledger — the audit trail binds a call to its minted session."""
    store = _store(tmp_path)
    store.save_spend(
        SpendEntry(
            workrun_id="wr-1",
            model="m",
            tokens=10,
            usd=Decimal("0.001"),
            virtual_key="vk-abc",
        )
    )
    store.save_spend(
        SpendEntry(workrun_id="wr-1", model="m", tokens=5, usd=Decimal("0"))
    )
    ledger = store.load_ledger("wr-1")
    assert ledger[0].virtual_key == "vk-abc"
    assert ledger[1].virtual_key == ""  # legacy rows default empty


def test_tenant_partition(tmp_path):
    store = _store(tmp_path)
    engine = _engine(store)
    engine._registry.register(ExecutionStrategy.DETERMINISTIC, _Completing())
    r1 = engine.run(_governed(tenant="acme"), ExecutionStrategy.DETERMINISTIC)
    r2 = engine.run(_governed(tenant="globex"), ExecutionStrategy.DETERMINISTIC)

    acme = _store(tmp_path).list_runs(tenant_id="acme")
    assert {r.workrun_id for r in acme} == {r1.workrun_id}
    globex = _store(tmp_path).list_runs(tenant_id="globex")
    assert {r.workrun_id for r in globex} == {r2.workrun_id}


def test_recover_missing_run_raises(tmp_path):
    with pytest.raises(KernelError):
        _engine(_store(tmp_path)).recover("wr-nope")


def _flaky_load(store, vanished_id):
    real_load = store.load_run

    def flaky(workrun_id):
        if workrun_id == vanished_id:
            raise KernelError(f"unknown workrun {workrun_id!r}")
        return real_load(workrun_id)

    return flaky


def test_list_runs_skips_run_vanished_mid_listing(tmp_path, monkeypatch):
    """A run row can disappear between the id enumeration and load_run
    (retention sweep, concurrent delete) — the listing skips it instead
    of 500ing the whole tenant rail."""
    store = _store(tmp_path)
    engine = _engine(store)
    engine._registry.register(ExecutionStrategy.DETERMINISTIC, _Completing())
    r1 = engine.run(_governed(tenant="acme"), ExecutionStrategy.DETERMINISTIC)
    r2 = engine.run(_governed(tenant="acme"), ExecutionStrategy.DETERMINISTIC)

    monkeypatch.setattr(store, "load_run", _flaky_load(store, r2.workrun_id))
    runs = store.list_runs(tenant_id="acme")
    assert [r.workrun_id for r in runs] == [r1.workrun_id]


def test_list_runs_by_thread_skips_vanished(tmp_path, monkeypatch):
    store = _store(tmp_path)
    engine = _engine(store)
    engine._registry.register(ExecutionStrategy.DETERMINISTIC, _Completing())
    task = _governed(tenant="acme")
    task.context["thread_id"] = "t1"
    r1 = engine.run(task, ExecutionStrategy.DETERMINISTIC)
    task2 = _governed(tenant="acme")
    task2.context["thread_id"] = "t1"
    r2 = engine.run(task2, ExecutionStrategy.DETERMINISTIC)

    monkeypatch.setattr(store, "load_run", _flaky_load(store, r2.workrun_id))
    runs = store.list_runs_by_thread("acme", "t1")
    assert [r.workrun_id for r in runs] == [r1.workrun_id]


def test_cas_roundtrip_and_dedup(tmp_path):
    cas = FileCAS(tmp_path / "cas")
    sha = cas.put("acme", b"invoice-bytes")
    assert cas.put("acme", b"invoice-bytes") == sha  # content-addressed dedup
    assert cas.get("acme", sha) == b"invoice-bytes"
    assert cas.exists("acme", sha)


def test_cas_tenant_isolation_and_traversal(tmp_path):
    cas = FileCAS(tmp_path / "cas")
    sha = cas.put("acme", b"secret")
    assert not cas.exists("globex", sha)
    with pytest.raises(KernelError):
        cas.get("globex", sha)
    for bad in ["../x", "..\\x", "a/b", "", "not-hex!"]:
        with pytest.raises(CapabilityDenied):
            cas.get("acme", bad)
    with pytest.raises(CapabilityDenied):
        cas.put("../evil", b"x")


def test_human_decision_roundtrip(tmp_path):
    store = _store(tmp_path)
    d = HumanDecision(workrun_id="wr-1", prompt="duyệt chi?", options=("yes", "no"))
    store.save_decision(d)

    loaded = _store(tmp_path).load_decision(d.decision_id)
    assert loaded.status.value == "pending"
    assert loaded.workrun_id == "wr-1"

    decided = loaded.decide(by="ke-toan", answer="yes")
    _store(tmp_path).save_decision(decided)
    final = _store(tmp_path).load_decision(d.decision_id)
    assert final.status.value == "decided"
    assert final.decided_by == "ke-toan"
    assert final.answer == "yes"


def test_pending_decisions_listable(tmp_path):
    store = _store(tmp_path)
    store.save_decision(HumanDecision(workrun_id="wr-1", prompt="a?"))
    d2 = HumanDecision(workrun_id="wr-1", prompt="b?").decide(by="u", answer="ok")
    store.save_decision(d2)

    pending = _store(tmp_path).list_pending_decisions("wr-1")
    assert len(pending) == 1
    assert pending[0].prompt == "a?"


def test_decision_row_with_null_options_loads(tmp_path):
    # rows written by older/other writers can carry JSON-null (or SQL NULL
    # via older schemas) options — loading must not crash the run view
    import sqlite3

    store = _store(tmp_path)
    store.save_decision(HumanDecision(workrun_id="wr-1", prompt="a?"))
    conn = sqlite3.connect(tmp_path / "ewcp.db")
    conn.execute(
        "INSERT INTO decisions (decision_id, workrun_id, prompt,"
        " options_json, status, created_at, kind)"
        " VALUES ('d-null', 'wr-1', 'legacy?', 'null', 'pending', 1.0,"
        " 'approval')"
    )
    conn.commit()
    conn.close()

    loaded = _store(tmp_path).load_decision("d-null")
    assert loaded.options == ()
    assert loaded.status.value == "pending"
