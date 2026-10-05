"""Books/ledger parser — MISA/Fast exports (.xlsx or CSV).

Real accounting exports are .xlsx with Vietnamese diacritics headers and
several title/preamble rows before the header row; the API stores every
books upload under the canonical name `books.csv`, so the format is
detected by content (zip magic), never by filename. Header names vary by
ERP/version → alias table per skill rule (no hard-coded single name).
"""
from __future__ import annotations

import csv
import hashlib
import io
import unicodedata
from datetime import date as _date, datetime as _datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import IO

from ..model import LedgerEntry, norm_currency
from .pdf_parser import parse_vn_number


class BooksParseError(ValueError):
    """Malformed books file — carries filename + line number."""


_FIELD_ALIASES = {
    "row_id": ["stt", "số thứ tự", "no", "seq", "row"],
    "mst_vendor": [
        "mst_ncc", "mst", "ma_so_thue", "tax_code", "mst ncc",
        "mã số thuế", "mã số thuế ncc", "mã số thuế người bán",
        "mst nhà cung cấp", "mst người bán",
    ],
    "number": [
        "so_hd", "so hoa don", "so_hoa_don", "invoice_no", "number",
        "so hd", "số hóa đơn", "số hoá đơn", "số hđ",
    ],
    "serial": [
        "ky_hieu", "serial", "ky hieu", "mau_so",
        "ký hiệu", "ký hiệu hóa đơn", "ký hiệu hoá đơn", "ký hiệu mẫu số",
    ],
    "date": [
        "ngay_hd", "ngay", "date", "ngay hoa don", "invoice_date",
        "ngày hóa đơn", "ngày hoá đơn", "ngày lập", "ngay lap",
    ],
    "amount": [
        "tien_hang", "truoc thue", "amount", "net", "tien truoc thue",
        "tổng tiền hàng", "tiền hàng", "tiền hàng hóa",
        "tổng tiền hàng hóa", "tiền trước thuế", "thành tiền",
        "giá trị hàng hóa",
    ],
    "tax": [
        "tien_thue", "vat", "tax", "thue", "tien thue",
        "tiền thuế", "tiền thuế gtgt", "thuế gtgt", "thuế",
        "tiền thuế vat",
    ],
    "total": [
        "tong_tien", "tong", "total", "gross", "tong tien", "tong_cong",
        "tổng tiền", "tổng cộng", "tổng thanh toán",
        "tổng tiền thanh toán", "tổng cộng thanh toán",
        "tổng tiền phải trả",
    ],
    "note": ["ghi_chu", "note", "ghi chu", "ghi chú"],
    # currency of the posted amounts — NOT "dvt"/"đvt"/"đơn vị tính"
    # (that's the unit of measure: cái/kg/…, not a currency)
    "currency": [
        "currency", "tien_te", "tiền tệ", "loai_tien", "loại tiền",
        "loại tiền tệ", "don_vi_tien_te", "đơn vị tiền tệ",
        "currency_code", "ccy", "đồng tiền", "dong tien",
    ],
}

# first ~10 rows are scanned for the header — ERP exports prepend title,
# company name, period line, etc.
_HEADER_SCAN_ROWS = 10
# a header row carries >=2 known column names
_HEADER_MIN_KNOWN = 2
# footer rows to skip (a total line is not a ledger entry)
_SKIP_FIRST_CELL = {"tổng cộng", "total"}

_OLE2_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"  # legacy .xls container
_ZIP_MAGIC = b"PK\x03\x04"  # .xlsx container


def _normalize(header: str) -> str:
    """NFC + lowercase + collapse whitespace — diacritics arrive both
    composed and decomposed depending on the exporting machine."""
    return " ".join(
        unicodedata.normalize("NFC", header).strip().lower().split()
    )


_KNOWN_HEADERS = {
    _normalize(a) for aliases in _FIELD_ALIASES.values() for a in aliases
}


def _field_map(headers: list[str]) -> dict[str, str]:
    norm = {_normalize(h): h for h in headers}
    out: dict[str, str] = {}
    for canon, aliases in _FIELD_ALIASES.items():
        for a in aliases:
            if a in norm:
                out[canon] = norm[a]
                break
    return out


def _cell_text(v: object) -> str:
    """openpyxl cell -> text. Dates come back as date/datetime objects,
    numbers as int/float; money columns stay Decimal-parseable."""
    if v is None:
        return ""
    if isinstance(v, _datetime):
        return v.date().isoformat()
    if isinstance(v, _date):
        return v.isoformat()
    if isinstance(v, float):
        return str(int(v)) if v.is_integer() else str(v)
    return str(v).strip()


def _read_csv_rows(raw: bytes, source_file: str) -> list[list[str]]:
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise BooksParseError(
            f"{source_file}: not utf-8 (export as .xlsx or utf-8 csv)"
        ) from exc
    return [row for row in csv.reader(io.StringIO(text))]


