"""three_way_match outcome pack — đối chiếu 3 chiều PO x phiếu nhận x HĐ.

Spec 003: ingest (PO xlsx/csv/pdf + receipts xlsx/csv + invoice xml reuse),
match engine (6 checks -> per-PO-line statuses), golden fixture, golden-free
validators with the spec's 7-mutation plan, and the governed e2e lifecycle
(intake -> run -> ask-back -> approve -> seal -> outcome/verify).

AC8 DoD: the pack must ride the register() seam — no app.py/router.py edits
beyond registration (the e2e here exercises it via the real create_app()).
"""
import io
import json
import re
import shutil
import zipfile
from dataclasses import replace
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from ewcp.api.app import create_app
from ewcp.kernel.models import TaskMode, TaskRequest
from ewcp.kernel.outcome import CheckContext

FIX = Path(__file__).parent.parent / "fixtures" / "three_way"

PO_FIELDS = dict(
    po_no="PO-900", date="2025-09-01", seller_mst="0100000001",
    seller_name="Cong ty TNHH Mau Alpha", buyer_mst="0300000001",
    buyer_name="Cong ty TNHH Mau Buyer",
)


# -- ingest: PO ----------------------------------------------------------------

def test_parse_po_csv():
    from ewcp.outcomes.three_way_match.ingest.po import parse_po_file

    pos = parse_po_file(FIX / "po" / "po_batch.csv")
    assert len(pos) == 10
    by_no = {p.po_no: p for p in pos}
    po1 = by_no["PO-001"]
    assert po1.source_file == "po_batch.csv"
    assert len(po1.source_sha256) == 64
    assert po1.seller.mst == "0100000001"
    assert po1.buyer.mst == "0300000001"
    assert po1.date == "2025-09-01"
    assert po1.currency == "VND"
    (line,) = po1.lines
    assert line.sku == "SKU-A"
    assert line.description == "Hang hoa mau A"
    assert line.qty_ordered == Decimal("10")
    assert line.unit_price == Decimal("100000")
    assert line.amount == Decimal("1000000")
    # the USD PO keeps its currency for the currency_check
    assert by_no["PO-004"].currency == "USD"


def test_parse_po_xlsx():
    from ewcp.outcomes.three_way_match.ingest.po import parse_po_file

    pos = parse_po_file(FIX / "po" / "po_010.xlsx")
    (po,) = pos
    assert po.po_no == "PO-010"
    assert po.source_file == "po_010.xlsx"
    (line,) = po.lines
    assert line.sku == "SKU-H"
    assert line.qty_ordered == Decimal("10")


def test_parse_po_missing_columns():
    from ewcp.outcomes.three_way_match.ingest.po import (
        POParseError, parse_po_file,
    )

    with pytest.raises(POParseError):
        parse_po_file(FIX / "corrupt_po" / "po_bad.csv")


def test_parse_po_text_extracts_doc_and_lines():
    """PDF text-layer path — unit level (no pdf-writing dep on the box)."""
    from ewcp.outcomes.three_way_match.ingest.po import parse_po_text

    text = (
        "DON DAT HANG / PURCHASE ORDER\n"
        "So PO: PO-T1   Ngay: 05/09/2025\n"
        "Nha cung cap: Cong ty Beta - MST: 0100000002\n"
        "Ben mua: Cong ty Buyer - MST: 0300000001\n"
        "SKU-T1  Vat tu T1  cai  2  1.000  2.000  VND\n"
        "SKU-T2  Vat tu T2  cai  3  500  1.500  VND\n"
    )
    pos, errors = parse_po_text(text, "po_t1.pdf", "0" * 64)
    assert not errors
    (po,) = pos
    assert po.po_no == "PO-T1"
    assert po.seller.mst == "0100000002"
    assert len(po.lines) == 2
    assert po.lines[0].qty_ordered == Decimal("2")
    assert po.lines[0].unit_price == Decimal("1000")


# -- ingest: receipts ----------------------------------------------------------

