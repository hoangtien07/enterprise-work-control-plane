"""M-1 FastAPI intake — run + decision + manifest endpoints."""
import io
import json
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from ewcp.api.app import create_app
from ewcp.kernel.models import (
    AttemptStatus,
    Deliverable,
    TaskMode,
    TaskRequest,
    TaskStatus,
    WorkRun,
)
from ewcp.kernel.persistence import SqliteStore

FIX = Path(__file__).parent.parent / "fixtures" / "recon"


@pytest.fixture()
def client(tmp_path):
    app = create_app(store_dir=tmp_path / "store", work_dir=tmp_path / "work")
    return TestClient(app)


def _zip_of(dirpath: Path) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for p in sorted(dirpath.glob("*.xml")):
            z.write(p, p.name)
    return buf.getvalue()


def _answer_pending(client, body: dict, headers: dict | None = None) -> None:
    """Direct-run posts the same ask-back chain as /tasks — an approval
    or reject only opens once every pending question is decided."""
    for q in body["pending_questions"]:
        answer = (
            "xác nhận đúng"
            if q["kind"] == "anomaly_confirm"
            else "giữ nguyên và trình duyệt"
        )
        resp = client.post(
            f"/workruns/{body['workrun_id']}/decisions",
            json={
                "decided_by": "kt@x.vn",
                "answer": answer,
                "decision_id": q["decision_id"],
            },
            headers=headers or {},
        )
        assert resp.status_code == 200, resp.text


