"""Canonical model for three_way_match — output of every ingest parser,
input to the match engine (spec 003 §Canonical model).

Parsers produce these and nothing else (no business logic upstream).
Invoice/InvoiceLine/Party are reused from invoice_recon unchanged.

Deviation vs the spec sketch: `GoodsReceipt` also carries `currency`
(the 3-doc currency_check needs it on every leg). Line-level `currency`
on POLine follows the spec sketch — a PO column absent means the doc-level
value applies.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from decimal import Decimal

from ewcp.outcomes.invoice_recon.model import Invoice, InvoiceLine, Party

__all__ = [
    "Invoice", "InvoiceLine", "Party",
    "POLine", "PurchaseOrder", "ReceiptLine", "GoodsReceipt",
    "norm_key", "norm_doc_no", "norm_num",
    "po_line_id", "rcpt_line_id", "inv_line_id",
]


@dataclass(frozen=True)
class POLine:
    sku: str = ""
    description: str = ""
    unit: str = ""
    qty_ordered: Decimal = Decimal("0")
    unit_price: Decimal | None = None
    amount: Decimal = Decimal("0")
    currency: str = ""  # "" => inherit the PO's doc currency


@dataclass(frozen=True)
class PurchaseOrder:
    source_file: str = ""
    source_sha256: str = ""
    po_no: str = ""
    date: str = ""  # ISO YYYY-MM-DD
    seller: Party = field(default_factory=lambda: Party(""))
    buyer: Party = field(default_factory=lambda: Party(""))
    lines: tuple[POLine, ...] = ()
    currency: str = "VND"


@dataclass(frozen=True)
class ReceiptLine:
    sku: str = ""
    description: str = ""
    unit: str = ""
    qty_received: Decimal = Decimal("0")
    unit_price: Decimal | None = None  # often absent on warehouse slips


@dataclass(frozen=True)
class GoodsReceipt:
    source_file: str = ""
    source_sha256: str = ""
    receipt_no: str = ""
    date: str = ""  # ISO
    po_ref: str = ""
    lines: tuple[ReceiptLine, ...] = ()
    currency: str = "VND"


# -- join keys + canonical line ids --------------------------------------------

_WS = re.compile(r"\s+")


def norm_key(s: str) -> str:
    """Line-join key material: NFC, lower, collapsed whitespace."""
    return _WS.sub(
        " ", unicodedata.normalize("NFC", s or "").strip().lower()
    )


def norm_doc_no(s: str) -> str:
    """Document-number key (po_no / po_ref / receipt_no): alnum-only lower —
    'PO-001', 'po 001', 'PO_001' all name the same document."""
    return re.sub(r"[^0-9a-zA-Z]", "", s or "").lower()


def norm_num(s: str) -> str:
    """Invoice-number key: alnum-lower, leading zeros stripped from the
    digit tail ('0000101' ~ '101')."""
    s = norm_doc_no(s)
    return s.lstrip("0") or "0"


def po_line_id(po: PurchaseOrder, idx: int) -> str:
    """Canonical input-line id (0-based idx -> L{idx+1}) — what a
    match-row's line_refs record for partition/traceability checks."""
    return f"po:{po.source_file}:{po.po_no}:L{idx + 1}"


def rcpt_line_id(gr: GoodsReceipt, idx: int) -> str:
    return f"rcpt:{gr.source_file}:{gr.receipt_no}:L{idx + 1}"


def inv_line_id(inv: Invoice, idx: int) -> str:
    return f"inv:{inv.source_file}:L{idx + 1}"
