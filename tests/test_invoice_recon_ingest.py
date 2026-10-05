"""Ingest tests — XML NĐ123, PDF text-layer, books CSV.

Parser contract (skill add-ingest-parser): canonical output only, errors
carry filename+location, no silent row drops.
"""
import csv
import hashlib
from decimal import Decimal
from pathlib import Path

import pytest

from ewcp.outcomes.invoice_recon.ingest.books import parse_books_csv
from ewcp.outcomes.invoice_recon.ingest.classify import DocType, classify
from ewcp.outcomes.invoice_recon.ingest.pdf_parser import parse_pdf_text
from ewcp.outcomes.invoice_recon.ingest.xml_parser import parse_invoice_xml

FIX = Path(__file__).parent.parent / "fixtures" / "recon"
REAL = FIX / "real_anonymized"


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


# ---- XML -----------------------------------------------------------------

def test_xml_parse_fields():
    inv = parse_invoice_xml(FIX / "invoices" / "inv_001.xml")
    assert inv.seller.mst == "0100000001"
    assert inv.buyer.mst == "0300000001"
    assert inv.serial == "1C25TAA" and inv.number == "0000101"
    assert inv.date == "2025-09-05"
    assert inv.subtotal == Decimal("1000000")
    assert inv.tax == Decimal("100000") and inv.total == Decimal("1100000")
    assert len(inv.lines) == 1 and inv.lines[0].amount == Decimal("1000000")
    assert inv.source_sha256 == _sha(FIX / "invoices" / "inv_001.xml")


def test_xml_malformed_reports_filename(tmp_path):
    bad = tmp_path / "broken.xml"
    bad.write_text("<HDon><DLHDon><TTChung>")  # unclosed
    with pytest.raises(Exception) as exc:
        parse_invoice_xml(bad)
    assert "broken.xml" in str(exc.value)


def test_xml_missing_required_field(tmp_path):
    f = tmp_path / "nomst.xml"
    f.write_text(
        "<HDon><DLHDon><TTChung><SHDon>1</SHDon>"
        "<NgayLap>2025-09-01</NgayLap></TTChung>"
        "<NBan><Ten>X</Ten></NBan><NMua/><LHHDon/>"
        "<TToan><TgTCThue>1</TgTCThue><TgTThue>0</TgTThue>"
        "<TgTTTBSo>1</TgTTTBSo></TToan></DLHDon></HDon>"
    )
    with pytest.raises(Exception) as exc:
        parse_invoice_xml(f)
    assert "nomst.xml" in str(exc.value)


# ---- XML real TCT schema (QĐ1450 sửa đổi QĐ1510) ----------------------------

TCT = FIX / "tct_schema"


def test_xml_tct_schema_with_envelope():
    """Real tax-authority XML inside TDiep/DLieu/HDon envelope parses."""
    inv = parse_invoice_xml(TCT / "inv_tct_001.xml")
    assert inv.seller.mst == "0100000002"
    assert inv.buyer.mst == "0300000001"
    # printed ký hiệu = KHMSHDon + KHHDon joined
    assert inv.serial == "1C25TAA" and inv.number == "0000201"
    assert inv.date == "2025-09-10"
    assert inv.subtotal == Decimal("2000000")
    assert inv.tax == Decimal("200000") and inv.total == Decimal("2200000")
    assert inv.currency == "VND"
    assert inv.mccqt == "00AAA0000000000000000000000000000000000001"
    assert len(inv.lines) == 1
    line = inv.lines[0]
    assert line.description == "Hang hoa mau B"
    assert line.quantity == Decimal("4")
    assert line.amount == Decimal("2000000")
    assert line.tax_rate == "10%" and line.tax_amount == Decimal("200000")
    assert inv.source_sha256 == _sha(TCT / "inv_tct_001.xml")


