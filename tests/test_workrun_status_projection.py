"""A6-07 — `workrun_status` list projection on GET /workruns.

Founder-approved small list view (DECISION_QUEUE 2026-10-09): each row is
`{workrun_id, status, pending_decision, last_event_at, result_class}`
served by ONE batched SQL read — the old per-row `_run_view` (a decisions
query per run) is gone from the list surface; full truth stays on
GET /workruns/{id}.

Wire semantics pinned here:
- `status` is the RAW kernel TaskStatus value — consumers (ewcp-product
  `lifecycleStatus`) project; the kernel does not re-label.
- `pending_decision` is true iff a decisions row with status='pending'
  exists for the run (any kind — ask-back, approval, contract).
- `last_event_at` is the freshness bound: the kernel's last persisted
  mutation touching the run (workrun row write or decision activity).
- `result_class` is the kernel's persisted-outcome classification
  (`personal_erp`, `non_erp`, `restricted`); personal rows are only
  visible to their bound owner/requester actor.
"""

import time

import pytest
from fastapi.testclient import TestClient

from ewcp.kernel.models import (
    HumanDecision,
    TaskMode,
    TaskRequest,
    TaskStatus,
    WorkRun,
)
from ewcp.kernel.persistence import SqliteStore

KEYS = {"k-a": "tenant-a", "k-b": "tenant-b"}


def _app(tmp_path, **kw):
    from ewcp.api.app import create_app

    return create_app(
        store_dir=tmp_path / "s", work_dir=tmp_path / "w", **kw
    )


def _store(tmp_path) -> SqliteStore:
    d = tmp_path / "s"
    d.mkdir(exist_ok=True)
    return SqliteStore(d / "runs.db")


def _run(tenant="tenant-a", workrun_id=None, intent="x") -> WorkRun:
    run = WorkRun(
        task=TaskRequest(
            intent=intent,
            mode=TaskMode.EXPLORATORY,
            tenant_id=tenant,
        )
    )
    if workrun_id:
        run.workrun_id = workrun_id
    return run


def _seed(tmp_path, run: WorkRun) -> None:
    store = _store(tmp_path)
    store.save_run(run)


# -- projection shape --------------------------------------------------------


def test_list_emits_workrun_status_projection(tmp_path):
    run = _run(workrun_id="wr-proj-1")
    run._status = TaskStatus.RUNNING
    _seed(tmp_path, run)
    client = TestClient(_app(tmp_path))

    rows = client.get(
        "/workruns", params={"tenant_id": "tenant-a"}
    ).json()
    assert len(rows) == 1
    (row,) = rows
    # exactly the approved projection — raw kernel status, not a view
    assert row["workrun_id"] == "wr-proj-1"
    assert row["status"] == "running"
    assert row["pending_decision"] is False
    assert isinstance(row["last_event_at"], (int, float))


def test_projection_status_is_raw_kernel_value(tmp_path):
    """Every TaskStatus serializes as its lowercase enum value — the
    product's lifecycleStatus projects; the kernel never relabels."""
    store = _store(tmp_path)
    for status in TaskStatus:
        run = _run(workrun_id=f"wr-{status.value}")
        # VERIFIED can't be reached by direct assignment through the
        # transition table, but the store persists the column verbatim.
        run._status = status
        store.save_run(run)
    client = TestClient(_app(tmp_path))
    rows = {
        r["workrun_id"]: r
        for r in client.get(
            "/workruns", params={"tenant_id": "tenant-a"}
        ).json()
    }
    assert {r["status"] for r in rows.values()} == {
        s.value for s in TaskStatus
    }


# -- pending_decision flag ---------------------------------------------------


def test_pending_decision_flag_tracks_decisions_table(tmp_path):
    run = _run(workrun_id="wr-pend")
    run._status = TaskStatus.AWAITING_INPUT
    store = _store(tmp_path)
    store.save_run(run)
    store.save_decision(
        HumanDecision(workrun_id="wr-pend", prompt="thiếu gì?")
    )
    client = TestClient(_app(tmp_path))

    (row,) = client.get(
        "/workruns", params={"tenant_id": "tenant-a"}
    ).json()
    assert row["pending_decision"] is True


