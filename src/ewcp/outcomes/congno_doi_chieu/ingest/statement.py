"""Statement ingest — bảng đối chiếu công nợ (một phía).

xlsx/csv export (MISA/Fast/template): one row per phát sinh — số chứng
từ, ngày, diễn giải, phát sinh nợ/có (+ optional kỳ ghi nhận, tiền tệ).
Both sides use the same template; direction is a MATCH parameter, not
an ingest concern. Per-file errors raise StatementParseError — the
pipeline quarantines the file, never swallows OSError.
"""
from __future__ import annotations

import re
from pathlib import Path

from ewcp.outcomes.invoice_recon.ingest.pdf_parser import parse_vn_number  # noqa: F401  (re-export for table)
from ewcp.outcomes.invoice_recon.model import norm_currency

from ..model import StatementRow
from .table import (
    _HEADER_SCAN_ROWS,
    TableParseError,
    data_rows,
    field_map,
    find_header,
    known_headers,
    load_table,
    money,
    parse_date,
)


class StatementParseError(ValueError):
    """Malformed statement file — carries filename (+ line)."""


_STATEMENT_ALIASES = {
    "doc_no": [
        "so_ct", "số ct", "số chứng từ", "so_chung_tu", "so chung tu",
        "chứng từ", "chung_tu", "so_hd", "số hóa đơn", "số hoá đơn",
        "số hđ", "so hoa don", "số phiếu", "so_phieu", "so phieu",
        "doc_no", "document_no", "invoice_no", "ct", "chứng từ số",
        "số chứng từ gốc",
    ],
    "doc_date": [
        "ngay_ct", "ngày ct", "ngày chứng từ", "ngay_chung_tu",
        "ngay chung tu", "ngay_hd", "ngày hóa đơn", "ngày hoá đơn",
        "ngay", "ngày", "date", "doc_date", "ngày lập", "ngay lap",
        "ngày phiếu",
    ],
    "period": [
        "ky", "kỳ", "ky_ghi_nhan", "kỳ ghi nhận", "ky ghi nhan",
        "thang", "tháng", "ky_hach_toan", "kỳ hạch toán",
        "ky hach toan", "ngay_ghi_so", "ngày ghi sổ", "ngay_hach_toan",
        "ngày hạch toán", "period", "ghi_nhan_ky", "tháng ghi nhận",
    ],
    "description": [
        "dien_giai", "diễn giải", "dien giai", "noi_dung", "nội dung",
        "noi dung", "ghi_chu", "ghi chú", "ghi chu", "description",
        "ly_do", "lý do", "nội dung chứng từ", "memo",
    ],
    "debit": [
        "no", "nợ", "phat_sinh_no", "phát sinh nợ", "phat sinh no",
        "ps_no", "ps nợ", "ghi_no", "ghi nợ", "debit", "nợ phát sinh",
        "so_tien_no", "số tiền nợ", "tien_no", "phát sinh bên nợ",
        "ps_no_", "no_ps", "nợ trong kỳ", "phát sinh nợ trong kỳ",
    ],
    "credit": [
        "co", "có", "phat_sinh_co", "phát sinh có", "phat sinh co",
        "ps_co", "ps có", "ghi_co", "ghi có", "credit", "có phát sinh",
        "so_tien_co", "số tiền có", "tien_co", "phát sinh bên có",
        "co_ps", "có trong kỳ", "phát sinh có trong kỳ",
    ],
    "currency": [
        "tien_te", "tiền tệ", "currency", "loai_tien", "loại tiền",
        "loại tiền tệ", "ccy", "don_vi_tien_te", "đơn vị tiền tệ",
        "đồng tiền", "dong tien", "currency_code",
    ],
}
_STATEMENT_KNOWN = known_headers(_STATEMENT_ALIASES)
_STATEMENT_REQUIRED = {"doc_no"}

_PERIOD_YM_RES = (
    re.compile(r"^(\d{4})[-/](\d{1,2})$"),   # 2025-09 / 2025/9
    re.compile(r"^(\d{1,2})[-/](\d{4})$"),   # 09-2025 / 9/2025
    re.compile(
        r"^(?:tháng|thang|kỳ|ky)\s*(\d{1,2})\s*(?:năm|nam)\s*(\d{4})$",
        re.IGNORECASE,
    ),
)


def parse_period(raw: str, fname: str, line: int) -> str:
    """Kỳ ghi nhận -> 'YYYY-MM'. Accepts YYYY-MM, MM/YYYY, 'tháng N năm
    YYYY', or a full date (period = its month). Empty stays empty —
    the column is optional."""
    raw = raw.strip()
    if not raw:
        return ""
    m = _PERIOD_YM_RES[0].match(raw)
    if m:
        return f"{m.group(1)}-{int(m.group(2)):02d}"
    m = _PERIOD_YM_RES[1].match(raw)
    if m:
        return f"{m.group(2)}-{int(m.group(1)):02d}"
    m = _PERIOD_YM_RES[2].match(raw)
    if m:
        return f"{m.group(2)}-{int(m.group(1)):02d}"
    try:
        d = parse_date(raw, fname, line)
        if d:
            return d[:7]
    except TableParseError:
        pass
    raise TableParseError(
        f"{fname}:line {line}: unparseable period {raw!r}"
    )


def parse_statement_file(path: Path | str) -> list[StatementRow]:
    """xlsx/csv công nợ statement -> StatementRow list (file order)."""
    path = Path(path)
    try:
        rows, sha = load_table(path)
    except TableParseError as exc:
        raise StatementParseError(str(exc)) from exc
    except OSError:
        raise
    if not rows:
        raise StatementParseError(f"{path.name}: empty file / no header")
    header_idx = find_header(rows, _STATEMENT_KNOWN)
    if header_idx is None:
        raise StatementParseError(
            f"{path.name}: no recognizable header row in first "
            f"{_HEADER_SCAN_ROWS} rows (need >=2 known cols)"
        )
    headers = rows[header_idx]
    fmap = field_map(headers, _STATEMENT_ALIASES)
    missing = _STATEMENT_REQUIRED - set(fmap)
    if not (fmap.get("debit") or fmap.get("credit")):
        missing.add("debit|credit")
    if missing:
        raise StatementParseError(
            f"{path.name}: missing required columns {sorted(missing)}"
        )

    out: list[StatementRow] = []
    for line_no, raw, _first in data_rows(rows, header_idx):
        def g(key: str) -> str:
            col = fmap.get(key)
            return (raw.get(col) or "").strip() if col else ""

        try:
            doc_date = parse_date(g("doc_date"), path.name, line_no)
            period = (
                parse_period(g("period"), path.name, line_no)
                if fmap.get("period")
                else ""
            )
            if not period:
                period = doc_date[:7]
            debit = money(g("debit"), path.name, line_no, "debit")
            credit = money(g("credit"), path.name, line_no, "credit")
            # a column that exists but holds blanks reads as 0 — only a
            # missing COLUMN means "this side has no such direction"
            row = StatementRow(
                source_file=path.name,
                source_sha256=sha,
                row_no=line_no,
                doc_no=g("doc_no"),
                doc_date=doc_date,
                period=period,
                description=g("description"),
                debit=debit,
                credit=credit,
                currency=norm_currency(g("currency") or "VND"),
            )
        except TableParseError as exc:
            raise StatementParseError(str(exc)) from exc
        out.append(row)
    if not out:
        raise StatementParseError(f"{path.name}: no data rows")
    return out
