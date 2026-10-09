"""North-Star metric — GET /metrics/cost-per-accepted-outcome.

Spec §11/§16 ("Cost-adjusted Accepted Work Outcomes"; glossary
"$/verified-outcome — gồm retry + failed runs + approval"):
every $ the tenant burns (accepted or not) amortized over the runs
whose outcomes were ACCEPTED inside the window.

A2′ semantic fix (post-council amendment 4): the seal and the
acceptance are DIFFERENT events —
- `engine.close()` emits `resolution="verified"` in the seal's own
  transaction (VERIFIED row + manifest + event atomically — a crash
  can never leave a verified run whose manifest/event is missing).
- `save_outcome_accepted` emits `resolution="accepted"` when a user
  (POST /workruns/{id}/accept) or an automated policy
  (auto_accept_verified) accepts the outcome — ts = accepted_at,
  detail {actor, via}. The dev-mode TestClient app auto-accepts
  (require_auth off ⇒ policy on); keyed apps need the explicit call.

Spend is ledger-derived only (invariant 7 — the ledger is the $
truth); detail.cost_coverage stamps which spend classes it covers.

Definitions pinned here:
- verified_outcomes: distinct workrun_ids with a verified event.
- accepted_outcomes: distinct workrun_ids with an accepted event.
- total_usd: every ledger entry (at >= since) across ALL the tenant's
  runs — failed/abandoned/open spend is real cost.
- productive_usd: the subset of total_usd spent by accepted runs
  (same window rule — productive_usd <= total_usd always).
- cost_per_accepted_outcome = total_usd / accepted_outcomes.
"""
import io
import time
import zipfile
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from ewcp.api.app import create_app
from ewcp.kernel.errors import CandidateCompletionOnly
from ewcp.kernel.evidence import CheckResult, StateCheck
from ewcp.kernel.models import (
    SpendEntry,
    TaskMode,
    TaskRequest,
    TaskStatus,
)
from ewcp.kernel.persistence import SqliteStore
from ewcp.kernel.run import ExecutionStrategy, ExecutorRegistry, WorkRunEngine

FIX = Path(__file__).parent.parent / "fixtures" / "recon"


@pytest.fixture()
def store_dir(tmp_path):
    return tmp_path / "store"


@pytest.fixture()
def client(tmp_path, store_dir):
    app = create_app(store_dir=store_dir, work_dir=tmp_path / "work")
    return TestClient(app)


def _store(store_dir) -> SqliteStore:
    return SqliteStore(store_dir / "runs.db")


def _zip_of(dirpath: Path) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for p in sorted(dirpath.glob("*.xml")):
            z.write(p, p.name)
    return buf.getvalue()


def _uploads():
    return {
        "invoices_zip": (
            "invoices.zip", _zip_of(FIX / "invoices"), "application/zip"
        ),
        "books": (
            "misa_export.csv",
            (FIX / "books" / "misa_export.csv").read_bytes(),
            "text/csv",
        ),
    }


def _post_task(client, *, intent, tenant="demo", files=None):
    return client.post(
        "/tasks",
        data={"intent": intent, "tenant_id": tenant},
        files=files or {},
    )


def _answer_questions(client, wid: str, view: dict) -> None:
    for q in view["pending_questions"]:
        answer = (
            "xác nhận đúng"
            if q["kind"] == "anomaly_confirm"
            else "giữ nguyên và trình duyệt"
        )
        resp = client.post(
            f"/workruns/{wid}/decisions",
            json={
                "decided_by": "kt@x.vn",
                "answer": answer,
                "decision_id": q["decision_id"],
            },
        )
        assert resp.status_code == 200, resp.text


def _sealed_run(client, tenant="demo") -> str:
    resp = _post_task(
        client,
        intent="đối soát hóa đơn",
        tenant=tenant,
        files=_uploads(),
    )
    wid = resp.json()["workrun_id"]
    _answer_questions(client, wid, resp.json())
    resp = client.post(
        f"/workruns/{wid}/decisions",
        json={"decided_by": "kt@x.vn", "answer": "approve"},
    )
    assert resp.json()["status"] == "verified"
    return wid


def _open_run(client, tenant="demo") -> str:
    """A run routed into a governed lane but paused awaiting inputs —
    never sealed; its spend is real cost with no accepted outcome."""
    resp = _post_task(client, intent="đối soát hóa đơn", tenant=tenant)
    assert resp.json()["status"] == "awaiting_input"
    return resp.json()["workrun_id"]


def _spend(store_dir, workrun_id: str, usd: str, tokens=100, at=None):
    _store(store_dir).save_spend(
        SpendEntry(
            workrun_id=workrun_id,
            model="m",
            tokens=tokens,
            usd=Decimal(usd),
            at=time.time() if at is None else at,
        )
    )