def test_pending_decision_clears_when_decided(tmp_path):
    store = _store(tmp_path)
    run = _run(workrun_id="wr-dec")
    store.save_run(run)
    d = HumanDecision(workrun_id="wr-dec", prompt="duyệt?")
    store.save_decision(d)
    store.save_decision(d.decide(by="ke-toan", answer="approve"))
    client = TestClient(_app(tmp_path))

    (row,) = client.get(
        "/workruns", params={"tenant_id": "tenant-a"}
    ).json()
    assert row["pending_decision"] is False


def test_decision_on_other_run_does_not_leak(tmp_path):
    store = _store(tmp_path)
    store.save_run(_run(workrun_id="wr-clean"))
    store.save_run(_run(workrun_id="wr-flagged"))
    store.save_decision(
        HumanDecision(workrun_id="wr-flagged", prompt="q?")
    )
    client = TestClient(_app(tmp_path))

    rows = {
        r["workrun_id"]: r["pending_decision"]
        for r in client.get(
            "/workruns", params={"tenant_id": "tenant-a"}
        ).json()
    }
    assert rows == {"wr-clean": False, "wr-flagged": True}


# -- last_event_at freshness -------------------------------------------------


def test_last_event_at_is_last_persisted_mutation(tmp_path):
    store = _store(tmp_path)
    run = _run(workrun_id="wr-fresh")
    store.save_run(run)
    client = TestClient(_app(tmp_path))
    (row,) = client.get(
        "/workruns", params={"tenant_id": "tenant-a"}
    ).json()
    first = row["last_event_at"]
    assert first > 0

    # a decision posted later IS event activity — last_event_at moves
    time.sleep(0.01)
    store.save_decision(
        HumanDecision(workrun_id="wr-fresh", prompt="q?", created_at=time.time())
    )
    (row,) = client.get(
        "/workruns", params={"tenant_id": "tenant-a"}
    ).json()
    assert row["last_event_at"] > first


def test_last_event_at_covers_decided_activity(tmp_path):
    """A decision being answered is also freshness-relevant activity —
    the bound is max(workrun write, any decision timestamp)."""
    store = _store(tmp_path)
    run = _run(workrun_id="wr-dec-ts")
    store.save_run(run)
    time.sleep(0.01)
    decided = HumanDecision(workrun_id="wr-dec-ts", prompt="q?").decide(
        by="ke-toan", answer="approve"
    )
    store.save_decision(decided)
    client = TestClient(_app(tmp_path))
    (row,) = client.get(
        "/workruns", params={"tenant_id": "tenant-a"}
    ).json()
    assert row["last_event_at"] >= decided.decided_at


# -- workrun_ids filter (product's batched lookup) ----------------------------


def test_workrun_ids_filter_returns_only_requested(tmp_path):
    store = _store(tmp_path)
    for wid in ("wr-a", "wr-b", "wr-c"):
        store.save_run(_run(workrun_id=wid))
    client = TestClient(_app(tmp_path))

    rows = client.get(
        "/workruns",
        params={"tenant_id": "tenant-a", "workrun_ids": "wr-a,wr-c"},
    ).json()
    assert {r["workrun_id"] for r in rows} == {"wr-a", "wr-c"}


def test_workrun_ids_filter_omits_unknown_ids(tmp_path):
    _seed(tmp_path, _run(workrun_id="wr-real"))
    client = TestClient(_app(tmp_path))
    rows = client.get(
        "/workruns",
        params={
            "tenant_id": "tenant-a",
            "workrun_ids": "wr-real,wr-ghost",
        },
    ).json()
    assert [r["workrun_id"] for r in rows] == ["wr-real"]


# -- no N+1 (the point of the approval) ---------------------------------------


def test_list_is_one_batched_query(tmp_path, monkeypatch):
    """The list surface must not fan out per row: load_run /
    list_pending_decisions / load_ledger are all per-run reads and any
    call from the list path is an N+1 regression."""
    store = _store(tmp_path)
    for wid in ("wr-1", "wr-2", "wr-3"):
        store.save_run(_run(workrun_id=wid))
    store.save_decision(HumanDecision(workrun_id="wr-2", prompt="q?"))

    def _boom(*a, **kw):
        raise AssertionError("per-row fetch on the list path (N+1)")

    monkeypatch.setattr(SqliteStore, "load_run", _boom)
    monkeypatch.setattr(SqliteStore, "list_pending_decisions", _boom)
    monkeypatch.setattr(SqliteStore, "load_ledger", _boom)
    client = TestClient(_app(tmp_path))
    rows = client.get(
        "/workruns", params={"tenant_id": "tenant-a"}
    ).json()
    assert len(rows) == 3


