"""Match engine — đối chiếu 3 chiều PO x phiếu nhận kho x hóa đơn NCC.

Deterministic joins only (spec 003 — no fuzzy/LLM):
- receipts attach to a PO by `po_ref` doc number; invoice lines attach by
  seller MST + normalized (sku | description) against the seller's PO lines.
- per PO line the three quantities reconcile into one status; documents
  that cannot join the batch produce their own NO_PO/DUPLICATE rows and a
  PO with no attachments is DORMANT_PO.
- every input line is consumed by exactly one match row (line_refs) — the
  seal's input_partition check enforces it.

Statuses (row vocabulary, spec §Row status): MATCHED, PARTIAL_RECEIPT,
OVER_RECEIPT, OVER_BILLED, PRICE_VARIANCE, AMOUNT_VARIANCE,
TERMS_MISMATCH, NO_PO, NO_RECEIPT, CURRENCY_MISMATCH, DUPLICATE,
DORMANT_PO, NEEDS_REVIEW.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date as _date
from decimal import Decimal
from enum import Enum
from typing import Iterable

from ewcp.outcomes.invoice_recon.model import Invoice, norm_currency

from ..model import (
    GoodsReceipt,
    PurchaseOrder,
    inv_line_id,
    norm_doc_no,
    norm_key,
    norm_num,
    po_line_id,
    rcpt_line_id,
)


class MatchStatus(Enum):
    MATCHED = "MATCHED"
    PARTIAL_RECEIPT = "PARTIAL_RECEIPT"   # received < ordered (qua ngưỡng)
    OVER_RECEIPT = "OVER_RECEIPT"         # received > ordered (qua ngưỡng)
    OVER_BILLED = "OVER_BILLED"           # invoiced_qty > received_qty
    PRICE_VARIANCE = "PRICE_VARIANCE"     # đơn giá HĐ ≠ đơn giá PO
    AMOUNT_VARIANCE = "AMOUNT_VARIANCE"   # tiền HĐ ≠ qty x giá PO
    TERMS_MISMATCH = "TERMS_MISMATCH"     # HĐ trước nhận hàng quá hạn
    NO_PO = "NO_PO"                       # chứng từ không tham chiếu PO
    NO_RECEIPT = "NO_RECEIPT"             # không có phiếu nhận cho dòng
    CURRENCY_MISMATCH = "CURRENCY_MISMATCH"
    DUPLICATE = "DUPLICATE"
    DORMANT_PO = "DORMANT_PO"             # PO không phiếu nhận lẫn hóa đơn
    NEEDS_REVIEW = "NEEDS_REVIEW"


_FAIL_STATUSES = frozenset(
    {
        MatchStatus.OVER_BILLED,
        MatchStatus.PRICE_VARIANCE,
        MatchStatus.AMOUNT_VARIANCE,
        MatchStatus.TERMS_MISMATCH,
        MatchStatus.NO_PO,
        MatchStatus.CURRENCY_MISMATCH,
        MatchStatus.DUPLICATE,
    }
)
_WARN_STATUSES = frozenset(
    {
        MatchStatus.PARTIAL_RECEIPT,
        MatchStatus.OVER_RECEIPT,
        MatchStatus.NO_RECEIPT,
        MatchStatus.DORMANT_PO,
        MatchStatus.NEEDS_REVIEW,
    }
)


@dataclass(frozen=True)
class MatchParams:
    """Bound run parameters — recorded on the result so the validators
    can prove the report was produced under the context it claims."""

    qty_tolerance_pct: float = 0.0
    price_tolerance_pct: float = 0.0
    invoice_lead_days: int = 0
    buyer_mst: str = ""
    ky: str = ""

    def as_dict(self) -> dict:
        return {
            "qty_tolerance_pct": self.qty_tolerance_pct,
            "price_tolerance_pct": self.price_tolerance_pct,
            "invoice_lead_days": self.invoice_lead_days,
            "buyer_mst": self.buyer_mst,
            "ky": self.ky,
        }


@dataclass(frozen=True)
class MatchRow:
    status: MatchStatus
    severity: str                  # "info" | "warn" | "fail"
    source: str                    # stable row id in the report
    line_refs: tuple[str, ...] = ()    # consumed canonical input lines
    sources: tuple[str, ...] = ()      # input files this row covers
    detail: str = ""
    flags: tuple[str, ...] = ()
    po_no: str = ""
    label: str = ""                  # sku/description for display
    ordered_qty: Decimal | None = None
    received_qty: Decimal | None = None
    invoiced_qty: Decimal | None = None
    ordered_price: Decimal | None = None
    invoiced_amount: Decimal | None = None
    currency: str = ""


@dataclass(frozen=True)
class MatchResult:
    rows: tuple[MatchRow, ...]
    verdict: str                   # pass | warn | fail
    params: MatchParams = field(default_factory=MatchParams)


# -- per-line evaluation --------------------------------------------------------


@dataclass(frozen=True)
class _LineAggs:
    """Aggregated 3-way quantities for one PO line — shared by the
    engine and the line_conservation validator (same code, so the check
    re-derives rather than re-judges)."""

    ordered_qty: Decimal
    ordered_price: Decimal | None
    received_qty: Decimal
    invoiced_qty: Decimal
    invoiced_amount: Decimal
    inv_prices: tuple[Decimal, ...]
    currencies: frozenset[str]
    min_rcpt_date: str = ""
    min_inv_date: str = ""
    extra_flags: frozenset[str] = ()


def _iso(d: str) -> _date | None:
    try:
        return _date.fromisoformat(d)
    except (ValueError, TypeError):
        return None


def _in_ky(d: str, ky: str) -> bool:
    """ky is a 'YYYY-MM' period; malformed/absent values don't flag."""
    if not d or not ky:
        return True
    return d.startswith(ky)