def test_parse_receipts_csv_and_xlsx():
    from ewcp.outcomes.three_way_match.ingest.receipts import (
        parse_receipt_file,
    )

    grs = parse_receipt_file(FIX / "receipts" / "receipts_main.csv")
    assert len(grs) == 10
    by_no = {g.receipt_no: g for g in grs}
    pnk1 = by_no["PNK-001"]
    assert pnk1.po_ref == "PO-001"
    assert pnk1.date == "2025-09-06"
    (line,) = pnk1.lines
    assert line.sku == "SKU-A"
    assert line.qty_received == Decimal("10")
    # two receipts share PO-002 (partial-then-complete across files)
    assert by_no["PNK-002"].po_ref == by_no["PNK-003"].po_ref == "PO-002"
    assert by_no["PNK-004"].currency == "USD"

    (gr_x,) = parse_receipt_file(FIX / "receipts" / "receipts_010.xlsx")
    assert gr_x.receipt_no == "PNK-010"
    assert gr_x.po_ref == "PO-010"


# -- pipeline ingest -----------------------------------------------------------

def _pipeline(tmp_path, po_dir=None, receipts_dir=None,
              invoices_dir=None, **kw):
    from ewcp.outcomes.three_way_match.pipeline import (
        ThreeWayMatchPipeline,
    )

    kw.setdefault("expected_buyer_mst", "0300000001")
    return ThreeWayMatchPipeline(
        po_dir if po_dir is not None else FIX / "po",
        invoices_dir if invoices_dir is not None else FIX / "invoices",
        receipts_dir if receipts_dir is not None else FIX / "receipts",
        tmp_path / "out",
        **kw,
    )


def test_pipeline_ingest_loads_all_slots(tmp_path):
    p = _pipeline(tmp_path)
    p.ingest()
    assert p.ingest_errors == []
    assert len(p.pos) == 11          # 10 csv + 1 xlsx
    assert len(p.receipts) == 11     # 10 csv + 1 xlsx
    assert len(p.invoices) == 12     # inv_009 + inv_009b are two files
    # recorded input hashes cover every doc FILE (po/receipt files hold
    # multiple docs each)
    assert len(p.input_hashes) == 2 + 12 + 2
    canon = p.canonicals()
    assert set(canon) == {"pos", "receipts", "invoices"}


def test_pipeline_quarantines_corrupt_po(tmp_path):
    work = tmp_path / "in"
    shutil.copytree(FIX / "po", work / "po")
    shutil.copy2(FIX / "corrupt_po" / "po_bad.csv", work / "po" / "po_bad.csv")
    p = _pipeline(tmp_path, po_dir=work / "po")
    p.ingest()
    assert any("po_bad.csv" in e for e in p.ingest_errors)
    # the bad file is quarantined (name+sha), the good files still load
    assert {q["name"] for q in p.quarantined_files} == {"po_bad.csv"}
    assert len(p.pos) == 11


# -- match engine --------------------------------------------------------------

def _match(tmp_path, **kw):
    p = _pipeline(tmp_path, **kw)
    p.ingest()
    p.analyze()
    return p


def test_match_golden_statuses(tmp_path):
    """AC2: every fixture row resolves to its golden status."""
    p = _match(tmp_path)
    expected = json.loads((FIX / "expected_statuses.json").read_text())
    got = {r.source: r.status.value for r in p.result.rows}
    assert got == expected
    assert p.result.verdict == "fail"  # fail-severity rows present


def test_match_row_quantities_and_refs(tmp_path):
    p = _match(tmp_path)
    rows = {r.source: r for r in p.result.rows}
    m = rows["po:PO-002:L1"]
    assert m.ordered_qty == Decimal("100")
    assert m.received_qty == Decimal("100")   # 60 + 40 across two receipts
    assert m.invoiced_qty == Decimal("100")
    # consumed refs cover the po line + 2 receipt lines + 1 invoice line
    assert any(r.startswith("po:po_batch.csv:PO-002") for r in m.line_refs)
    assert sum(r.startswith("rcpt:") for r in m.line_refs) == 2
    assert sum(r.startswith("inv:") for r in m.line_refs) == 1
    assert "receipts_main.csv" in m.sources