# -- tenant scoping -----------------------------------------------------------


def test_projection_stays_tenant_scoped(tmp_path):
    store = _store(tmp_path)
    store.save_run(_run(tenant="tenant-a", workrun_id="wr-a"))
    store.save_run(_run(tenant="tenant-b", workrun_id="wr-b"))
    client = TestClient(_app(tmp_path, tenant_keys=KEYS))
    h_a = {"X-Api-Key": "k-a"}

    rows = client.get("/workruns", headers=h_a).json()
    assert [r["workrun_id"] for r in rows] == ["wr-a"]
    # the ids filter cannot cross the tenant partition either
    rows = client.get(
        "/workruns",
        headers=h_a,
        params={"workrun_ids": "wr-b"},
    ).json()
    assert rows == []


# -- RB1: result_class + actor-filtered personal rows -------------------------
#
# Ported from the reviewed R2-10 status-classification line
# (cbfa2ed / c80676f / 0989bbf). These tests fail on V4 base 315a2ca0
# because its list projection has neither result_class nor the personal-row
# actor filter.


def test_projection_hides_other_actors_personal_erp_run_status(tmp_path):
    store = _store(tmp_path)
    store.save_run(_run(tenant="tenant-a", workrun_id="wr-general"))
    for wid, outcome, context in (
        (
            "wr-read-a",
            "erp_reads",
            {"delegated_erp_owner": "user:a"},
        ),
        (
            "wr-read-b",
            "erp_reads",
            {"delegated_erp_owner": "user:b"},
        ),
        (
            "wr-write-a",
            "erp_write_po",
            {"proposed_action": {"requester": "user:a@tenant:tenant-a"}},
        ),
        (
            "wr-write-b",
            "erp_write_po",
            {"proposed_action": {"requester": "user:b@tenant:tenant-a"}},
        ),
    ):
        store.save_run(
            WorkRun(
                TaskRequest(
                    intent=wid,
                    mode=TaskMode.GOVERNED_OUTCOME,
                    outcome_type=outcome,
                    tenant_id="tenant-a",
                    context=context,
                ),
                workrun_id=wid,
            )
        )

    client = TestClient(_app(tmp_path, tenant_keys=KEYS))
    actor_a = {"X-Api-Key": "k-a", "X-Ewcp-Actor": "user:a"}
    rows = client.get("/workruns", headers=actor_a).json()
    ids = {row["workrun_id"] for row in rows}
    assert ids == {"wr-general", "wr-read-a", "wr-write-a"}

    malformed_actor_rows = client.get(
        "/workruns", headers={"X-Api-Key": "k-a", "X-Ewcp-Actor": ""}
    ).json()
    assert {row["workrun_id"] for row in malformed_actor_rows} == {"wr-general"}


def test_status_result_class_uses_persisted_outcome_type_not_intent(tmp_path):
    store = _store(tmp_path)
    # A caller-controlled intent can mention an ERP outcome, but the
    # status classification is based only on the kernel-persisted type.
    store.save_run(
        WorkRun(
            TaskRequest(
                intent="erp_reads",
                mode=TaskMode.GOVERNED_OUTCOME,
                outcome_type="invoice_recon",
                tenant_id="tenant-a",
            ),
            workrun_id="wr-forged-alias",
        )
    )
    store.save_run(
        WorkRun(
            TaskRequest(
                intent="read invoices",
                mode=TaskMode.GOVERNED_OUTCOME,
                outcome_type="erp_reads",
                tenant_id="tenant-a",
                context={"delegated_erp_owner": "user:a"},
            ),
            workrun_id="wr-personal-erp",
        )
    )
    client = TestClient(_app(tmp_path, tenant_keys=KEYS))

    rows = client.get(
        "/workruns",
        headers={"X-Api-Key": "k-a", "X-Ewcp-Actor": "user:a"},
    ).json()
    by_id = {row["workrun_id"]: row for row in rows}
    assert by_id["wr-forged-alias"]["result_class"] == "non_erp"
    assert by_id["wr-personal-erp"]["result_class"] == "personal_erp"
    assert set(by_id["wr-forged-alias"]) == {
        "workrun_id",
        "status",
        "pending_decision",
        "last_event_at",
        "result_class",
    }
    assert set(by_id["wr-personal-erp"]) == set(
        by_id["wr-forged-alias"]
    )