def test_xml_tct_schema_without_envelope():
    """Bare <HDon> root (provider download, no TDiep) also parses."""
    inv = parse_invoice_xml(TCT / "inv_tct_002_noenvelope.xml")
    assert inv.seller.mst == "0100000003"
    assert inv.buyer.mst == "0300000001"
    assert inv.serial == "1C25TAA" and inv.number == "0000305"
    assert inv.date == "2025-09-18"
    assert inv.total == Decimal("825000")
    assert inv.mccqt == ""  # no MCCQT tag present


def test_xml_tct_batch_file_rejected(tmp_path):
    """A TDiep carrying several HDon is quarantined honestly, not parsed
    as its first invoice."""
    f = tmp_path / "batch.xml"
    f.write_text(
        "<TDiep><DLieu>"
        "<HDon><DLHDon><NDHDon><NBan><MST>1</MST></NBan></NDHDon></DLHDon></HDon>"
        "<HDon><DLHDon><NDHDon><NBan><MST>2</MST></NBan></NDHDon></DLHDon></HDon>"
        "</DLieu></TDiep>"
    )
    with pytest.raises(Exception) as exc:
        parse_invoice_xml(f)
    assert "batch.xml" in str(exc.value)


def test_xml_tct_missing_seller_mst(tmp_path):
    """Missing required NBan/MST still fails with the filename."""
    f = tmp_path / "tct_nomst.xml"
    f.write_text(
        "<HDon><DLHDon><TTChung><SHDon>1</SHDon><NLap>2025-09-01</NLap>"
        "</TTChung><NDHDon><NBan><Ten>X</Ten></NBan>"
        "<TToan><TgTCThue>1</TgTCThue><TgTThue>0</TgTThue>"
        "<TgTTTBSo>1</TgTTTBSo></TToan></NDHDon></DLHDon></HDon>"
    )
    with pytest.raises(Exception) as exc:
        parse_invoice_xml(f)
    assert "tct_nomst.xml" in str(exc.value)


# ---- hóa đơn điều chỉnh / thay thế (TTChung/TTHDLDon + TTHDLQuan) ----------


def test_xml_tct_no_kind_defaults_original():
    """No TTHDLDon element = a normal (original-issue) invoice."""
    inv = parse_invoice_xml(TCT / "inv_tct_001.xml")
    assert inv.kind == "original"
    assert inv.ref_number == "" and inv.ref_serial == ""
    assert inv.ref_date == ""


def test_xml_tct_adjustment_kind_and_ref():
    """TTHDLDon=3 → điều chỉnh; TTHDLQuan carries the related original
    (serial 1C25TAA, number 0000201, date 2025-09-10)."""
    inv = parse_invoice_xml(TCT / "inv_tct_003_adjustment.xml")
    assert inv.kind == "adjustment"
    assert inv.number == "0000305" and inv.serial == "1C25TAA"
    assert inv.ref_number == "0000201"
    assert inv.ref_serial == "1C25TAA"
    assert inv.ref_date == "2025-09-10"
    assert inv.total == Decimal("440000")
    assert inv.seller.mst == "0100000002"


def test_xml_tct_replacement_kind_and_ref():
    """TTHDLDon=2 → thay thế; new SHDon, ref back to the superseded."""
    inv = parse_invoice_xml(TCT / "inv_tct_004_replacement.xml")
    assert inv.kind == "replacement"
    assert inv.number == "0000307"
    assert inv.ref_number == "0000201"
    assert inv.ref_serial == "1C25TAA"
    assert inv.ref_date == "2025-09-10"


def test_xml_tct_superseded_kind(tmp_path):
    """TTHDLDon=4/5 mark the document itself as replaced/adjusted."""
    for code, kind in (("4", "replaced"), ("5", "adjusted")):
        f = tmp_path / f"tct_{code}.xml"
        f.write_text(
            "<HDon><DLHDon>"
            f"<TTChung><SHDon>9</SHDon><NLap>2025-09-01</NLap>"
            f"<TTHDLDon>{code}</TTHDLDon></TTChung>"
            "<NDHDon><NBan><MST>1</MST></NBan>"
            "<TToan><TgTCThue>1</TgTCThue><TgTThue>0</TgTThue>"
            "<TgTTTBSo>1</TgTTTBSo></TToan></NDHDon>"
            "</DLHDon></HDon>"
        )
        assert parse_invoice_xml(f).kind == kind


