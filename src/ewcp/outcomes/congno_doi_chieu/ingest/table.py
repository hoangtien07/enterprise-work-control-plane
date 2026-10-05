"""Shared xlsx/csv table loading for congno_doi_chieu ingest (statement rows).

Same approach as invoice_recon.ingest.books: magic-byte sniff (a .csv name
can carry xlsx bytes), header scan inside the first rows, alias tables
mapping varying ERP column names to canonical fields. Kept pack-local:
the pack must stay self-contained (pack contract — kernel/peers never
import into it).
"""
from __future__ import annotations

import csv
import hashlib
import io
import unicodedata
from datetime import date as _date, datetime as _datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from ewcp.outcomes.invoice_recon.ingest.pdf_parser import parse_vn_number


class TableParseError(ValueError):
    """Malformed table file — carries filename + line number."""


_ZIP_MAGIC = b"PK\x03\x04"   # .xlsx container
_OLE2_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb0\x1a\xe1"  # legacy .xls container

_HEADER_SCAN_ROWS = 10
_HEADER_MIN_KNOWN = 2
# footer rows that are totals, not data
_SKIP_FIRST_CELL = {"tổng cộng", "total", "tổng"}


def normalize(header: str) -> str:
    """NFC + lowercase + collapse whitespace."""
    return " ".join(
        unicodedata.normalize("NFC", header).strip().lower().split()
    )


def cell_text(v: object) -> str:
    """openpyxl cell -> text; dates to ISO, integral floats to int-str."""
    if v is None:
        return ""
    if isinstance(v, _datetime):
        return v.date().isoformat()
    if isinstance(v, _date):
        return v.isoformat()
    if isinstance(v, float):
        return str(int(v)) if v.is_integer() else str(v)
    return str(v).strip()


def load_table(path: Path) -> tuple[list[list[str]], str]:
    """Read an xlsx/csv upload -> (rows as text, sha256 of raw bytes).

    The container is sniffed from magic bytes, never the filename."""
    raw = path.read_bytes()
    sha = hashlib.sha256(raw).hexdigest()
    if raw[:4] == _ZIP_MAGIC:
        return _xlsx_rows(raw, path.name), sha
    if raw[:8] == _OLE2_MAGIC:
        raise TableParseError(
            f"{path.name}: legacy .xls — re-export as .xlsx or csv"
        )
    return _csv_rows(raw, path.name), sha


def _csv_rows(raw: bytes, fname: str) -> list[list[str]]:
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise TableParseError(
            f"{fname}: not utf-8 (export as .xlsx or utf-8 csv)"
        ) from exc
    return [row for row in csv.reader(io.StringIO(text))]


def _xlsx_rows(raw: bytes, fname: str) -> list[list[str]]:
    from openpyxl import load_workbook

    try:
        wb = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
    except Exception as exc:
        raise TableParseError(
            f"{fname}: looks like .xlsx but cannot be opened"
        ) from exc
    ws = wb.active
    if ws is None:
        raise TableParseError(f"{fname}: .xlsx has no sheet")
    return [
        [cell_text(c) for c in row]
        for row in ws.iter_rows(values_only=True)
    ]


def find_header(rows: list[list[str]], known: frozenset[str]) -> int | None:
    """First row within the scan window holding >=min_known aliases."""
    for i, row in enumerate(rows[:_HEADER_SCAN_ROWS]):
        hits = sum(1 for c in row if normalize(c) in known)
        if hits >= _HEADER_MIN_KNOWN:
            return i
    return None


def field_map(
    headers: list[str], aliases: dict[str, list[str]]
) -> dict[str, str]:
    """canonical field -> actual header label in this file."""
    norm = {normalize(h): h for h in headers}
    out: dict[str, str] = {}
    for canon, names in aliases.items():
        for a in names:
            if a in norm:
                out[canon] = norm[a]
                break
    return out


def known_headers(aliases: dict[str, list[str]]) -> frozenset[str]:
    return frozenset(
        normalize(a) for names in aliases.values() for a in names
    )


def data_rows(rows, header_idx):
    """(spreadsheet_line_no, raw dict-by-header, first_cell) after the
    header — blank rows and total footers skipped."""
    headers = rows[header_idx]
    for i, row in enumerate(rows[header_idx + 1:], start=header_idx + 2):
        first_cell = next((c for c in row if c.strip()), "")
        if not first_cell:
            continue
        if normalize(first_cell) in _SKIP_FIRST_CELL:
            continue
        yield i, {
            h: (row[j].strip() if j < len(row) else "")
            for j, h in enumerate(headers)
            if h
        }, first_cell


def parse_date(raw: str, fname: str, line: int) -> str:
    """DD/MM/YYYY | YYYY-MM-DD -> ISO. Empty stays empty (optional cols)."""
    raw = raw.strip()
    if not raw:
        return ""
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
    raise TableParseError(f"{fname}:line {line}: unparseable date {raw!r}")


def money(raw: str, fname: str, line: int, col: str) -> Decimal:
    try:
        return parse_vn_number(raw or "0")
    except InvalidOperation as exc:
        raise TableParseError(
            f"{fname}:line {line}: unparseable {col} {raw!r}"
        ) from exc


def maybe_money(raw: str, fname: str, line: int, col: str) -> Decimal | None:
    raw = raw.strip()
    return money(raw, fname, line, col) if raw else None
