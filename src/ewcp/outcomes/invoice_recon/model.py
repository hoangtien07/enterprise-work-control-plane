"""Canonical model — output of every ingest parser, input to recon.

Parsers produce these and nothing else (no business logic upstream).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal


@dataclass(frozen=True)
class Party:
    mst: str
    name: str = ""


@dataclass(frozen=True)
class InvoiceLine:
    description: str = ""
    quantity: Decimal | None = None
    unit_price: Decimal | None = None
    amount: Decimal = Decimal("0")
    tax_rate: str = ""
    tax_amount: Decimal | None = None


@dataclass(frozen=True)
class Invoice:
    """One invoice / debit note in canonical form."""

    source_file: str
    source_sha256: str
    doc_type: str  # DocType value
    serial: str = ""
    number: str = ""
    date: str = ""  # ISO YYYY-MM-DD
    seller: Party = field(default_factory=lambda: Party(""))
    buyer: Party = field(default_factory=lambda: Party(""))
    lines: tuple[InvoiceLine, ...] = ()
    subtotal: Decimal = Decimal("0")
    tax: Decimal = Decimal("0")
    total: Decimal = Decimal("0")
    currency: str = "VND"
    # mã của cơ quan thuế — present on tax-authority-issued e-invoices
    # (HDon/MCCQT, QĐ1450/QĐ-TCT); "" for PDF-sourced or pre-mã invoices
    mccqt: str = ""
    # invoice kind per TTChung/TTHDLDon (QĐ1510): original(1),
    # replacement(2), adjustment(3), replaced(4), adjusted(5). An
    # adjustment nets into the referenced original; a replacement
    # supersedes it — matching singles would double-count.
    kind: str = "original"  # original|replacement|adjustment|replaced|adjusted
    # related-invoice reference (TTChung/TTHDLQuan): the original this
    # document adjusts or replaces — "" when absent/unparseable.
    ref_number: str = ""
    ref_serial: str = ""
    ref_date: str = ""


@dataclass(frozen=True)
class LedgerEntry:
    """One book/ledger row the invoices reconcile against."""

    row_id: str
    mst_vendor: str
    serial: str
    number: str
    date: str  # ISO
    amount: Decimal
    tax: Decimal
    total: Decimal
    note: str = ""
    source_file: str = ""
    source_sha256: str = ""
    # posting currency — VN ledgers post in VND, so a books export
    # without a currency column is read as VND (spec 001)
    currency: str = "VND"


_VND_SPELLINGS = {"VND", "VNĐ", "ĐỒNG", "DONG", "VNĐỒNG"}


def norm_currency(raw: str) -> str:
    """Normalize a currency tag for comparison: upper-cased, common VND
    spellings folded to 'VND'. Unknown values pass through upper-cased —
    an unrecognized tag still constrains (it can only match itself)."""
    c = (raw or "").strip().upper()
    return "VND" if c in _VND_SPELLINGS else c
