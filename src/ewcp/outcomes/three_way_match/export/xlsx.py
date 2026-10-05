"""Export — matching.xlsx (sheet 1: toàn bộ match rows; sheet 2:
exceptions) + three_way_result.json (canonical result carrying the
recorded input hashes the seal binds).
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from openpyxl import Workbook

from ..match.match import MatchResult, MatchStatus


def _cell(v):
    """Inert cell value — prefix-quote so source data can never evaluate
    as a spreadsheet formula."""
    if isinstance(v, str) and v and v[0] in "=+-@":
        return "'" + v
    return v


def _num(v):
    return None if v is None else str(v)


_HEADERS = [
    "status", "severity", "source", "po_no", "label",
    "ordered_qty", "received_qty", "invoiced_qty",
    "ordered_price", "invoiced_amount", "currency",
    "flags", "detail", "sources", "line_refs",
]


def _row_cells(r) -> list:
    return [
        _cell(v)
        for v in [
            r.status.value,
            r.severity,
            r.source,
            r.po_no,
            r.label,
            _num(r.ordered_qty),
            _num(r.received_qty),
            _num(r.invoiced_qty),
            _num(r.ordered_price),
            _num(r.invoiced_amount),
            r.currency,
            ",".join(r.flags),
            r.detail,
            ",".join(r.sources),
            ",".join(r.line_refs),
        ]
    ]


def export_xlsx(result: MatchResult, path: Path) -> str:
    """matching.xlsx — sheet 'matching' every row; sheet 'exceptions'
    the actionable rows (anything not MATCHED)."""
    wb = Workbook()
    ws = wb.active
    ws.title = "matching"
    ws.append(_HEADERS)
    for r in result.rows:
        ws.append(_row_cells(r))
    ws2 = wb.create_sheet("exceptions")
    ws2.append(_HEADERS)
    for r in result.rows:
        if r.status is not MatchStatus.MATCHED:
            ws2.append(_row_cells(r))
    wb.save(path)
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _rows_for_json(result: MatchResult) -> list[dict]:
    return [
        {
            "status": r.status.value,
            "severity": r.severity,
            "source": r.source,
            "sources": list(r.sources),
            "line_refs": list(r.line_refs),
            "flags": list(r.flags),
            "po_no": r.po_no,
            "label": r.label,
            "ordered_qty": _num(r.ordered_qty),
            "received_qty": _num(r.received_qty),
            "invoiced_qty": _num(r.invoiced_qty),
            "ordered_price": _num(r.ordered_price),
            "invoiced_amount": _num(r.invoiced_amount),
            "currency": r.currency,
            "detail": r.detail,
        }
        for r in result.rows
    ]


def export_json(
    result: MatchResult, documents: list[dict], path: Path
) -> str:
    """three_way_result.json — the sealed canonical result. `documents`
    records file->sha256 per input doc so the seal binds the INGESTED
    bytes (traceability re-hashes the live files against this)."""
    payload = {
        "verdict": result.verdict,
        "params": result.params.as_dict(),
        "rows": _rows_for_json(result),
        "inputs": {"documents": documents},
    }
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2)
    )
    return hashlib.sha256(path.read_bytes()).hexdigest()
