"""Canonical model for congno_doi_chieu — đối chiếu công nợ 2 chiều.

Every ingest parser produces StatementRow and nothing else (no business
logic upstream). A row is one phát sinh line on ONE side's statement;
which side it belongs to is decided by the slot it arrived under, and
the canonical line-id carries that side for partition/traceability.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal

__all__ = [
    "StatementRow",
    "norm_doc_key",
    "norm_num",
    "line_id",
    "signed_amount",
]


@dataclass(frozen=True)
class StatementRow:
    """One phát sinh row on a công nợ statement (either side).

    `debit`/`credit` keep the raw columns as the statement wrote them —
    direction is applied at match time via `signed_amount`, never baked
    into ingest (the counterparty's mirror convention is a run param).
    """

    source_file: str = ""
    source_sha256: str = ""
    row_no: int = 0            # spreadsheet line number (1-based)
    doc_no: str = ""           # số chứng từ / số hóa đơn / số phiếu
    doc_date: str = ""         # ISO YYYY-MM-DD — ngày chứng từ
    period: str = ""           # YYYY-MM — kỳ ghi nhận (explicit col, else doc month)
    description: str = ""      # diễn giải
    debit: Decimal = Decimal("0")    # phát sinh nợ (raw column)
    credit: Decimal = Decimal("0")   # phát sinh có (raw column)
    currency: str = "VND"      # norm_currency applied at parse


_WS = re.compile(r"[^0-9a-zA-Z]")


def norm_num(s: str) -> str:
    """Document-number key: alnum-lower, leading zeros stripped from the
    digit tail ('0000101' ~ '101', 'HĐ-001' ~ 'hd 001' ~ 'HD_0001')."""
    s = _WS.sub("", s or "").lower()
    return s.lstrip("0") or "0"


def norm_doc_key(s: str) -> str:
    """Join key for a chứng từ — alias of norm_num kept for readability
    at the match layer (both statements agree on the same key)."""
    return norm_num(s)


def line_id(side: str, row: StatementRow) -> str:
    """Canonical input-line id: {side}:{file}:L{row} — side ∈
    {ours, cp}; what a result row's line_refs record for the
    input_partition/traceability checks."""
    return f"{side}:{row.source_file}:L{row.row_no}"


def signed_amount(
    row: StatementRow, side: str, cp_same_direction: bool = False
) -> Decimal:
    """Net signed amount in the shared frame: positive = đối tác nợ ta.

    Mirror convention (131 ta ↔ 331 họ): our "nợ" is their "có", so the
    counterparty side flips — `signed_cp = credit − debit` — unless the
    partner's statement already writes our direction
    (`cp_same_direction`)."""
    if side == "cp" and not cp_same_direction:
        return row.credit - row.debit
    return row.debit - row.credit
