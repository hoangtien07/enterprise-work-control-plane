"""Recon engine — match tiers per spec 001.

Tier 1 exact: (seller MST, serial, normalized invoice number).
Tier 2 candidate: same seller MST + equal total + |Δdate| <= day_tol.
Everything else: exception row — never silently dropped.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from enum import Enum

from ..model import Invoice, LedgerEntry


class ReconStatus(Enum):
    MATCHED = "MATCHED"
    MISSING_BOOK = "MISSING_BOOK"
    MISSING_INVOICE = "MISSING_INVOICE"
    DUPLICATE = "DUPLICATE"
    AMOUNT_MISMATCH = "AMOUNT_MISMATCH"
    NEEDS_REVIEW = "NEEDS_REVIEW"
    UNVERIFIED_SOURCE = "UNVERIFIED_SOURCE"  # RISKY_SUPPLIER tier (Q7)


@dataclass(frozen=True)
class ReconRow:
    """One report row. `source` = primary entity id; `sources` = every
    input entity the row references (invoice files + book_row_<id>)."""

    status: ReconStatus
    source: str
    sources: tuple[str, ...]
    confidence: str = "exact"  # exact | candidate
    detail: str = ""
    invoice_refs: tuple[str, ...] = ()   # source_file of invoices
    book_refs: tuple[str, ...] = ()      # row_id of book entries


@dataclass
class ReconResult:
    rows: list[ReconRow] = field(default_factory=list)


def _norm_number(n: str) -> str:
    n = n.strip().lower()
    digits = "".join(ch for ch in n if ch.isalnum())
    stripped = digits.lstrip("0")
    return stripped or "0"


def _key_inv(inv: Invoice) -> tuple[str, str, str]:
    return (inv.seller.mst, inv.serial.lower(), _norm_number(inv.number))


def _key_book(e: LedgerEntry) -> tuple[str, str, str]:
    return (e.mst_vendor, e.serial.lower(), _norm_number(e.number))


def _days(d: str) -> int | None:
    try:
        y, m, dd = (int(x) for x in d.split("-"))
        return date(y, m, dd).toordinal()
    except (ValueError, AttributeError):
        return None


def reconcile(
    invoices: list[Invoice],
    books: list[LedgerEntry],
    day_tol: int = 3,
) -> ReconResult:
    """Match invoices vs book entries. Duplicate book row_id = bad input."""
    book_ids = [e.row_id for e in books]
    if len(set(book_ids)) != len(book_ids):
        raise ValueError("books input has duplicate row_id — ambiguous primary")

    by_key: dict[tuple[str, str, str], list[LedgerEntry]] = {}
    for e in books:
        by_key.setdefault(_key_book(e), []).append(e)

    consumed: set[str] = set()          # book row_ids claimed by any row
    seen_inv_keys: set[tuple[str, str, str]] = set()
    result = ReconResult()
    unmatched_invoices: list[Invoice] = []

    for inv in invoices:
        key = _key_inv(inv)
        src = inv.source_file
        if key in seen_inv_keys:
            result.rows.append(ReconRow(
                ReconStatus.DUPLICATE, src, (src,),
                detail="invoice key already claimed — duplicate submission",
                invoice_refs=(src,)))
            continue
        seen_inv_keys.add(key)
        # only book rows not already claimed — one row, one claimant
        matches = [e for e in by_key.get(key, []) if e.row_id not in consumed]
        if len(matches) > 1:
            consumed.update(e.row_id for e in matches)
            result.rows.append(ReconRow(
                ReconStatus.DUPLICATE, src,
                (src, *(f"book_row_{e.row_id}" for e in matches)),
                detail=f"{len(matches)} book rows share key",
                invoice_refs=(src,),
                book_refs=tuple(e.row_id for e in matches),
            ))
        elif len(matches) == 1:
            e = matches[0]
            consumed.add(e.row_id)
            bid = f"book_row_{e.row_id}"
            if e.total != inv.total:
                result.rows.append(ReconRow(
                    ReconStatus.AMOUNT_MISMATCH, src, (src, bid),
                    detail=f"invoice {inv.total} vs book {e.total}",
                    invoice_refs=(src,), book_refs=(e.row_id,)))
            elif e.tax != inv.tax:
                result.rows.append(ReconRow(
                    ReconStatus.AMOUNT_MISMATCH, src, (src, bid),
                    detail=(f"totals equal but tax differs: "
                            f"invoice {inv.tax} vs book {e.tax}"),
                    invoice_refs=(src,), book_refs=(e.row_id,)))
            else:
                result.rows.append(ReconRow(
                    ReconStatus.MATCHED, src, (src, bid),
                    invoice_refs=(src,), book_refs=(e.row_id,)))
        else:
            unmatched_invoices.append(inv)

    # tier 2: candidate by (mst, total, ±day_tol)
    still_unmatched: list[Invoice] = []
    for inv in unmatched_invoices:
        src = inv.source_file
        inv_day = _days(inv.date)
        best: LedgerEntry | None = None
        for e in books:
            if e.row_id in consumed or e.mst_vendor != inv.seller.mst:
                continue
            if e.total != inv.total:
                continue
            ed = _days(e.date)
            if inv_day is not None and ed is not None and abs(inv_day - ed) <= day_tol:
                best = e
                break
        if best is not None:
            consumed.add(best.row_id)
            result.rows.append(ReconRow(
                ReconStatus.NEEDS_REVIEW, src,
                (src, f"book_row_{best.row_id}"),
                confidence="candidate",
                detail="same supplier+amount, key/date differ",
                invoice_refs=(src,), book_refs=(best.row_id,)))
        else:
            still_unmatched.append(inv)

    for inv in still_unmatched:
        result.rows.append(ReconRow(
            ReconStatus.MISSING_BOOK, inv.source_file, (inv.source_file,),
            invoice_refs=(inv.source_file,), detail="invoice without book entry"))

    for e in books:
        if e.row_id not in consumed:
            rid = f"book_row_{e.row_id}"
            result.rows.append(ReconRow(
                ReconStatus.MISSING_INVOICE, rid, (rid,),
                book_refs=(e.row_id,), detail="book entry without invoice"))

    return result