def eval_status(
    a: _LineAggs, p: MatchParams
) -> tuple[MatchStatus, tuple[str, ...], str]:
    """Flags + status + severity for one PO-line aggregate.

    Tolerance basis is the PO line (ordered qty / ordered price); a
    tolerance of 0 means exact."""
    flags: list[str] = []
    qty_tol = a.ordered_qty * Decimal(str(p.qty_tolerance_pct)) / 100
    if len(a.currencies) > 1:
        flags.append("currency_mismatch")
    if a.received_qty == 0:
        flags.append("no_receipt")
    elif a.received_qty < a.ordered_qty - qty_tol:
        flags.append("partial_receipt")
    elif a.received_qty > a.ordered_qty + qty_tol:
        flags.append("over_receipt")
    if a.invoiced_qty > a.received_qty + qty_tol:
        flags.append("over_billed")
    if a.ordered_price is not None:
        price_tol = (
            abs(a.ordered_price)
            * Decimal(str(p.price_tolerance_pct))
            / 100
        )
        if any(abs(ip - a.ordered_price) > price_tol
               for ip in a.inv_prices):
            flags.append("price_variance")
        if a.invoiced_qty:
            expected = a.invoiced_qty * a.ordered_price
            amt_tol = (
                abs(expected)
                * Decimal(str(p.price_tolerance_pct))
                / 100
            )
            if abs(a.invoiced_amount - expected) > amt_tol:
                flags.append("amount_variance")
    inv_d = _iso(a.min_inv_date)
    rcpt_d = _iso(a.min_rcpt_date)
    if (
        inv_d is not None
        and rcpt_d is not None
        and (rcpt_d - inv_d).days > p.invoice_lead_days
    ):
        # the invoice predates the goods receipt by more than the lead
        # window — billing for goods not yet received
        flags.append("terms_mismatch")
    flags.extend(sorted(a.extra_flags))

    # precedence: the most payment-relevant flag names the row
    _ORDER = (
        ("currency_mismatch", MatchStatus.CURRENCY_MISMATCH),
        ("no_receipt", MatchStatus.NO_RECEIPT),
        ("over_billed", MatchStatus.OVER_BILLED),
        ("price_variance", MatchStatus.PRICE_VARIANCE),
        ("amount_variance", MatchStatus.AMOUNT_VARIANCE),
        ("terms_mismatch", MatchStatus.TERMS_MISMATCH),
        ("over_receipt", MatchStatus.OVER_RECEIPT),
        ("partial_receipt", MatchStatus.PARTIAL_RECEIPT),
    )
    status = next(
        (s for f, s in _ORDER if f in flags),
        MatchStatus.NEEDS_REVIEW if flags else MatchStatus.MATCHED,
    )
    if status in _FAIL_STATUSES or (
        status is MatchStatus.NO_RECEIPT and a.invoiced_qty > 0
    ):
        severity = "fail"
    elif status is MatchStatus.MATCHED:
        severity = "info"
    else:
        severity = "warn"
    return status, tuple(flags), severity


