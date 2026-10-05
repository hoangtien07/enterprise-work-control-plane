"""Export — reconciliation.xlsx + reconciliation.json + exceptions_report.

Every row carries its input refs (invoice file, book row) + input sha256
prefix so a reviewer can trace any line back to the source artifact.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from openpyxl import Workbook

from ..model import Invoice, LedgerEntry
from ..recon.match import ReconResult, ReconStatus


def _cell(v):
    """Inert cell value — a leading =,+,-,@ makes Excel evaluate the
    string as a formula; prefix-quote so source data can never execute
    in the reviewer's spreadsheet."""
    if isinstance(v, str) and v and v[0] in "=+-@":
        return "'" + v
    return v


def _rows_for_json(result: ReconResult) -> list[dict]:
    return [
        {
            "status": r.status.value,
            "source": r.source,
            "sources": list(r.sources),
            "confidence": r.confidence,
            "detail": r.detail,
        }
        for r in result.rows
    ]


def export_json(result: ReconResult, path: Path) -> str:
    data = _rows_for_json(result)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2))
    return hashlib.sha256(path.read_bytes()).hexdigest()


def export_xlsx(
    result: ReconResult,
    invoices: list[Invoice],
    books: list[LedgerEntry],
    path: Path,
) -> str:
    inv = {i.source_file: i for i in invoices}
    book = {e.row_id: e for e in books}

    wb = Workbook()
    ws = wb.active
    ws.title = "reconciliation"
    ws.append([
        "status", "primary_source", "invoice_file", "book_row",
        "seller_mst", "serial", "number", "date",
        "invoice_total", "book_total", "confidence", "detail",
        "invoice_sha256", "book_sha256", "invoice_ccy", "book_ccy",
    ])
    for r in result.rows:
        first_inv = inv.get(r.invoice_refs[0]) if r.invoice_refs else None
        first_book = book.get(r.book_refs[0]) if r.book_refs else None
        ws.append([
            _cell(v)
            for v in [
                r.status.value,
                r.source,
                ",".join(r.invoice_refs),
                ",".join(r.book_refs),
                first_inv.seller.mst if first_inv else (first_book.mst_vendor if first_book else ""),
                first_inv.serial if first_inv else (first_book.serial if first_book else ""),
                first_inv.number if first_inv else (first_book.number if first_book else ""),
                first_inv.date if first_inv else (first_book.date if first_book else ""),
                str(first_inv.total) if first_inv else "",
                str(first_book.total) if first_book else "",
                r.confidence,
                r.detail,
                first_inv.source_sha256 if first_inv else "",
                first_book.source_sha256 if first_book else "",
                first_inv.currency if first_inv else "",
                first_book.currency if first_book else "",
            ]
        ])
    wb.save(path)
    return hashlib.sha256(path.read_bytes()).hexdigest()


def export_exceptions(result: ReconResult, path: Path) -> str:
    """Markdown list of rows a human must look at — the accountant's worklist."""
    actionable = {
        ReconStatus.MISSING_INVOICE, ReconStatus.MISSING_BOOK,
        ReconStatus.DUPLICATE, ReconStatus.AMOUNT_MISMATCH,
        ReconStatus.NEEDS_REVIEW, ReconStatus.UNVERIFIED_SOURCE,
    }
    lines = ["# Exceptions report\n"]
    count = 0
    for r in result.rows:
        if r.status in actionable:
            count += 1
            lines.append(
                f"- **{r.status.value}** `{r.source}` "
                f"(refs: {', '.join(r.sources)}) — {r.detail or 'cần xem xét'}"
            )
    if count == 0:
        lines.append("Không có ngoại lệ.")
    path.write_text("\n".join(lines) + "\n")
    return hashlib.sha256(path.read_bytes()).hexdigest()
