"""Books/ledger CSV parser — MISA export + standard template.

Header names vary by MISA version → alias table per skill rule
(no hard-coded Vietnamese column names).
"""
from __future__ import annotations

import csv
import hashlib
import io
from datetime import date as _date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import IO

from ..model import LedgerEntry
from .pdf_parser import parse_vn_number


class BooksParseError(ValueError):
    """Malformed books file — carries filename + line number."""


_FIELD_ALIASES = {
    "row_id": ["stt", "stt ", "no", "seq", "row"],
    "mst_vendor": ["mst_ncc", "mst", "ma_so_thue", "tax_code", "mst ncc"],
    "number": ["so_hd", "so hoa don", "so_hoa_don", "invoice_no", "number", "so hd"],
    "serial": ["ky_hieu", "serial", "ky hieu", "mau_so"],
    "date": ["ngay_hd", "ngay", "date", "ngay hoa don", "invoice_date"],
    "amount": ["tien_hang", "truoc thue", "amount", "net", "tien truoc thue"],
    "tax": ["tien_thue", "vat", "tax", "thue", "tien thue"],
    "total": ["tong_tien", "tong", "total", "gross", "tong tien", "tong_cong"],
    "note": ["ghi_chu", "note", "ghi chu"],
}


def _normalize(header: str) -> str:
    return header.strip().lower()


def _field_map(headers: list[str]) -> dict[str, str]:
    norm = {_normalize(h): h for h in headers}
    out: dict[str, str] = {}
    for canon, aliases in _FIELD_ALIASES.items():
        for a in aliases:
            if a in norm:
                out[canon] = norm[a]
                break
    return out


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


def parse_books_csv(
    fh: IO[str] | str | Path, source_file: str = "books.csv"
) -> list[LedgerEntry]:
    """Parse a books CSV (MISA export or standard template) -> LedgerEntry."""
    raw_bytes: bytes | None = None
    if isinstance(fh, (str, Path)):
        raw_bytes = Path(fh).read_bytes()
        fh = io.StringIO(raw_bytes.decode("utf-8-sig"))
    elif hasattr(fh, "read"):
        content = fh.read()
        raw_bytes = content.encode("utf-8") if isinstance(content, str) else content
        fh = io.StringIO(content if isinstance(content, str) else content.decode("utf-8-sig"))
    sha = hashlib.sha256(raw_bytes or b"").hexdigest()

    reader = csv.DictReader(fh)
    if reader.fieldnames is None:
        raise BooksParseError(f"{source_file}: empty file / no header")
    fmap = _field_map(reader.fieldnames)
    required = {"mst_vendor", "number", "serial", "date", "total"}
    missing = required - set(fmap)
    if missing:
        raise BooksParseError(
            f"{source_file}: missing required columns {sorted(missing)} "
            f"(header: {len(reader.fieldnames)} cols)"
        )

    entries: list[LedgerEntry] = []
    seen_ids: set[str] = set()
    for i, row in enumerate(reader, start=2):
        def g(key: str) -> str:
            col = fmap.get(key)
            return (row.get(col) or "").strip() if col else ""

        row_id = g("row_id") or str(i - 1)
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
                )
            )
        except BooksParseError:
            raise
        except Exception as exc:
            raise BooksParseError(f"{source_file}:line {i}: {exc}") from exc
    if not entries:
        raise BooksParseError(f"{source_file}: no data rows")
    return entries