def aggs_for_line(
    po: PurchaseOrder,
    line_idx: int,
    rcpts: Iterable[tuple[GoodsReceipt, int]],
    invs: Iterable[tuple[Invoice, int]],
    params: MatchParams,
) -> _LineAggs:
    """Aggregate the consumed lines of one PO line — engine and
    validator share this so conservation is re-derivation, not re-judging.
    `rcpts`/`invs` carry (doc, line_idx) pairs."""
    pl = po.lines[line_idx]
    currencies = {norm_currency(po.currency)}
    received = Decimal("0")
    invoiced_qty = Decimal("0")
    invoiced_amount = Decimal("0")
    inv_prices: list[Decimal] = []
    rcpt_dates: list[str] = []
    inv_dates: list[str] = []
    extra: set[str] = set()

    docs = [po]
    for gr, i in rcpts:
        received += gr.lines[i].qty_received
        currencies.add(norm_currency(gr.currency))
        if gr.date:
            rcpt_dates.append(gr.date)
        docs.append(gr)
    for inv, i in invs:
        ln = inv.lines[i]
        invoiced_qty += ln.quantity or Decimal("0")
        invoiced_amount += ln.amount
        if ln.unit_price is not None:
            inv_prices.append(ln.unit_price)
        currencies.add(norm_currency(inv.currency))
        if inv.date:
            inv_dates.append(inv.date)
        docs.append(inv)

    if params.buyer_mst:
        for d in docs:
            buyer_mst = getattr(d, "buyer", None)
            if (
                buyer_mst is not None
                and buyer_mst.mst
                and buyer_mst.mst != params.buyer_mst
            ):
                extra.add("buyer_mst_mismatch")
                break
    if params.ky and any(not _in_ky(d.date, params.ky) for d in docs):
        extra.add("ky_out_of_range")

    return _LineAggs(
        ordered_qty=pl.qty_ordered,
        ordered_price=pl.unit_price,
        received_qty=received,
        invoiced_qty=invoiced_qty,
        invoiced_amount=invoiced_amount,
        inv_prices=tuple(inv_prices),
        currencies=frozenset(currencies),
        min_rcpt_date=min(rcpt_dates) if rcpt_dates else "",
        min_inv_date=min(inv_dates) if inv_dates else "",
        extra_flags=frozenset(extra),
    )


# -- doc-level helpers -----------------------------------------------------------


def _po_line_keys(sku: str, desc: str) -> frozenset[str]:
    return frozenset(
        k for k in (norm_key(sku), norm_key(desc)) if k
    )


def _find_po_line(po: PurchaseOrder, keys: frozenset[str]) -> list[int]:
    """Line indexes of `po` matching any join key."""
    return [
        j
        for j, pl in enumerate(po.lines)
        if keys & _po_line_keys(pl.sku, pl.description)
    ]


def _dup_groups(items, key_fn):
    """Doc-level duplicate groups: same key on >=2 docs — every member is
    flagged (the first copy is no more trustworthy than the rest)."""
    groups: dict = {}
    for d in items:
        groups.setdefault(key_fn(d), []).append(d)
    return {
        k: g for k, g in groups.items() if len(g) > 1 and k is not None
    }


def _verdict(rows: list[MatchRow]) -> str:
    if any(r.severity == "fail" for r in rows):
        return "fail"
    if any(r.severity == "warn" for r in rows):
        return "warn"
    return "pass"


# -- the engine ------------------------------------------------------------------


