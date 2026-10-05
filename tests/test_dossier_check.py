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


def test_extract_customs_decl_full_fields():
    """Tờ khai đủ field — the anchors a flattened VN customs decl
    actually carries (barcode line, Trưởng Hải quan timestamp, the
    ngày đến/pieces/gross sequence, phương tiện, Tổng trị giá hóa đơn
    and the VND tax base on the next line)."""
    from ewcp.outcomes.dossier_check.ingest.extract import extract_fields

    f = extract_fields(_text("ToKhaiHQ7N_QDTQ_108190571640.txt"),
                       DocType.CUSTOMS_DECL)
    assert f["decl_no"] == "0912345604"
    assert f["cleared_at"] == "15/03/2026 14:20:10"
    assert f["arrival_date"] == "15/03/2026"
    assert f["transport_means"] == "CK0287/24APR"
    assert f["incoterm"] == "EXW"
    assert f["decl_currency"] == "USD"
    # '2.309' is VN thousands-sep → 2309 USD, matching the tờ khai's
    # own line items (900+426+180+803)
    assert Decimal(f["decl_value"]) == Decimal("2309")
    assert Decimal(f["tax_value"]) == Decimal("71943270")


def test_extract_arrival_eta():
    from ewcp.outcomes.dossier_check.ingest.extract import extract_fields

    f = extract_fields(_text("ANA26040150.txt"), DocType.ARRIVAL_NOTICE)
    assert f["arrival_date"] == "15/03/2026"


def test_extract_manifest_freight_term():
    from ewcp.outcomes.dossier_check.ingest.extract import extract_fields

    f = extract_fields(_text("HVWH26041037_HAWB_MANIFEST.txt"),
                       DocType.MANIFEST)
    assert f["freight_term"] == "COLLECT"


def test_extract_ci_incoterm_and_currency():
    from ewcp.outcomes.dossier_check.ingest.extract import extract_fields

    f = extract_fields(_text("CI_空运.txt"), DocType.COMMERCIAL_INVOICE)
    assert f["incoterm"] == "EXW"
    assert f["total_currency"] == "USD"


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


def test_real_dossier_rows():
    """The real anonymized dossier is internally consistent on identity,
    quantities, parties, incoterm↔freight and clearance↔arrival — but
    NOT on value: the tờ khai declares 2,309 USD (`Tổng trị giá hóa
    đơn A - EXW - USD - 2.309`) while its own invoice CI-0000-SX totals
    $1,400.00. That is a real divergence in the fixture data (whether
    the original documents diverged or anonymization did), and the
    customs_value check exists to catch exactly this — the honest
    verdict is 'fail'."""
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
    assert statuses["incoterm_freight"] is CheckRowStatus.PASS
    assert statuses["clearance_arrival"] is CheckRowStatus.PASS
    assert statuses["customs_value"] is CheckRowStatus.FAIL
    assert result.verdict == "fail"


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


# -- new depth checks: incoterm↔freight, customs value, clearance↔arrival ----


def _ship(src, doc_type, fields):
    from ewcp.outcomes.dossier_check.model import ShipmentDoc

    return ShipmentDoc(
        source_file=src,
        source_sha256="d" * 64,
        doc_type=doc_type,
        fields=fields,
    )


def test_incoterm_freight_consistent_air_dossier():
    """EXW + FREIGHT COLLECT: under ex-works the buyer pays carriage —
    a collect-on-delivery AWB is the consistent document."""
    from ewcp.outcomes.dossier_check.checks import (
        CheckRowStatus, check_dossier,
    )

    result = check_dossier(_docs())
    row = next(r for r in result.rows if r.check == "incoterm_freight")
    assert row.status is CheckRowStatus.PASS


def test_incoterm_seller_term_with_collect_fails():
    """CIF + freight COLLECT: the term obliges the SELLER to pay main
    carriage; a collect freight charge contradicts the declared term."""
    from ewcp.outcomes.dossier_check.checks import (
        CheckRowStatus, check_dossier,
    )

    docs = [
        _ship("tk.txt", DocType.CUSTOMS_DECL, {"incoterm": "CIF"}),
        _ship("m.txt", DocType.MANIFEST, {"freight_term": "COLLECT"}),
    ]
    result = check_dossier(docs)
    row = next(r for r in result.rows if r.check == "incoterm_freight")
    assert row.status is CheckRowStatus.FAIL
    assert "CIF" in row.detail and "COLLECT" in row.detail
    assert "tk.txt" in row.doc_refs and "m.txt" in row.doc_refs


