"""dossier_check outcome pack — kiểm tra hồ sơ chứng từ shipment.

Extractors per doc type (real anonymized Ningbo batch), cross-doc
consistency checks, golden-free spec validators, governed e2e run.
"""
import hashlib
import io
import json
import zipfile
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from ewcp.api.app import create_app
from ewcp.outcomes.invoice_recon.ingest.classify import DocType, classify

FIX = Path(__file__).parent.parent / "fixtures" / "recon" / "real_anonymized"


def _text(name: str) -> str:
    return (FIX / name).read_text()


# -- field extractors ----------------------------------------------------------

def test_extract_manifest_fields():
    from ewcp.outcomes.dossier_check.ingest.extract import extract_fields

    f = extract_fields(_text("HVWH26041037_HAWB_MANIFEST.txt"),
                       DocType.MANIFEST)
    assert f["hawb_no"] == "SAMP26040001"
    assert f["pieces"] == "7"
    assert Decimal(f["gross_kg"]) == Decimal("89.0")


def test_extract_arrival_hawb():
    from ewcp.outcomes.dossier_check.ingest.extract import extract_fields

    f = extract_fields(_text("ANA26040150.txt"), DocType.ARRIVAL_NOTICE)
    assert f["hawb_no"] == "SAMP26040001"


def test_extract_commercial_invoice():
    from ewcp.outcomes.dossier_check.ingest.extract import extract_fields

    f = extract_fields(_text("CI_空运.txt"), DocType.COMMERCIAL_INVOICE)
    assert f["ci_no"] == "CI-0000-SX"
    assert f["total_qty"] == "261"
    assert f["buyer"] == "MAUX INDUSTRIAL CO.LTD"


def test_extract_packing_list():
    from ewcp.outcomes.dossier_check.ingest.extract import extract_fields

    f = extract_fields(_text("PKL_空运.txt"), DocType.PACKING_LIST)
    assert f["ci_no"] == "CI-0000-SX"
    assert f["total_qty"] == "261"
    assert f["box_count"] == "7"


def test_extract_customs_decl():
    from ewcp.outcomes.dossier_check.ingest.extract import extract_fields

    f = extract_fields(_text("ToKhaiHQ7N_QDTQ_108190571640.txt"),
                       DocType.CUSTOMS_DECL)
    assert f["hawb_no"] == "SAMP26040001"
    assert f["ci_no"] == "CI-0000-SX"
    assert Decimal(f["gross_kgm"]) == Decimal("89")


def test_extract_debit_note():
    from ewcp.outcomes.dossier_check.ingest.extract import extract_fields

    f = extract_fields(_text("DEBIT.txt"), DocType.DEBIT_NOTE)
    assert f["packages"] == "7"
    assert Decimal(f["kgs"]) == Decimal("89.000")


# -- cross-doc checks -----------------------------------------------------------

def _docs():
    from ewcp.outcomes.dossier_check.ingest.extract import extract_fields
    from ewcp.outcomes.dossier_check.model import ShipmentDoc

    docs = []
    for p in sorted(FIX.glob("*.txt")):
        if p.name in {"_manifest.json", "README.md"}:
            continue
        if p.name.startswith("Hồ_Sơ_TT"):
            continue  # composite dossier copy — would double-count
        text = p.read_text()
        docs.append(
            ShipmentDoc(
                source_file=p.name,
                source_sha256=hashlib.sha256(
                    p.read_bytes()
                ).hexdigest(),
                doc_type=classify(text),
                fields=extract_fields(text, classify(text)),
            )
        )
    return docs


def test_real_dossier_passes():
    from ewcp.outcomes.dossier_check.checks import (
        CheckRowStatus, check_dossier,
    )

    result = check_dossier(_docs())
    statuses = {r.check: r.status for r in result.rows}
    assert statuses["completeness"] is CheckRowStatus.PASS
    assert statuses["hawb_binding"] is CheckRowStatus.PASS
    assert statuses["ci_binding"] is CheckRowStatus.PASS
    assert statuses["quantity_consistency"] is CheckRowStatus.PASS
    assert statuses["weight_consistency"] is CheckRowStatus.PASS
    assert statuses["party_consistency"] is CheckRowStatus.PASS
    assert result.verdict == "pass"


def test_missing_required_doc_fails_completeness():
    from ewcp.outcomes.dossier_check.checks import (
        CheckRowStatus, check_dossier,
    )

    docs = [d for d in _docs() if d.doc_type is not DocType.PACKING_LIST]
    result = check_dossier(docs)
    row = next(r for r in result.rows if r.check == "completeness")
    assert row.status is CheckRowStatus.FAIL
    assert "packing_list" in row.detail
    assert result.verdict == "fail"