def run_match(
    pos: list[PurchaseOrder],
    receipts: list[GoodsReceipt],
    invoices: list[Invoice],
    params: MatchParams | None = None,
) -> MatchResult:
    params = params or MatchParams()
    rows: list[MatchRow] = []
    sources_of = lambda docs: tuple(dict.fromkeys(d.source_file for d in docs))

    # --- duplicate_check: same (MST NCC, số HĐ) / (số phiếu, PO) ------
    def _inv_dup_key(inv: Invoice):
        if not inv.seller.mst or not inv.number:
            return None  # an unnumbered invoice can't be a dup key
        return (inv.seller.mst, norm_num(inv.number))

    def _rcpt_dup_key(gr: GoodsReceipt):
        if not gr.receipt_no or not gr.po_ref:
            return None
        return (norm_doc_no(gr.receipt_no), norm_doc_no(gr.po_ref))

    dup_inv_keys = _dup_groups(invoices, _inv_dup_key)
    dup_rcpt_keys = _dup_groups(receipts, _rcpt_dup_key)
    dup_invs = {id(i) for g in dup_inv_keys.values() for i in g}
    dup_rcpts = {id(g) for g in dup_rcpt_keys.values() for g in g}

    for key, group in dup_inv_keys.items():
        for inv in group:
            peers = sorted(
                i.source_file for i in group if i is not inv
            )
            rows.append(
                MatchRow(
                    status=MatchStatus.DUPLICATE,
                    severity="fail",
                    source=f"inv:{inv.source_file}",
                    line_refs=tuple(
                        inv_line_id(inv, i) for i in range(len(inv.lines))
                    ),
                    sources=(inv.source_file,),
                    detail=(
                        f"hóa đơn trùng (MST {key[0]}, số {key[1]}) "
                        f"với {', '.join(peers)}"
                    ),
                    flags=("duplicate",),
                )
            )
    for key, group in dup_rcpt_keys.items():
        for gr in group:
            peers = sorted(
                g.source_file for g in group if g is not gr
            )
            rows.append(
                MatchRow(
                    status=MatchStatus.DUPLICATE,
                    severity="fail",
                    source=f"rcpt:{gr.source_file}:{gr.receipt_no}",
                    line_refs=tuple(
                        rcpt_line_id(gr, i) for i in range(len(gr.lines))
                    ),
                    sources=(gr.source_file,),
                    detail=(
                        f"phiếu nhập trùng (số {gr.receipt_no}, "
                        f"PO {gr.po_ref}) với {', '.join(peers)}"
                    ),
                    flags=("duplicate",),
                )
            )

    po_by_no: dict[str, PurchaseOrder] = {}
    for po in pos:
        po_by_no.setdefault(norm_doc_no(po.po_no), po)

    # --- receipts attach (doc-level po_ref, line-level sku|desc) ------
    rcpt_attach: dict[tuple[int, int], list[tuple[GoodsReceipt, int]]] = {}
    pos_with_rcpt: set[int] = set()
    for gr in receipts:
        if id(gr) in dup_rcpts:
            continue
        po = po_by_no.get(norm_doc_no(gr.po_ref))
        if po is None:
            rows.append(
                MatchRow(
                    status=MatchStatus.NO_PO,
                    severity="fail",
                    source=f"rcpt:{gr.source_file}:{gr.receipt_no}",
                    line_refs=tuple(
                        rcpt_line_id(gr, i) for i in range(len(gr.lines))
                    ),
                    sources=(gr.source_file,),
                    detail=(
                        f"phiếu {gr.receipt_no} tham chiếu "
                        f"{gr.po_ref or '(trống)'} — không có PO trong đợt"
                    ),
                    flags=("no_po",),
                )
            )
            continue
        for i, line in enumerate(gr.lines):
            hits = _find_po_line(
                po, _po_line_keys(line.sku, line.description)
            )
            if len(hits) == 1:
                rcpt_attach.setdefault((id(po), hits[0]), []).append(
                    (gr, i)
                )
                pos_with_rcpt.add(id(po))
            else:
                rows.append(
                    MatchRow(
                        status=MatchStatus.NEEDS_REVIEW,
                        severity="warn",
                        source=(
                            f"rcpt:{gr.source_file}:{gr.receipt_no}:"
                            f"L{i + 1}"
                        ),
                        line_refs=(rcpt_line_id(gr, i),),
                        sources=(gr.source_file,),
                        detail=(
                            f"dòng {i + 1} phiếu {gr.receipt_no}: "
                            + (
                                "không khớp dòng nào của "
                                f"{po.po_no}"
                                if not hits
                                else f"khớp {len(hits)} dòng của {po.po_no}"
                            )
                        ),
                        flags=("unmatched_receipt_line",),
                    )
                )

    # --- invoices attach (seller MST -> line-level description) -------
    seller_pos: dict[str, list[PurchaseOrder]] = {}
    for po in pos:
        seller_pos.setdefault(po.seller.mst, []).append(po)

    inv_attach: dict[tuple[int, int], list[tuple[Invoice, int]]] = {}
    pos_with_inv: set[int] = set()
    for inv in invoices:
        if id(inv) in dup_invs:
            continue
        cands = seller_pos.get(inv.seller.mst, []) if inv.seller.mst else []
        attachments: list[tuple[int, PurchaseOrder, int]] = []
        orphans: list[tuple[int, int]] = []
        for i, ln in enumerate(inv.lines):
            key = norm_key(ln.description)
            hits = (
                [
                    (po, j)
                    for po in cands
                    for j in _find_po_line(po, frozenset({key}))
                ]
                if key
                else []
            )
            if len(hits) == 1:
                attachments.append((i, hits[0][0], hits[0][1]))
            else:
                orphans.append((i, len(hits)))
        if not attachments:
            rows.append(
                MatchRow(
                    status=MatchStatus.NO_PO,
                    severity="fail",
                    source=f"inv:{inv.source_file}",
                    line_refs=tuple(
                        inv_line_id(inv, i) for i in range(len(inv.lines))
                    ),
                    sources=(inv.source_file,),
                    detail=(
                        f"hóa đơn {inv.number} (MST {inv.seller.mst or '—'}) "
                        "không khớp PO nào trong đợt"
                    ),
                    flags=("no_po",),
                )
            )
            continue
        for i, po, j in attachments:
            inv_attach.setdefault((id(po), j), []).append((inv, i))
            pos_with_inv.add(id(po))
        for i, n_hits in orphans:
            rows.append(
                MatchRow(
                    status=MatchStatus.NEEDS_REVIEW,
                    severity="warn",
                    source=f"inv:{inv.source_file}:L{i + 1}",
                    line_refs=(inv_line_id(inv, i),),
                    sources=(inv.source_file,),
                    detail=(
                        f"dòng {i + 1} hóa đơn {inv.number}: "
                        + (
                            "không khớp dòng PO nào"
                            if n_hits == 0
                            else f"khớp {n_hits} dòng PO"
                        )
                    ),
                    flags=("unmatched_invoice_line",),
                )
            )

    # --- per-PO rows: dormant or per-line 3-way ------------------------
    for po in pos:
        if id(po) not in pos_with_rcpt and id(po) not in pos_with_inv:
            rows.append(
                MatchRow(
                    status=MatchStatus.DORMANT_PO,
                    severity="warn",
                    source=f"po:{po.source_file}:{po.po_no}",
                    line_refs=tuple(
                        po_line_id(po, j) for j in range(len(po.lines))
                    ),
                    sources=(po.source_file,),
                    po_no=po.po_no,
                    currency=po.currency,
                    detail=(
                        f"PO {po.po_no} không có phiếu nhận lẫn hóa đơn "
                        "trong đợt"
                    ),
                    flags=("dormant",),
                )
            )
            continue
        for j, pl in enumerate(po.lines):
            rcpts = rcpt_attach.get((id(po), j), [])
            invs = inv_attach.get((id(po), j), [])
            a = aggs_for_line(po, j, rcpts, invs, params)
            status, flags, severity = eval_status(a, params)
            rows.append(
                MatchRow(
                    status=status,
                    severity=severity,
                    source=f"po:{po.po_no}:L{j + 1}",
                    line_refs=(
                        (po_line_id(po, j),)
                        + tuple(
                            rcpt_line_id(gr, i) for gr, i in rcpts
                        )
                        + tuple(
                            inv_line_id(inv, i) for inv, i in invs
                        )
                    ),
                    sources=sources_of(
                        [po]
                        + [gr for gr, _ in rcpts]
                        + [inv for inv, _ in invs]
                    ),
                    detail=_line_detail(po, j, a, status),
                    flags=flags,
                    po_no=po.po_no,
                    label=pl.sku or pl.description,
                    ordered_qty=a.ordered_qty,
                    received_qty=a.received_qty,
                    invoiced_qty=a.invoiced_qty,
                    ordered_price=a.ordered_price,
                    invoiced_amount=(
                        a.invoiced_amount if invs else None
                    ),
                    currency=po.currency,
                )
            )

    return MatchResult(
        rows=tuple(rows), verdict=_verdict(rows), params=params
    )