def test_incoterm_buyer_term_with_prepaid_warns():
    """EXW + freight PREPAID is not a hard contradiction — sellers often
    prepay on the buyer's behalf — but it is a flag for review."""
    from ewcp.outcomes.dossier_check.checks import (
        CheckRowStatus, check_dossier,
    )

    docs = [
        _ship("tk.txt", DocType.CUSTOMS_DECL, {"incoterm": "EXW"}),
        _ship("m.txt", DocType.MANIFEST, {"freight_term": "PREPAID"}),
    ]
    result = check_dossier(docs)
    row = next(r for r in result.rows if r.check == "incoterm_freight")
    assert row.status is CheckRowStatus.WARN


def test_incoterm_ci_vs_decl_conflict_fails():
    """The invoice says CIF while customs declared EXW — two parties'
    papers disagree on who pays freight: hard inconsistency."""
    from ewcp.outcomes.dossier_check.checks import (
        CheckRowStatus, check_dossier,
    )

    docs = [
        _ship("tk.txt", DocType.CUSTOMS_DECL, {"incoterm": "EXW"}),
        _ship("ci.txt", DocType.COMMERCIAL_INVOICE, {"incoterm": "CIF"}),
    ]
    result = check_dossier(docs)
    row = next(r for r in result.rows if r.check == "incoterm_freight")
    assert row.status is CheckRowStatus.FAIL


def test_incoterm_unmeasured_warns():
    from ewcp.outcomes.dossier_check.checks import (
        CheckRowStatus, check_dossier,
    )

    docs = [
        _ship("tk.txt", DocType.CUSTOMS_DECL, {}),
        _ship("m.txt", DocType.MANIFEST, {}),
    ]
    result = check_dossier(docs)
    row = next(r for r in result.rows if r.check == "incoterm_freight")
    assert row.status is CheckRowStatus.WARN


def test_customs_value_real_divergence_fails():
    """The fixture tờ khai declares 2,309 USD to customs while its CI
    totals $1,400 — a 65% divergence, far past tolerance."""
    from ewcp.outcomes.dossier_check.checks import (
        CheckRowStatus, check_dossier,
    )

    result = check_dossier(_docs())
    row = next(r for r in result.rows if r.check == "customs_value")
    assert row.status is CheckRowStatus.FAIL
    assert "2" in row.detail and "309" in row.detail
    assert "400" in row.detail


def test_customs_value_within_tolerance_passes():
    """Minor rounding between declared invoice value and the CI (here
    1.5%) stays inside tolerance."""
    from ewcp.outcomes.dossier_check.checks import (
        CheckRowStatus, check_dossier,
    )

    docs = [
        _ship(
            "tk.txt",
            DocType.CUSTOMS_DECL,
            {"decl_value": "1000", "decl_currency": "USD"},
        ),
        _ship(
            "ci.txt",
            DocType.COMMERCIAL_INVOICE,
            {"total_amount": "1,015", "total_currency": "USD"},
        ),
    ]
    result = check_dossier(docs)
    row = next(r for r in result.rows if r.check == "customs_value")
    assert row.status is CheckRowStatus.PASS


def test_customs_value_currency_mismatch_warns():
    """Declared in USD but the CI prices in EUR — different units cannot
    be compared numerically; flag, not a blind fail or pass."""
    from ewcp.outcomes.dossier_check.checks import (
        CheckRowStatus, check_dossier,
    )

    docs = [
        _ship(
            "tk.txt",
            DocType.CUSTOMS_DECL,
            {"decl_value": "1000", "decl_currency": "USD"},
        ),
        _ship(
            "ci.txt",
            DocType.COMMERCIAL_INVOICE,
            {"total_amount": "900", "total_currency": "EUR"},
        ),
    ]
    result = check_dossier(docs)
    row = next(r for r in result.rows if r.check == "customs_value")
    assert row.status is CheckRowStatus.WARN


def test_customs_value_unmeasured_warns():
    from ewcp.outcomes.dossier_check.checks import (
        CheckRowStatus, check_dossier,
    )

    docs = [
        _ship("tk.txt", DocType.CUSTOMS_DECL, {}),
        _ship("ci.txt", DocType.COMMERCIAL_INVOICE, {}),
    ]
    result = check_dossier(docs)
    row = next(r for r in result.rows if r.check == "customs_value")
    assert row.status is CheckRowStatus.WARN