def test_match_no_receipts_marks_every_line(tmp_path):
    """G5 semantics: receipts slot absent -> run proceeds, NO_RECEIPT.

    Every PO *line* row carries the no_receipt flag (received==0); the
    row status may still name a higher-precedence flag (CURRENCY_MISMATCH
    outranks it) and a PO with no invoices either stays DORMANT_PO."""
    p = _match(tmp_path, receipts_dir=tmp_path / "no_such_dir")
    line_rows = [
        r
        for r in p.result.rows
        if r.source.startswith("po:") and ":L" in r.source
    ]
    assert line_rows
    assert all("no_receipt" in r.flags for r in line_rows)
    statuses = {r.status.value for r in line_rows}
    assert statuses <= {"NO_RECEIPT", "CURRENCY_MISMATCH"}


def test_qty_and_price_tolerances(tmp_path):
    """Tolerance context flips the same data between MATCHED and flags."""
    # qty: ordered 100, received 95 -> PARTIAL at 0% tol, MATCHED at 5%
    pos, receipts, invoices = _one_line_case()
    strict_result = _run_match(pos, receipts, invoices,
                               qty_tolerance_pct=0.0)
    (row,) = strict_result.rows
    assert row.status.value == "PARTIAL_RECEIPT"
    loose = _run_match(pos, receipts, invoices, qty_tolerance_pct=5.0)
    (row,) = loose.rows
    assert row.status.value == "MATCHED"

    # price: invoice at 104k vs PO 100k -> PRICE_VARIANCE at 0%, ok at 5%
    # (quantities held equal so only price deviates)
    pos2, receipts2, invoices2 = _one_line_case(
        inv_price=104000, inv_qty=100, rcpt_qty=100
    )
    (r0,) = _run_match(pos2, receipts2, invoices2).rows
    assert r0.status.value == "PRICE_VARIANCE"
    (r5,) = _run_match(pos2, receipts2, invoices2,
                       price_tolerance_pct=5.0).rows
    assert r5.status.value == "MATCHED"


def _one_line_case(inv_qty=95, inv_price=None, po_qty=100, po_price=100000,
                 rcpt_qty=95, inv_number="0000999", inv_date="2025-09-05"):
    """Minimal synthetic canonicals — no files needed."""
    from ewcp.outcomes.invoice_recon.model import Invoice, InvoiceLine, Party
    from ewcp.outcomes.three_way_match.model import (
        GoodsReceipt, POLine, PurchaseOrder, ReceiptLine,
    )

    price = po_price if inv_price is None else inv_price
    po = PurchaseOrder(
        source_file="po.csv", source_sha256="a" * 64,
        po_no=PO_FIELDS["po_no"], date=PO_FIELDS["date"],
        seller=Party(mst=PO_FIELDS["seller_mst"],
                     name=PO_FIELDS["seller_name"]),
        buyer=Party(mst=PO_FIELDS["buyer_mst"],
                    name=PO_FIELDS["buyer_name"]),
        lines=(POLine(sku="SKU-1", description="Vat tu 1", unit="cai",
                      qty_ordered=Decimal(str(po_qty)),
                      unit_price=Decimal(str(po_price)),
                      amount=Decimal(str(po_qty * po_price))),),
    )
    gr = GoodsReceipt(
        source_file="rc.csv", source_sha256="b" * 64,
        receipt_no="PNK-1", date="2025-09-03", po_ref="PO-900",
        lines=(ReceiptLine(sku="SKU-1", description="Vat tu 1",
                           unit="cai",
                           qty_received=Decimal(str(rcpt_qty)),
                           unit_price=None),),
    )
    inv = Invoice(
        source_file="inv.xml", source_sha256="c" * 64,
        doc_type="vat_invoice", number=inv_number, date=inv_date,
        seller=Party(mst="0100000001"), buyer=Party(mst="0300000001"),
        lines=(InvoiceLine(description="Vat tu 1",
                           quantity=Decimal(str(inv_qty)),
                           unit_price=Decimal(str(price)),
                           amount=Decimal(str(inv_qty * price))),),
        subtotal=Decimal(str(inv_qty * price)), tax=Decimal("0"),
        total=Decimal(str(inv_qty * price)),
    )
    return [po], [gr], [inv]