# ---- doc-type classifier ---------------------------------------------------

@pytest.mark.parametrize(
    "fname,expected",
    [
        ("00007870.txt", DocType.VAT_INVOICE),
        ("63947.txt", DocType.VAT_INVOICE),
        ("DEBIT.txt", DocType.DEBIT_NOTE),
        ("ANA26040150.txt", DocType.ARRIVAL_NOTICE),
        ("CI_空运.txt", DocType.COMMERCIAL_INVOICE),
        ("PKL_空运.txt", DocType.PACKING_LIST),
        ("HVWH26041037_HAWB_MANIFEST.txt", DocType.MANIFEST),
        ("ToKhaiHQ7N_QDTQ_108190571640.txt", DocType.CUSTOMS_DECL),
    ],
)
def test_classify_real_docs(fname, expected):
    text = (REAL / fname).read_text()
    assert classify(text) is expected


# ---- PDF text-layer parser -------------------------------------------------

def test_pdf_vat_invoice_63947():
    text = (REAL / "63947.txt").read_text()
    doc = parse_pdf_text(text, source_file="63947.pdf", sha256="x" * 64)
    assert doc.doc_type is DocType.VAT_INVOICE
    inv = doc.invoice
    # anonymized fixture values (script xáo số hiệu + số tiền)
    assert inv.serial == "1K26TAC" and inv.number == "70001"
    assert inv.date == "2026-04-28"
    assert inv.seller.mst.isdigit() and len(inv.seller.mst) >= 10
    assert inv.buyer.mst == "0912345601"
    assert inv.subtotal == Decimal("577998.00")
    assert inv.tax == Decimal("46240.00") and inv.total == Decimal("624238.00")
    assert inv.currency == "VND"


def test_pdf_vat_invoice_00007870():
    text = (REAL / "00007870.txt").read_text()
    doc = parse_pdf_text(text, source_file="00007870.pdf", sha256="x" * 64)
    assert doc.doc_type is DocType.VAT_INVOICE
    inv = doc.invoice
    assert inv.seller.mst == "0912345602"
    assert inv.buyer.mst == "0912345601"  # labeled MST, not the phone number
    assert inv.date == "2026-03-05"  # anonymized
    assert inv.total > 0


def test_pdf_debit_note_fields():
    text = (REAL / "DEBIT.txt").read_text()
    doc = parse_pdf_text(text, source_file="DEBIT.pdf", sha256="x" * 64)
    assert doc.doc_type is DocType.DEBIT_NOTE
    inv = doc.invoice
    assert inv.number  # debit note number extracted
    assert inv.total > 0


def test_pdf_supporting_doc_not_recon():
    text = (REAL / "PKL_空运.txt").read_text()
    doc = parse_pdf_text(text, source_file="PKL.pdf", sha256="x" * 64)
    assert doc.doc_type is DocType.PACKING_LIST
    assert doc.invoice is None


def test_pdf_no_text_layer_flags():
    doc = parse_pdf_text("", source_file="scan.pdf", sha256="x" * 64)
    assert doc.doc_type is DocType.UNKNOWN and doc.invoice is None
    assert doc.errors


# ---- books CSV -------------------------------------------------------------

def test_books_parse():
    with open(FIX / "books" / "misa_export.csv") as f:
        entries = parse_books_csv(f, source_file="misa_export.csv")
    assert len(entries) == 6
    e = entries[0]
    assert e.mst_vendor == "0100000001" and e.number == "0000101"
    assert e.total == Decimal("1100000") and e.date == "2025-09-05"


def test_books_header_aliases(tmp_path):
    f = tmp_path / "alt.csv"
    f.write_text(
        "stt,mst,so hoa don,serial,ngay,truoc thue,vat,tong,note\n"
        "1,0100000001,0000101,1C25TAA,2025-09-05,1000000,100000,1100000,x\n"
    )
    with open(f) as fh:
        entries = parse_books_csv(fh, source_file="alt.csv")
    assert len(entries) == 1 and entries[0].number == "0000101"


