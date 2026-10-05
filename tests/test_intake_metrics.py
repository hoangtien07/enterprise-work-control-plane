"""P1.5 intake/run telemetry — governed_resolution_rate instrumentation.

breadth-council ROUND2 metric framework:
    governed_resolution_rate = involvement_rate x in_lane_success
      involvement_rate = % intakes routed into a governed lane
      in_lane_success  = % governed runs sealed (manifest) via approve

Events are appended to the store (metric_events, tenant-partitioned);
GET /metrics/summary exposes the raw counts in a ?days=N window.
Privacy: intent text is never stored — sha256[:16] of the normalized
text only (AGENTS.md: "Log không in PII").
"""
import hashlib
import io
import sqlite3
import unicodedata
import zipfile
from pathlib import Path
from typing import Callable

import pytest
from fastapi.testclient import TestClient

from ewcp.api.app import create_app
from ewcp.kernel.models import TaskRequest
from ewcp.kernel.outcome import InputReq, OutcomeSpec, RouteInfo
from ewcp.kernel.persistence import SqliteStore

FIX = Path(__file__).parent.parent / "fixtures" / "recon"


def _hash(intent: str) -> str:
    norm = unicodedata.normalize("NFC", intent.strip().lower())
    return hashlib.sha256(norm.encode()).hexdigest()[:16]


@pytest.fixture()
def store_dir(tmp_path):
    return tmp_path / "store"


@pytest.fixture()
def client(tmp_path, store_dir):
    app = create_app(store_dir=store_dir, work_dir=tmp_path / "work")
    return TestClient(app)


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