def test_clearance_arrival_consistent():
    """Real dossier: ngày hàng đến 15/03 = arrival-notice ETA 15/03 and
    clearance stamped the same day — consistent."""
    from ewcp.outcomes.dossier_check.checks import (
        CheckRowStatus, check_dossier,
    )

    result = check_dossier(_docs())
    row = next(r for r in result.rows if r.check == "clearance_arrival")
    assert row.status is CheckRowStatus.PASS


def test_clearance_before_arrival_fails():
    """Cleared 14/03 while the goods only arrived 15/03 — an impossible
    sequence: customs cannot clear cargo that has not landed."""
    from ewcp.outcomes.dossier_check.checks import (
        CheckRowStatus, check_dossier,
    )

    docs = [
        _ship(
            "tk.txt",
            DocType.CUSTOMS_DECL,
            {"cleared_at": "14/03/2026 10:00:00",
             "arrival_date": "15/03/2026"},
        ),
    ]
    result = check_dossier(docs)
    row = next(r for r in result.rows if r.check == "clearance_arrival")
    assert row.status is CheckRowStatus.FAIL


def test_clearance_arrival_vs_notice_mismatch_fails():
    """Tờ khai says goods arrived 15/03; the agent's arrival notice says
    ETA 16/03 — the two date records disagree."""
    from ewcp.outcomes.dossier_check.checks import (
        CheckRowStatus, check_dossier,
    )

    docs = [
        _ship(
            "tk.txt",
            DocType.CUSTOMS_DECL,
            {"cleared_at": "16/03/2026 09:00:00",
             "arrival_date": "15/03/2026"},
        ),
        _ship(
            "ana.txt",
            DocType.ARRIVAL_NOTICE,
            {"arrival_date": "16/03/2026"},
        ),
    ]
    result = check_dossier(docs)
    row = next(r for r in result.rows if r.check == "clearance_arrival")
    assert row.status is CheckRowStatus.FAIL
    assert "ana.txt" in row.doc_refs


def test_clearance_unmeasured_warns():
    from ewcp.outcomes.dossier_check.checks import (
        CheckRowStatus, check_dossier,
    )

    docs = [_ship("tk.txt", DocType.CUSTOMS_DECL, {})]
    result = check_dossier(docs)
    row = next(r for r in result.rows if r.check == "clearance_arrival")
    assert row.status is CheckRowStatus.WARN


# -- consistent dossier fixture (tờ khai đủ field, self-agreeing values) -----

CONS_FIX = (
    Path(__file__).parent.parent / "fixtures" / "dossier_consistent"
)


def _docs_at(dirpath: Path):
    from ewcp.outcomes.dossier_check.ingest.extract import extract_fields
    from ewcp.outcomes.dossier_check.model import ShipmentDoc

    docs = []
    for p in sorted(dirpath.glob("*.txt")):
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


def test_consistent_fixture_classifies_and_extracts():
    """The new fixture's tờ khai must classify + extract every anchor —
    guard that the fixture itself is shaped like the real layout."""
    from ewcp.outcomes.dossier_check.ingest.extract import extract_fields

    text = (CONS_FIX / "ToKhai_consistent.txt").read_text()
    assert classify(text) is DocType.CUSTOMS_DECL
    f = extract_fields(text, DocType.CUSTOMS_DECL)
    assert f["decl_no"] == "0912345605"
    assert f["cleared_at"] == "16/03/2026 15:10:22"
    assert f["arrival_date"] == "16/03/2026"
    assert f["transport_means"] == "CK0288/25APR"
    assert f["incoterm"] == "EXW"
    assert f["decl_currency"] == "USD"
    assert Decimal(f["decl_value"]) == Decimal("1400")
    assert Decimal(f["tax_value"]) == Decimal("36400000")
    assert f["hawb_no"] == "SAMP26040002"
    assert f["ci_no"] == "CI-1400-SX"


def test_consistent_dossier_all_checks_pass():
    """The fully consistent dossier is the clean-pass e2e baseline —
    every check including the three new depth checks must PASS."""
    from ewcp.outcomes.dossier_check.checks import (
        CheckRowStatus, check_dossier,
    )

    result = check_dossier(_docs_at(CONS_FIX))
    not_pass = [
        (r.check, r.status.value, r.detail)
        for r in result.rows
        if r.status is not CheckRowStatus.PASS
    ]
    assert not_pass == []
    assert result.verdict == "pass"