def _line_detail(po, j, a: _LineAggs, status: MatchStatus) -> str:
    """One-line VN explanation for the accountant review pane."""
    qty = (
        f"đặt {a.ordered_qty} / nhận {a.received_qty} "
        f"/ bị tính {a.invoiced_qty}"
    )
    if status is MatchStatus.MATCHED:
        return f"{po.po_no} dòng {j + 1}: khớp ({qty})"
    _LABELS = {
        MatchStatus.CURRENCY_MISMATCH: "tiền tệ không đồng nhất",
        MatchStatus.NO_RECEIPT: "chưa có phiếu nhận",
        MatchStatus.OVER_BILLED: "bị tính vượt số đã nhận",
        MatchStatus.PRICE_VARIANCE: "đơn giá hóa đơn lệch PO",
        MatchStatus.AMOUNT_VARIANCE: "thành tiền hóa đơn lệch PO",
        MatchStatus.TERMS_MISMATCH: "hóa đơn trước nhận hàng quá hạn",
        MatchStatus.OVER_RECEIPT: "nhận vượt số lượng đặt",
        MatchStatus.PARTIAL_RECEIPT: "nhận thiếu so với đặt",
        MatchStatus.NEEDS_REVIEW: "cần xem xét",
    }
    return f"{po.po_no} dòng {j + 1}: {_LABELS[status]} ({qty})"
