"""Recon engine — match tiers per spec 001.

Tier 1 exact: (seller MST, serial, normalized invoice number) — and same
currency: amounts in different units are never compared (USD != VND);
a key-exact pair with different currencies is NEEDS_REVIEW.
Tier 2 candidate: same seller MST + same currency + equal total +
|Δdate| <= day_tol.
Provenance: an invoice without MCCQT (mã của cơ quan thuế) cannot be
source-verified on-prem — a clean match is surfaced as UNVERIFIED_SOURCE
(RISKY_SUPPLIER degrade tier, spec 001 Q7), never as MATCHED.
Everything else: exception row — never silently dropped.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from datetime import date
from decimal import Decimal
from enum import Enum

from ..model import Invoice, LedgerEntry, norm_currency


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


_KY_YM = re.compile(r"(\d{4})-(\d{1,2})")       # 2025-09
_KY_MY = re.compile(r"(\d{1,2})/(\d{4})")       # 09/2025


def _parse_ky(ky: str) -> str | None:
    """Normalize a kỳ value to 'YYYY-MM'; None when unparseable — a
    malformed context value disables the check rather than flagging
    every invoice."""
    ky = ky.strip()
    m = _KY_YM.fullmatch(ky)
    if m:
        return f"{int(m.group(1)):04d}-{int(m.group(2)):02d}"
    m = _KY_MY.fullmatch(ky)
    if m:
        return f"{int(m.group(2)):04d}-{int(m.group(1)):02d}"
    return None


def _context_flags(
    inv: Invoice, expected_buyer_mst: str, ky: str
) -> list[str]:
    """Task-context checks the router collects but recon previously
    ignored: the invoice must belong to this company (buyer MST) and
    to this period (kỳ)."""
    flags: list[str] = []
    if expected_buyer_mst:
        bm = inv.buyer.mst.strip()
        if not bm:
            flags.append(
                "buyer MST missing on invoice — cannot verify against "
                "mst_doanh_nghiep"
            )
        elif bm != expected_buyer_mst:
            flags.append(
                f"buyer MST {bm} != mst_doanh_nghiep {expected_buyer_mst}"
            )
    ky_norm = _parse_ky(ky) if ky else None
    if ky_norm:
        inv_ym = _ym(inv.date)
        if inv_ym is None or inv_ym != ky_norm:
            flags.append(
                f"invoice date {inv.date or '?'} outside ky {ky_norm}"
            )
    return flags


def _ym(d: str) -> str | None:
    try:
        y, m, _dd = (int(x) for x in d.split("-"))
        return f"{y:04d}-{m:02d}"
    except (ValueError, AttributeError):
        return None


_UNVERIFIED_NOTE = (
    "unverified source: invoice lacks MCCQT (mã cơ quan thuế) — "
    "provenance not established"
)


# TTChung/TTHDLDon kinds (parser maps the decree's 1-5 codes onto these)
_RELATED_KINDS = {"adjustment", "replacement"}   # reference an original
_DEAD_KINDS = {"replaced", "adjusted"}           # marked superseded
_KIND_VN = {
    "adjustment": "điều chỉnh",
    "replacement": "thay thế",
    "replaced": "bị thay thế",
    "adjusted": "bị điều chỉnh",
}


def _group_net(members: list[Invoice]) -> tuple[Decimal, Decimal]:
    """Net (total, tax) of one related-invoice group.

    - adjustments only: original + Σ adjustments (tăng/giảm by sign)
    - a replacement present: the replacement restates the whole amount,
      so its totals are the group's — plus adjustments chained onto the
      REPLACEMENT's number (pre-replacement adjustments are already
      inside the restated amount [giả định: hóa đơn thay thế nêu lại
      toàn bộ giá trị, không cộng dồn điều chỉnh trước đó]).
    The spec validator recomputes this exact figure.
    """
    repls = [m for m in members if m.kind == "replacement"]
    if repls:
        effective = repls[0]
        total, tax = effective.total, effective.tax
        eff_num = _norm_number(effective.number)
        for a in members:
            if a.kind == "adjustment" and (
                _norm_number(a.ref_number) == eff_num
            ):
                total += a.total
                tax += a.tax
        return total, tax
    total = sum((m.total for m in members), Decimal("0"))
    tax = sum((m.tax for m in members), Decimal("0"))
    return total, tax


def _free_books_at(
    by_key: dict[tuple[str, str, str], list[LedgerEntry]],
    mst: str,
    serial: str,
    number: str,
    consumed: set[str],
) -> list[LedgerEntry]:
    """Unconsumed book rows at an exact key."""
    return [
        e
        for e in by_key.get((mst, serial.lower(), _norm_number(number)), [])
        if e.row_id not in consumed
    ]


def _free_books_loose(
    books: list[LedgerEntry],
    mst: str,
    number: str,
    consumed: set[str],
) -> list[LedgerEntry]:
    """Number+mst match with serial ignored — for references that carry
    no ký hiệu (some emitters omit it inside TTHDLQuan)."""
    num = _norm_number(number)
    return [
        e
        for e in books
        if e.row_id not in consumed
        and e.mst_vendor == mst
        and _norm_number(e.number) == num
    ]


def _book_probe(
    inv: Invoice,
    books: list[LedgerEntry],
    by_key: dict[tuple[str, str, str], list[LedgerEntry]],
    consumed: set[str],
) -> list[LedgerEntry]:
    """Rows this invoice could explain: its own key first, then — for
    related docs — the referenced original's key (serial-exact when the
    ref carries a ký hiệu, loose otherwise)."""
    matches = _free_books_at(
        by_key, inv.seller.mst, inv.serial, inv.number, consumed
    )
    if matches or not inv.ref_number:
        return matches
    if inv.ref_serial:
        matches = _free_books_at(
            by_key, inv.seller.mst, inv.ref_serial, inv.ref_number,
            consumed,
        )
    else:
        matches = _free_books_loose(
            books, inv.seller.mst, inv.ref_number, consumed
        )
    return matches


def _group_row(
    base: Invoice,
    members: list[Invoice],
    books: list[LedgerEntry],
    by_key: dict[tuple[str, str, str], list[LedgerEntry]],
    consumed: set[str],
) -> ReconRow:
    """One row for the whole related set — the group is the matching
    unit so an adjustment cannot double-count its original."""
    srcs = tuple(m.source_file for m in members)
    repls = [m for m in members if m.kind == "replacement"]
    adjs = [m for m in members if m.kind == "adjustment"]
    src = base.source_file

    member_keys = [_key_inv(m) for m in members]
    if len(set(member_keys)) != len(member_keys):
        return ReconRow(
            ReconStatus.DUPLICATE, src, srcs,
            detail="duplicate invoice inside related group",
            invoice_refs=srcs,
        )
    if len(repls) > 1:
        return ReconRow(
            ReconStatus.NEEDS_REVIEW, src, srcs,
            detail=(
                f"{len(repls)} hóa đơn thay thế cùng gốc {base.number} "
                "— không xác định được bản hiệu lực"
            ),
            invoice_refs=srcs,
        )

    net_total, net_tax = _group_net(members)
    if repls:
        group_desc = (
            f"{repls[0].source_file} thay thế {base.number}"
        )
    else:
        group_desc = (
            f"gốc {base.number} + {len(adjs)} điều chỉnh → net "
            f"{net_total}"
        )

    # the ledger almost always keeps the ORIGINAL number; probe base
    # first, then each related doc's own key
    matches: list[LedgerEntry] = []
    for cand in (base, *repls, *adjs):
        matches = _free_books_at(
            by_key, cand.seller.mst, cand.serial, cand.number, consumed
        )
        if matches:
            break

    if len(matches) > 1:
        consumed.update(e.row_id for e in matches)
        return ReconRow(
            ReconStatus.DUPLICATE, src,
            (*srcs, *(f"book_row_{e.row_id}" for e in matches)),
            detail=f"{len(matches)} book rows share key",
            invoice_refs=srcs,
            book_refs=tuple(e.row_id for e in matches),
        )
    if not matches:
        return ReconRow(
            ReconStatus.MISSING_BOOK, src, srcs,
            detail=(
                f"nhóm {group_desc} không có dòng sổ kế toán"
            ),
            invoice_refs=srcs,
        )
    e = matches[0]
    consumed.add(e.row_id)
    bid = f"book_row_{e.row_id}"
    mismatch_cur = any(
        norm_currency(m.currency) != norm_currency(e.currency)
        for m in members
    )
    if mismatch_cur:
        return ReconRow(
            ReconStatus.NEEDS_REVIEW, src, (*srcs, bid),
            detail=(
                f"{group_desc}: currency differs vs book "
                f"{e.currency or '?'} — amounts not compared"
            ),
            invoice_refs=srcs, book_refs=(e.row_id,),
        )
    if e.total != net_total or e.tax != net_tax:
        return ReconRow(
            ReconStatus.AMOUNT_MISMATCH, src, (*srcs, bid),
            detail=(
                f"{group_desc}: net {net_total}/{net_tax} vs book "
                f"{e.total}/{e.tax}"
            ),
            invoice_refs=srcs, book_refs=(e.row_id,),
        )
    return ReconRow(
        ReconStatus.MATCHED, src, (*srcs, bid),
        detail=group_desc,
        invoice_refs=srcs, book_refs=(e.row_id,),
    )


def _orphan_row(
    inv: Invoice,
    books: list[LedgerEntry],
    by_key: dict[tuple[str, str, str], list[LedgerEntry]],
    consumed: set[str],
) -> ReconRow:
    """A related/superseded invoice whose counterpart is not in the
    batch — link whatever book row it explains, then NEEDS_REVIEW
    (a lone adjustment booked standalone still leaves the original
    unverifiable). A replacement whose ledger row sits at the ORIGINAL
    number with matching amounts is the one clean case: the ref is the
    bridge."""
    src = inv.source_file
    vn = _KIND_VN.get(inv.kind, inv.kind)
    matches = _book_probe(inv, books, by_key, consumed)
    bids = tuple(e.row_id for e in matches)

    if (
        inv.kind == "replacement"
        and inv.ref_number
        and len(matches) == 1
        and _norm_number(matches[0].number) == _norm_number(inv.ref_number)
    ):
        e = matches[0]
        if norm_currency(e.currency) != norm_currency(inv.currency):
            pass  # falls through to NEEDS_REVIEW below
        elif e.total == inv.total and e.tax == inv.tax:
            consumed.add(e.row_id)
            return ReconRow(
                ReconStatus.MATCHED, src,
                (src, f"book_row_{e.row_id}"),
                detail=(
                    f"hóa đơn thay thế {inv.number} — khớp sổ theo số "
                    f"gốc {inv.ref_number}"
                ),
                invoice_refs=(src,), book_refs=(e.row_id,),
            )

    if matches:
        consumed.update(bids)
        sources = (src, *(f"book_row_{b}" for b in bids))
    else:
        sources = (src,)
    if inv.kind in _DEAD_KINDS:
        detail = (
            f"hóa đơn {inv.number} đã {vn} nhưng hóa đơn xử lý không "
            "có trong lô — kiểm tra doanh số trùng/sai"
        )
    elif not inv.ref_number:
        detail = (
            f"hóa đơn {vn} {inv.number} không khai tham chiếu hóa đơn "
            "gốc (TTHDLQuan)"
        )
    else:
        detail = (
            f"hóa đơn {vn} {inv.number} tham chiếu gốc "
            f"{inv.ref_number} không có trong lô"
        )
    return ReconRow(
        ReconStatus.NEEDS_REVIEW, src, sources,
        detail=detail, invoice_refs=(src,), book_refs=bids,
    )


def reconcile(
    invoices: list[Invoice],
    books: list[LedgerEntry],
    day_tol: int = 3,
    expected_buyer_mst: str = "",
    ky: str = "",
) -> ReconResult:
    """Match invoices vs book entries. Duplicate book row_id = bad input.

    `expected_buyer_mst`/`ky` come from the task context
    (`mst_doanh_nghiep`, `kỳ`). A flagged invoice folds into
    NEEDS_REVIEW when it would otherwise be MATCHED; rows already in a
    failure status keep it and the reason is appended to `detail`."""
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

    # pass 0 — related-invoice grouping (hóa đơn điều chỉnh/thay thế):
    # a doc whose ref resolves to another invoice in the same batch
    # joins that invoice's group; the group is the matching unit so the
    # referenced original is never counted twice.
    by_src = {i.source_file: i for i in invoices}
    by_num: dict[tuple[str, str], list[Invoice]] = {}
    for i in invoices:
        by_num.setdefault(
            (i.seller.mst, _norm_number(i.number)), []
        ).append(i)
    group_root: dict[str, str] = {}   # member src -> base src
    for inv in invoices:
        if inv.kind not in _RELATED_KINDS or not inv.ref_number:
            continue
        if _norm_number(inv.ref_number) == _norm_number(inv.number):
            continue  # self-reference — the orphan path flags it
        cands = [
            i
            for i in by_num.get((inv.seller.mst,
                                 _norm_number(inv.ref_number)), ())
            if i.source_file != inv.source_file
        ]
        if not cands:
            continue
        root = cands[0]
        # chain: the ref target may itself be related (adj -> repl) —
        # resolve to the group root so chains land on the original
        while root.source_file in group_root:
            root = by_src[group_root[root.source_file]]
        group_root[inv.source_file] = root.source_file
    groups: dict[str, list[Invoice]] = {}
    for src_i, root_src in group_root.items():
        groups.setdefault(root_src, []).append(by_src[src_i])

    for inv in invoices:
        key = _key_inv(inv)
        src = inv.source_file
        if src in group_root:
            continue  # emitted inside its base's group row
        if src in groups:
            members = [inv, *groups[src]]
            for m in members:
                seen_inv_keys.add(_key_inv(m))
            result.rows.append(
                _group_row(inv, members, books, by_key, consumed)
            )
            continue
        if inv.kind in _RELATED_KINDS | _DEAD_KINDS:
            seen_inv_keys.add(key)
            result.rows.append(_orphan_row(inv, books, by_key, consumed))
            continue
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
            if norm_currency(e.currency) != norm_currency(inv.currency):
                # units differ — comparing digits across currencies is a
                # wrong match, not an amount mismatch
                result.rows.append(ReconRow(
                    ReconStatus.NEEDS_REVIEW, src, (src, bid),
                    detail=(f"currency differs: invoice "
                            f"{inv.currency or '?'} vs book "
                            f"{e.currency or '?'} — amounts not compared"),
                    invoice_refs=(src,), book_refs=(e.row_id,)))
            elif e.total != inv.total:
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
            if norm_currency(e.currency) != norm_currency(inv.currency):
                continue  # same-unit amounts only — cross-currency pairs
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

    # task-context flags (buyer MST / kỳ) + source provenance. Context
    # checks stay opt-in — empty context values disable them so headless
    # runs behave as before. Provenance is always on: an invoice without
    # MCCQT cannot be source-verified on-prem (no TCT portal lookup) —
    # the spec's RISKY_SUPPLIER tier ships as UNVERIFIED_SOURCE.
    ctx_on = bool(expected_buyer_mst.strip() or _parse_ky(ky))
    inv_by_src = {i.source_file: i for i in invoices}
    for i, row in enumerate(result.rows):
        refs = [
            inv_by_src[ref]
            for ref in row.invoice_refs
            if ref in inv_by_src
        ]
        flags: list[str] = []
        if ctx_on:
            for inv in refs:
                flags.extend(
                    _context_flags(inv, expected_buyer_mst.strip(), ky)
                )
        unverified = any(not (inv.mccqt or "").strip() for inv in refs)
        if not flags and not unverified:
            continue
        why = "; ".join(dict.fromkeys(flags))
        if row.status is ReconStatus.MATCHED:
            # precedence: NEEDS_REVIEW (hard anomaly) > UNVERIFIED_SOURCE;
            # a row carrying both keeps the stronger status and notes both
            if flags:
                detail = why + ("; " + _UNVERIFIED_NOTE if unverified else "")
                result.rows[i] = replace(
                    row, status=ReconStatus.NEEDS_REVIEW, detail=detail
                )
            else:
                result.rows[i] = replace(
                    row,
                    status=ReconStatus.UNVERIFIED_SOURCE,
                    detail=_UNVERIFIED_NOTE,
                )
        else:
            extra = "; ".join(
                b for b in (f"flag: {why}" if why else "",
                            _UNVERIFIED_NOTE if unverified else "")
                if b
            )
            detail = f"{row.detail}; {extra}" if row.detail else extra
            result.rows[i] = replace(row, detail=detail)

    return result