# -- spec validators (mutation) ------------------------------------------------

def test_validators_catch_tampered_result():
    from ewcp.outcomes.dossier_check.checks import (
        CheckRow, CheckRowStatus, check_dossier,
    )
    from ewcp.outcomes.dossier_check.spec import build_checks

    docs = _docs()
    result = check_dossier(docs)
    checks = {c.name: c for c in build_checks({"dossier": docs}, result)}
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
    checks = {c.name: c for c in build_checks({"dossier": docs}, result)}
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


def _cons_zip() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for p in sorted(CONS_FIX.glob("*.txt")):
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


def test_dossier_outcome_endpoint(client):
    resp = client.post(
        "/tasks",
        data={
            "intent": "kiểm tra hồ sơ chứng từ lô hàng",
            "tenant_id": "demo",
        },
        files={"dossier_zip": ("d.zip", _dossier_zip(), "application/zip")},
    )
    wid = resp.json()["workrun_id"]
    resp = client.get(f"/workruns/{wid}/outcome")
    assert resp.status_code == 200
    body = resp.json()
    assert body["outcome_type"] == "dossier_check"
    assert body["result"]["verdict"] in ("pass", "fail")
    assert body["result"]["rows"]
    assert body["result"]["documents"]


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


# -- review regressions (PR#26 findings) ---------------------------------------

def _zip_names(names):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for n in names:
            z.write(FIX / n, n)
    return buf.getvalue()


def test_second_copy_disagreement_fails():
    """A second packing list disagreeing with the first must not be
    invisible — only first() was compared before."""
    from ewcp.outcomes.dossier_check.checks import (
        CheckRowStatus, check_dossier,
    )
    from ewcp.outcomes.dossier_check.model import ShipmentDoc

    docs = _docs()
    docs.append(
        ShipmentDoc(
            source_file="PKL2.txt",
            source_sha256="a" * 64,
            doc_type=DocType.PACKING_LIST,
            fields={"box_count": "999"},
        )
    )
    result = check_dossier(docs)
    row = next(
        r for r in result.rows if r.check == "quantity_consistency"
    )
    assert row.status is CheckRowStatus.FAIL
    assert "PKL2.txt" in row.detail


def test_unmeasured_quantities_warn_not_pass():
    """Nothing comparable => WARN, not a false 'nhất quán' PASS."""
    from ewcp.outcomes.dossier_check.checks import (
        CheckRowStatus, check_dossier,
    )
    from ewcp.outcomes.dossier_check.model import ShipmentDoc

    docs = [
        ShipmentDoc(
            source_file="ci.txt",
            source_sha256="b" * 64,
            doc_type=DocType.COMMERCIAL_INVOICE,
            fields={"ci_no": "CI-1"},
        ),
        ShipmentDoc(
            source_file="pkl.txt",
            source_sha256="c" * 64,
            doc_type=DocType.PACKING_LIST,
            fields={"ci_no": "CI-1"},
        ),
    ]
    result = check_dossier(docs)
    row = next(
        r for r in result.rows if r.check == "quantity_consistency"
    )
    assert row.status is CheckRowStatus.WARN
    row = next(
        r for r in result.rows if r.check == "weight_consistency"
    )
    assert row.status is CheckRowStatus.WARN


def test_traceability_recatches_changed_input(tmp_path):
    """A doc edited after ingest must break traceability, not pass on
    the stale hash."""
    from ewcp.kernel.outcome import CheckContext
    from ewcp.outcomes.dossier_check.checks import check_dossier
    from ewcp.outcomes.dossier_check.spec import build_checks

    docs = _docs()
    for d in docs:
        (tmp_path / d.source_file).write_bytes(
            (FIX / d.source_file).read_bytes()
        )
    result = check_dossier(docs)
    (tmp_path / docs[0].source_file).write_bytes(b"tampered input bytes")
    checks = {
        c.name: c
        for c in build_checks({"dossier": docs}, result, context=CheckContext(input_paths={"dossier": tmp_path}))
    }
    assert checks["traceability"].result.value == "fail"