def _run_match(pos, receipts, invoices, **kw):
    from ewcp.outcomes.three_way_match.match.match import (
        MatchParams, run_match,
    )

    params = MatchParams(**kw) if kw else MatchParams()
    return run_match(pos, receipts, invoices, params)


def test_terms_check_invoice_before_receipt(tmp_path):
    pos, receipts, invoices = _one_line_case(
        inv_qty=100, rcpt_qty=100, inv_date="2025-08-20",
    )
    (row,) = _run_match(pos, receipts, invoices).rows
    assert row.status.value == "TERMS_MISMATCH"
    # a lead window absorbs the same data
    (row2,) = _run_match(pos, receipts, invoices,
                         invoice_lead_days=30).rows
    assert row2.status.value == "MATCHED"


def test_ky_flag_downgrades_match(tmp_path):
    pos, receipts, invoices = _one_line_case(inv_qty=100, rcpt_qty=100)
    (row,) = _run_match(pos, receipts, invoices, ky="2025-08").rows
    assert row.status.value == "NEEDS_REVIEW"
    assert "ky_out_of_range" in row.flags


def test_buyer_mst_mismatch_flag(tmp_path):
    pos, receipts, invoices = _one_line_case(inv_qty=100, rcpt_qty=100)
    inv_bad = replace(invoices[0], buyer=invoices[0].buyer.__class__("999"))
    (row,) = _run_match(
        pos, receipts, [inv_bad], buyer_mst="0300000001"
    ).rows
    assert "buyer_mst_mismatch" in row.flags
    assert row.status.value == "NEEDS_REVIEW"


# -- export --------------------------------------------------------------------

def _clean_pipeline(tmp_path):
    return _pipeline(
        tmp_path,
        po_dir=FIX / "clean" / "po",
        receipts_dir=FIX / "clean" / "receipts",
        invoices_dir=FIX / "clean" / "invoices",
    )


def test_export_writes_three_deliverables(tmp_path):
    p = _clean_pipeline(tmp_path)
    p.ingest(); p.analyze(); p.export()
    assert {d.kind for d in p.deliverables} == {
        "matching_xlsx", "three_way_json", "ingest_report",
    }
    xlsx = Path(p.deliverables[0].uri)
    wb = load_workbook(xlsx)
    assert wb.sheetnames == ["matching", "exceptions"]
    ws = wb["matching"]
    assert ws.max_row - 1 == len(p.result.rows)  # header + one row each
    # result json carries verdict + rows + recorded input hashes
    js = json.loads((p.out_dir / "three_way_result.json").read_text())
    assert js["verdict"] == "pass"
    assert len(js["rows"]) == len(p.result.rows)
    recorded = js["inputs"]["documents"]
    assert {d["file"] for d in recorded} == set(p.input_hashes)
    for d in recorded:
        assert len(d["sha256"]) == 64


# -- validators (build_checks) --------------------------------------------------

def _canon_and_ctx(p, tmp_path):
    ctx = CheckContext(
        task_context={
            "mst_doanh_nghiep": "0300000001",
            "qty_tolerance_pct": 0.0,
            "price_tolerance_pct": 0.0,
            "invoice_lead_days": 0,
        },
        input_paths={
            "po_files": Path(p.po_dir),
            "invoices": Path(p.invoices_dir),
            "receipts": Path(p.receipts_dir),
        },
        out_dir=p.out_dir,
    )
    return p.canonicals(), ctx


def _check_names(checks):
    return {c.name: c for c in checks}