def _read_xlsx_rows(raw: bytes, source_file: str) -> list[list[str]]:
    from openpyxl import load_workbook

    try:
        wb = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
    except Exception as exc:
        raise BooksParseError(
            f"{source_file}: looks like .xlsx but cannot be opened"
        ) from exc
    ws = wb.active
    if ws is None:
        raise BooksParseError(f"{source_file}: .xlsx has no sheet")
    return [[_cell_text(c) for c in row] for row in ws.iter_rows(values_only=True)]


def _find_header(rows: list[list[str]]) -> int | None:
    """First row (within the scan window) holding >=2 known column names."""
    for i, row in enumerate(rows[: _HEADER_SCAN_ROWS]):
        known = sum(1 for c in row if _normalize(c) in _KNOWN_HEADERS)
        if known >= _HEADER_MIN_KNOWN:
            return i
    return None


def _parse_date(raw: str, fname: str, line: int) -> str:
    raw = raw.strip()
    for sep in ("/", "-"):
        parts = raw.split(sep)
        if len(parts) == 3:
            try:
                if len(parts[0]) == 4:
                    y, m, d = int(parts[0]), int(parts[1]), int(parts[2])
                else:
                    d, m, y = int(parts[0]), int(parts[1]), int(parts[2])
                _date(y, m, d)
                return f"{y:04d}-{m:02d}-{d:02d}"
            except ValueError:
                continue
    raise BooksParseError(f"{fname}:line {line}: unparseable date {raw!r}")


def _money(raw: str, fname: str, line: int, col: str) -> Decimal:
    try:
        return parse_vn_number(raw or "0")
    except InvalidOperation as exc:
        raise BooksParseError(
            f"{fname}:line {line}: unparseable {col} {raw!r}"
        ) from exc


def parse_books(
    fh: IO[str] | IO[bytes] | str | Path, source_file: str = "books.csv"
) -> list[LedgerEntry]:
    """Parse a books ledger (.xlsx or CSV) -> LedgerEntry.

    The upload lands as `books.csv` regardless of the real extension —
    the container is sniffed from magic bytes instead."""
    if isinstance(fh, (str, Path)):
        raw_bytes = Path(fh).read_bytes()
    else:
        content = fh.read()
        raw_bytes = (
            content.encode("utf-8") if isinstance(content, str) else content
        )
    sha = hashlib.sha256(raw_bytes or b"").hexdigest()

    if raw_bytes[:4] == _ZIP_MAGIC:
        rows = _read_xlsx_rows(raw_bytes, source_file)
    elif raw_bytes[:8] == _OLE2_MAGIC:
        raise BooksParseError(
            f"{source_file}: legacy .xls — re-export as .xlsx or csv"
        )
    else:
        rows = _read_csv_rows(raw_bytes, source_file)

    if not rows:
        raise BooksParseError(f"{source_file}: empty file / no header")
    header_idx = _find_header(rows)
    if header_idx is None:
        raise BooksParseError(
            f"{source_file}: no recognizable header row in first "
            f"{_HEADER_SCAN_ROWS} rows (need >=2 known cols)"
        )
    headers = rows[header_idx]
    fmap = _field_map(headers)
    required = {"mst_vendor", "number", "serial", "date", "total"}
    missing = required - set(fmap)
    if missing:
        raise BooksParseError(
            f"{source_file}: missing required columns {sorted(missing)} "
            f"(header: {len(headers)} cols)"
        )

    entries: list[LedgerEntry] = []
    seen_ids: set[str] = set()
    # spreadsheet line number = row index (1-based, preamble included)
    for i, row in enumerate(rows[header_idx + 1 :], start=header_idx + 2):
        raw = {h: (row[j].strip() if j < len(row) else "") for j, h in enumerate(headers) if h}

        def g(key: str) -> str:
            col = fmap.get(key)
            return (raw.get(col) or "").strip() if col else ""

        first_cell = next((c for c in row if c.strip()), "")
        if not first_cell:
            continue  # blank row — not data
        if _normalize(first_cell) in _SKIP_FIRST_CELL:
            continue  # export footer (Tổng cộng / total line)

        row_id = g("row_id") or str(i - header_idx - 1)
        if row_id in seen_ids:
            raise BooksParseError(
                f"{source_file}:line {i}: duplicate row id {row_id!r}"
            )
        seen_ids.add(row_id)
        try:
            entries.append(
                LedgerEntry(
                    row_id=row_id,
                    mst_vendor=g("mst_vendor"),
                    serial=g("serial"),
                    number=g("number"),
                    date=_parse_date(g("date"), source_file, i),
                    amount=_money(g("amount"), source_file, i, "amount"),
                    tax=_money(g("tax"), source_file, i, "tax"),
                    total=_money(g("total"), source_file, i, "total"),
                    note=g("note"),
                    source_file=source_file,
                    source_sha256=sha,
                    # absent column / empty cell => VND: VN ledgers post
                    # in VND by convention (spec 001)
                    currency=norm_currency(g("currency") or "VND"),
                )
            )
        except BooksParseError:
            raise
        except Exception as exc:
            raise BooksParseError(f"{source_file}:line {i}: {exc}") from exc
    if not entries:
        raise BooksParseError(f"{source_file}: no data rows")
    return entries


# canonical name since CSV was the only accepted format — kept as alias
parse_books_csv = parse_books
