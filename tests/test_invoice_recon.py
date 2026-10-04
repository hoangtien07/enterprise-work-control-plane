"""Recon engine — golden fixture + status tiers + validators (AC2/4/5)."""
import json
from decimal import Decimal
from pathlib import Path

import pytest

from ewcp.outcomes.invoice_recon.ingest.books import parse_books_csv
from ewcp.outcomes.invoice_recon.ingest.xml_parser import parse_invoice_xml
from ewcp.outcomes.invoice_recon.recon.match import ReconStatus, reconcile
from ewcp.outcomes.invoice_recon.spec import build_checks

FIX = Path(__file__).parent.parent / "fixtures" / "recon"


def _inputs(invoices_dir=FIX / "invoices", books_file=FIX / "books" / "misa_export.csv"):
    invoices = [parse_invoice_xml(p) for p in sorted(invoices_dir.glob("*.xml"))]
    with open(books_file) as f:
        books = parse_books_csv(f, source_file=books_file.name)
    return invoices, books


def test_golden_statuses():
    golden = json.loads((FIX / "golden.json").read_text())
    invoices, books = _inputs()
    result = reconcile(invoices, books)
    by_source = {r.source: r for r in result.rows}
    for exp in golden["expected"]:
        row = by_source.get(exp["source"]) or next(
            (r for r in result.rows if exp["source"] in r.sources), None
        )
        assert row is not None, f"missing row for {exp['source']}"
        assert row.status.value == exp["status"], (
            f"{exp['source']}: {row.status.value} != {exp['status']}"
        )


def test_no_matched_on_conflict():
    """AC2: never MATCHED when totals disagree."""
    invoices, books = _inputs()
    result = reconcile(invoices, books)
    mm = next(r for r in result.rows if r.status is ReconStatus.AMOUNT_MISMATCH)
    assert "inv_003.xml" in mm.sources


def test_validator_input_partition():
    invoices, books = _inputs()
    result = reconcile(invoices, books)
    checks = build_checks(invoices, books, result)
    part = next(c for c in checks if c.name == "input_partition")
    assert part.result.value == "pass"


def test_validator_totals_match():
    invoices, books = _inputs()
    result = reconcile(invoices, books)
    checks = build_checks(invoices, books, result)
    tot = next(c for c in checks if c.name == "totals_match")
    assert tot.result.value == "pass"


def test_validator_traceability():
    invoices, books = _inputs()
    result = reconcile(invoices, books)
    checks = build_checks(invoices, books, result)
    tr = next(c for c in checks if c.name == "traceability")
    assert tr.result.value == "pass"


# ---- mutation tests (AC5: validators must FAIL on corrupted reports) -----
# Validators verify report-vs-input conservation, so mutations target the
# produced report — a dropped/duplicated/mislabeled row is corruption
# regardless of where it entered (engine bug, tampered artifact, bad merge).

from ewcp.outcomes.invoice_recon.recon.match import ReconRow


def _fresh_result():
    invoices, books = _inputs()
    return invoices, books, reconcile(invoices, books)


def test_mutation_drop_row_fails():
    invoices, books, result = _fresh_result()
    result.rows.pop(0)  # drop a report row -> partition breaks
    checks = build_checks(invoices, books, result)
    assert any(
        c.name == "input_partition" and c.result.value == "fail" for c in checks
    )


def test_mutation_dup_row_fails():
    invoices, books, result = _fresh_result()
    result.rows.append(result.rows[0])  # duplicate a report row
    checks = build_checks(invoices, books, result)
    assert any(
        c.name == "input_partition" and c.result.value == "fail" for c in checks
    )


def test_mutation_mislabel_status_fails():
    invoices, books, result = _fresh_result()
    mm = next(r for r in result.rows if r.status is ReconStatus.AMOUNT_MISMATCH)
    idx = result.rows.index(mm)
    result.rows[idx] = ReconRow(
        ReconStatus.MATCHED, mm.source, mm.sources, mm.confidence,
        mm.detail, mm.invoice_refs, mm.book_refs,
    )
    checks = build_checks(invoices, books, result)
    assert any(
        c.name == "totals_match" and c.result.value == "fail" for c in checks
    )