def test_stale_warn_does_not_mask_new_failures(client):
    """Answering 'bổ sung chứng từ rồi chạy lại' then resuming must post
    fresh questions — the leftover warn pending can't suppress them."""
    names = [
        p.name
        for p in sorted(FIX.glob("*.txt"))
        if not p.name.startswith("Hồ_Sơ_TT")
        and p.name != "ToKhaiHQ7N_QDTQ_108190571640.txt"
    ]
    resp = client.post(
        "/tasks",
        data={"intent": "kiểm tra hồ sơ chứng từ", "tenant_id": "demo"},
        files={"dossier_zip": ("d.zip", _zip_names(names), "application/zip")},
    )
    body = resp.json()
    wid = body["workrun_id"]
    kinds = {q["kind"] for q in body["pending_questions"]}
    assert "option_choice" in kinds  # completeness FAIL
    oc = next(
        q for q in body["pending_questions"]
        if q["kind"] == "option_choice"
    )
    client.post(
        f"/workruns/{wid}/decisions",
        json={
            "decided_by": "ketoan@x.vn",
            "answer": "bổ sung chứng từ rồi chạy lại",
            "decision_id": oc["decision_id"],
        },
    )
    assert client.get(f"/workruns/{wid}").json()["status"] == (
        "awaiting_input"
    )
    resp = client.post(
        f"/tasks/{wid}/inputs",
        files={"dossier_zip": ("d.zip", _zip_names(names), "application/zip")},
    )
    body = resp.json()
    assert body["status"] == "candidate_complete"
    # fresh questions for the NEW result — before the fix the stale
    # anomaly suppressed them and pending_questions came back empty
    assert "option_choice" in {
        q["kind"] for q in body["pending_questions"]
    }


def test_both_zip_slots_rejected(client):
    """Two archives in one request double the resource allowance —
    refuse instead of silently holding both."""
    from tests.test_request_agent import _uploads

    resp = client.post(
        "/tasks",
        data={"intent": "đối soát hóa đơn", "tenant_id": "demo"},
        files={
            "invoices_zip": _uploads()["invoices_zip"],
            "dossier_zip": ("d.zip", _dossier_zip(), "application/zip"),
        },
    )
    assert resp.status_code == 400


# -- review regressions round 3 (PR#28 findings) -------------------------------

def test_second_manifest_conflicting_consignee_fails():
    """A second manifest whose consignee disagrees must fail — first-match
    logic used to bless it."""
    from ewcp.outcomes.dossier_check.checks import (
        CheckRowStatus, check_dossier,
    )
    from ewcp.outcomes.dossier_check.model import ShipmentDoc

    docs = _docs()
    docs.append(
        ShipmentDoc(
            source_file="MAN2.txt",
            source_sha256="9" * 64,
            doc_type=DocType.MANIFEST,
            fields={"consignee": "TOTALLY DIFFERENT CORP"},
        )
    )
    result = check_dossier(docs)
    row = next(
        r for r in result.rows if r.check == "party_consistency"
    )
    assert row.status is CheckRowStatus.FAIL
    assert "MAN2.txt" in row.detail


def test_unmeasured_party_warn_not_skipped():
    """A CI without buyer + manifest without consignee = nothing
    comparable — WARN, not silent pass."""
    from ewcp.outcomes.dossier_check.checks import (
        CheckRowStatus, check_dossier,
    )
    from ewcp.outcomes.dossier_check.model import ShipmentDoc

    docs = [
        ShipmentDoc(
            source_file="ci.txt",
            source_sha256="b" * 64,
            doc_type=DocType.COMMERCIAL_INVOICE,
            fields={"ci_no": "CI-1"},
        ),
        ShipmentDoc(
            source_file="man.txt",
            source_sha256="c" * 64,
            doc_type=DocType.MANIFEST,
            fields={"hawb_no": "H1"},
        ),
    ]
    result = check_dossier(docs)
    row = next(
        r for r in result.rows if r.check == "party_consistency"
    )
    assert row.status is CheckRowStatus.WARN


