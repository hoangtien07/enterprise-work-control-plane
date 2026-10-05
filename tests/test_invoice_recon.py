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
    checks = build_checks({"invoices": invoices, "books": books}, result)
    part = next(c for c in checks if c.name == "input_partition")
    assert part.result.value == "pass"


def test_validator_totals_match():
    invoices, books = _inputs()
    result = reconcile(invoices, books)
    checks = build_checks({"invoices": invoices, "books": books}, result)
    tot = next(c for c in checks if c.name == "totals_match")
    assert tot.result.value == "pass"


def test_validator_traceability():
    invoices, books = _inputs()
    result = reconcile(invoices, books)
    checks = build_checks({"invoices": invoices, "books": books}, result)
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
    checks = build_checks({"invoices": invoices, "books": books}, result)
    assert any(
        c.name == "input_partition" and c.result.value == "fail" for c in checks
    )


def test_mutation_dup_row_fails():
    invoices, books, result = _fresh_result()
    result.rows.append(result.rows[0])  # duplicate a report row
    checks = build_checks({"invoices": invoices, "books": books}, result)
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
    checks = build_checks({"invoices": invoices, "books": books}, result)
    assert any(
        c.name == "totals_match" and c.result.value == "fail" for c in checks
    )


def test_mutation_strip_sources_fails():
    invoices, books, result = _fresh_result()
    r = result.rows[0]
    result.rows[0] = ReconRow(
        r.status, r.source, (), r.confidence, r.detail, (), (),
    )
    checks = build_checks({"invoices": invoices, "books": books}, result)
    assert any(c.result.value == "fail" for c in checks)


def test_mutation_dup_book_row_fails():
    invoices, books = _inputs()
    dup = list(books) + [books[0]]  # duplicate book row id reuse
    with pytest.raises(Exception):
        reconcile(invoices, dup)


def test_all_checks_pass_clean():
    invoices, books = _inputs()
    result = reconcile(invoices, books)
    checks = build_checks({"invoices": invoices, "books": books}, result)
    assert all(c.result.value == "pass" for c in checks)
    assert {c.name for c in checks} == {
        "input_partition", "totals_match", "traceability"
    }


# ---- edge-case matches (book-row consumption + tax comparison) -----

from ewcp.outcomes.invoice_recon.model import Invoice, LedgerEntry, Party


def _inv(src, mst="0300000002", serial="1k26", number="70001",
         total="1000", tax="80", date="2026-03-05", buyer_mst="",
         currency="VND", mccqt="00AAA0000000000000000000000000000000000001",
         kind="original", ref_number="", ref_serial="", ref_date=""):
    return Invoice(
        source_file=src, source_sha256="0" * 64, doc_type="VAT_INVOICE",
        serial=serial, number=number, date=date,
        seller=Party(mst=mst), buyer=Party(mst=buyer_mst),
        subtotal=Decimal(total) - Decimal(tax),
        tax=Decimal(tax), total=Decimal(total),
        currency=currency, mccqt=mccqt,
        kind=kind, ref_number=ref_number,
        ref_serial=ref_serial, ref_date=ref_date,
    )