def test_mutation_strip_sources_fails():
    invoices, books, result = _fresh_result()
    r = result.rows[0]
    result.rows[0] = ReconRow(
        r.status, r.source, (), r.confidence, r.detail, (), (),
    )
    checks = build_checks(invoices, books, result)
    assert any(c.result.value == "fail" for c in checks)


def test_mutation_dup_book_row_fails():
    invoices, books = _inputs()
    dup = list(books) + [books[0]]  # duplicate book row id reuse
    with pytest.raises(Exception):
        reconcile(invoices, dup)


def test_all_checks_pass_clean():
    invoices, books = _inputs()
    result = reconcile(invoices, books)
    checks = build_checks(invoices, books, result)
    assert all(c.result.value == "pass" for c in checks)
    assert {c.name for c in checks} == {
        "input_partition", "totals_match", "traceability"
    }


# ---- edge-case matches (book-row consumption + tax comparison) -----

from ewcp.outcomes.invoice_recon.model import Invoice, LedgerEntry, Party


def _inv(src, mst="0300000002", serial="1k26", number="70001",
         total="1000", tax="80", date="2026-03-05"):
    return Invoice(
        source_file=src, source_sha256="0" * 64, doc_type="VAT_INVOICE",
        serial=serial, number=number, date=date,
        seller=Party(mst=mst), subtotal=Decimal(total) - Decimal(tax),
        tax=Decimal(tax), total=Decimal(total),
    )


def _book(row_id, mst="0300000002", serial="1k26", number="70001",
          total="1000", tax="80", date="2026-03-05"):
    return LedgerEntry(
        row_id=row_id, mst_vendor=mst, serial=serial, number=number,
        date=date, amount=Decimal(total) - Decimal(tax), tax=Decimal(tax),
        total=Decimal(total), source_file="books.csv",
        source_sha256="1" * 64,
    )


def test_second_invoice_same_key_is_duplicate_not_matched():
    """Two invoices sharing the match key + one book row: the book row is
    consumed by the first — the second must NOT also MATCHED it."""
    invs = [_inv("a.xml"), _inv("b.xml")]
    books = [_book("r1")]
    result = reconcile(invs, books)
    rows = {r.source: r for r in result.rows}
    assert rows["a.xml"].status is ReconStatus.MATCHED
    assert rows["b.xml"].status is ReconStatus.DUPLICATE
    matched_books = [
        br for r in result.rows if r.status is ReconStatus.MATCHED
        for br in r.book_refs
    ]
    assert matched_books == ["r1"]


def test_tax_differs_is_amount_mismatch():
    """Equal totals but different tax: the invoice is NOT clean-matched."""
    invs = [_inv("c.xml", total="1000", tax="80")]
    books = [_book("r1", total="1000", tax="90")]
    result = reconcile(invs, books)
    row = result.rows[0]
    assert row.status is ReconStatus.AMOUNT_MISMATCH
    assert "tax" in row.detail


def test_xlsx_cells_never_formulas(tmp_path):
    """SEC: source fields must reach the sheet as text — a leading
    =,+,-,@ makes Excel evaluate; cells must be prefix-quoted."""
    from openpyxl import load_workbook

    from ewcp.outcomes.invoice_recon.export.xlsx import _cell, export_xlsx
    from ewcp.outcomes.invoice_recon.recon.match import (
        ReconResult, ReconRow, ReconStatus,
    )

    assert _cell("=cmd") == "'=cmd"
    assert _cell("+1") == "'+1"
    assert _cell("plain") == "plain"
    assert _cell(12) == 12

    inv = _inv("a.xml", serial="=1+1")
    book = _book("r1")
    result = ReconResult(rows=[
        ReconRow(
            status=ReconStatus.MATCHED, source="a.xml",
            sources=("a.xml", "book_row_r1"),
            invoice_refs=("a.xml",), book_refs=("r1",),
        ),
    ])
    out = tmp_path / "r.xlsx"
    export_xlsx(result, [inv], [book], out)
    ws = load_workbook(out).active
    serial_cell = ws.cell(row=2, column=6).value
    assert serial_cell == "'=1+1" and not serial_cell.startswith("=")