def test_traceability_binds_recorded_not_reingested(tmp_path):
    """After a restart the pipeline re-ingests CURRENT bytes — a tampered
    doc re-blesses itself unless traceability compares against the
    report's recorded hashes."""
    from ewcp.kernel.outcome import CheckContext
    from ewcp.outcomes.dossier_check.checks import check_dossier
    from ewcp.outcomes.dossier_check.spec import build_checks

    docs = _docs()
    recorded = {d.source_file: d.source_sha256 for d in docs}
    # the sealed export is what traceability binds — write it where the
    # check context's out_dir points
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    (out_dir / "dossier_result.json").write_text(
        json.dumps(
            {
                "documents": [
                    {"file": f, "sha256": s}
                    for f, s in recorded.items()
                ]
            }
        )
    )
    for d in docs:
        (tmp_path / d.source_file).write_bytes(
            (FIX / d.source_file).read_bytes()
        )
    # tamper: file on disk AND the re-ingested doc both show new bytes
    from dataclasses import replace

    victim = docs[0]
    (tmp_path / victim.source_file).write_bytes(b"edited after export")
    docs[0] = replace(
        victim,
        source_sha256=hashlib.sha256(
            b"edited after export"
        ).hexdigest(),
    )
    result = check_dossier(docs)
    checks = {
        c.name: c
        for c in build_checks(
            {"dossier": docs}, result,
            context=CheckContext(
                input_paths={"dossier": tmp_path},
                out_dir=out_dir,
            ),
        )
    }
    assert checks["traceability"].result.value == "fail"


def test_fail_verdict_needs_disposition_to_seal():
    """dossier_outcome fails on a raw fail verdict; an explicit human
    disposition is the only override."""
    from ewcp.kernel.outcome import CheckContext
    from ewcp.outcomes.dossier_check.checks import check_dossier
    from ewcp.outcomes.dossier_check.spec import build_checks

    docs = [d for d in _docs() if d.doc_type is not DocType.PACKING_LIST]
    result = check_dossier(docs)
    assert result.verdict == "fail"
    checks = {c.name: c for c in build_checks({"dossier": docs}, result)}
    assert checks["dossier_outcome"].result.value == "fail"
    checks = {
        c.name: c
        for c in build_checks({"dossier": docs}, result, context=CheckContext(task_context={"dossier_disposed": True}))
    }
    assert checks["dossier_outcome"].result.value == "pass"
    detail = json.loads(checks["dossier_outcome"].detail)
    assert detail == {"verdict": "fail", "disposed": True}