def test_books_bad_row_reported(tmp_path):
    f = tmp_path / "bad.csv"
    f.write_text(
        "stt,mst_ncc,so_hd,ky_hieu,ngay_hd,tien_hang,tien_thue,tong_tien,ghi_chu\n"
        "1,0100000001,0000101,1C25TAA,not-a-date,abc,def,ghi,row bad\n"
    )
    with open(f) as fh:
        with pytest.raises(Exception) as exc:
            parse_books_csv(fh, source_file="bad.csv")
    assert "bad.csv" in str(exc.value)


# ---- books .xlsx + preamble -------------------------------------------------

def _write_xlsx(path, rows):
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    for r in rows:
        ws.append(r)
    wb.save(path)


def test_books_xlsx_diacritics_headers_and_preamble(tmp_path):
    """Real MISA/Fast shape: title rows, diacritics headers, date cells
    as datetime, a Tổng cộng footer — must parse like the CSV path."""
    import datetime as dt

    f = tmp_path / "ke_toan_thang_9.xlsx"
    _write_xlsx(
        f,
        [
            ["CÔNG TY TNHH KIỂM THỬ"],  # preamble
            ["BẢNG KÊ HÓA ĐƠN MUA VÀO"],
            ["Kỳ: 09/2025"],
            [],
            [
                "STT",
                "Mã số thuế",
                "Số hóa đơn",
                "Ký hiệu",
                "Ngày hóa đơn",
                "Tổng tiền hàng",
                "Tiền thuế GTGT",
                "Tổng cộng",
                "Ghi chú",
            ],
            ["1", "0100000001", "0000101", "1C25TAA",
             dt.datetime(2025, 9, 5), 1000000, 100000, 1100000, "x"],
            ["2", "0100000003", "0000103", "1C25TAA",
             dt.date(2025, 9, 12), 2050000, 205000, 2255000, "y"],
            ["Tổng cộng", "", "", "", "", 3050000, 305000, 3355000, ""],
        ],
    )
    entries = parse_books_csv(f, source_file="books.csv")
    assert len(entries) == 2  # preamble + footer skipped
    e = entries[0]
    assert e.mst_vendor == "0100000001" and e.number == "0000101"
    assert e.serial == "1C25TAA" and e.date == "2025-09-05"
    assert e.total == Decimal("1100000") and e.tax == Decimal("100000")


def test_books_csv_preamble_rows_skipped(tmp_path):
    """Preamble lines before the header (title, company) — detected by
    scanning for a row with >=2 known column names."""
    f = tmp_path / "pre.csv"
    f.write_text(
        "Công ty TNHH X\n"
        "Bảng kê hóa đơn mua vào kỳ 09/2025\n"
        "stt,mst_ncc,so_hd,ky_hieu,ngay_hd,tien_hang,tien_thue,tong_tien\n"
        "1,0100000001,0000101,1C25TAA,05/09/2025,1.000.000,100.000,1.100.000\n"
    )
    with open(f) as fh:
        entries = parse_books_csv(fh, source_file="pre.csv")
    assert len(entries) == 1 and entries[0].date == "2025-09-05"
    assert entries[0].total == Decimal("1100000")


def test_books_xlsx_missing_columns_fail_loud(tmp_path):
    f = tmp_path / "thin.xlsx"
    _write_xlsx(f, [["Số hóa đơn", "Ngày hóa đơn"], ["1", "05/09/2025"]])
    with pytest.raises(Exception) as exc:
        parse_books_csv(f, source_file="books.csv")
    assert "books.csv" in str(exc.value) and "missing required columns" in str(
        exc.value
    )


def test_books_garbage_no_header(tmp_path):
    f = tmp_path / "garbage.csv"
    f.write_text("totally,unrelated,stuff\n1,2,3\n4,5,6\n")
    with open(f) as fh:
        with pytest.raises(Exception) as exc:
            parse_books_csv(fh, source_file="garbage.csv")
    assert "garbage.csv" in str(exc.value)
