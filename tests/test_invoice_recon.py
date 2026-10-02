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