def test_invoice_recon_run_to_verified(client):
    invoices_zip = _zip_of(FIX / "invoices")
    books = (FIX / "books" / "misa_export.csv").read_bytes()

    resp = client.post(
        "/outcomes/invoice_recon/run",
        data={
            "tenant_id": "dvkt-mau",
            "mst_doanh_nghiep": "0300000001",
            "ky": "2025-09",
        },
        files={
            "invoices_zip": ("invoices.zip", invoices_zip, "application/zip"),
            "books": ("misa_export.csv", books, "text/csv"),
        },
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "candidate_complete"
    wid = body["workrun_id"]
    assert {d["kind"] for d in body["deliverables"]} >= {
        "reconciliation", "exceptions_report"
    }
    # same fixture as /tasks -> the same ask-back questions; the
    # approval is gated on answering them (parity across entry paths)
    assert {q["kind"] for q in body["pending_questions"]} == {
        "option_choice", "anomaly_confirm"
    }

    # status endpoint
    resp = client.get(f"/workruns/{wid}")
    assert resp.status_code == 200
    assert resp.json()["status"] == "candidate_complete"

    _answer_pending(client, body)

    # human decision -> close -> VERIFIED + manifest
    resp = client.post(
        f"/workruns/{wid}/decisions",
        json={"decided_by": "ketoan.mau@example.com", "answer": "approve"},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "verified"
    assert len(resp.json()["manifest_hash"]) == 64

    resp = client.get(f"/workruns/{wid}/manifest")
    assert resp.status_code == 200
    checks = {c["name"] for c in resp.json()["checks"]}
    assert checks >= {
        "input_partition", "totals_match", "traceability",
        "deliverable_integrity", "human_approval",
    }


def test_manifest_404_until_closed(client):
    resp = client.get("/workruns/nonexistent/manifest")
    assert resp.status_code == 404


def test_direct_run_posts_ask_back_like_intake(client):
    """Boundary parity: POST /outcomes/{t}/run and POST /tasks must gate
    approval on the SAME spec-declared human questions — a governed run
    cannot skip ask-back by choosing the programmatic entry path."""
    invoices_zip = _zip_of(FIX / "invoices")
    books = (FIX / "books" / "misa_export.csv").read_bytes()
    files = {
        "invoices_zip": ("invoices.zip", invoices_zip, "application/zip"),
        "books": ("misa_export.csv", books, "text/csv"),
    }
    direct = client.post(
        "/outcomes/invoice_recon/run",
        data={
            "tenant_id": "t",
            "mst_doanh_nghiep": "0300000001",
            "ky": "2025-09",
        },
        files=files,
    ).json()
    routed = client.post(
        "/tasks",
        data={"intent": "đối soát hóa đơn", "tenant_id": "t"},
        files=files,
    ).json()
    assert direct["status"] == routed["status"] == "candidate_complete"
    direct_kinds = {q["kind"] for q in direct["pending_questions"]}
    routed_kinds = {q["kind"] for q in routed["pending_questions"]}
    assert direct_kinds == routed_kinds
    assert direct_kinds  # the fixture really triggers ask-back

    # approval is blocked on the direct run exactly like the routed one
    resp = client.post(
        f"/workruns/{direct['workrun_id']}/decisions",
        json={"decided_by": "kt@x.vn", "answer": "approve"},
    )
    assert resp.status_code == 409


def test_runs_partitioned_by_tenant(client):
    invoices_zip = _zip_of(FIX / "invoices")
    books = (FIX / "books" / "misa_export.csv").read_bytes()
    for tenant in ("dvkt-a", "dvkt-b"):
        r = client.post(
            "/outcomes/invoice_recon/run",
            data={"tenant_id": tenant, "mst_doanh_nghiep": "0300000001",
                  "ky": "2025-09"},
            files={
                "invoices_zip": ("z.zip", invoices_zip, "application/zip"),
                "books": ("b.csv", books, "text/csv"),
            },
        )
        assert r.status_code == 200
    runs_a = client.get("/workruns", params={"tenant_id": "dvkt-a"}).json()
    runs_b = client.get("/workruns", params={"tenant_id": "dvkt-b"}).json()
    assert len(runs_a) == 1 and len(runs_b) == 1
    assert runs_a[0]["workrun_id"] != runs_b[0]["workrun_id"]


DOSSIER_FIX = Path(__file__).parent.parent / "fixtures" / "dossier_consistent"
TWM_FIX = Path(__file__).parent.parent / "fixtures" / "three_way"


def _zip_dir(dirpath: Path) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for p in sorted(dirpath.iterdir()):
            if p.is_file():
                z.write(p, p.name)
    return buf.getvalue()


def test_run_view_counts_spec_driven(client):
    """The wire's counts must reflect the pack's own summarize(): a
    dossier run reports docs and omits the recon keys; a three-way
    run surfaces pos/receipts instead of faking the canonical recon
    labels with zeros."""
    r = client.post(
        "/outcomes/dossier_check/run",
        data={"tenant_id": "t"},
        files={
            "dossier_zip": (
                "d.zip", _zip_dir(DOSSIER_FIX), "application/zip",
            ),
        },
    )
    assert r.status_code == 200, r.text
    counts = r.json()["counts"]
    assert counts["docs"] > 0
    assert "invoices" not in counts and "book_rows" not in counts
    assert all(type(v) is int for v in counts.values())

    files = [
        (
            "po_files",
            (p.name, p.read_bytes(), "application/octet-stream"),
        )
        for p in sorted((TWM_FIX / "po").iterdir())
    ]
    files.append((
        "invoices_zip",
        (
            "invoices.zip", _zip_of(TWM_FIX / "invoices"),
            "application/zip",
        ),
    ))
    files += [
        (
            "receipts",
            (p.name, p.read_bytes(), "application/octet-stream"),
        )
        for p in sorted((TWM_FIX / "receipts").iterdir())
    ]
    r = client.post(
        "/outcomes/three_way_match/run",
        data={"tenant_id": "t", "mst_doanh_nghiep": "0300000001"},
        files=files,
    )
    assert r.status_code == 200, r.text
    counts = r.json()["counts"]
    # spec-driven keys from three_way's own summarize()
    assert counts["pos"] > 0
    assert counts["receipts"] > 0
    assert counts["invoices"] > 0
    assert "docs" not in counts  # not this pack's counter: absent, not 0
    assert all(type(v) is int for v in counts.values())


def test_decision_reject_does_not_verify(client):
    invoices_zip = _zip_of(FIX / "invoices")
    books = (FIX / "books" / "misa_export.csv").read_bytes()
    r = client.post(
        "/outcomes/invoice_recon/run",
        data={"tenant_id": "t", "mst_doanh_nghiep": "0300000001", "ky": "2025-09"},
        files={
            "invoices_zip": ("z.zip", invoices_zip, "application/zip"),
            "books": ("b.csv", books, "text/csv"),
        },
    )
    _answer_pending(client, r.json())
    wid = r.json()["workrun_id"]
    resp = client.post(
        f"/workruns/{wid}/decisions",
        json={"decided_by": "boss@example.com", "answer": "reject"},
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "candidate_complete"  # stays open

    # a rejected run cannot be approved unchanged — one decision per run
    resp = client.post(
        f"/workruns/{wid}/decisions",
        json={"decided_by": "boss@example.com", "answer": "approve"},
    )
    assert resp.status_code == 409


def _run_one(client):
    invoices_zip = _zip_of(FIX / "invoices")
    books = (FIX / "books" / "misa_export.csv").read_bytes()
    r = client.post(
        "/outcomes/invoice_recon/run",
        data={"tenant_id": "t", "mst_doanh_nghiep": "0300000001",
              "ky": "2025-09"},
        files={
            "invoices_zip": ("z.zip", invoices_zip, "application/zip"),
            "books": ("b.csv", books, "text/csv"),
        },
    )
    assert r.status_code == 200, r.text
    return r.json()


def test_decisions_invalid_answer_422(client):
    body = _run_one(client)
    _answer_pending(client, body)
    wid = body["workrun_id"]
    resp = client.post(
        f"/workruns/{wid}/decisions",
        json={"decided_by": "x@x.com", "answer": "maybe"},
    )
    assert resp.status_code == 422


def test_context_flags_buyer_mst_and_ky(client):
    """The router collects mst_doanh_nghiep + ky into task context —
    recon must enforce them: an invoice for another company or outside
    the period can no longer come back MATCHED."""
    invoices_zip = _zip_of(FIX / "invoices")
    books = (FIX / "books" / "misa_export.csv").read_bytes()

    def _rows(body):
        did = next(
            d["deliverable_id"]
            for d in body["deliverables"]
            if d["kind"] == "reconciliation_json"
        )
        r = client.get(
            f"/workruns/{body['workrun_id']}/deliverables/{did}"
        )
        assert r.status_code == 200
        # input files land renamed with a NNNN- ordering prefix
        return {
            row["source"].split("-", 1)[-1]: row for row in r.json()
        }

    # wrong buyer MST -> what was MATCHED folds into NEEDS_REVIEW
    r = client.post(
        "/outcomes/invoice_recon/run",
        data={"tenant_id": "t", "mst_doanh_nghiep": "9999999999",
              "ky": "2025-09"},
        files={
            "invoices_zip": ("z.zip", invoices_zip, "application/zip"),
            "books": ("b.csv", books, "text/csv"),
        },
    )
    assert r.status_code == 200, r.text
    rows = _rows(r.json())
    assert rows["inv_001.xml"]["status"] == "NEEDS_REVIEW"
    assert "9999999999" in rows["inv_001.xml"]["detail"]
    # an already-failing row keeps its real status, flag appended
    assert rows["inv_003.xml"]["status"] == "AMOUNT_MISMATCH"
    assert "flag:" in rows["inv_003.xml"]["detail"]

    # wrong kỳ -> same flag path
    r = client.post(
        "/outcomes/invoice_recon/run",
        data={"tenant_id": "t", "mst_doanh_nghiep": "0300000001",
              "ky": "2025-10"},
        files={
            "invoices_zip": ("z.zip", invoices_zip, "application/zip"),
            "books": ("b.csv", books, "text/csv"),
        },
    )
    assert r.status_code == 200, r.text
    rows = _rows(r.json())
    assert rows["inv_001.xml"]["status"] == "NEEDS_REVIEW"
    assert "outside ky" in rows["inv_001.xml"]["detail"]


def test_deliverable_download(client):
    body = _run_one(client)
    did = next(d["deliverable_id"] for d in body["deliverables"]
               if d["kind"] == "reconciliation")
    resp = client.get(f"/workruns/{body['workrun_id']}/deliverables/{did}")
    assert resp.status_code == 200 and len(resp.content) > 0
    assert client.get(
        f"/workruns/{body['workrun_id']}/deliverables/nope"
    ).status_code == 404


def test_deliverable_download_bounded_to_task_dir(client, tmp_path):
    """The download boundary is the run's own task dir, not the shared
    work_dir root — a declared URI resolving into another task's files
    (cross-task/cross-tenant read) must be refused."""
    victim_dir = tmp_path / "work" / "task-victim"
    victim_dir.mkdir(parents=True)
    secret = victim_dir / "secret.txt"
    secret.write_text("cross-task data")

    store = SqliteStore(tmp_path / "store" / "runs.db")
    run = WorkRun(
        task=TaskRequest(intent="x", tenant_id="t1",
                         task_id="task-attacker"),
        workrun_id="wr-attack1",
    )
    run.deliverables = [
        Deliverable(deliverable_id="evil1", sha256="0" * 64,
                    kind="report", uri=str(secret))
    ]
    store.save_run(run)

    resp = client.get("/workruns/wr-attack1/deliverables/evil1")
    assert resp.status_code == 403


def test_outcome_detail_on_general_run_is_404(client, tmp_path):
    """The general lane has no pack result file — /outcome must answer
    404, not 500 on the unregistered (synthesized) spec."""
    store = SqliteStore(tmp_path / "store" / "runs.db")
    run = WorkRun(
        task=TaskRequest(
            intent="x",
            outcome_type="general",
            task_id="task-gen",
        ),
        workrun_id="wr-gen1",
    )
    store.save_run(run)
    assert client.get("/workruns/wr-gen1/outcome").status_code == 404


def test_approve_after_fresh_app_rebuilds_pipeline(tmp_path):
    """Restart simulation: a new app instance over the same store/work
    dirs can still approve the persisted candidate run."""
    invoices_zip = _zip_of(FIX / "invoices")
    books = (FIX / "books" / "misa_export.csv").read_bytes()
    c1 = TestClient(create_app(store_dir=tmp_path / "store",
                               work_dir=tmp_path / "work"))
    r = c1.post(
        "/outcomes/invoice_recon/run",
        data={"tenant_id": "t", "mst_doanh_nghiep": "0300000001",
              "ky": "2025-09"},
        files={
            "invoices_zip": ("z.zip", invoices_zip, "application/zip"),
            "books": ("b.csv", books, "text/csv"),
        },
    )
    wid = r.json()["workrun_id"]

    c2 = TestClient(create_app(store_dir=tmp_path / "store",
                               work_dir=tmp_path / "work"))
    # ask-back questions persist across the rebuild — the fresh app
    # enforces the same gate before approval opens
    _answer_pending(c2, c2.get(f"/workruns/{wid}").json())
    resp = c2.post(
        f"/workruns/{wid}/decisions",
        json={"decided_by": "ketoan.mau@example.com", "answer": "approve"},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "verified"


# --- P0 demo hardening ------------------------------------------------------

KEYS = {"k-a": "tenant-a", "k-b": "tenant-b"}


@pytest.fixture()
def keyed_client(tmp_path):
    app = create_app(
        store_dir=tmp_path / "store",
        work_dir=tmp_path / "work",
        tenant_keys=KEYS,
    )
    return TestClient(app)


def _post_run_keyed(client, key="k-a"):
    invoices_zip = _zip_of(FIX / "invoices")
    books = (FIX / "books" / "misa_export.csv").read_bytes()
    return client.post(
        "/outcomes/invoice_recon/run",
        headers={"X-Api-Key": key},
        data={"mst_doanh_nghiep": "0300000001", "ky": "2025-09"},
        files={
            "invoices_zip": ("z.zip", invoices_zip, "application/zip"),
            "books": ("b.csv", books, "text/csv"),
        },
    )


def test_api_key_required_when_configured(keyed_client):
    assert _post_run_keyed(keyed_client, key="").status_code == 401
    assert _post_run_keyed(keyed_client, key="bogus").status_code == 401
    assert _post_run_keyed(keyed_client).status_code == 200


def test_tenant_derived_from_key_not_claimed(keyed_client):
    """A forged tenant_id field cannot escape the key's tenant —
    WP-A5a invoke contract (spec 006 §3): the mismatch is rejected
    outright (403 tenant_mismatch), not silently re-scoped."""
    invoices_zip = _zip_of(FIX / "invoices")
    books = (FIX / "books" / "misa_export.csv").read_bytes()
    r = keyed_client.post(
        "/outcomes/invoice_recon/run",
        headers={"X-Api-Key": "k-a"},
        data={"tenant_id": "tenant-b", "mst_doanh_nghiep": "0300000001",
              "ky": "2025-09"},
        files={
            "invoices_zip": ("z.zip", invoices_zip, "application/zip"),
            "books": ("b.csv", books, "text/csv"),
        },
    )
    assert r.status_code == 403
    assert r.json()["error"] == "tenant_mismatch"


def test_cross_tenant_run_hidden(keyed_client):
    wid = _post_run_keyed(keyed_client, "k-a").json()["workrun_id"]
    h = {"X-Api-Key": "k-b"}
    assert keyed_client.get(
        f"/workruns/{wid}", headers=h).status_code == 404
    assert keyed_client.post(
        f"/workruns/{wid}/decisions", headers=h,
        json={"decided_by": "x", "answer": "approve"}).status_code == 404
    assert keyed_client.get(
        f"/workruns/{wid}/manifest", headers=h).status_code == 404
    did = _post_run_keyed(keyed_client, "k-a").json()["deliverables"][0]
    assert keyed_client.get(
        f"/workruns/{wid}/deliverables/{did['deliverable_id']}",
        headers=h,
    ).status_code == 404


def test_delete_run_drops_content_keeps_audit_spine(keyed_client):
    """A7a-8: DELETE removes the run's content rows + artifacts, but the
    audit spine survives — the sealed manifest still resolves on
    /verify/{manifest_hash} (and its decision rows stay in the store).
    A tenant delete is a retention act, never an audit escape hatch."""
    h = {"X-Api-Key": "k-a"}
    body = _post_run_keyed(keyed_client, "k-a").json()
    wid = body["workrun_id"]
    _answer_pending(keyed_client, body, headers=h)
    r = keyed_client.post(
        f"/workruns/{wid}/decisions", headers=h,
        json={"decided_by": "kt@x.vn", "answer": "approve"},
    )
    assert r.json()["status"] == "verified"
    mh = r.json()["manifest_hash"]
    # cross-tenant delete → hidden
    assert keyed_client.delete(
        f"/workruns/{wid}", headers={"X-Api-Key": "k-b"}).status_code == 404
    assert keyed_client.delete(
        f"/workruns/{wid}", headers=h).status_code == 204
    assert keyed_client.get(f"/workruns/{wid}", headers=h).status_code == 404
    # the manifest endpoint scopes through the (deleted) run — also 404
    assert keyed_client.get(
        f"/workruns/{wid}/manifest", headers=h).status_code == 404
    # the seal permalink still resolves — that is the whole point of
    # the carve-out: proof-of-seal outlives run content
    v = keyed_client.get(f"/verify/{mh}")
    assert v.status_code == 200
    assert v.json()["workrun_id"] == wid
    assert v.json()["manifest"]["manifest_hash"] == mh


def test_delete_run_tolerates_missing_artifact_dir(keyed_client, tmp_path):
    """R5-06 composite finding: a run whose artifact dir was never
    persisted (or was already removed) must still delete — the absent
    dir is not an error, unlike an unremovable one which must fail
    closed (test_delete_keeps_run_when_files_unremovable)."""
    h = {"X-Api-Key": "k-a"}
    body = _post_run_keyed(keyed_client, "k-a").json()
    wid = body["workrun_id"]
    # simulate the no-artifact-dir run: remove what intake persisted
    for p in (tmp_path / "work").iterdir():
        if p.is_dir():
            import shutil
            shutil.rmtree(p)
    assert keyed_client.delete(f"/workruns/{wid}", headers=h).status_code == 204
    assert keyed_client.get(f"/workruns/{wid}", headers=h).status_code == 404
    # run_purged attestation survives in the audit feed
    feed = keyed_client.get("/audit/events?since_seq=0&limit=500", headers=h).json()
    kinds = {e["kind"] for e in feed["events"]}
    assert "run_purged" in kinds


def test_audit_trace_tolerates_tuple_deliverable_refs(keyed_client):
    """The recon pipeline stores deliverables_json as positional tuples
    [deliverable_id, sha256, kind, uri]; audit_trace must resolve them —
    previously it did d.get('sha256') and 500'd on every recon run."""
    h = {"X-Ewcp-Api-Key": "k-a"}
    body = _post_run_keyed(keyed_client, "k-a").json()
    wid = body["workrun_id"]
    tr = keyed_client.get(f"/audit/trace/{wid}", headers=h)
    assert tr.status_code == 200, tr.text
    delivs = tr.json()["segments"]["output_revision"]
    assert delivs, "tuple refs should normalize into the deliverables segment"
    assert all(d["deliverable_id"] and d["sha256"] for d in delivs)


def test_verify_permalink_public_redacted_full_needs_key(keyed_client):
    """Founder Q6: public /verify/{hash} returns a redacted projection —
    existence + per-check verdict + seal, never approver principals or
    business fields (check detail, deliverable names). ?full=1 returns
    the stored manifest but requires a valid tenant key."""
    h = {"X-Api-Key": "k-a"}
    body = _post_run_keyed(keyed_client, "k-a").json()
    wid = body["workrun_id"]
    _answer_pending(keyed_client, body, headers=h)
    r = keyed_client.post(
        f"/workruns/{wid}/decisions", headers=h,
        json={"decided_by": "kt@x.vn", "answer": "approve"},
    )
    assert r.json()["status"] == "verified"
    mh = r.json()["manifest_hash"]

    # public: redacted projection — no principal/business fields
    v = keyed_client.get(f"/verify/{mh}")
    assert v.status_code == 200
    man = v.json()["manifest"]
    assert man["manifest_hash"] == mh and man["redacted"] is True
    assert "deliverables" not in man
    assert man["checks"]
    for c in man["checks"]:
        assert set(c) == {"name", "result"}
    # the approver principal bound into human_approval's detail must
    # not leak through the public path
    assert "tenant-a" not in v.text and "kt@x.vn" not in v.text

    # full view is tenant-scoped to the manifest's owner: no key → 401,
    # another tenant's key → 403, the owner's key → 200 (the tenant
    # binding resolves through the sealed workrun's row)
    assert keyed_client.get(f"/verify/{mh}?full=1").status_code == 401
    assert (
        keyed_client.get(
            f"/verify/{mh}?full=1", headers={"X-Api-Key": "k-b"}
        ).status_code
        == 403
    )
    f = keyed_client.get(f"/verify/{mh}?full=1", headers=h)
    assert f.status_code == 200
    fm = f.json()["manifest"]
    assert fm["manifest_hash"] == mh and "redacted" not in fm
    assert "deliverables" in fm
    assert any("detail" in c for c in fm["checks"])
    assert "tenant-a" in f.text


def test_verify_full_denied_after_run_purge(keyed_client):
    """Audit carve-out keeps the manifest when its workrun is deleted —
    the public redacted permalink still resolves, but `?full=1` can no
    longer prove the owner tenant (manifests carry no tenant_id), so
    full access denies rather than trusting an unprovable scope."""
    h = {"X-Api-Key": "k-a"}
    body = _post_run_keyed(keyed_client, "k-a").json()
    wid = body["workrun_id"]
    _answer_pending(keyed_client, body, headers=h)
    r = keyed_client.post(
        f"/workruns/{wid}/decisions", headers=h,
        json={"decided_by": "kt@x.vn", "answer": "approve"},
    )
    assert r.json()["status"] == "verified"
    mh = r.json()["manifest_hash"]

    assert keyed_client.delete(
        f"/workruns/{wid}", headers=h
    ).status_code == 204
    # seal permalink still resolves (carve-out), redacted as public
    v = keyed_client.get(f"/verify/{mh}")
    assert v.status_code == 200
    assert v.json()["manifest"]["redacted"] is True
    # but full access is now unprovable → denied even to the ex-owner
    assert (
        keyed_client.get(f"/verify/{mh}?full=1", headers=h).status_code
        == 403
    )


@pytest.fixture()
def capped_client(tmp_path):
    app = create_app(
        store_dir=tmp_path / "store",
        work_dir=tmp_path / "work",
        tenant_keys=KEYS,
        max_books_bytes=1024,
        max_zip_entries=3,
        max_unpacked_bytes=1 << 20,
    )
    return TestClient(app)


def _post_run_capped(client, zip_bytes, books=b"a,b\n1,2\n"):
    return client.post(
        "/outcomes/invoice_recon/run",
        headers={"X-Api-Key": "k-a"},
        data={"mst_doanh_nghiep": "0300000001", "ky": "2025-09"},
        files={
            "invoices_zip": ("z.zip", zip_bytes, "application/zip"),
            "books": ("b.csv", books, "text/csv"),
        },
    )


def test_upload_books_size_cap(capped_client):
    invoices_zip = _zip_of(FIX / "invoices")
    big_books = b"x" * 2048
    r = _post_run_capped(capped_client, invoices_zip, books=big_books)
    assert r.status_code == 413


def test_upload_zip_bomb_cap(capped_client):
    """Decompression-total cap: uncompressed size is checked, not bytes on
    the wire."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("big.txt", "0" * (2 * 1024 * 1024))
    assert _post_run_capped(capped_client, buf.getvalue()).status_code == 413


def test_upload_zip_entry_cap(capped_client):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for i in range(5):
            z.writestr(f"inv{i}.txt", "x")
    assert _post_run_capped(capped_client, buf.getvalue()).status_code == 413


def test_rejected_upload_leaves_no_files(capped_client, tmp_path):
    """A 413/400 response must not orphan extracted input files."""
    invoices_zip = _zip_of(FIX / "invoices")
    r = _post_run_capped(capped_client, invoices_zip,
                         books=b"x" * 2048)
    assert r.status_code == 413
    work_root = tmp_path / "work"
    assert not work_root.exists() or not any(work_root.iterdir())


def test_require_auth_refuses_open_boot(tmp_path):
    with pytest.raises(RuntimeError, match="tenant keys"):
        create_app(
            store_dir=tmp_path / "store",
            work_dir=tmp_path / "work",
            tenant_keys={},
            require_auth=True,
        )


def test_bogus_keys_share_ip_quota(tmp_path):
    """Rotating invalid api-keys must not mint fresh rate-limit buckets."""
    app = create_app(
        store_dir=tmp_path / "store",
        work_dir=tmp_path / "work",
        tenant_keys=KEYS,
        rate_limit="3/minute",
    )
    c = TestClient(app)
    codes = [
        c.get("/workruns",
              headers={"X-Api-Key": f"bogus-{i}"}).status_code
        for i in range(5)
    ]
    assert codes[:3] == [401, 401, 401]
    assert 429 in codes[3:]


def test_concurrent_runs_keep_own_artifacts(tmp_path):
    """Two simultaneous uploads must not cross-wire executors: each run's
    deliverables must point into its own task dir."""
    import asyncio

    import httpx

    work_dir = tmp_path / "work"
    store_dir = tmp_path / "store"
    app = create_app(store_dir=store_dir, work_dir=work_dir,
                     tenant_keys=KEYS)

    z_a = _zip_of(FIX / "invoices")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        # fewer invoices -> different artifact set
        z.writestr("a.xml", (FIX / "invoices" /
                             sorted(p.name for p in
                                    (FIX / "invoices").iterdir())[0]
                             ).read_bytes())
    z_b = buf.getvalue()
    books = (FIX / "books" / "misa_export.csv").read_bytes()

    async def go():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://t"
        ) as c:
            h = {"X-Api-Key": "k-a"}
            d = {"mst_doanh_nghiep": "0300000001", "ky": "2025-09"}
            return await asyncio.gather(
                c.post("/outcomes/invoice_recon/run", headers=h, data=d,
                       files={"invoices_zip": ("z.zip", z_a),
                              "books": ("b.csv", books)}),
                c.post("/outcomes/invoice_recon/run", headers=h, data=d,
                       files={"invoices_zip": ("z.zip", z_b),
                              "books": ("b.csv", books)}),
            )

    r1, r2 = asyncio.run(go())
    assert r1.status_code == 200 and r2.status_code == 200
    store = SqliteStore(store_dir / "runs.db")
    for body in (r1.json(), r2.json()):
        run = store.load_run(body["workrun_id"])
        own_dir = str(work_dir / run.task.task_id)
        for d in body["deliverables"]:
            assert d["uri"].startswith(own_dir), (
                f"{body['workrun_id']} deliverable {d['uri']} "
                f"outside {own_dir} — cross-wired executor"
            )


def test_delete_keeps_run_when_files_unremovable(keyed_client, tmp_path):
    """If artifact removal fails, the run rows must survive so the
    delete can be retried — no silent orphaning."""
    import os
    import stat

    h = {"X-Api-Key": "k-a"}
    wid = _post_run_keyed(keyed_client, "k-a").json()["workrun_id"]
    task_dir = tmp_path / "work"
    # lock the whole work tree read-only so rmtree fails
    for p in [task_dir, *task_dir.rglob("*")]:
        os.chmod(p, stat.S_IRUSR | stat.S_IXUSR)
    try:
        strict = TestClient(keyed_client.app,
                            raise_server_exceptions=False)
        assert strict.delete(
            f"/workruns/{wid}", headers=h).status_code == 500
        assert strict.get(
            f"/workruns/{wid}", headers=h).status_code == 200
    finally:
        for p in [task_dir, *task_dir.rglob("*")]:
            os.chmod(p, stat.S_IRWXU)
    assert keyed_client.delete(
        f"/workruns/{wid}", headers=h).status_code == 204


def test_ingest_errors_surfaced(keyed_client):
    r = _post_run_keyed(keyed_client, "k-a")
    body = r.json()
    assert "ingest_errors" in body and "skipped" in body
    wid = body["workrun_id"]
    # persisted — survives beyond the in-memory pipeline
    got = keyed_client.get(
        f"/workruns/{wid}", headers={"X-Api-Key": "k-a"}).json()
    assert "ingest_errors" in got and "skipped" in got


def test_retention_sweep_on_run(tmp_path):
    """retention_days=0 → every DEAD prior run is swept on the next
    POST. M-EA5: the sweep is status-gated — a freshly posted run sits
    at candidate_complete awaiting questions (alive) and is never
    swept; the row must be dead before retention can collect it."""
    app = create_app(
        store_dir=tmp_path / "store",
        work_dir=tmp_path / "work",
        tenant_keys=KEYS,
        retention_days=0,
    )
    c = TestClient(app)
    wid1 = _post_run_keyed(c, "k-a").json()["workrun_id"]
    # simulate the run finishing: dead status makes it sweepable
    import sqlite3 as _sq

    conn = _sq.connect(tmp_path / "store" / "runs.db")
    conn.execute(
        "UPDATE workruns SET status='verified' WHERE workrun_id=?",
        (wid1,),
    )
    conn.commit()
    conn.close()
    _post_run_keyed(c, "k-a")
    h = {"X-Api-Key": "k-a"}
    assert c.get(f"/workruns/{wid1}", headers=h).status_code == 404
    # negative disables sweeping entirely
    app2 = create_app(
        store_dir=tmp_path / "s2", work_dir=tmp_path / "w2",
        tenant_keys=KEYS, retention_days=-1,
    )
    c2 = TestClient(app2)
    wid2 = _post_run_keyed(c2, "k-a").json()["workrun_id"]
    conn = _sq.connect(tmp_path / "s2" / "runs.db")
    conn.execute(
        "UPDATE workruns SET status='verified' WHERE workrun_id=?",
        (wid2,),
    )
    conn.commit()
    conn.close()
    _post_run_keyed(c2, "k-a")
    assert c2.get(f"/workruns/{wid2}", headers=h).status_code == 200


def test_decision_surfaced_on_run_view(keyed_client):
    h = {"X-Api-Key": "k-a"}
    body = _post_run_keyed(keyed_client, "k-a").json()
    _answer_pending(keyed_client, body, headers=h)
    wid = body["workrun_id"]
    keyed_client.post(
        f"/workruns/{wid}/decisions", headers=h,
        json={"decided_by": "boss@cty.vn", "answer": "reject"},
    )
    got = keyed_client.get(f"/workruns/{wid}", headers=h).json()
    # decided_by is the authenticated principal — the body's claimed
    # name survives only as display label
    assert got["decision"] == {
        "answer": "reject",
        "decided_by": "tenant:tenant-a",
        "decider_label": "boss@cty.vn",
    }
    # a second decision is still refused — the surfaced state is final
    assert keyed_client.post(
        f"/workruns/{wid}/decisions", headers=h,
        json={"decided_by": "boss@cty.vn", "answer": "approve"},
    ).status_code == 409


def test_decision_actor_header_binds_product_user(keyed_client):
    """A trusted M2M peer (the product extension, holding the tenant
    key) asserts the acting user via X-Ewcp-Actor: the audit principal
    becomes `<actor>@tenant:<tenant>` instead of the bare tenant."""
    h = {"X-Api-Key": "k-a", "X-Ewcp-Actor": "user:u-42"}
    body = _post_run_keyed(keyed_client, "k-a").json()
    _answer_pending(keyed_client, body, headers=h)
    wid = body["workrun_id"]
    keyed_client.post(
        f"/workruns/{wid}/decisions", headers=h,
        json={"decided_by": "user:u-42", "answer": "reject"},
    )
    got = keyed_client.get(f"/workruns/{wid}", headers=h).json()
    assert got["decision"] == {
        "answer": "reject",
        "decided_by": "user:u-42@tenant:tenant-a",
        "decider_label": "user:u-42",
    }


def test_decision_actor_header_malformed_falls_back(keyed_client):
    """A malformed X-Ewcp-Actor never reaches the audit principal —
    the decision records the tenant principal instead of guessing."""
    h = {"X-Api-Key": "k-a", "X-Ewcp-Actor": "not an actor!!"}
    body = _post_run_keyed(keyed_client, "k-a").json()
    _answer_pending(keyed_client, body, headers=h)
    wid = body["workrun_id"]
    keyed_client.post(
        f"/workruns/{wid}/decisions", headers=h,
        json={"decided_by": "boss@cty.vn", "answer": "approve"},
    )
    got = keyed_client.get(f"/workruns/{wid}", headers=h).json()
    assert got["decision"]["decided_by"] == "tenant:tenant-a"


def test_actor_header_ignored_in_dev_mode(client):
    """C10 impersonation boundary: dev mode has no trusted peer, so
    X-Ewcp-Actor must not mint a `user:*` principal — the header is
    ignored and the decision records the declared label / dev:anonymous,
    never `<actor>@tenant:*`."""
    invoices_zip = _zip_of(FIX / "invoices")
    books = (FIX / "books" / "misa_export.csv").read_bytes()
    r = client.post(
        "/outcomes/invoice_recon/run",
        data={"tenant_id": "dvkt", "mst_doanh_nghiep": "0300000001",
              "ky": "2025-09"},
        files={
            "invoices_zip": ("z.zip", invoices_zip, "application/zip"),
            "books": ("b.csv", books, "text/csv"),
        },
    )
    assert r.status_code == 200, r.text
    body = r.json()
    wid = body["workrun_id"]
    _answer_pending(client, body)
    resp = client.post(
        f"/workruns/{wid}/decisions",
        headers={"X-Ewcp-Actor": "user:admin"},
        json={"answer": "reject"},
    )
    assert resp.status_code == 200, resp.text
    decided = client.get(f"/workruns/{wid}").json()["decision"]
    assert "@tenant:" not in decided["decided_by"]
    assert decided["decided_by"] != "user:admin"


def test_actor_header_without_tenant_key_is_401(keyed_client):
    """C10: the header is honored only alongside the tenant credential —
    asserting an actor without a valid X-Api-Key authenticates nothing
    and the request never reaches _actor."""
    h = {"X-Ewcp-Actor": "user:admin"}
    body = _post_run_keyed(keyed_client, "k-a").json()
    wid = body["workrun_id"]
    assert keyed_client.get(f"/workruns/{wid}", headers=h).status_code == 401
    assert keyed_client.post(
        f"/workruns/{wid}/decisions", headers=h,
        json={"answer": "approve"},
    ).status_code == 401


def test_index_serves_demo_ui(client):
    r = client.get("/")
    assert r.status_code == 200
    assert "EWCP" in r.text and "invoice" not in r.headers["content-type"]


def test_boot_reconciles_interrupted_runs(tmp_path):
    """Reconcile-on-boot: a run persisted as `running` means the last
    process died mid-attempt — nothing will ever re-drive it (the
    pipeline object died with the process). Lifespan startup must move
    it to an honest terminal state; paused statuses stay untouched —
    they resume via the decisions/inputs endpoints."""
    store_dir, work_dir = tmp_path / "store", tmp_path / "work"
    store_dir.mkdir()

    def _task() -> TaskRequest:
        return TaskRequest(
            intent="đối soát",
            mode=TaskMode.GOVERNED_OUTCOME,
            outcome_type="invoice_recon",
            tenant_id="t1",
        )

    store = SqliteStore(store_dir / "runs.db")
    dead = WorkRun(task=_task())
    dead.start_attempt()  # row persisted mid-flight, as a crash leaves it
    store.save_run(dead)
    untouched = {}
    for st in (
        TaskStatus.AWAITING_INPUT,
        TaskStatus.AWAITING_APPROVAL,
        TaskStatus.CANDIDATE_COMPLETE,
        TaskStatus.VERIFIED,
        TaskStatus.FAILED,
        TaskStatus.CANCELLED,
    ):
        r = WorkRun(task=_task(), _status=st)
        store.save_run(r)
        untouched[r.workrun_id] = st
    store.close()

    app = create_app(store_dir=store_dir, work_dir=work_dir)
    with TestClient(app) as c:  # entering runs the lifespan startup
        view = c.get(f"/workruns/{dead.workrun_id}").json()
        assert view["status"] == "failed"
        assert "restart" in view["error"]
        for wid, st in untouched.items():
            assert c.get(f"/workruns/{wid}").json()["status"] == st.value

    after = SqliteStore(store_dir / "runs.db")
    crashed = after.load_run(dead.workrun_id)
    assert crashed.status is TaskStatus.FAILED
    throws = [
        e for e in crashed.receipt.events if e.get("type") == "throw"
    ]
    assert throws[-1]["error"] == "interrupted by process restart"
    # the orphaned attempt is CRASHED — the run closes FAILED on the
    # deterministic pack's default on_crash="fail" policy
    assert all(
        a.status is AttemptStatus.CRASHED for a in crashed.attempts
    )
    after.close()


def test_rate_limit(tmp_path):
    app = create_app(
        store_dir=tmp_path / "store",
        work_dir=tmp_path / "work",
        tenant_keys=KEYS,
        rate_limit="5/minute",
    )
    c = TestClient(app)
    codes = [
        c.get("/workruns", headers={"X-Api-Key": "k-a"}).status_code
        for _ in range(6)
    ]
    assert 429 in codes