def test_validators_pass_on_clean_run(tmp_path):
    from ewcp.outcomes.three_way_match.spec import build_checks

    p = _clean_pipeline(tmp_path)
    p.ingest(); p.analyze(); p.export()
    canon, ctx = _canon_and_ctx(p, tmp_path)
    checks = _check_names(
        build_checks(canon, p.result, p.deliverables, ctx)
    )
    assert set(checks) >= {
        "input_partition", "line_conservation", "verdict_recompute",
        "traceability", "match_outcome", "deliverable_integrity",
    }
    assert all(c.result.value == "pass" for c in checks.values())


def _fail_map(checks):
    return {c.name for c in checks if c.result.value == "fail"}


def test_mutation_drop_receipt_line(tmp_path):
    """Spec mutation 1: remove a receipt line -> partition FAIL."""
    from ewcp.outcomes.three_way_match.match.match import rcpt_line_id

    p = _clean_pipeline(tmp_path)
    p.ingest(); p.analyze(); p.export()
    canon, ctx = _canon_and_ctx(p, tmp_path)
    from ewcp.outcomes.three_way_match.spec import build_checks
    gr = canon["receipts"][0]
    canon["receipts"] = [
        replace(gr, lines=gr.lines[:1]) if g is gr else g
        for g in canon["receipts"]
    ]
    fails = _fail_map(build_checks(canon, p.result, p.deliverables, ctx))
    assert "input_partition" in fails or "line_conservation" in fails


def test_mutation_bump_invoice_qty(tmp_path):
    """Spec mutation 2: invoiced > received -> conservation FAIL."""
    from ewcp.outcomes.three_way_match.spec import build_checks

    p = _clean_pipeline(tmp_path)
    p.ingest(); p.analyze(); p.export()
    canon, ctx = _canon_and_ctx(p, tmp_path)
    inv = canon["invoices"][0]
    canon["invoices"] = [
        replace(
            inv,
            lines=(replace(inv.lines[0],
                           quantity=inv.lines[0].quantity + 5),)
            + inv.lines[1:],
        )
        if i is inv else i
        for i in canon["invoices"]
    ]
    fails = _fail_map(build_checks(canon, p.result, p.deliverables, ctx))
    assert "line_conservation" in fails


def test_mutation_currency_change(tmp_path):
    """Spec mutation 3: currency edit -> status divergence FAIL."""
    from ewcp.outcomes.three_way_match.spec import build_checks

    p = _clean_pipeline(tmp_path)
    p.ingest(); p.analyze(); p.export()
    canon, ctx = _canon_and_ctx(p, tmp_path)
    canon["invoices"] = [
        replace(i, currency="USD") for i in canon["invoices"]
    ]
    fails = _fail_map(build_checks(canon, p.result, p.deliverables, ctx))
    assert "line_conservation" in fails or "verdict_recompute" in fails


def test_mutation_duplicate_result_row(tmp_path):
    """Spec mutation 4: duplicated match row -> partition FAIL."""
    from ewcp.outcomes.three_way_match.spec import build_checks

    p = _clean_pipeline(tmp_path)
    p.ingest(); p.analyze(); p.export()
    canon, ctx = _canon_and_ctx(p, tmp_path)
    dup_result = replace(p.result, rows=p.result.rows + (p.result.rows[0],))
    fails = _fail_map(build_checks(canon, dup_result, p.deliverables, ctx))
    assert "input_partition" in fails


def test_mutation_flip_status_on_disk(tmp_path):
    """Spec mutation 5: edited three_way_result.json -> integrity FAIL."""
    from ewcp.outcomes.three_way_match.spec import build_checks

    p = _clean_pipeline(tmp_path)
    p.ingest(); p.analyze(); p.export()
    canon, ctx = _canon_and_ctx(p, tmp_path)
    js_path = p.out_dir / "three_way_result.json"
    data = json.loads(js_path.read_text())
    data["rows"][0]["status"] = "PRICE_VARIANCE"
    js_path.write_text(json.dumps(data, ensure_ascii=False, indent=2))
    fails = _fail_map(build_checks(canon, p.result, p.deliverables, ctx))
    assert "deliverable_integrity" in fails