def _post_task(client, *, intent, files=None, data=None, headers=None):
    d = {"intent": intent, "tenant_id": "demo"}
    d.update(data or {})
    return client.post(
        "/tasks", data=d, files=files or {}, headers=headers or {}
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


def _sealed_run(client) -> str:
    resp = _post_task(
        client, intent="đối soát hóa đơn", files=_uploads()
    )
    wid = resp.json()["workrun_id"]
    _answer_questions(client, wid, resp.json())
    resp = client.post(
        f"/workruns/{wid}/decisions",
        json={"decided_by": "kt@x.vn", "answer": "approve"},
    )
    assert resp.json()["status"] == "verified"
    return wid


def _intake_rows(store_dir, tenant="demo"):
    return SqliteStore(store_dir / "runs.db").list_metric_events(
        tenant, kind="intake"
    )


def _summary(client, **params):
    resp = client.get("/metrics/summary", params=params)
    assert resp.status_code == 200, resp.text
    return resp.json()


# -- intake events -------------------------------------------------------------


def test_intake_event_records_hash_only_no_pii(client, store_dir):
    intent = "Đối Soát   HÓA ĐƠN tháng 9"
    resp = _post_task(client, intent=intent, files=_uploads())
    assert resp.status_code == 200, resp.text
    wid = resp.json()["workrun_id"]

    [row] = _intake_rows(store_dir)
    assert row["outcome"] == "invoice_recon"
    assert row["route_via"] == "keyword"
    assert row["workrun_id"] == wid
    assert row["intent_hash"] == _hash(intent)
    assert len(row["intent_hash"]) == 16
    # no PII: the raw text appears in no stored column
    assert all(intent not in str(v) for v in row.values())
    assert all("HÓA ĐƠN" not in str(v) for v in row.values())


def test_clarify_intake_event_outcome_null(client, store_dir):
    resp = _post_task(client, intent="xin chào, hôm nay trời đẹp")
    assert resp.json()["status"] == "clarify"
    [row] = _intake_rows(store_dir)
    assert row["outcome"] is None
    assert row["route_via"] == "keyword"
    assert row["workrun_id"] is None
    assert row["intent_hash"] == _hash("xin chào, hôm nay trời đẹp")


def test_intake_routed_missing_inputs_still_counts(client, store_dir):
    """Routed into a governed lane but paused for inputs: the intake
    counts as routed (involvement), the run opens and waits."""
    resp = _post_task(client, intent="đối soát hóa đơn")
    body = resp.json()
    assert body["status"] == "awaiting_input"
    [row] = _intake_rows(store_dir)
    assert row["outcome"] == "invoice_recon"
    assert row["workrun_id"] == body["workrun_id"]


def test_idempotent_replay_recorded_with_own_via(client, store_dir):
    h = {"Idempotency-Key": "k-1"}
    _post_task(client, intent="đối soát hóa đơn", files=_uploads(),
               headers=h)
    r2 = _post_task(client, intent="đối soát hóa đơn", files=_uploads(),
                    headers=h)
    assert r2.headers.get("idempotent-replay") == "true"
    rows = _intake_rows(store_dir)
    assert [r["route_via"] for r in rows] == ["keyword", "idempotent_replay"]
    assert rows[1]["outcome"] == "invoice_recon"


# -- clarify resolution ---------------------------------------------------------


def test_clarify_followup_routed_marks_converted(client, store_dir):
    _post_task(client, intent="hôm nay trời đẹp")          # clarify
    resp = _post_task(client, intent="đối soát hóa đơn")   # routed
    assert resp.json()["status"] == "awaiting_input"

    s = _summary(client, tenant_id="demo")
    assert s["clarify"]["opened"] == 1
    assert s["clarify"]["converted"] == 1
    assert s["clarify"]["reclarified"] == 0
    assert s["clarify"]["pending"] == 0
    assert s["clarify"]["dead"] == 0
    assert s["clarify"]["conversion_rate"] == 1.0

    # the conversion event names neither raw text — only the clarify's
    # hash and the intake row it resolves
    events = SqliteStore(store_dir / "runs.db").list_metric_events(
        "demo", kind="clarify"
    )
    [conv] = events
    assert conv["resolution"] == "converted"
    assert conv["outcome"] == "invoice_recon"
    assert conv["intent_hash"] == _hash("hôm nay trời đẹp")
    assert conv["workrun_id"] == resp.json()["workrun_id"]


def test_clarify_followup_clarify_marks_reclarified(client):
    """The answer to a clarify turn that itself falls through counts
    against conversion — the user rephrased and still did not route."""
    _post_task(client, intent="việc chưa rõ một")
    _post_task(client, intent="vẫn chưa rõ hai")
    s = _summary(client, tenant_id="demo")
    assert s["clarify"]["opened"] == 2
    assert s["clarify"]["reclarified"] == 1
    assert s["clarify"]["converted"] == 0
    assert s["clarify"]["pending"] == 1  # the newest clarify awaits an answer
    assert s["clarify"]["conversion_rate"] == 0.0


def test_clarify_dead_after_ttl(tmp_path):
    """No follow-up within the TTL -> conversion fail (dead)."""
    app = create_app(
        store_dir=tmp_path / "s",
        work_dir=tmp_path / "w",
        clarify_ttl_s=0,
    )
    c = TestClient(app)
    _post_task(c, intent="hôm nay trời đẹp")
    s = _summary(c, tenant_id="demo")
    assert s["clarify"]["opened"] == 1
    assert s["clarify"]["dead"] == 1
    assert s["clarify"]["pending"] == 0
    assert s["clarify"]["conversion_rate"] == 0.0


def test_clarify_stale_past_ttl_not_converted(tmp_path):
    """An intake arriving after the TTL must NOT rescue the dead
    clarify — it opens a new conversation, the old one stays dead."""
    app = create_app(
        store_dir=tmp_path / "s",
        work_dir=tmp_path / "w",
        clarify_ttl_s=0,
    )
    c = TestClient(app)
    _post_task(c, intent="hôm nay trời đẹp")
    _post_task(c, intent="đối soát hóa đơn")
    s = _summary(c, tenant_id="demo")
    assert s["clarify"]["converted"] == 0
    assert s["clarify"]["dead"] == 1


# -- run resolution -------------------------------------------------------------


def test_run_sealed_approved_counts(client):
    _sealed_run(client)
    s = _summary(client, tenant_id="demo")
    assert s["runs"]["total"] == 1
    assert s["runs"]["sealed_approved"] == 1
    assert s["runs"]["in_lane_success"] == 1.0


def test_run_rejected_is_misroute_signal(client):
    resp = _post_task(client, intent="đối soát hóa đơn", files=_uploads())
    wid = resp.json()["workrun_id"]
    _answer_questions(client, wid, resp.json())
    resp = client.post(
        f"/workruns/{wid}/decisions",
        json={"decided_by": "kt@x.vn", "answer": "reject"},
    )
    assert resp.status_code == 200
    s = _summary(client, tenant_id="demo")
    assert s["runs"]["rejected"] == 1
    assert s["runs"]["decision_events"]["reject"] == 1
    assert s["runs"]["sealed_approved"] == 0
    assert s["runs"]["in_lane_success"] == 0.0


def test_run_request_changes_counts_resubmit(client):
    resp = _post_task(client, intent="đối soát hóa đơn", files=_uploads())
    wid = resp.json()["workrun_id"]
    _answer_questions(client, wid, resp.json())
    resp = client.post(
        f"/workruns/{wid}/decisions",
        json={"decided_by": "kt@x.vn", "answer": "request_changes"},
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "awaiting_input"
    s = _summary(client, tenant_id="demo")
    assert s["runs"]["resubmit"] == 1
    assert s["runs"]["decision_events"]["request_changes"] == 1
    # still resumable — the class reflects the latest approval decision
    assert s["runs"]["sealed_approved"] == 0


def test_run_failed_pipeline_counts_failed(tmp_path):
    """A pipeline that throws leaves the run FAILED — telemetry must
    count it (failed bucket), not swallow it."""
    class _BoomStep:
        name = "boom"
        requires = None

        def run(self, task: TaskRequest) -> None:
            raise RuntimeError("ingest died")

    class _BoomPipeline:
        ingest_errors: list = []
        skipped: list = []

        def steps(self):
            return [_BoomStep()]

    boom = OutcomeSpec(
        outcome_type="boom_pack",
        description="pack whose pipeline always dies",
        requires_inputs=(),
        route=RouteInfo(
            patterns=(r"\bboom\b",),
            label="boom pack",
            example="boom task",
        ),
        intent_template="boom task",
        pipeline_factory=lambda task, run_input, out_parent, run_id=None: (
            _BoomPipeline()
        ),
    )
    app = create_app(
        store_dir=tmp_path / "s",
        work_dir=tmp_path / "w",
        extra_specs=[boom],
    )
    c = TestClient(app)
    resp = _post_task(c, intent="boom task please")
    assert resp.status_code == 422  # pipeline failed

    s = _summary(c, tenant_id="demo")
    assert s["runs"]["total"] == 1
    assert s["runs"]["failed"] == 1
    assert s["runs"]["in_lane_success"] == 0.0
    # the intake still counted as routed (involvement happened)
    assert s["intake"]["routed"] == 1
    events = SqliteStore(tmp_path / "s" / "runs.db").list_metric_events(
        "demo", kind="run"
    )
    assert [e["resolution"] for e in events] == ["failed"]


def test_run_open_then_abandoned_after_ttl(tmp_path):
    app = create_app(
        store_dir=tmp_path / "s",
        work_dir=tmp_path / "w",
        abandoned_ttl_s=0,
    )
    c = TestClient(app)
    _post_task(c, intent="đối soát hóa đơn")  # awaiting_input forever
    s = _summary(c, tenant_id="demo")
    assert s["runs"]["open"] == 0
    assert s["runs"]["abandoned"] == 1


def test_rejected_beats_abandoned(tmp_path):
    """A stale run with a reject decision classifies as rejected — the
    misroute signal outranks the age signal."""
    app = create_app(
        store_dir=tmp_path / "s",
        work_dir=tmp_path / "w",
        abandoned_ttl_s=0,
    )
    c = TestClient(app)
    resp = _post_task(c, intent="đối soát hóa đơn", files=_uploads())
    wid = resp.json()["workrun_id"]
    _answer_questions(c, wid, resp.json())
    c.post(
        f"/workruns/{wid}/decisions",
        json={"decided_by": "kt@x.vn", "answer": "reject"},
    )
    s = _summary(c, tenant_id="demo")
    assert s["runs"]["rejected"] == 1
    assert s["runs"]["abandoned"] == 0


def test_reconcile_interrupted_emits_failed(tmp_path):
    """Boot-time FAILED (interrupted run) records a resolution event
    like an executor throw."""
    (tmp_path / "s").mkdir(parents=True)
    store = SqliteStore(tmp_path / "s" / "runs.db")
    app = create_app(store_dir=tmp_path / "s", work_dir=tmp_path / "w")
    # simulate a crashed mid-attempt row: persisted as RUNNING
    run = store.load_run(  # noqa: F841 — persisted via engine below
        _run_id_running(store)
    )
    store.close()
    with TestClient(app):  # lifespan runs reconcile on boot
        pass
    events = SqliteStore(tmp_path / "s" / "runs.db").list_metric_events(
        "demo", kind="run"
    )
    assert any(e["resolution"] == "failed" for e in events)


def _run_id_running(store: SqliteStore) -> str:
    from ewcp.kernel.models import TaskMode, WorkRun

    task = TaskRequest(
        intent="x",
        mode=TaskMode.GOVERNED_OUTCOME,
        outcome_type="invoice_recon",
        tenant_id="demo",
    )
    run = WorkRun(task=task)
    run.start_attempt()
    store.save_run(run)
    return run.workrun_id


# -- summary wire shape + math --------------------------------------------------


def test_summary_wire_shape_empty(client):
    s = _summary(client, tenant_id="demo")
    assert s["tenant_id"] == "demo"
    assert s["window_days"] == 30
    assert isinstance(s["generated_at"], float)
    intake = s["intake"]
    assert intake["total"] == 0
    assert intake["routed"] == 0
    assert intake["clarify"] == 0
    assert intake["involvement_rate"] is None
    assert intake["by_via"] == {}
    assert intake["top_unmapped_intents"] == []
    clarify = s["clarify"]
    assert clarify == {
        "opened": 0,
        "converted": 0,
        "reclarified": 0,
        "dead": 0,
        "pending": 0,
        "conversion_rate": None,
    }
    runs = s["runs"]
    assert runs["total"] == 0
    for k in (
        "sealed_approved", "rejected", "resubmit", "failed",
        "cancelled", "abandoned", "open",
    ):
        assert runs[k] == 0
    assert runs["in_lane_success"] is None
    assert s["governed_resolution_rate"] is None


def test_summary_math_and_top_unmapped(client):
    """Full flow: 2 clarifies (same intent) + 3 routed. Pin the rates
    and the unmapped-intent ranking."""
    _post_task(client, intent="việc chưa map")   # clarify
    _post_task(client, intent="việc chưa map")   # clarify again -> #1 reclarified
    _post_task(client, intent="đối soát hóa đơn")  # routed, awaiting_input -> converts #2
    _sealed_run(client)                            # routed + sealed
    resp = _post_task(client, intent="đối soát hóa đơn", files=_uploads())
    wid = resp.json()["workrun_id"]
    _answer_questions(client, wid, resp.json())
    client.post(
        f"/workruns/{wid}/decisions",
        json={"decided_by": "kt@x.vn", "answer": "reject"},
    )

    s = _summary(client, tenant_id="demo")
    intake = s["intake"]
    assert intake["total"] == 5
    assert intake["routed"] == 3
    assert intake["clarify"] == 2
    assert intake["involvement_rate"] == pytest.approx(3 / 5)
    assert intake["top_unmapped_intents"] == [
        {"intent_hash": _hash("việc chưa map"), "count": 2}
    ]
    clarify = s["clarify"]
    assert clarify["opened"] == 2
    assert clarify["converted"] == 1
    assert clarify["reclarified"] == 1
    assert clarify["conversion_rate"] == pytest.approx(0.5)

    runs = s["runs"]
    assert runs["total"] == 3
    assert runs["sealed_approved"] == 1
    assert runs["rejected"] == 1
    assert runs["open"] == 1
    assert runs["in_lane_success"] == pytest.approx(1 / 3)
    assert s["governed_resolution_rate"] == pytest.approx(0.6 * (1 / 3))


# -- tenancy + window -----------------------------------------------------------


def test_summary_tenant_scoped(tmp_path):
    app = create_app(
        store_dir=tmp_path / "s",
        work_dir=tmp_path / "w",
        tenant_keys={"k-a": "tenant-a", "k-b": "tenant-b"},
    )
    c = TestClient(app)
    c.post(
        "/tasks",
        headers={"X-Api-Key": "k-a"},
        data={"intent": "đối soát hóa đơn"},
    )
    c.post(
        "/tasks",
        headers={"X-Api-Key": "k-b"},
        data={"intent": "hôm nay trời đẹp"},
    )
    sa = c.get("/metrics/summary", headers={"X-Api-Key": "k-a"}).json()
    sb = c.get("/metrics/summary", headers={"X-Api-Key": "k-b"}).json()
    assert sa["tenant_id"] == "tenant-a"
    assert sa["intake"]["routed"] == 1 and sa["intake"]["clarify"] == 0
    assert sa["runs"]["total"] == 1
    assert sb["intake"]["clarify"] == 1 and sb["intake"]["routed"] == 0
    assert sb["runs"]["total"] == 0
    # no key -> 401, bogus key -> 401; the claimed tenant_id param can
    # never cross tenants under keyed auth
    assert c.get("/metrics/summary").status_code == 401
    assert (
        c.get("/metrics/summary", headers={"X-Api-Key": "bogus"})
        .status_code == 401
    )


def test_summary_window_days_filters(client, store_dir):
    _post_task(client, intent="đối soát hóa đơn")
    # an intake from 40 days ago — straight into the store
    SqliteStore(store_dir / "runs.db").save_metric_event(
        "demo",
        "intake",
        intent_hash=_hash("intent cũ"),
        route_via="keyword",
        outcome=None,
        ts=__import__("time").time() - 40 * 86400,
    )
    s7 = _summary(client, tenant_id="demo", days=7)
    assert s7["intake"]["total"] == 1
    assert s7["clarify"]["opened"] == 0
    s45 = _summary(client, tenant_id="demo", days=45)
    assert s45["intake"]["total"] == 2
    assert s45["clarify"]["opened"] == 1
    # out-of-window clarify is not counted dead either — it's outside
    # the report window entirely


def test_summary_run_window_uses_created_at(client, store_dir):
    """Runs created before the window stay out even when recently
    updated — created_at, not updated_at, is the bucket key."""
    resp = _post_task(client, intent="đối soát hóa đơn")
    wid = resp.json()["workrun_id"]
    conn = sqlite3.connect(store_dir / "runs.db")
    conn.execute(
        "UPDATE workruns SET created_at=? WHERE workrun_id=?",
        (__import__("time").time() - 40 * 86400, wid),
    )
    conn.commit()
    conn.close()
    s7 = _summary(client, tenant_id="demo", days=7)
    assert s7["runs"]["total"] == 0
    s45 = _summary(client, tenant_id="demo", days=45)
    assert s45["runs"]["total"] == 1


def test_summary_days_param_validated(client):
    assert client.get(
        "/metrics/summary", params={"tenant_id": "demo", "days": 0}
    ).status_code == 422
    assert client.get(
        "/metrics/summary", params={"tenant_id": "demo", "days": 400}
    ).status_code == 422


def test_summary_requires_tenant(client):
    resp = client.get("/metrics/summary")
    assert resp.status_code == 422


# -- direct-run lane ------------------------------------------------------------


def test_direct_outcome_run_counts_in_lane_not_intake(client):
    """POST /outcomes/{t}/run bypasses intake (no routing decision) but
    its run still counts for in_lane_success."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for p in sorted((FIX / "invoices").glob("*.xml")):
            z.write(p, p.name)
    resp = client.post(
        "/outcomes/invoice_recon/run",
        data={
            "tenant_id": "demo",
            "mst_doanh_nghiep": "0300000001",
            "ky": "2025-09",
        },
        files={
            "invoices_zip": ("inv.zip", buf.getvalue(), "application/zip"),
            "books": (
                "b.csv",
                (FIX / "books" / "misa_export.csv").read_bytes(),
                "text/csv",
            ),
        },
    )
    assert resp.status_code == 200, resp.text
    wid = resp.json()["workrun_id"]
    # direct-run gets the same ask-back chain as intake — approve only
    # opens once the pending questions are decided
    _answer_questions(client, wid, resp.json())
    client.post(
        f"/workruns/{wid}/decisions",
        json={"decided_by": "kt@x.vn", "answer": "approve"},
    )
    s = _summary(client, tenant_id="demo")
    assert s["intake"]["total"] == 0  # no intake event — never routed
    assert s["runs"]["sealed_approved"] == 1
    assert s["runs"]["in_lane_success"] == 1.0


# -- demand telemetry (unmapped intents -> pack-roadmap signal) ----------


def _demand_rows(store_dir, tenant="demo"):
    return SqliteStore(store_dir / "runs.db").list_demand_intents(tenant)


def test_clarify_writes_demand_intent_row(client, store_dir):
    intent = "báo cáo tài chính tháng 9 cho công ty ABC"
    resp = _post_task(client, intent=intent)
    body = resp.json()
    assert body["status"] == "clarify"
    assert body["assist_available"] is False
    [row] = _demand_rows(store_dir)
    # tenant is the partition key: another tenant sees no row
    assert _demand_rows(store_dir, tenant="other") == []
    assert row["intent_hash"] == _hash(intent)
    assert row["intent_len"] == len(intent)
    assert row["route_via"] == "keyword"
    assert row["ts"] > 0
    # both hash columns are sha256[:16], never raw text
    for col in ("intent_hash", "prefix_hash"):
        assert len(row[col]) == 16
        int(row[col], 16)


def test_routed_intake_writes_no_demand_row(client, store_dir):
    resp = _post_task(client, intent="đối soát hóa đơn", files=_uploads())
    assert resp.json()["status"] != "clarify"
    assert _demand_rows(store_dir) == []


def test_summary_exposes_unmapped_counts_and_clusters(client):
    # two demands sharing a 32-char prefix collapse into one cluster
    _post_task(client, intent="báo cáo tài chính tháng 9 cho công ty ABC")
    _post_task(client, intent="báo cáo tài chính tháng 9 cho công ty XYZ")
    _post_task(client, intent="hôm nay trời đẹp")
    s = _summary(client, tenant_id="demo")
    assert s["demand"]["unmapped_intents"] == 3
    top = s["demand"]["top_clusters"]
    assert top[0]["count"] == 2
    assert all(set(c) == {"prefix_hash", "count"} for c in top)
    # demand counts are tenant-scoped
    s2 = _summary(client, tenant_id="other")
    assert s2["demand"]["unmapped_intents"] == 0
    assert s2["demand"]["top_clusters"] == []


def test_demand_row_stores_no_pii_email_intent(client, store_dir):
    intent = "báo giá dịch vụ gửi cho nam.nguyen@congtyabc.vn tháng 9"
    resp = _post_task(client, intent=intent)
    assert resp.json()["status"] == "clarify"
    [row] = _demand_rows(store_dir)
    for needle in (
        "nam.nguyen@congtyabc.vn",
        "nam.nguyen",
        "congtyabc",
        "báo giá",
        intent,
    ):
        assert all(needle not in str(v) for v in row.values())
    # raw table dump: no column can carry the email either
    raw = sqlite3.connect(store_dir / "runs.db").execute(
        "SELECT * FROM demand_intents"
    ).fetchall()
    assert all(
        "nam.nguyen@congtyabc.vn" not in str(v) for r in raw for v in r
    )
