"""WP-A5a §4 row 14 — synthetic end-to-end over the invoke contract.

The composed chain a product-side ExecutionRun follows:
GET descriptor -> governed invoke (files+context, Idempotency-Key,
invocation_id, execution_run_id) -> GET /workruns/{id} echo -> ask-back
-> approve -> manifest -> public verify -> deliverable download -> the
budget account joined on the caller's execution_run_id.
"""

import io
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from ewcp.api.app import create_app

FIX = Path(__file__).parent.parent / "fixtures" / "recon"
H = {"X-Ewcp-Api-Key": "key-a"}


@pytest.fixture()
def client(tmp_path):
    app = create_app(
        store_dir=tmp_path / "store",
        work_dir=tmp_path / "work",
        tenant_keys={"key-a": "tenant-a"},
    )
    return TestClient(app)


def _recon_upload():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for p in sorted((FIX / "invoices").glob("*.xml")):
            z.write(p, p.name)
    return {
        "invoices_zip": ("invoices.zip", buf.getvalue(), "application/zip"),
        "books": (
            "misa_export.csv",
            (FIX / "books" / "misa_export.csv").read_bytes(),
            "text/csv",
        ),
    }


def _answer_pending(client, view: dict) -> None:
    for q in view["pending_questions"]:
        answer = (
            "xác nhận đúng"
            if q["kind"] == "anomaly_confirm"
            else "giữ nguyên và trình duyệt"
        )
        resp = client.post(
            f"/workruns/{view['workrun_id']}/decisions",
            json={
                "decided_by": "kt@x.vn",
                "answer": answer,
                "decision_id": q["decision_id"],
            },
            headers=H,
        )
        assert resp.status_code == 200, resp.text


def test_descriptor_invoke_verify_e2e(client):
    # 1. discover — the descriptor IS the agent's contract
    d = client.get("/outcomes/invoice_recon", headers=H).json()
    assert d["capability_id"] == "pack:invoice_recon"
    assert d["contract_version"] == "1"
    assert d["side_effect_class"] == "workspace_write"
    assert {i["name"] for i in d["input_schema"]["inputs"]} >= {
        "invoices_zip",
        "books",
    }

    # 2. the caller's execution_run_id keys the budget ledger first
    erun = "erun-e2e-1"
    adm = client.post(
        "/budget/admissions",
        json={
            "execution_run_id": erun,
            "cap_usd": "0.10",
            "reserve_usd": "0.01",
        },
        headers=H,
    )
    assert adm.status_code == 201, adm.text

    # 3. invoke — one typed call carrying correlation + idempotency
    invoke = {
        "mst_doanh_nghiep": "0300000001",
        "ky": "2025-09",
        "invocation_id": "inv-e2e-1",
        "execution_run_id": erun,
        "contract_version": "1",
    }
    r = client.post(
        "/outcomes/invoice_recon/run",
        data=invoke,
        files=_recon_upload(),
        headers={**H, "Idempotency-Key": "e2e-idem-1"},
    )
    assert r.status_code == 200, r.text
    view = r.json()
    wid = view["workrun_id"]
    assert view["capability_id"] == "pack:invoice_recon"
    assert view["contract_version"] == "1"
    assert view["invocation_id"] == "inv-e2e-1"
    assert view["execution_run_id"] == erun
    assert view["status"] == "candidate_complete"

    # 3b. a transport retry replays the same run (no duplicate work)
    r2 = client.post(
        "/outcomes/invoice_recon/run",
        data=invoke,
        files=_recon_upload(),
        headers={**H, "Idempotency-Key": "e2e-idem-1"},
    )
    assert r2.status_code == 200
    assert r2.headers.get("idempotent-replay") == "true"
    assert r2.json()["workrun_id"] == wid

    # 4. the correlation echo survives a later read
    got = client.get(f"/workruns/{wid}", headers=H).json()
    assert got["invocation_id"] == "inv-e2e-1"
    assert got["execution_run_id"] == erun

    # 5. governed lifecycle: ask-back answers, approve, seal
    _answer_pending(client, got)
    r = client.post(
        f"/workruns/{wid}/decisions",
        json={"decided_by": "ketoan.mau@example.com", "answer": "approve"},
        headers=H,
    )
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "verified"
    manifest_hash = r.json()["manifest_hash"]
    assert len(manifest_hash) == 64

    # 6. evidence chain: manifest -> public verify permalink
    m = client.get(f"/workruns/{wid}/manifest", headers=H)
    assert m.status_code == 200
    assert m.json()["manifest_hash"] == manifest_hash
    v = client.get(f"/verify/{manifest_hash}", headers=H)
    assert v.status_code == 200
    assert v.json()["workrun_id"] == wid

    # 7. sealed deliverable downloads through the run
    did = got["deliverables"][0]["deliverable_id"]
    dl = client.get(f"/workruns/{wid}/deliverables/{did}", headers=H)
    assert dl.status_code == 200

    # 8. audit join: execution_run_id links budget ledger <-> workrun
    acct = client.get(f"/budget/accounts/{erun}", headers=H)
    assert acct.status_code == 200
    assert acct.json()["execution_run_id"] == erun
    assert acct.json()["tenant_id"] == "tenant-a"
