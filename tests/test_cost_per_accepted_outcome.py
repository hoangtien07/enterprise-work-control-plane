"""North-Star metric — GET /metrics/cost-per-accepted-outcome.

Spec §11/§16 ("Cost-adjusted Accepted Work Outcomes"; glossary
"$/verified-outcome — gồm retry + failed runs + approval"):
every $ the tenant burns (accepted or not) amortized over the runs that
reached VERIFIED (sealed manifest) inside the window.

Event: `engine.close()` emits one `metric_events` row kind="outcome",
resolution="accepted", deduped on workrun_id — written in the same
transaction as the run's VERIFIED status so a crash can never split the
denominator from the seal it counts. Spend is ledger-derived only
(invariant 7 — the ledger is the $ truth).

Definitions pinned here:
- accepted_outcomes: distinct workrun_ids with an accepted outcome
  event in the window (event ts = accepted_at).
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


def _cpao(client, **params):
    resp = client.get("/metrics/cost-per-accepted-outcome", params=params)
    assert resp.status_code == 200, resp.text
    return resp.json()


def _outcome_events(store_dir, tenant="demo"):
    return _store(store_dir).list_metric_events(tenant, kind="outcome")


# -- the accepted-outcome event -------------------------------------------------


def test_seal_emits_one_accepted_outcome_event(client, store_dir):
    wid = _sealed_run(client)
    [e] = _outcome_events(store_dir)
    assert e["resolution"] == "accepted"
    assert e["outcome"] == "invoice_recon"
    assert e["workrun_id"] == wid
    assert e["ts"] > time.time() - 60  # ts IS accepted_at
    detail = e["detail_json"]
    assert isinstance(detail, str)
    import json

    d = json.loads(detail)
    assert d["lane"] == "pack"
    assert d["usd"] == 0.0  # no LLM calls on the pack path
    assert d["calls"] == 0
    assert d["tokens"] == 0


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
    [e] = _outcome_events(store_dir)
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
    assert e["resolution"] == "accepted"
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
    assert json.loads(e["detail_json"])["lane"] == "general"


def test_double_seal_never_double_counts(client, store_dir):
    wid = _sealed_run(client)
    # VERIFIED is terminal — a second approval cannot reach close()
    resp = client.post(
        f"/workruns/{wid}/decisions",
        json={"decided_by": "kt@x.vn", "answer": "approve"},
    )
    assert resp.status_code == 409
    assert len(_outcome_events(store_dir)) == 1
    # a replayed seal write is a no-op on the denominator row
    store = _store(store_dir)
    store.save_run_accepted(store.load_run(wid))
    assert len(_outcome_events(store_dir)) == 1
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
    assert len(store.list_metric_events("demo", kind="outcome")) == 1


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


class _Noop:
    def execute(self, ctx, task, complete):
        complete()
        return TaskStatus.CANDIDATE_COMPLETE