def _book(row_id, mst="0300000002", serial="1k26", number="70001",
          total="1000", tax="80", date="2026-03-05", currency="VND"):
    return LedgerEntry(
        row_id=row_id, mst_vendor=mst, serial=serial, number=number,
        date=date, amount=Decimal(total) - Decimal(tax), tax=Decimal(tax),
        total=Decimal(total), source_file="books.csv",
        source_sha256="1" * 64, currency=currency,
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


# ---- task-context flags (mst_doanh_nghiep / kỳ) ------------------


def test_buyer_mst_mismatch_flags_matched_row():
    """Buyer MST != context mst_doanh_nghiep: a clean match must not
    stay MATCHED — folds into NEEDS_REVIEW with the reason."""
    invs = [_inv("a.xml", buyer_mst="0999999999")]
    books = [_book("r1")]
    res = reconcile(invs, books, expected_buyer_mst="0300000002")
    row = res.rows[0]
    assert row.status is ReconStatus.NEEDS_REVIEW
    assert "0999999999" in row.detail and "0300000002" in row.detail


def test_buyer_mst_missing_flagged_when_context_set():
    invs = [_inv("a.xml")]  # no buyer MST parsed
    books = [_book("r1")]
    res = reconcile(invs, books, expected_buyer_mst="0300000002")
    assert res.rows[0].status is ReconStatus.NEEDS_REVIEW
    assert "missing" in res.rows[0].detail


def test_buyer_mst_match_keeps_matched():
    invs = [_inv("a.xml", buyer_mst="0300000002")]
    books = [_book("r1")]
    res = reconcile(invs, books, expected_buyer_mst="0300000002")
    assert res.rows[0].status is ReconStatus.MATCHED


def test_ky_outside_period_flags_matched_row():
    invs = [_inv("a.xml", date="2026-03-05")]
    books = [_book("r1")]
    res = reconcile(invs, books, ky="2026-04")
    row = res.rows[0]
    assert row.status is ReconStatus.NEEDS_REVIEW
    assert "outside ky 2026-04" in row.detail


def test_ky_inside_period_keeps_matched():
    for ky in ("2026-03", "03/2026"):
        invs = [_inv("a.xml", date="2026-03-05")]
        books = [_book("r1")]
        res = reconcile(invs, books, ky=ky)
        assert res.rows[0].status is ReconStatus.MATCHED, ky


def test_flag_appends_reason_without_changing_failure_status():
    """An already-failing row keeps its status; the flag is appended
    to detail, not promoted over the real failure."""
    invs = [_inv("a.xml", buyer_mst="0999999999", total="1000")]
    books = [_book("r1", total="2000")]
    res = reconcile(
        invs, books, expected_buyer_mst="0300000002", ky="2026-04"
    )
    row = res.rows[0]
    assert row.status is ReconStatus.AMOUNT_MISMATCH
    assert "flag:" in row.detail and "outside ky" in row.detail


def test_empty_context_no_flags():
    """No context -> identical behavior to before: nothing flagged."""
    invs = [_inv("a.xml", buyer_mst="0999999999", date="1999-01-01")]
    books = [_book("r1")]
    res = reconcile(invs, books)
    assert res.rows[0].status is ReconStatus.MATCHED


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


# ---- currency-aware matching (moat-integrity: USD != VND) --------


def test_currency_mismatch_never_matched():
    """Mutation target: a USD invoice must never silently MATCH a VND
    book row — equal digits in different units is not a match."""
    invs = [_inv("usd.xml", currency="USD")]
    books = [_book("r1", currency="VND")]
    res = reconcile(invs, books)
    row = next(r for r in res.rows if r.source == "usd.xml")
    assert row.status is ReconStatus.NEEDS_REVIEW
    assert "USD" in row.detail and "VND" in row.detail
    # the book row is claimed by this key-exact invoice — not freed
    # into MISSING_INVOICE for another claimant
    assert not any(r.status is ReconStatus.MISSING_INVOICE for r in res.rows)


def test_same_currency_still_matches():
    invs = [_inv("usd.xml", currency="USD")]
    books = [_book("r1", currency="USD")]
    res = reconcile(invs, books)
    assert res.rows[0].status is ReconStatus.MATCHED


def test_tier2_cross_currency_not_candidate():
    """Tier-2 (supplier + amount + date) must not pair across currencies
    either — a USD invoice near a VND row is MISSING_BOOK, not a
    'candidate' that a human then approves into a wrong match."""
    invs = [_inv("usd.xml", currency="USD", number="99999")]
    books = [_book("r1", currency="VND", number="88888", date="2026-03-06")]
    res = reconcile(invs, books)
    row = next(r for r in res.rows if r.source == "usd.xml")
    assert row.status is ReconStatus.MISSING_BOOK


def test_currency_normalization_vnd_variants():
    """VNĐ/Đồng spellings on the books side compare equal to VND."""
    invs = [_inv("a.xml")]
    books = [_book("r1", currency="VNĐ")]
    res = reconcile(invs, books)
    assert res.rows[0].status is ReconStatus.MATCHED


def test_mutation_currency_mismatch_labeled_matched_fails():
    """A cross-currency pair relabeled MATCHED is corruption the
    totals_match validator must catch (engine-bug coverage)."""
    invs = [_inv("usd.xml", currency="USD")]
    books = [_book("r1", currency="VND")]
    result = reconcile(invs, books)
    row = result.rows[0]
    assert row.status is ReconStatus.NEEDS_REVIEW
    result.rows[0] = ReconRow(
        ReconStatus.MATCHED, row.source, row.sources, row.confidence,
        row.detail, row.invoice_refs, row.book_refs,
    )
    checks = build_checks({"invoices": invs, "books": books}, result)
    assert any(
        c.name == "totals_match" and c.result.value == "fail"
        for c in checks
    )


def test_books_currency_column_parsed():
    import io

    from ewcp.outcomes.invoice_recon.ingest.books import parse_books_csv

    csv = (
        "stt,mst_ncc,so_hd,ky_hieu,ngay_hd,tien_hang,tien_thue,"
        "tong_tien,loai_tien\n"
        "1,0300000002,70001,1K26,2026-03-05,920,80,1000,USD\n"
    )
    entries = parse_books_csv(io.StringIO(csv), source_file="b.csv")
    assert entries[0].currency == "USD"


def test_books_no_currency_column_defaults_vnd():
    """Defined behavior (spec 001): a ledger without a currency column is
    read as VND — VN books post in VND; declared USD invoices then flag
    instead of blind-matching."""
    import io

    from ewcp.outcomes.invoice_recon.ingest.books import parse_books_csv

    csv = (
        "stt,mst_ncc,so_hd,ky_hieu,ngay_hd,tien_hang,tien_thue,tong_tien\n"
        "1,0300000002,70001,1K26,2026-03-05,920,80,1000\n"
    )
    entries = parse_books_csv(io.StringIO(csv), source_file="b.csv")
    assert entries[0].currency == "VND"


# ---- UNVERIFIED_SOURCE emission (RISKY_SUPPLIER degrade, spec 001 Q7)


def test_unverified_source_emitted_for_invoice_without_mccqt():
    """An invoice with no tax-authority code has unverifiable provenance —
    a clean key match must surface UNVERIFIED_SOURCE, not MATCHED."""
    invs = [_inv("plain.xml", mccqt="")]
    books = [_book("r1")]
    res = reconcile(invs, books)
    assert res.rows[0].status is ReconStatus.UNVERIFIED_SOURCE
    assert "MCCQT" in res.rows[0].detail or "provenance" in res.rows[0].detail


def test_mccqt_invoice_stays_matched():
    invs = [_inv("tct.xml", mccqt="00AAA0000000000000000000000000000000000001")]
    books = [_book("r1")]
    res = reconcile(invs, books)
    assert res.rows[0].status is ReconStatus.MATCHED


def test_unverified_flag_appended_not_promoted():
    """A failing row keeps its real status; unverified provenance is
    appended to detail, never promoted over the actual failure."""
    invs = [_inv("plain.xml", mccqt="", total="1000")]
    books = [_book("r1", total="2000")]
    res = reconcile(invs, books)
    row = res.rows[0]
    assert row.status is ReconStatus.AMOUNT_MISMATCH
    assert "unverified" in row.detail.lower()


def test_unverified_missing_book_keeps_status():
    invs = [_inv("plain.xml", mccqt="", number="99999")]
    books = [_book("r1", number="88888", total="9999", date="2026-03-06")]
    res = reconcile(invs, books)
    row = next(r for r in res.rows if r.source == "plain.xml")
    assert row.status is ReconStatus.MISSING_BOOK
    assert "unverified" in row.detail.lower()


def test_mutation_unverified_labeled_matched_fails():
    """A no-MCCQT row relabeled MATCHED is corruption the validator
    must catch."""
    invs = [_inv("plain.xml", mccqt="")]
    books = [_book("r1")]
    result = reconcile(invs, books)
    row = result.rows[0]
    assert row.status is ReconStatus.UNVERIFIED_SOURCE
    result.rows[0] = ReconRow(
        ReconStatus.MATCHED, row.source, row.sources, row.confidence,
        row.detail, row.invoice_refs, row.book_refs,
    )
    checks = build_checks({"invoices": invs, "books": books}, result)
    assert any(
        c.name == "totals_match" and c.result.value == "fail"
        for c in checks
    )


# ---- hóa đơn điều chỉnh / thay thế — group-aware matching ------------------
# QĐ1450 TTHDLDon kinds: adjustment (3) nets against its referenced
# original; replacement (2) supersedes it. Matching each document as a
# separate single would double-count — the group is the unit.


def test_adjustment_nets_into_original_matched():
    """Gốc 1000 + điều chỉnh -200, sổ ghi 800 theo số gốc → one MATCHED
    row covering both files; the adjustment must not match or flag
    separately (that is the old double-count bug)."""
    orig = _inv("orig.xml", number="70001", total="1000", tax="80")
    adj = _inv(
        "adj.xml", number="70009", total="-200", tax="-20",
        kind="adjustment", ref_number="70001", ref_serial="1k26",
    )
    books = [_book("r1", number="70001", total="800", tax="60")]
    result = reconcile([orig, adj], books)
    assert len(result.rows) == 1
    row = result.rows[0]
    assert row.status is ReconStatus.MATCHED
    assert set(row.invoice_refs) == {"orig.xml", "adj.xml"}
    assert row.book_refs == ("r1",)
    assert "800" in row.detail or "net" in row.detail.lower()


def test_adjustment_book_gross_is_amount_mismatch():
    """Same group but the ledger still holds the pre-adjustment gross
    (1000 not 800) — AMOUNT_MISMATCH naming the expected net."""
    orig = _inv("orig.xml", number="70001", total="1000", tax="80")
    adj = _inv(
        "adj.xml", number="70009", total="-200", tax="-20",
        kind="adjustment", ref_number="70001",
    )
    books = [_book("r1", number="70001", total="1000", tax="80")]
    result = reconcile([orig, adj], books)
    row = result.rows[0]
    assert row.status is ReconStatus.AMOUNT_MISMATCH
    assert "800" in row.detail
    assert set(row.invoice_refs) == {"orig.xml", "adj.xml"}


def test_adjustments_sum_both_directions():
    """Multiple adjustments — one +200 tăng and one -50 giảm — net into
    the same original: 1000 + 200 - 50 = 1150."""
    orig = _inv("orig.xml", number="70001", total="1000", tax="80")
    adj_up = _inv(
        "adj_up.xml", number="70009", total="200", tax="20",
        kind="adjustment", ref_number="70001",
    )
    adj_dn = _inv(
        "adj_dn.xml", number="70010", total="-50", tax="-5",
        kind="adjustment", ref_number="70001",
    )
    books = [_book("r1", number="70001", total="1150", tax="95")]
    result = reconcile([orig, adj_up, adj_dn], books)
    assert len(result.rows) == 1
    row = result.rows[0]
    assert row.status is ReconStatus.MATCHED
    assert set(row.invoice_refs) == {"orig.xml", "adj_up.xml", "adj_dn.xml"}


def test_replacement_supersedes_original():
    """Gốc + hóa đơn thay thế in batch; sổ keeps the ORIGINAL number but
    the replacement's amounts — MATCHED on the replacement's totals."""
    orig = _inv("orig.xml", number="70001", total="1000", tax="80")
    repl = _inv(
        "repl.xml", number="70020", total="1100", tax="90",
        kind="replacement", ref_number="70001", ref_serial="1k26",
    )
    books = [_book("r1", number="70001", total="1100", tax="90")]
    result = reconcile([orig, repl], books)
    assert len(result.rows) == 1
    row = result.rows[0]
    assert row.status is ReconStatus.MATCHED
    assert set(row.invoice_refs) == {"orig.xml", "repl.xml"}
    assert "repl.xml" in row.detail or "thay" in row.detail.lower()


def test_replacement_alone_matches_book_via_ref():
    """Replacement in batch WITHOUT its original: the ledger row still
    sits at the original number — the ref is the bridge."""
    repl = _inv(
        "repl.xml", number="70020", total="1100", tax="90",
        kind="replacement", ref_number="70001", ref_serial="1k26",
    )
    books = [_book("r1", number="70001", total="1100", tax="90")]
    result = reconcile([repl], books)
    assert len(result.rows) == 1
    row = result.rows[0]
    assert row.status is ReconStatus.MATCHED
    assert row.book_refs == ("r1",)
    # the book row is consumed — no MISSING_INVOICE ghost
    assert not any(
        r.status is ReconStatus.MISSING_INVOICE for r in result.rows
    )


def test_adjustment_without_original_flags_review():
    """Điều chỉnh tham chiếu gốc không có trong lô — cannot verify the
    net; flag NEEDS_REVIEW (never a lone MATCHED/MISSING_BOOK)."""
    adj = _inv(
        "adj.xml", number="70009", total="-200", tax="-20",
        kind="adjustment", ref_number="70001",
    )
    books = [_book("r2", number="88888", total="500", date="2026-03-06")]
    result = reconcile([adj], books)
    row = next(r for r in result.rows if r.source == "adj.xml")
    assert row.status is ReconStatus.NEEDS_REVIEW
    assert "gốc" in row.detail or "70001" in row.detail


def test_adjustment_booked_standalone_flags_review():
    """A book row keyed to the adjustment's OWN number exists — link it
    so the reviewer sees both sides, still NEEDS_REVIEW (the original
    is unverifiable in this batch)."""
    adj = _inv(
        "adj.xml", number="70009", total="-200", tax="-20",
        kind="adjustment", ref_number="70001",
    )
    books = [_book("r1", number="70009", total="-200", tax="-20")]
    result = reconcile([adj], books)
    row = next(r for r in result.rows if r.source == "adj.xml")
    assert row.status is ReconStatus.NEEDS_REVIEW
    assert row.book_refs == ("r1",)


def test_adjusted_original_without_successor_flags():
    """An invoice marked 'bị điều chỉnh' whose correcting doc is absent
    must not match as clean revenue — the mark itself is the flag."""
    orig = _inv("orig.xml", number="70001", total="1000", tax="80",
                kind="adjusted")
    books = [_book("r1", number="70001", total="1000", tax="80")]
    result = reconcile([orig], books)
    row = result.rows[0]
    assert row.status is ReconStatus.NEEDS_REVIEW
    assert "điều chỉnh" in row.detail or "adjusted" in row.detail


def test_replacement_without_ref_flags_review():
    """Điều chỉnh/thay thế không khai TTHDLQuan — unverifiable lineage."""
    repl = _inv("repl.xml", number="70020", total="1100", tax="90",
                kind="replacement")
    books = [_book("r1", number="70020", total="1100", tax="90")]
    result = reconcile([repl], books)
    row = result.rows[0]
    assert row.status is ReconStatus.NEEDS_REVIEW


def test_group_validator_recomputes_net():
    """Validator mutation target: a group row labeled MATCHED is only
    honest when book == base + Σadjustments — relabeling a wrong-total
    group as MATCHED must fail totals_match."""
    orig = _inv("orig.xml", number="70001", total="1000", tax="80")
    adj = _inv(
        "adj.xml", number="70009", total="-200", tax="-20",
        kind="adjustment", ref_number="70001",
    )
    # sổ holds the GROSS amount — a wrong MATCHED group row
    books = [_book("r1", number="70001", total="1000", tax="80")]
    result = reconcile([orig, adj], books)
    assert result.rows[0].status is ReconStatus.AMOUNT_MISMATCH
    row = result.rows[0]
    result.rows[0] = ReconRow(
        ReconStatus.MATCHED, row.source, row.sources, row.confidence,
        row.detail, row.invoice_refs, row.book_refs,
    )
    checks = build_checks({"invoices": [orig, adj], "books": books},
                          result)
    assert any(
        c.name == "totals_match" and c.result.value == "fail"
        for c in checks
    )


def test_group_member_without_mccqt_is_unverified():
    """The group matches on amounts, but one member lacks the tax
    authority code — provenance incomplete → UNVERIFIED_SOURCE."""
    orig = _inv("orig.xml", number="70001", total="1000", tax="80")
    adj = _inv(
        "adj.xml", number="70009", total="-200", tax="-20",
        kind="adjustment", ref_number="70001", mccqt="",
    )
    books = [_book("r1", number="70001", total="800", tax="60")]
    result = reconcile([orig, adj], books)
    row = result.rows[0]
    assert row.status is ReconStatus.UNVERIFIED_SOURCE