def test_mutation_edit_input_byte(tmp_path):
    """Spec mutation 6: input edited post-ingest -> traceability FAIL."""
    from ewcp.outcomes.three_way_match.spec import build_checks

    work = tmp_path / "in"
    shutil.copytree(FIX / "clean" / "po", work / "po")
    shutil.copytree(FIX / "clean" / "receipts", work / "receipts")
    shutil.copytree(FIX / "clean" / "invoices", work / "invoices")
    p = _pipeline(
        tmp_path, po_dir=work / "po", receipts_dir=work / "receipts",
        invoices_dir=work / "invoices",
    )
    p.ingest(); p.analyze(); p.export()
    canon, ctx = _canon_and_ctx(p, tmp_path)
    # touch one input byte after the run
    po_file = next((work / "po").iterdir())
    po_file.write_bytes(po_file.read_bytes() + b"x")
    fails = _fail_map(build_checks(canon, p.result, p.deliverables, ctx))
    assert "traceability" in fails


def test_mutation_drop_xlsx_row(tmp_path):
    """Spec mutation 7: drop a matching.xlsx row -> integrity FAIL."""
    from ewcp.outcomes.three_way_match.spec import build_checks

    p = _clean_pipeline(tmp_path)
    p.ingest(); p.analyze(); p.export()
    canon, ctx = _canon_and_ctx(p, tmp_path)
    xlsx = next(d for d in p.deliverables if d.kind == "matching_xlsx")
    wb = load_workbook(xlsx.uri)
    ws = wb["matching"]
    ws.delete_rows(2, 1)
    wb.save(xlsx.uri)
    fails = _fail_map(build_checks(canon, p.result, p.deliverables, ctx))
    assert "deliverable_integrity" in fails


def test_match_outcome_blocks_undisposed_fail(tmp_path):
    """verdict=fail must not seal unless a human disposition exists."""
    from ewcp.outcomes.three_way_match.spec import build_checks

    p = _match(tmp_path)  # full batch -> verdict "fail"
    canon, ctx = _canon_and_ctx(p, tmp_path)
    checks = _check_names(
        build_checks(canon, p.result, (), ctx)
    )
    assert checks["match_outcome"].result.value == "fail"
    ctx_disposed = CheckContext(
        task_context={**ctx.task_context, "match_disposed": True},
        input_paths=ctx.input_paths, out_dir=ctx.out_dir,
    )
    checks2 = _check_names(
        build_checks(canon, p.result, (), ctx_disposed)
    )
    assert checks2["match_outcome"].result.value == "pass"


# -- e2e governed lifecycle (TestClient) ---------------------------------------

def _zip_of(dirpath: Path) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for p in sorted(dirpath.glob("*.xml")):
            z.write(p, p.name)
    return buf.getvalue()


def _uploads(po_dir=FIX / "po", receipts_dir=FIX / "receipts",
             invoices_dir=FIX / "invoices"):
    files = [
        ("po_files", (p.name, p.read_bytes(), "application/octet-stream"))
        for p in sorted(po_dir.iterdir())
    ]
    files.append((
        "invoices_zip",
        ("invoices.zip", _zip_of(invoices_dir), "application/zip"),
    ))
    files += [
        ("receipts", (p.name, p.read_bytes(), "application/octet-stream"))
        for p in sorted(receipts_dir.iterdir())
    ]
    return files


def _post_three_way(client, files, **data):
    form = {
        "intent": "đối chiếu 3 chiều PO với phiếu nhận kho và hóa đơn",
        "tenant_id": "demo",
        "mst_doanh_nghiep": "0300000001",
    }
    form.update(data)
    return client.post("/tasks", data=form, files=files)


@pytest.fixture()
def client(tmp_path):
    app = create_app(store_dir=tmp_path / "store", work_dir=tmp_path / "work")
    return TestClient(app)


