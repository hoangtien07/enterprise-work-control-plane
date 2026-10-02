"""M-1 FastAPI intake — run + decision + manifest endpoints."""
import io
import json
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from ewcp.api.app import create_app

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

    # status endpoint
    resp = client.get(f"/workruns/{wid}")
    assert resp.status_code == 200
    assert resp.json()["status"] == "candidate_complete"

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
    wid = _run_one(client)["workrun_id"]
    resp = client.post(
        f"/workruns/{wid}/decisions",
        json={"decided_by": "x@x.com", "answer": "maybe"},
    )
    assert resp.status_code == 422


def test_deliverable_download(client):
    body = _run_one(client)
    did = next(d["deliverable_id"] for d in body["deliverables"]
               if d["kind"] == "reconciliation")
    resp = client.get(f"/workruns/{body['workrun_id']}/deliverables/{did}")
    assert resp.status_code == 200 and len(resp.content) > 0
    assert client.get(
        f"/workruns/{body['workrun_id']}/deliverables/nope"
    ).status_code == 404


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
    resp = c2.post(
        f"/workruns/{wid}/decisions",
        json={"decided_by": "ketoan.mau@example.com", "answer": "approve"},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "verified"
