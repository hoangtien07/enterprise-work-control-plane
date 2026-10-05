"""Export — doi_chieu.xlsx (sheet 1: toàn bộ result rows; sheet 2:
chenh_lech exceptions) + congno_result.json (canonical result carrying
the recorded input hashes + two-side totals the seal binds).
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from openpyxl import Workbook

from ..match.match import CongnoResult, CongnoStatus


def _cell(v):
    """Inert cell value — prefix-quote so source data can never evaluate
    as a spreadsheet formula."""
    if isinstance(v, str) and v and v[0] in "=+-@":
        return "'" + v
    return v


def _num(v):
    return None if v is None else str(v)


_HEADERS = [
    "status", "severity", "source", "doc_no",
    "our_amount", "cp_amount", "currency",
    "our_period", "cp_period", "our_date", "cp_date",
    "flags", "detail", "sources", "line_refs",
]


def _row_cells(r) -> list:
    return [
        _cell(v)
        for v in [
            r.status.value,
            r.severity,
            r.source,
            r.doc_no,
            _num(r.our_amount),
            _num(r.cp_amount),
            r.currency,
            r.our_period,
            r.cp_period,
            r.our_date,
            r.cp_date,
            ",".join(r.flags),
            r.detail,
            ",".join(r.sources),
            ",".join(r.line_refs),
        ]
    ]


def export_xlsx(result: CongnoResult, path: Path) -> str:
    """doi_chieu.xlsx — sheet 'doi_chieu' every row; sheet 'chenh_lech'
    the actionable rows (anything not MATCHED)."""
    wb = Workbook()
    ws = wb.active
    ws.title = "doi_chieu"
    ws.append(_HEADERS)
    for r in result.rows:
        ws.append(_row_cells(r))
    ws2 = wb.create_sheet("chenh_lech")
    ws2.append(_HEADERS)
    for r in result.rows:
        if r.status is not CongnoStatus.MATCHED:
            ws2.append(_row_cells(r))
    wb.save(path)
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _rows_for_json(result: CongnoResult) -> list[dict]:
    return [
        {
            "status": r.status.value,
            "severity": r.severity,
            "source": r.source,
            "sources": list(r.sources),
            "line_refs": list(r.line_refs),
            "flags": list(r.flags),
            "doc_no": r.doc_no,
            "our_amount": _num(r.our_amount),
            "cp_amount": _num(r.cp_amount),
            "our_period": r.our_period,
            "cp_period": r.cp_period,
            "our_date": r.our_date,
            "cp_date": r.cp_date,
            "currency": r.currency,
            "detail": r.detail,
        }
        for r in result.rows
    ]


def export_json(
    result: CongnoResult, documents: list[dict], path: Path
) -> str:
    """congno_result.json — the sealed canonical result. `documents`
    records file->sha256 per input doc so the seal binds the INGESTED
    bytes; `totals` carries the two-side net position ("ai nợ ai")."""
    payload = {
        "verdict": result.verdict,
        "params": result.params.as_dict(),
        "totals": {
            side: {k: str(v) for k, v in cols.items()}
            for side, cols in result.totals.items()
            if side != "net_diff"
        },
        "net_diff": str(result.totals.get("net_diff", "0")),
        "rows": _rows_for_json(result),
        "inputs": {"documents": documents},
    }
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2)
    )
    return hashlib.sha256(path.read_bytes()).hexdigest()