def _decide(client, wid, decision_id, answer):
    resp = client.post(
        f"/workruns/{wid}/decisions",
        json={"decided_by": "kt@x.vn", "answer": answer,
              "decision_id": decision_id},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_e2e_full_lifecycle(client):
    """intake -> run -> ask-back x3 -> approve -> seal -> outcome."""
    resp = _post_three_way(client, _uploads())
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["outcome_type"] == "three_way_match"
    assert body["status"] == "candidate_complete"
    assert body["input_flags"] == []
    wid = body["workrun_id"]

    # three pack ask-backs: exceptions, no_po, anomaly — dispatched by slug
    qs = {q["prompt"]: q for q in body["pending_questions"]}
    assert len(body["pending_questions"]) == 3
    exc_q = next(q for q in body["pending_questions"]
                 if "lệch" in q["prompt"])
    nopo_q = next(q for q in body["pending_questions"]
                  if "PO" in q["prompt"] and q["kind"] == "option_choice")
    anom_q = next(q for q in body["pending_questions"]
                  if q["kind"] == "anomaly_confirm")
    exc_ids = {o["id"] for o in exc_q["options_v2"]}
    assert exc_ids == {"accept_variance", "hold_payment",
                       "fix_inputs_rerun"}
    nopo_ids = {o["id"] for o in nopo_q["options_v2"]}
    assert nopo_ids == {"provide_po_rerun", "flag_no_po_proceed"}
    anom_ids = {o["id"] for o in anom_q["options_v2"]}
    assert anom_ids == {"confirm_accurate", "flag_manual_review"}

    for q, slug in (
        (exc_q, "accept_variance"),
        (nopo_q, "flag_no_po_proceed"),
        (anom_q, "confirm_accurate"),
    ):
        body = _decide(client, wid, q["decision_id"], slug)

    # approve seals: all spec checks + approval present in the manifest
    resp = client.post(
        f"/workruns/{wid}/decisions",
        json={"decided_by": "kt@x.vn", "answer": "approve"},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "verified"
    man = client.get(f"/workruns/{wid}/manifest").json()
    names = {c["name"] for c in man["checks"]}
    assert {
        "input_partition", "line_conservation", "verdict_recompute",
        "traceability", "match_outcome", "deliverable_integrity",
        "human_approval",
    } <= names
    assert all(c["result"] == "pass" for c in man["checks"])
    assert man["deliverables"]

    # /outcome serves the sealed three_way_result.json
    resp = client.get(f"/workruns/{wid}/outcome")
    assert resp.status_code == 200
    result = resp.json()["result"]
    # uploaded files land as NNNN-{basename} — normalize that prefix out
    # of the file-name component before comparing to the golden map
    got = {
        re.sub(r"^((?:inv|rcpt|po):)\d{4}-", r"\1", r["source"]):
        r["status"]
        for r in result["rows"]
    }
    expected = json.loads((FIX / "expected_statuses.json").read_text())
    for src, st in expected.items():
        assert got[src] == st, f"{src}: {got.get(src)} != {st}"
    assert result["verdict"] == "fail"  # sealed as dispositioned-fail


def test_e2e_counts_are_pack_owned(client):
    """Run view `counts` carries THIS pack's spec.summarize keys
    (n_pos/n_receipts verbatim, n_invoices under its legacy display
    name) — not zero-filled recon/dossier counters."""
    resp = _post_three_way(client, _uploads())
    assert resp.status_code == 200, resp.text
    wid = resp.json()["workrun_id"]

    counts = client.get(f"/workruns/{wid}").json()["counts"]
    assert counts["n_pos"] > 0
    assert counts["n_receipts"] > 0
    assert counts["invoices"] > 0
    for v in counts.values():
        assert type(v) is int
    # counters this pack does not emit stay absent — a zero would
    # read as "counted, none found" rather than "not this pack's"
    assert "book_rows" not in counts
    assert "docs" not in counts


def test_e2e_no_receipts_flags_and_seals(client):
    """Receipts slot absent -> NO_RECEIPT flag stamped + recorded."""
    files = [
        u for u in _uploads() if u[0] != "receipts"
    ]
    resp = _post_three_way(client, files)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert "NO_RECEIPT" in body["input_flags"]
    wid = body["workrun_id"]
    for q in body["pending_questions"]:
        ids = {o["id"] for o in q["options_v2"]}
        slug = next(
            (s for s in ("accept_variance", "flag_no_po_proceed",
                         "confirm_accurate", "continue_skip_errors")
             if s in ids),
            ids.pop(),
        )
        _decide(client, wid, q["decision_id"], slug)
    resp = client.post(
        f"/workruns/{wid}/decisions",
        json={"decided_by": "kt@x.vn", "answer": "approve"},
    )
    assert resp.json()["status"] == "verified"
    result = client.get(f"/workruns/{wid}/outcome").json()["result"]
    line_rows = [
        r
        for r in result["rows"]
        if r["source"].startswith("po:") and ":L" in r["source"]
    ]
    assert line_rows and all(
        "no_receipt" in r["flags"] for r in line_rows
    )


def test_e2e_fix_inputs_rerun_resets_disposition(client):
    """AC6: fix_inputs_rerun pauses -> resupply -> same run resumes; the
    first attempt's disposition does not leak into the new attempt."""
    resp = _post_three_way(client, _uploads())
    body = resp.json()
    wid = body["workrun_id"]
    exc_q = next(q for q in body["pending_questions"]
                 if "lệch" in q["prompt"])
    body = _decide(client, wid, exc_q["decision_id"], "fix_inputs_rerun")
    assert body["status"] == "awaiting_input"
    assert any(q["kind"] == "missing_input"
               for q in body["pending_questions"])

    # resupply the same batch -> attempt resumes on the same workrun
    resp = client.post(f"/tasks/{wid}/inputs", files=_uploads())
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["workrun_id"] == wid
    assert body["status"] == "candidate_complete"
    # the earlier superseded question is gone; fresh ones are pending
    assert len(body["pending_questions"]) == 3


def test_e2e_missing_po_asks_for_input(client):
    files = [u for u in _uploads() if u[0] != "po_files"]
    resp = _post_three_way(client, files)
    body = resp.json()
    assert body["status"] == "awaiting_input"
    q = body["pending_questions"][0]
    assert q["kind"] == "missing_input"


def test_e2e_verify_pass_then_tamper_fail(client):
    """AC7: /verify on manifest + matching.xlsx -> PASS; one edited cell
    of the xlsx -> FAIL."""
    # seal a clean run (no exceptions -> no ask-backs)
    resp = _post_three_way(
        client,
        _uploads(po_dir=FIX / "clean" / "po",
                 receipts_dir=FIX / "clean" / "receipts",
                 invoices_dir=FIX / "clean" / "invoices"),
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "candidate_complete"
    wid = body["workrun_id"]
    resp = client.post(
        f"/workruns/{wid}/decisions",
        json={"decided_by": "kt@x.vn", "answer": "approve"},
    )
    assert resp.json()["status"] == "verified"

    ev = client.get(f"/workruns/{wid}/evidence").json()
    dl = client.get(f"/workruns/{wid}").json()["deliverables"]

    def verify_files(tamper=False):
        files = []
        for d in dl:
            content = client.get(
                f"/workruns/{wid}/deliverables/{d['deliverable_id']}"
            ).content
            name = Path(d["uri"]).name
            if tamper and name == "matching.xlsx":
                content += b"!"
            files.append(("files", (name, content)))
        return client.post(
            "/verify",
            files=[("evidence_json", ("evidence.json", json.dumps(ev)))]
            + files,
        )

    resp = verify_files()
    assert resp.status_code == 200, resp.text
    assert resp.json()["verdict"] == "PASS"
    assert resp.json()["manifest_ok"] is True

    resp = verify_files(tamper=True)
    assert resp.status_code == 200
    assert resp.json()["verdict"] == "FAIL"
    assert any(a["ok"] is False for a in resp.json()["artifacts"])