def test_disposed_fail_seals_transparently(client):
    """e2e: fail dossier → 'vẫn trình duyệt kèm cảnh báo' → approve seals
    with verdict=fail + disposed=true bound in the manifest."""
    names = [
        p.name
        for p in sorted(FIX.glob("*.txt"))
        if not p.name.startswith("Hồ_Sơ_TT")
        and p.name != "ToKhaiHQ7N_QDTQ_108190571640.txt"
    ]
    resp = client.post(
        "/tasks",
        data={"intent": "kiểm tra hồ sơ chứng từ", "tenant_id": "demo"},
        files={"dossier_zip": ("d.zip", _zip_names(names), "application/zip")},
    )
    body = resp.json()
    wid = body["workrun_id"]
    for q in body["pending_questions"]:
        answer = (
            "vẫn trình duyệt kèm cảnh báo"
            if q["kind"] == "option_choice"
            else q["options"][0]
        )
        client.post(
            f"/workruns/{wid}/decisions",
            json={
                "decided_by": "ketoan@x.vn",
                "answer": answer,
                "decision_id": q["decision_id"],
            },
        )
    resp = client.post(
        f"/workruns/{wid}/decisions",
        json={"decided_by": "ketoan@x.vn", "answer": "approve"},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "verified"
    man = client.get(f"/workruns/{wid}/manifest").json()
    outcome = next(
        c for c in man["checks"] if c["name"] == "dossier_outcome"
    )
    assert outcome["result"] == "pass"
    assert json.loads(outcome["detail"]) == {
        "verdict": "fail",
        "disposed": True,
    }


def test_disposition_does_not_carry_over_rerun(client):
    """Dispose attempt 1, request_changes, run attempt 2 that PASSES —
    the seal must not claim disposed=true inherited from the old attempt."""
    names = [
        p.name
        for p in sorted(FIX.glob("*.txt"))
        if not p.name.startswith("Hồ_Sơ_TT")
        and p.name != "ToKhaiHQ7N_QDTQ_108190571640.txt"
    ]
    resp = client.post(
        "/tasks",
        data={"intent": "kiểm tra hồ sơ chứng từ", "tenant_id": "demo"},
        files={"dossier_zip": ("d.zip", _zip_names(names), "application/zip")},
    )
    body = resp.json()
    wid = body["workrun_id"]
    for q in body["pending_questions"]:
        answer = (
            "vẫn trình duyệt kèm cảnh báo"
            if q["kind"] == "option_choice"
            else q["options"][0]
        )
        client.post(
            f"/workruns/{wid}/decisions",
            json={
                "decided_by": "ketoan@x.vn",
                "answer": answer,
                "decision_id": q["decision_id"],
            },
        )
    # instead of approving, request changes -> new attempt
    client.post(
        f"/workruns/{wid}/decisions",
        json={"decided_by": "ketoan@x.vn", "answer": "request_changes"},
    )
    # supply the COMPLETE + CONSISTENT dossier this time -> clean pass
    # (the real_anonymized zip itself carries a genuine customs-vs-CI
    # value divergence; the consistent fixture is the clean-pass path)
    resp = client.post(
        f"/tasks/{wid}/inputs",
        files={"dossier_zip": ("d.zip", _cons_zip(), "application/zip")},
    )
    body = resp.json()
    assert body["status"] == "candidate_complete"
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
    man = client.get(f"/workruns/{wid}/manifest").json()
    outcome = next(
        c for c in man["checks"] if c["name"] == "dossier_outcome"
    )
    # attempt 1's disposition must NOT leak into attempt 2's seal
    assert json.loads(outcome["detail"]) == {
        "verdict": "pass",
        "disposed": False,
    }


def test_partial_unmeasured_party_warns():
    """One matching pair + another CI missing its buyer => WARN, not
    a clean PASS."""
    from ewcp.outcomes.dossier_check.checks import (
        CheckRowStatus, check_dossier,
    )
    from ewcp.outcomes.dossier_check.model import ShipmentDoc

    docs = _docs()
    docs.append(
        ShipmentDoc(
            source_file="CI2.txt",
            source_sha256="7" * 64,
            doc_type=DocType.COMMERCIAL_INVOICE,
            fields={"ci_no": "CI-2"},  # no buyer field at all
        )
    )
    result = check_dossier(docs)
    row = next(
        r for r in result.rows if r.check == "party_consistency"
    )
    assert row.status is CheckRowStatus.WARN
    assert "CI2.txt" in row.detail
    # structured refs must carry the unmeasured file too — consumers
    # parse doc_refs, not the prose detail
    assert "CI2.txt" in row.doc_refs


# -- sea freight (bill of lading) -----------------------------------------------

SEA_FIX = Path(__file__).parent.parent / "fixtures" / "dossier_sea"


def test_classify_bill_of_lading():
    text = (SEA_FIX / "BL_sea.txt").read_text()
    assert classify(text) is DocType.BILL_OF_LADING


def test_extract_bill_of_lading():
    from ewcp.outcomes.dossier_check.ingest.extract import extract_fields

    f = extract_fields(
        (SEA_FIX / "BL_sea.txt").read_text(), DocType.BILL_OF_LADING
    )
    assert f["hawb_no"] == "SAMP26040001"
    assert f["pieces"] == "7"
    assert Decimal(f["gross_kg"]) == Decimal("89.0")
    assert f["consignee"] == "MAUX INDUSTRIAL CO.LTD"


def test_sea_dossier_rows():
    """A sea dossier carries a B/L instead of an air manifest — the
    transport-doc requirement accepts either, and the B/L slots into
    every cross-doc check. This fixture is additionally a stitched
    INCONSISTENT dossier: the same ToKhai (declared 2,309 USD) is
    paired with CI_sea's $1,400 — customs_value must FAIL — and the
    B/L marks 'Freight: PREPAID' against the declared EXW, which the
    incoterm check flags (WARN: seller-prepaid-on-behalf happens in
    practice, but needs review)."""
    from ewcp.outcomes.dossier_check.checks import (
        CheckRowStatus, check_dossier,
    )
    from ewcp.outcomes.dossier_check.ingest.extract import extract_fields
    from ewcp.outcomes.dossier_check.model import ShipmentDoc

    docs = []
    for p in sorted(SEA_FIX.glob("*.txt")):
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
    result = check_dossier(docs)
    by_name = {r.check: r for r in result.rows}
    assert by_name["completeness"].status is CheckRowStatus.PASS
    assert by_name["hawb_binding"].status is CheckRowStatus.PASS
    assert by_name["party_consistency"].status is CheckRowStatus.PASS
    assert by_name["incoterm_freight"].status is CheckRowStatus.WARN
    assert by_name["clearance_arrival"].status is CheckRowStatus.PASS
    assert by_name["customs_value"].status is CheckRowStatus.FAIL
    assert result.verdict == "fail"


def test_bl_with_arrival_text_still_bl():
    """A B/L whose boilerplate mentions 'arrival' must still classify
    as the transport doc, not an arrival notice."""
    text = (
        (SEA_FIX / "BL_sea.txt").read_text()
        + "\nCARGO ARRIVAL WILL BE NOTIFIED TO CONSIGNEE\n"
    )
    assert classify(text) is DocType.BILL_OF_LADING


def test_bl_longform_label_extracts_number():
    from ewcp.outcomes.dossier_check.ingest.extract import extract_fields

    f = extract_fields(
        "BILL OF LADING\nBill of Lading No: DIFF1234\n"
        "Consignee:\nMAUX INDUSTRIAL CO.LTD\n",
        DocType.BILL_OF_LADING,
    )
    assert f["hawb_no"] == "DIFF1234"


def test_bl_line_item_packages_do_not_override_total():
    """Goods rows may list per-item package counts before the shipment
    total — extraction must prefer the labeled total."""
    from ewcp.outcomes.dossier_check.ingest.extract import extract_fields

    f = extract_fields(
        "BILL OF LADING\nB/L NO: X1\n"
        "STEEL PIPES Packages: 3\nCOPPER WIRE Packages: 2\n"
        "No. of Packages: 7\n",
        DocType.BILL_OF_LADING,
    )
    assert f["pieces"] == "7"


def test_arrival_notice_citing_bl_still_arrival():
    """A sea arrival notice that names the B/L it covers must not
    classify as the transport doc itself."""
    text = (
        "GIẤY BÁO HÀNG ĐẾN/ARRIVAL NOTICE\n"
        "Please present BILL OF LADING SAMP26040001 when picking up.\n"
        "LÔ HÀNG NHẬP\n"
    )
    assert classify(text) is DocType.ARRIVAL_NOTICE


def test_bl_subtotal_packages_does_not_win():
    from ewcp.outcomes.dossier_check.ingest.extract import extract_fields

    f = extract_fields(
        "BILL OF LADING\nB/L NO: X1\n"
        "Subtotal Packages: 3\n"
        "Total Packages: 7\n",
        DocType.BILL_OF_LADING,
    )
    assert f["pieces"] == "7"


# -- mutation tests: a corrupted report row must not survive the ----------
# spec validator — verdict_recompute re-runs the check engine on the
# canonical docs, so relabeling or dropping a FAIL row is caught.


def test_mutation_fail_row_relabeled_pass_caught():
    """Relabeling customs_value FAIL -> PASS in the reported result is
    exactly the corruption the validator exists to catch."""
    from ewcp.outcomes.dossier_check.checks import check_dossier
    from ewcp.outcomes.dossier_check.model import (
        CheckRow, CheckRowStatus, DossierResult,
    )
    from ewcp.outcomes.dossier_check.spec import build_checks
    import dataclasses

    docs = _docs()  # real anonymized dossier — customs_value FAILs
    result = check_dossier(docs)
    assert any(
        r.check == "customs_value" and r.status is CheckRowStatus.FAIL
        for r in result.rows
    )
    mutated = [
        (
            dataclasses.replace(r, status=CheckRowStatus.PASS)
            if r.check == "customs_value"
            else r
        )
        for r in result.rows
    ]
    bad = DossierResult(rows=mutated, verdict="pass")
    checks = build_checks({"dossier": docs}, bad)
    assert any(
        c.name == "verdict_recompute" and c.result.value == "fail"
        for c in checks
    )


def test_mutation_fail_row_dropped_caught():
    """Dropping the customs_value row from the report is caught the
    same way — the recompute sees a row set that no longer matches."""
    from ewcp.outcomes.dossier_check.checks import check_dossier
    from ewcp.outcomes.dossier_check.model import (
        CheckRowStatus, DossierResult,
    )
    from ewcp.outcomes.dossier_check.spec import build_checks

    docs = _docs()
    result = check_dossier(docs)
    mutated = [r for r in result.rows if r.check != "customs_value"]
    bad = DossierResult(rows=mutated, verdict="pass")
    checks = build_checks({"dossier": docs}, bad)
    assert any(
        c.name == "verdict_recompute" and c.result.value == "fail"
        for c in checks
    )