def test_hawb_conflict_fails():
    from ewcp.outcomes.dossier_check.checks import (
        CheckRowStatus, check_dossier,
    )
    from ewcp.outcomes.dossier_check.model import ShipmentDoc

    docs = _docs()
    docs.append(
        ShipmentDoc(
            source_file="other.txt",
            source_sha256="f" * 64,
            doc_type=DocType.MANIFEST,
            fields={"hawb_no": "DIFF99999999"},
        )
    )
    result = check_dossier(docs)
    row = next(r for r in result.rows if r.check == "hawb_binding")
    assert row.status is CheckRowStatus.FAIL
    assert result.verdict == "fail"


def test_unknown_doc_warned_not_dropped():
    from ewcp.outcomes.dossier_check.checks import (
        CheckRowStatus, check_dossier,
    )
    from ewcp.outcomes.dossier_check.model import ShipmentDoc

    docs = _docs()
    docs.append(
        ShipmentDoc(
            source_file="mystery.txt",
            source_sha256="e" * 64,
            doc_type=DocType.UNKNOWN,
            fields={},
        )
    )
    result = check_dossier(docs)
    row = next(r for r in result.rows if r.check == "completeness")
    assert "mystery.txt" in row.detail
    # unknown is a warn-signal, not a hard fail of the dossier itself
    assert row.status in {CheckRowStatus.WARN, CheckRowStatus.PASS}
    refs = {ref for r in result.rows for ref in r.doc_refs}
    assert "mystery.txt" in refs or any(
        "mystery.txt" in r.detail for r in result.rows
    )


# -- spec validators (mutation) ------------------------------------------------

def test_validators_catch_tampered_result():
    from ewcp.outcomes.dossier_check.checks import (
        CheckRow, CheckRowStatus, check_dossier,
    )
    from ewcp.outcomes.dossier_check.spec import build_checks

    docs = _docs()
    result = check_dossier(docs)
    checks = {c.name: c for c in build_checks(docs, result)}
    assert checks["doc_partition"].result.value == "pass"
    assert checks["verdict_recompute"].result.value == "pass"
    assert checks["traceability"].result.value == "pass"

    # mutation: flip a check row to FAIL — verdict_recompute must catch it
    result.rows = [
        CheckRow(
            check="hawb_binding",
            status=CheckRowStatus.FAIL,
            detail="forged",
            doc_refs=r.doc_refs,
        )
        if r.check == "hawb_binding"
        else r
        for r in result.rows
    ]
    result.verdict = "fail"
    checks = {c.name: c for c in build_checks(docs, result)}
    assert checks["verdict_recompute"].result.value == "fail"


# -- governed e2e ----------------------------------------------------------------

@pytest.fixture()
def client(tmp_path):
    app = create_app(
        store_dir=tmp_path / "store", work_dir=tmp_path / "work"
    )
    return TestClient(app)


def _dossier_zip() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for p in sorted(FIX.glob("*.txt")):
            if p.name.startswith("Hồ_Sơ_TT"):
                continue
            z.write(p, p.name)
    return buf.getvalue()


def test_dossier_check_e2e_sealed(client):
    resp = client.post(
        "/tasks",
        data={"intent": "kiểm tra hồ sơ chứng từ lô hàng", "tenant_id": "demo"},
        files={"dossier_zip": ("d.zip", _dossier_zip(), "application/zip")},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["outcome_type"] == "dossier_check"
    assert body["status"] == "candidate_complete"
    wid = body["workrun_id"]
    for q in body["pending_questions"]:
        client.post(
            f"/workruns/{wid}/decisions",
            json={
                "decided_by": "ketoan@x.vn",
                "answer": q["options"][0],
                "decision_id": q["decision_id"],
            },
        )
    resp = client.post(
        f"/workruns/{wid}/decisions",
        json={"decided_by": "ketoan@x.vn", "answer": "approve"},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "verified"
    assert resp.json()["manifest_hash"]
    ev = client.get(f"/workruns/{wid}/evidence").json()
    assert ev["outcome_type"] == "dossier_check"


def test_dossier_missing_input_ask_back(client):
    resp = client.post(
        "/tasks",
        data={"intent": "kiểm tra hồ sơ chứng từ", "tenant_id": "demo"},
    )
    body = resp.json()
    assert body["status"] == "awaiting_input"
    wid = body["workrun_id"]
    resp = client.post(
        f"/tasks/{wid}/inputs",
        files={"dossier_zip": ("d.zip", _dossier_zip(), "application/zip")},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "candidate_complete"