def test_status_result_class_hides_personal_without_actor(tmp_path):
    store = _store(tmp_path)
    store.save_run(
        WorkRun(
            TaskRequest(
                intent="reconcile invoices",
                mode=TaskMode.GOVERNED_OUTCOME,
                outcome_type="invoice_recon",
                tenant_id="tenant-a",
            ),
            workrun_id="wr-non-erp",
        )
    )
    store.save_run(
        WorkRun(
            TaskRequest(
                intent="read invoices",
                mode=TaskMode.GOVERNED_OUTCOME,
                outcome_type="erp_reads",
                tenant_id="tenant-a",
                context={"delegated_erp_owner": "user:a"},
            ),
            workrun_id="wr-personal-erp",
        )
    )
    client = TestClient(_app(tmp_path, tenant_keys=KEYS))

    rows = client.get("/workruns", headers={"X-Api-Key": "k-a"}).json()
    assert {row["workrun_id"] for row in rows} == {"wr-non-erp"}
    assert rows[0]["result_class"] == "non_erp"


def test_status_result_class_restricts_unknown_and_legacy_types(tmp_path):
    store = _store(tmp_path)
    for wid, outcome in (("wr-unknown", "legacy_pack"), ("wr-no-type", None)):
        store.save_run(
            WorkRun(
                TaskRequest(
                    intent="ordinary task",
                    mode=TaskMode.EXPLORATORY,
                    outcome_type=outcome,
                    tenant_id="tenant-a",
                ),
                workrun_id=wid,
            )
        )
    client = TestClient(_app(tmp_path, tenant_keys=KEYS))

    rows = client.get("/workruns", headers={"X-Api-Key": "k-a"}).json()
    assert {row["workrun_id"]: row["result_class"] for row in rows} == {
        "wr-unknown": "restricted",
        "wr-no-type": "restricted",
    }


def test_status_result_class_restricts_malformed_persisted_task_json(tmp_path):
    store = _store(tmp_path)
    malformed = _run(workrun_id="wr-malformed")
    malformed_shape = _run(workrun_id="wr-malformed-shape")
    malformed_encoding = _run(workrun_id="wr-malformed-encoding")
    store.save_run(malformed)
    store.save_run(malformed_shape)
    store.save_run(malformed_encoding)
    store._conn.execute(
        "UPDATE workruns SET task_json=? WHERE workrun_id=?",
        ("{malformed", malformed.workrun_id),
    )
    store._conn.execute(
        "UPDATE workruns SET task_json=? WHERE workrun_id=?",
        (
            '{"outcome_type": {}, "context": null}',
            malformed_shape.workrun_id,
        ),
    )
    store._conn.execute(
        "UPDATE workruns SET task_json=? WHERE workrun_id=?",
        (b"\xff", malformed_encoding.workrun_id),
    )
    store._conn.commit()
    client = TestClient(_app(tmp_path, tenant_keys=KEYS))

    response = client.get("/workruns", headers={"X-Api-Key": "k-a"})
    assert response.status_code == 200
    rows = response.json()
    assert len(rows) == 1
    assert rows[0]["workrun_id"] == malformed_shape.workrun_id
    assert rows[0]["result_class"] == "restricted"


def test_status_result_class_does_not_resurrect_purged_run(tmp_path):
    store = _store(tmp_path)
    run = WorkRun(
        TaskRequest(
            intent="read invoices",
            mode=TaskMode.GOVERNED_OUTCOME,
            outcome_type="erp_reads",
            tenant_id="tenant-a",
            context={"delegated_erp_owner": "user:a"},
        ),
        workrun_id="wr-purged",
    )
    store.save_run(run)
    store.delete_run(run.workrun_id)
    client = TestClient(_app(tmp_path, tenant_keys=KEYS))

    response = client.get(
        "/workruns",
        headers={"X-Api-Key": "k-a", "X-Ewcp-Actor": "user:a"},
    )
    assert response.status_code == 200
    assert response.json() == []