def _cpao(client, _key=None, **params):
    resp = client.get(
        "/metrics/cost-per-accepted-outcome",
        params=params,
        headers={"X-Api-Key": _key} if _key else {},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def _outcome_events(store_dir, tenant="demo", resolution=None):
    evs = _store(store_dir).list_metric_events(tenant, kind="outcome")
    if resolution is not None:
        evs = [e for e in evs if e["resolution"] == resolution]
    return evs


KEYS = {"k-a": "tenant-a", "k-b": "tenant-b"}


@pytest.fixture()
def keyed_client(tmp_path):
    """Keyed app — tenant keys configured ⇒ auto-accept policy OFF by
    default, so a sealed run is verified-but-unaccepted until an
    explicit POST /workruns/{id}/accept."""
    app = create_app(
        store_dir=tmp_path / "store",
        work_dir=tmp_path / "work",
        tenant_keys=KEYS,
    )
    return TestClient(app), tmp_path


def _post_task_keyed(client, *, intent, key="k-a", files=None):
    return client.post(
        "/tasks",
        headers={"X-Api-Key": key},
        data={"intent": intent},
        files=files or {},
    )


def _answer_questions_keyed(client, wid: str, view: dict, key="k-a"):
    for q in view["pending_questions"]:
        answer = (
            "xác nhận đúng"
            if q["kind"] == "anomaly_confirm"
            else "giữ nguyên và trình duyệt"
        )
        resp = client.post(
            f"/workruns/{wid}/decisions",
            headers={"X-Api-Key": key},
            json={
                "decided_by": "kt@x.vn",
                "answer": answer,
                "decision_id": q["decision_id"],
            },
        )
        assert resp.status_code == 200, resp.text


def _sealed_run_keyed(client, key="k-a") -> str:
    resp = _post_task_keyed(
        client,
        intent="đối soát hóa đơn",
        key=key,
        files=_uploads(),
    )
    assert resp.status_code == 200, resp.text
    wid = resp.json()["workrun_id"]
    _answer_questions_keyed(client, wid, resp.json(), key=key)
    resp = client.post(
        f"/workruns/{wid}/decisions",
        headers={"X-Api-Key": key},
        json={"decided_by": "kt@x.vn", "answer": "approve"},
    )
    assert resp.json()["status"] == "verified", resp.text
    return wid


# -- the outcome events --------------------------------------------------------


def test_seal_emits_verified_then_policy_acceptance(client, store_dir):
    """Dev-mode app auto-accepts (no auth ⇒ auto_accept_verified on):
    seal emits 'verified' in the seal tx, then the policy emits
    'accepted' — two distinct events, distinct timestamps."""
    wid = _sealed_run(client)
    evs = _outcome_events(store_dir)
    assert [e["resolution"] for e in evs] == ["verified", "accepted"]
    v, a = evs
    assert v["outcome"] == "invoice_recon"
    assert v["workrun_id"] == wid
    assert v["ts"] > time.time() - 60  # ts IS verified_at
    assert a["ts"] >= v["ts"]  # accepted_at follows the seal
    detail = v["detail_json"]
    assert isinstance(detail, str)
    import json

    d = json.loads(detail)
    assert d["lane"] == "pack"
    assert d["usd"] == 0.0  # no LLM calls on the pack path
    assert d["calls"] == 0
    assert d["tokens"] == 0
    assert d["cost_coverage"] == ["llm_gateway"]
    da = json.loads(a["detail_json"])
    assert da["actor"] == "policy:auto_accept_verified"
    assert da["via"] == "policy"


def test_seal_records_ledger_spend_on_the_event(client, store_dir):
    resp = _post_task(
        client, intent="đối soát hóa đơn", files=_uploads()
    )
    wid = resp.json()["workrun_id"]
    _answer_questions(client, wid, resp.json())
    # spend lands before the seal — the ledger must precede the run
    _spend(store_dir, wid, "0.1234", tokens=250)
    resp = client.post(
        f"/workruns/{wid}/decisions",
        json={"decided_by": "kt@x.vn", "answer": "approve"},
    )
    assert resp.json()["status"] == "verified"
    [e] = _outcome_events(store_dir, resolution="verified")
    import json

    d = json.loads(e["detail_json"])
    assert d["usd"] == pytest.approx(0.1234)
    assert d["calls"] == 1
    assert d["tokens"] == 250


def test_engine_close_emits_event_without_api(tmp_path):
    """The emission lives at the seal, not the HTTP layer — cli/invoke
    paths that close a run through the same engine count identically."""
    store = SqliteStore(tmp_path / "s.db")
    engine = WorkRunEngine(ExecutorRegistry(), store=store)
    engine._registry.register(ExecutionStrategy.DETERMINISTIC, _Noop())
    run = engine.run(
        TaskRequest(
            intent="x",
            mode=TaskMode.GOVERNED_WORKFLOW,
            outcome_type="invoice_recon",
            tenant_id="demo",
        ),
        ExecutionStrategy.DETERMINISTIC,
    )
    engine.close(run, [StateCheck("ok", CheckResult.PASS)])
    [e] = store.list_metric_events("demo", kind="outcome")
    assert e["resolution"] == "verified"
    assert e["workrun_id"] == run.workrun_id


def test_engine_close_general_lane_label(tmp_path):
    store = SqliteStore(tmp_path / "s.db")
    engine = WorkRunEngine(ExecutorRegistry(), store=store)
    engine._registry.register(ExecutionStrategy.DETERMINISTIC, _Noop())
    run = engine.run(
        TaskRequest(
            intent="x",
            mode=TaskMode.GOVERNED_WORKFLOW,
            outcome_type="general",
            tenant_id="demo",
        ),
        ExecutionStrategy.DETERMINISTIC,
    )
    engine.close(run, [StateCheck("ok", CheckResult.PASS)])
    import json

    [e] = store.list_metric_events("demo", kind="outcome")
    assert e["resolution"] == "verified"
    assert json.loads(e["detail_json"])["lane"] == "general"


def test_double_seal_never_double_counts(client, store_dir):
    wid = _sealed_run(client)
    # VERIFIED is terminal — a second approval cannot reach close()
    resp = client.post(
        f"/workruns/{wid}/decisions",
        json={"decided_by": "kt@x.vn", "answer": "approve"},
    )
    assert resp.status_code == 409
    assert len(_outcome_events(store_dir)) == 2  # verified + accepted
    # a replayed seal write is a no-op on the denominator rows
    store = _store(store_dir)
    store.save_run_accepted(store.load_run(wid))
    assert len(_outcome_events(store_dir, resolution="verified")) == 1
    s = _cpao(client, tenant_id="demo", days=1)
    assert s["accepted_outcomes"] == 1


def test_close_after_verified_raises_and_does_not_emit(tmp_path):
    store = SqliteStore(tmp_path / "s.db")
    engine = WorkRunEngine(ExecutorRegistry(), store=store)
    engine._registry.register(ExecutionStrategy.DETERMINISTIC, _Noop())
    run = engine.run(
        TaskRequest(
            intent="x",
            mode=TaskMode.GOVERNED_WORKFLOW,
            outcome_type="invoice_recon",
            tenant_id="demo",
        ),
        ExecutionStrategy.DETERMINISTIC,
    )
    engine.close(run, [StateCheck("ok", CheckResult.PASS)])
    with pytest.raises(CandidateCompletionOnly):
        engine.close(run, [StateCheck("ok", CheckResult.PASS)])
    evs = store.list_metric_events("demo", kind="outcome")
    assert [e["resolution"] for e in evs] == ["verified"]


# -- the endpoint ---------------------------------------------------------------


def test_cpao_counts_failed_and_open_spend_in_numerator(
    client, store_dir
):
    """Spec: cost per ACCEPTED — failed/abandoned spend stays in the
    numerator (total_usd), only accepted runs' spend is productive."""
    accepted = _sealed_run(client)
    _spend(store_dir, accepted, "0.50")

    open_wid = _open_run(client)
    _spend(store_dir, open_wid, "1.50")

    # a run that died: spend incurred, no outcome
    failed_wid = _open_run(client)
    store = _store(store_dir)
    run = store.load_run(failed_wid)
    run._transition(TaskStatus.FAILED)
    store.save_run(run)
    _spend(store_dir, failed_wid, "0.25")

    s = _cpao(client, tenant_id="demo", days=7)
    assert s["accepted_outcomes"] == 1
    assert s["total_usd"] == pytest.approx(2.25)
    assert s["productive_usd"] == pytest.approx(0.50)
    assert s["unproductive_usd"] == pytest.approx(1.75)
    assert s["cost_per_accepted_outcome"] == pytest.approx(2.25)
    assert s["productive_cost_per_accepted"] == pytest.approx(0.50)


def test_cpao_acceptance_changes_denominator(client, store_dir):
    """Fake-run acceptance moves the denominator — a second seal halves
    the metric (the W4 roadmap's pinned test)."""
    _sealed_run(client)
    _spend(store_dir, _open_run(client), "2.00")
    first = _cpao(client, tenant_id="demo", days=7)
    assert first["accepted_outcomes"] == 1
    assert first["cost_per_accepted_outcome"] == pytest.approx(2.00)

    _sealed_run(client)
    second = _cpao(client, tenant_id="demo", days=7)
    assert second["accepted_outcomes"] == 2
    assert second["cost_per_accepted_outcome"] == pytest.approx(1.00)


def test_cpao_by_outcome_type_breakdown(client, store_dir):
    wid = _sealed_run(client)
    _spend(store_dir, wid, "0.40")
    other = _open_run(client)  # same pack — awaiting inputs
    _spend(store_dir, other, "0.60")
    s = _cpao(client, tenant_id="demo", days=7)
    row = s["by_outcome_type"]["invoice_recon"]
    assert row["accepted"] == 1
    assert row["productive_usd"] == pytest.approx(0.40)
    assert row["total_usd"] == pytest.approx(1.00)
    assert s["by_outcome_type"]["invoice_recon"][
        "cost_per_accepted_outcome"
    ] == pytest.approx(1.00)


def test_cpao_tenant_partition(client, store_dir):
    _sealed_run(client, tenant="demo")
    _sealed_run(client, tenant="other")
    s = _cpao(client, tenant_id="demo", days=7)
    assert s["accepted_outcomes"] == 1
    assert s["tenant_id"] == "demo"
    s_other = _cpao(client, tenant_id="other", days=7)
    assert s_other["accepted_outcomes"] == 1
    # spend rows keyed to the other tenant's run never leak in
    other_wid = _open_run(client, tenant="other")
    _spend(store_dir, other_wid, "9.99")
    assert _cpao(client, tenant_id="demo")["total_usd"] == 0.0


def test_cpao_window_filters_events_and_spend(client, store_dir):
    _sealed_run(client)
    # an acceptance that predates the window does not count
    _store(store_dir).save_metric_event(
        "demo",
        "outcome",
        outcome="invoice_recon",
        workrun_id="wr-stale",
        resolution="accepted",
        detail={"usd": 5.0, "lane": "pack"},
        ts=time.time() - 10 * 86400,
    )
    s1 = _cpao(client, tenant_id="demo", days=1)
    assert s1["accepted_outcomes"] == 1
    s30 = _cpao(client, tenant_id="demo", days=30)
    assert s30["accepted_outcomes"] == 2
    # spend outside the window leaves the numerator too
    open_wid = _open_run(client)
    _spend(store_dir, open_wid, "7.00", at=time.time() - 10 * 86400)
    s1b = _cpao(client, tenant_id="demo", days=1)
    assert s1b["total_usd"] == 0.0
    assert s1b["productive_usd"] == 0.0


def test_cpao_empty_window(client):
    s = _cpao(client, tenant_id="demo", days=7)
    assert s["verified_outcomes"] == 0
    assert s["accepted_outcomes"] == 0
    assert s["total_usd"] == 0.0
    assert s["productive_usd"] == 0.0
    assert s["unproductive_usd"] == 0.0
    assert s["cost_per_accepted_outcome"] is None
    assert s["productive_cost_per_accepted"] is None
    assert s["by_outcome_type"] == {}


def test_cpao_requires_tenant(client):
    resp = client.get("/metrics/cost-per-accepted-outcome")
    assert resp.status_code == 422


# -- verified vs accepted (A2′ split) -------------------------------------------


def test_keyed_seal_is_verified_not_accepted(keyed_client):
    """Auth deployment without the auto-accept policy: a sealed run
    lands in verified_outcomes, NOT the accepted denominator — until
    an explicit acceptance."""
    client, kp = keyed_client
    wid = _sealed_run_keyed(client)
    s = _cpao(client, _key="k-a", days=1)
    assert s["verified_outcomes"] == 1
    assert s["accepted_outcomes"] == 0
    assert s["cost_per_accepted_outcome"] is None
    assert s["by_outcome_type"]["invoice_recon"]["verified"] == 1
    assert s["by_outcome_type"]["invoice_recon"]["accepted"] == 0
    evs = _store(kp / "store").list_metric_events(
        "tenant-a", kind="outcome"
    )
    assert [e["resolution"] for e in evs] == ["verified"]

    resp = client.post(
        f"/workruns/{wid}/accept",
        headers={"X-Api-Key": "k-a"},
        json={"accepted_by": "kt@x.vn"},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["accepted"] is True
    assert body["idempotent_replay"] is False

    s2 = _cpao(client, _key="k-a", days=1)
    assert s2["accepted_outcomes"] == 1
    assert s2["verified_outcomes"] == 1
    import json

    evs = _store(kp / "store").list_metric_events(
        "tenant-a", kind="outcome"
    )
    acc = [e for e in evs if e["resolution"] == "accepted"]
    [a] = acc
    # the audit identity is the authenticated principal, not the
    # body's self-declared label
    assert json.loads(a["detail_json"])["actor"] == "tenant:tenant-a"


def test_accept_replay_is_idempotent(keyed_client):
    client, kp = keyed_client
    wid = _sealed_run_keyed(client)
    first = client.post(
        f"/workruns/{wid}/accept",
        headers={"X-Api-Key": "k-a"},
        json={},
    ).json()
    second = client.post(
        f"/workruns/{wid}/accept",
        headers={"X-Api-Key": "k-a"},
        json={"accepted_by": "someone-else"},
    ).json()
    assert second["idempotent_replay"] is True
    assert second["accepted_at"] == first["accepted_at"]
    assert len(
        _store(kp / "store").list_metric_events(
            "tenant-a", kind="outcome"
        )
    ) == 2


def test_accept_rejects_unverified_and_unknown(keyed_client):
    client, _ = keyed_client
    resp = client.post(
        "/workruns/nope/accept", headers={"X-Api-Key": "k-a"}, json={}
    )
    assert resp.status_code == 404
    # awaiting_input run — cannot accept what isn't verified
    resp = _post_task_keyed(client, intent="đối soát hóa đơn")
    wid = resp.json()["workrun_id"]
    assert resp.json()["status"] == "awaiting_input"
    resp = client.post(
        f"/workruns/{wid}/accept", headers={"X-Api-Key": "k-a"}, json={}
    )
    assert resp.status_code == 409
    # cross-tenant existence stays hidden
    other = _post_task_keyed(client, intent="đối soát hóa đơn", key="k-b")
    resp = client.post(
        f"/workruns/{other.json()['workrun_id']}/accept",
        headers={"X-Api-Key": "k-a"},
        json={},
    )
    assert resp.status_code == 404


def test_seal_commit_is_one_transaction(tmp_path):
    """Crash-consistency (audit amendment 4): the VERIFIED row, the
    verified event and the manifest commit atomically — a failure mid
    write leaves NO partial seal."""
    from ewcp.kernel.evidence import VerificationManifest

    store = SqliteStore(tmp_path / "s.db")
    engine = WorkRunEngine(ExecutorRegistry(), store=store)
    engine._registry.register(ExecutionStrategy.DETERMINISTIC, _Noop())
    run = engine.run(
        TaskRequest(
            intent="x",
            mode=TaskMode.GOVERNED_WORKFLOW,
            outcome_type="invoice_recon",
            tenant_id="demo",
        ),
        ExecutionStrategy.DETERMINISTIC,
    )
    manifest = VerificationManifest.create(
        run.workrun_id, [StateCheck("ok", CheckResult.PASS)]
    )

    def boom(_m):
        raise RuntimeError("crash mid seal commit")

    store._save_manifest_row = boom  # simulate the crash point
    with pytest.raises(RuntimeError):
        store.save_run_accepted(run, manifest=manifest)
    # nothing landed: no VERIFIED row update, no metric event, no manifest
    assert store.load_run(run.workrun_id).status is not TaskStatus.VERIFIED
    assert store.list_metric_events("demo", kind="outcome") == []
    with pytest.raises(Exception):
        store.load_manifest(run.workrun_id)


def test_legacy_accepted_events_migrate_to_verified(tmp_path):
    """Pre-fix DBs carry seal-time 'accepted' rows (detail has
    ledger-derived 'calls'); reopening the store renames them to
    'verified'. Rows written by the NEW accept path ({actor,via}) are
    genuine acceptances and must survive untouched."""
    import json
    import sqlite3

    db = tmp_path / "s.db"
    store = SqliteStore(db)
    store.save_metric_event(
        "demo",
        "outcome",
        outcome="invoice_recon",
        workrun_id="wr-legacy",
        resolution="accepted",
        detail={"usd": 1.0, "tokens": 5, "calls": 1, "lane": "pack"},
    )
    store.close()
    # simulate a genuine post-fix acceptance row landing before the
    # next boot (written directly, like save_outcome_accepted would)
    conn = sqlite3.connect(str(db))
    conn.execute(
        "INSERT INTO metric_events"
        " (tenant_id, kind, ts, outcome, workrun_id, resolution,"
        "  detail_json) VALUES (?,?,?,?,?,?,?)",
        (
            "demo",
            "outcome",
            time.time(),
            "invoice_recon",
            "wr-real",
            "accepted",
            json.dumps({"actor": "tenant:demo", "via": "api"}),
        ),
    )
    conn.commit()
    conn.close()

    store = SqliteStore(db)  # migration runs on open
    evs = {
        e["workrun_id"]: e["resolution"]
        for e in store.list_metric_events("demo", kind="outcome")
    }
    assert evs == {"wr-legacy": "verified", "wr-real": "accepted"}


def test_accept_concurrent_two_connections_single_event(tmp_path):
    """Two store objects on the same db file racing
    save_outcome_accepted: the uq_metric_events_outcome constraint makes
    exactly one row land; the loser replays the winner's accepted_at —
    the instance-local lock alone could not guarantee this."""
    import threading

    db = tmp_path / "s.db"
    store1 = SqliteStore(db)
    engine = WorkRunEngine(ExecutorRegistry(), store=store1)
    engine._registry.register(ExecutionStrategy.DETERMINISTIC, _Noop())
    run = engine.run(
        TaskRequest(
            intent="x",
            mode=TaskMode.GOVERNED_WORKFLOW,
            outcome_type="invoice_recon",
            tenant_id="demo",
        ),
        ExecutionStrategy.DETERMINISTIC,
    )
    engine.close(run, [StateCheck("ok", CheckResult.PASS)])
    run = store1.load_run(run.workrun_id)

    store2 = SqliteStore(db)
    results, errors = [], []
    barrier = threading.Barrier(3)

    def accept(store, actor):
        barrier.wait()
        try:
            results.append(
                store.save_outcome_accepted(run, actor=actor, via="api")
            )
        except Exception as exc:  # collected — asserted below
            errors.append(exc)

    t1 = threading.Thread(target=accept, args=(store1, "tenant:demo"))
    t2 = threading.Thread(target=accept, args=(store2, "tenant:demo"))
    t1.start()
    t2.start()
    barrier.wait()
    t1.join()
    t2.join()

    assert errors == []
    evs = [
        e
        for e in store1.list_metric_events("demo", kind="outcome")
        if e["resolution"] == "accepted"
    ]
    assert len(evs) == 1
    assert sorted(r["replay"] for r in results) == [False, True]
    assert results[0]["accepted_at"] == results[1]["accepted_at"]


def test_retention_delete_run_preserves_cpao(client, store_dir):
    """#110: run content deletion must not silently shrink the CpAO
    numerator while the acceptance denominator survives — ledger rows
    are telemetry and outlive the workrun row."""
    wid = _sealed_run(client)  # dev-mode auto-accept: accepted event
    _spend(store_dir, wid, "1.20")
    before = _cpao(client, tenant_id="demo", days=7)
    assert before["accepted_outcomes"] == 1
    assert before["total_usd"] == pytest.approx(1.20)
    assert before["productive_usd"] == pytest.approx(1.20)

    _store(store_dir).delete_run(wid)

    after = _cpao(client, tenant_id="demo", days=7)
    # timestamps move between calls — compare the metric fields
    for field in (
        "accepted_outcomes", "verified_outcomes", "total_usd",
        "productive_usd", "unproductive_usd",
        "cost_per_accepted_outcome", "productive_cost_per_accepted",
        "by_outcome_type",
    ):
        assert after[field] == before[field], field


def test_failed_run_spend_survives_retention_delete(client, store_dir):
    """#110: failed-run spend stays in the numerator even after its
    run row is swept — the metric reports real cost, not survivor cost."""
    wid = _open_run(client)
    store = _store(store_dir)
    run = store.load_run(wid)
    run._transition(TaskStatus.FAILED)
    store.save_run(run)
    _spend(store_dir, wid, "0.75")

    store.delete_run(wid)

    s = _cpao(client, tenant_id="demo", days=7)
    assert s["accepted_outcomes"] == 0
    assert s["total_usd"] == pytest.approx(0.75)
    assert s["unproductive_usd"] == pytest.approx(0.75)


def test_deleted_run_spend_stays_tenant_scoped(client, store_dir):
    """Cross-tenant: tenant B must never see tenant A's retained spend,
    before or after the run row is deleted."""
    wid_a = _sealed_run(client, tenant="tenantA")
    _spend(store_dir, wid_a, "2.00")
    _store(store_dir).delete_run(wid_a)

    b = _cpao(client, tenant_id="tenantB", days=7)
    assert b["total_usd"] == 0
    assert b["accepted_outcomes"] == 0
    a = _cpao(client, tenant_id="tenantA", days=7)
    assert a["total_usd"] == pytest.approx(2.00)
    assert a["accepted_outcomes"] == 1


def test_legacy_ledger_rows_backfill_tenant_on_open(tmp_path):
    """Migration: a DB written before ledger.tenant_id existed gets the
    column + backfill on open, so already-live spend joins the window —
    and opening the same file twice is safe (idempotent)."""
    import sqlite3

    db = tmp_path / "old.db"
    # build the legacy shape: full schema first, then drop the new
    # ledger cols so the store's migration exercises ALTER + backfill
    store0 = SqliteStore(db)
    store0.close()
    conn = sqlite3.connect(str(db))
    conn.execute("ALTER TABLE ledger DROP COLUMN tenant_id")
    conn.execute("ALTER TABLE ledger DROP COLUMN outcome_type")
    conn.execute(
        "INSERT INTO workruns (workrun_id, tenant_id, task_json, status,"
        " updated_at, created_at)"
        " VALUES ('wr-old', 'demo',"
        " '{\"outcome_type\": \"invoice_recon\"}', 'verified', 0, 0)"
    )
    conn.execute(
        "INSERT INTO ledger (workrun_id, model, tokens, usd, at,"
        " virtual_key) VALUES ('wr-old', 'm', 5, '0.30', ?, '')",
        (time.time(),),
    )
    conn.commit()
    conn.close()

    store = SqliteStore(db)
    rows = store.spend_since("demo", 0)
    assert len(rows) == 1
    assert rows[0]["workrun_id"] == "wr-old"
    assert rows[0]["outcome_type"] == "invoice_recon"
    assert Decimal(rows[0]["usd"]) == Decimal("0.30")

    # second open: ALTER+backfill must be a no-op, row unchanged
    store2 = SqliteStore(db)
    assert len(store2.spend_since("demo", 0)) == 1


def test_reconcile_unaccepted_policy_replays_pending(tmp_path):
    """#111: crash between the seal commit and the auto-accept emit
    leaves a VERIFIED run with `auto_accept_pending` recorded but no
    accepted event. Boot reconcile re-emits the recorded intent —
    actor stays the policy, via='policy-reconcile' marks the replay;
    re-running reconcile is a no-op (uq index), and the seal itself
    never forges human acceptance."""
    import json
    import sqlite3

    db = tmp_path / "s.db"
    store1 = SqliteStore(db)
    engine1 = WorkRunEngine(
        ExecutorRegistry(), store=store1, auto_accept_verified=True
    )
    engine1._registry.register(ExecutionStrategy.DETERMINISTIC, _Noop())
    run = engine1.run(
        TaskRequest(
            intent="x",
            mode=TaskMode.GOVERNED_WORKFLOW,
            outcome_type="invoice_recon",
            tenant_id="demo",
        ),
        ExecutionStrategy.DETERMINISTIC,
    )
    engine1.close(run, [StateCheck("ok", CheckResult.PASS)])
    evs = store1.list_metric_events("demo", kind="outcome")
    verified = [e for e in evs if e["resolution"] == "verified"][0]
    assert json.loads(verified["detail_json"])["auto_accept_pending"] is True

    # crash: the policy emit never landed — same state as a kill
    # between the two commits, reproduced honestly by deleting the row
    conn = sqlite3.connect(str(db))
    conn.execute(
        "DELETE FROM metric_events WHERE resolution='accepted'"
    )
    conn.commit()
    conn.close()

    # new process: policy now OFF — the recorded intent still replays
    store2 = SqliteStore(db)
    engine2 = WorkRunEngine(
        ExecutorRegistry(), store=store2, auto_accept_verified=False
    )
    replayed = engine2.reconcile_unaccepted_policy()
    assert [r.workrun_id for r in replayed] == [run.workrun_id]

    evs = store2.list_metric_events("demo", kind="outcome")
    accepted = [e for e in evs if e["resolution"] == "accepted"]
    assert len(accepted) == 1
    detail = json.loads(accepted[0]["detail_json"])
    assert detail["actor"] == "policy:auto_accept_verified"
    assert detail["via"] == "policy-reconcile"

    # idempotent: a second boot reconcile does not double-emit
    assert engine2.reconcile_unaccepted_policy() == []
    evs = store2.list_metric_events("demo", kind="outcome")
    assert len([e for e in evs if e["resolution"] == "accepted"]) == 1


def test_no_pending_flag_no_reconcile(tmp_path):
    """A run sealed under a policy-off engine must never gain an
    accepted event from reconcile — the seal recorded no such intent."""
    store = SqliteStore(tmp_path / "s.db")
    engine = WorkRunEngine(
        ExecutorRegistry(), store=store, auto_accept_verified=False
    )
    engine._registry.register(ExecutionStrategy.DETERMINISTIC, _Noop())
    run = engine.run(
        TaskRequest(
            intent="x",
            mode=TaskMode.GOVERNED_WORKFLOW,
            outcome_type="invoice_recon",
            tenant_id="demo",
        ),
        ExecutionStrategy.DETERMINISTIC,
    )
    engine.close(run, [StateCheck("ok", CheckResult.PASS)])

    engine2 = WorkRunEngine(
        ExecutorRegistry(), store=store, auto_accept_verified=True
    )
    assert engine2.reconcile_unaccepted_policy() == []
    evs = store.list_metric_events("demo", kind="outcome")
    assert [e["resolution"] for e in evs] == ["verified"]


def test_reconcile_skips_deleted_pending_run(tmp_path):
    """Review finding (post-#113): delete_run keeps metric_events, so a
    VERIFIED+pending run that is later deleted leaves its verified
    event behind — reconcile must SKIP the orphan, not raise
    KernelError and take boot down with it."""
    import json
    import sqlite3

    db = tmp_path / "s.db"
    store1 = SqliteStore(db)
    engine1 = WorkRunEngine(
        ExecutorRegistry(), store=store1, auto_accept_verified=True
    )
    engine1._registry.register(ExecutionStrategy.DETERMINISTIC, _Noop())
    run = engine1.run(
        TaskRequest(
            intent="x",
            mode=TaskMode.GOVERNED_WORKFLOW,
            outcome_type="invoice_recon",
            tenant_id="demo",
        ),
        ExecutionStrategy.DETERMINISTIC,
    )
    engine1.close(run, [StateCheck("ok", CheckResult.PASS)])
    conn = sqlite3.connect(str(db))
    conn.execute("DELETE FROM metric_events WHERE resolution='accepted'")
    conn.commit()
    conn.close()
    # retention sweep removes the run; the pending verified event stays
    store1.delete_run(run.workrun_id)

    store2 = SqliteStore(db)
    engine2 = WorkRunEngine(
        ExecutorRegistry(), store=store2, auto_accept_verified=True
    )
    assert engine2.reconcile_unaccepted_policy() == []


def test_intent_routing_spend_is_tenant_scoped(tmp_path):
    """Intent-router model charges use synthetic ids
    `intent:<tenant>:<ns>` with no workrun row — their spend still
    belongs to the tenant's CpAO numerator."""
    store = SqliteStore(tmp_path / "s.db")
    store.save_spend(
        SpendEntry(
            workrun_id=f"intent:demo:{time.time_ns()}",
            model="m",
            tokens=10,
            usd=Decimal("0.05"),
            at=time.time(),
        )
    )
    rows = store.spend_since("demo", 0)
    assert len(rows) == 1
    assert Decimal(rows[0]["usd"]) == Decimal("0.05")
    assert store.spend_since("other-tenant", 0) == []


def test_legacy_admission_ledger_rows_backfill(tmp_path):
    """Pre-#113 admission-settle rows carry a product execution_run_id
    (no workrun row) — the tenant must be recovered from the
    budget_admissions row on reopen."""
    import sqlite3
    import time as _time

    db = tmp_path / "s.db"
    SqliteStore(db).close()
    conn = sqlite3.connect(str(db))
    conn.execute(
        "INSERT INTO budget_admissions"
        " (admission_id, tenant_id, execution_run_id, reserve_usd,"
        "  status, created_at, expires_at)"
        " VALUES ('adm-1','demo','exec-adm-1','1.0','settled',0,0)"
    )
    conn.execute(
        "INSERT INTO ledger (workrun_id, model, tokens, usd, at,"
        " virtual_key, tenant_id, outcome_type)"
        " VALUES ('exec-adm-1','m',5,'0.25',?,'vk',NULL,NULL)",
        (_time.time(),),
    )
    conn.commit()
    conn.close()

    store = SqliteStore(db)
    rows = store.spend_since("demo", 0)
    assert len(rows) == 1
    assert Decimal(rows[0]["usd"]) == Decimal("0.25")


def test_legacy_intent_ledger_rows_backfill(tmp_path):
    """Pre-fix intent-routing rows sit at tenant_id NULL — parsed back
    from the synthetic id on reopen; rows no source can scope stay
    NULL without breaking the open (SELECT-gate stays honest)."""
    import sqlite3
    import time as _time

    db = tmp_path / "s.db"
    SqliteStore(db).close()
    conn = sqlite3.connect(str(db))
    conn.execute(
        "INSERT INTO ledger (workrun_id, model, tokens, usd, at,"
        " virtual_key, tenant_id, outcome_type)"
        " VALUES ('intent:legacy:42','m',5,'0.10',?,'vk',NULL,NULL)",
        (_time.time(),),
    )
    conn.execute(
        "INSERT INTO ledger (workrun_id, model, tokens, usd, at,"
        " virtual_key, tenant_id, outcome_type)"
        " VALUES ('gone-forever','m',5,'0.99',?,'vk',NULL,NULL)",
        (_time.time(),),
    )
    conn.commit()
    conn.close()

    store = SqliteStore(db)
    assert len(store.spend_since("legacy", 0)) == 1
    # unrecoverable row stays unscoped, open is unharmed
    assert store.spend_since("gone-forever", 0) == []
    store2 = SqliteStore(db)
    assert len(store2.spend_since("legacy", 0)) == 1


def test_intent_spend_colon_tenant_not_split(tmp_path):
    """SEC: a tenant named 'alpha:branch' produces
    'intent:alpha:branch:<ns>' — the tenant is everything up to the
    trailing ':<digits>', never truncated at the first colon."""
    store = SqliteStore(tmp_path / "s.db")
    store.save_spend(
        SpendEntry(
            workrun_id="intent:alpha:branch:123456789",
            model="m",
            tokens=10,
            usd=Decimal("0.05"),
            at=time.time(),
        )
    )
    assert len(store.spend_since("alpha:branch", 0)) == 1
    assert store.spend_since("alpha", 0) == []


def test_ambiguous_execution_run_id_stays_unscoped(tmp_path):
    """SEC: two tenants reusing the same execution_run_id — the
    backfill must NOT attribute the charge to either one (COUNT
    DISTINCT = 1 gate)."""
    import sqlite3
    import time as _time

    db = tmp_path / "s.db"
    SqliteStore(db).close()
    conn = sqlite3.connect(str(db))
    for adm, ten in (("adm-a", "alpha"), ("adm-b", "beta")):
        conn.execute(
            "INSERT INTO budget_admissions"
            " (admission_id, tenant_id, execution_run_id, reserve_usd,"
            "  status, created_at, expires_at)"
            " VALUES (?,?,?,'1.0','settled',0,0)",
            (adm, ten, "shared-exec"),
        )
    conn.execute(
        "INSERT INTO ledger (workrun_id, model, tokens, usd, at,"
        " virtual_key, tenant_id, outcome_type)"
        " VALUES ('shared-exec','m',5,'0.25',?,'vk',NULL,NULL)",
        (_time.time(),),
    )
    conn.commit()
    conn.close()

    store = SqliteStore(db)
    assert store.spend_since("alpha", 0) == []
    assert store.spend_since("beta", 0) == []


class _Noop:
    def execute(self, ctx, task, complete):
        complete()
        return TaskStatus.CANDIDATE_COMPLETE
