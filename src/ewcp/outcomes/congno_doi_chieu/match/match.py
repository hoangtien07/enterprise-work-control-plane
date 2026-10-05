"""Match engine — đối chiếu công nợ 2 chiều (ta ↔ đối tác).

Deterministic joins only (spec 004 — no fuzzy/LLM):
- rows join on the normalized chứng từ key `norm_doc_key(doc_no)`; the
  doc number is the one thing both parties commit to writing identically.
- same key on both sides, 1:1 -> a pair row compared on currency, signed
  amount (mirror convention) and recording period; ours-only ->
  MISSING_COUNTERPARTY, theirs-only -> MISSING_OURS; a key repeated on
  ONE side -> every member DUPLICATE, the singleton on the other side
  NEEDS_REVIEW (ambiguous — nothing to guess against).
- every input line is consumed by exactly one result row (line_refs) —
  the seal's input_partition check enforces it.

Statuses (row vocabulary, spec 004 §Row status): MATCHED, AMOUNT_DIFF,
TIMING_DIFF, MISSING_COUNTERPARTY, MISSING_OURS, DUPLICATE,
CURRENCY_MISMATCH, NEEDS_REVIEW.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from enum import Enum

from ewcp.outcomes.invoice_recon.model import norm_currency

from ..model import (
    StatementRow,
    line_id,
    norm_doc_key,
    signed_amount,
)


class CongnoStatus(Enum):
    MATCHED = "MATCHED"
    AMOUNT_DIFF = "AMOUNT_DIFF"           # cùng chứng từ, khác số tiền
    TIMING_DIFF = "TIMING_DIFF"           # cùng chứng từ, khác kỳ ghi nhận
    MISSING_COUNTERPARTY = "MISSING_COUNTERPARTY"  # đối tác không ghi
    MISSING_OURS = "MISSING_OURS"         # ta không ghi — đối tác khai
    DUPLICATE = "DUPLICATE"               # một phía ghi trùng số CT
    CURRENCY_MISMATCH = "CURRENCY_MISMATCH"
    NEEDS_REVIEW = "NEEDS_REVIEW"


_FAIL_STATUSES = frozenset(
    {
        CongnoStatus.AMOUNT_DIFF,
        CongnoStatus.MISSING_COUNTERPARTY,
        CongnoStatus.MISSING_OURS,
        CongnoStatus.DUPLICATE,
        CongnoStatus.CURRENCY_MISMATCH,
    }
)
_WARN_STATUSES = frozenset(
    {
        CongnoStatus.TIMING_DIFF,
        CongnoStatus.NEEDS_REVIEW,
    }
)


@dataclass(frozen=True)
class MatchParams:
    """Bound run parameters — recorded on the result so the validators
    can prove the report was produced under the context it claims."""

    amount_tolerance: Decimal = Decimal("0")
    ky: str = ""
    partner_name: str = ""
    mst_doi_tac: str = ""
    cp_same_direction: bool = False

    def as_dict(self) -> dict:
        return {
            "amount_tolerance": str(self.amount_tolerance),
            "ky": self.ky,
            "partner_name": self.partner_name,
            "mst_doi_tac": self.mst_doi_tac,
            "cp_same_direction": self.cp_same_direction,
        }


@dataclass(frozen=True)
class CongnoRow:
    status: CongnoStatus
    severity: str                     # "info" | "warn" | "fail"
    source: str                       # stable row id in the report
    line_refs: tuple[str, ...] = ()   # consumed canonical input lines
    sources: tuple[str, ...] = ()     # input files this row covers
    detail: str = ""
    flags: tuple[str, ...] = ()
    doc_no: str = ""
    our_amount: Decimal | None = None   # signed, partner-owes-us frame
    cp_amount: Decimal | None = None
    our_period: str = ""
    cp_period: str = ""
    our_date: str = ""
    cp_date: str = ""
    currency: str = ""


@dataclass(frozen=True)
class CongnoResult:
    rows: tuple[CongnoRow, ...]
    verdict: str                      # pass | warn | fail
    params: MatchParams = field(default_factory=MatchParams)
    totals: dict = field(default_factory=dict)


# -- per-pair evaluation ----------------------------------------------------------


def eval_pair(
    ours_row: StatementRow,
    cp_row: StatementRow,
    p: MatchParams,
) -> tuple[CongnoStatus, tuple[str, ...], str, Decimal, Decimal]:
    """Flags + status + severity + the two signed amounts for one
    matched chứng từ pair — engine and amount_conservation validator
    share this, so the check re-derives rather than re-judges."""
    flags: list[str] = []
    our_signed = signed_amount(ours_row, "ours", p.cp_same_direction)
    cp_signed = signed_amount(cp_row, "cp", p.cp_same_direction)

    if norm_currency(ours_row.currency) != norm_currency(cp_row.currency):
        flags.append("currency_mismatch")
    if abs(our_signed - cp_signed) > p.amount_tolerance:
        flags.append("amount_diff")
    if (
        ours_row.period
        and cp_row.period
        and ours_row.period != cp_row.period
    ):
        flags.append("period_diff")
    if p.ky:
        if ours_row.period and ours_row.period != p.ky:
            flags.append("out_of_period")
        elif cp_row.period and cp_row.period != p.ky:
            flags.append("out_of_period")

    _ORDER = (
        ("currency_mismatch", CongnoStatus.CURRENCY_MISMATCH),
        ("amount_diff", CongnoStatus.AMOUNT_DIFF),
        ("period_diff", CongnoStatus.TIMING_DIFF),
    )
    status = next(
        (s for f, s in _ORDER if f in flags),
        CongnoStatus.NEEDS_REVIEW if flags else CongnoStatus.MATCHED,
    )
    severity = _severity(status)
    return status, tuple(dict.fromkeys(flags)), severity, our_signed, cp_signed


def _severity(status: CongnoStatus) -> str:
    if status in _FAIL_STATUSES:
        return "fail"
    if status is CongnoStatus.MATCHED:
        return "info"
    return "warn"


def _verdict(rows: list[CongnoRow]) -> str:
    if any(r.severity == "fail" for r in rows):
        return "fail"
    if any(r.severity == "warn" for r in rows):
        return "warn"
    return "pass"


# -- the engine ------------------------------------------------------------------


def run_match(
    ours: list[StatementRow],
    counterparty: list[StatementRow],
    params: MatchParams | None = None,
) -> CongnoResult:
    """Pairwise 1:1 deterministic match over the doc key."""
    params = params or MatchParams()
    rows: list[CongnoRow] = []

    def _groups(side_rows):
        g: dict[str, list[StatementRow]] = {}
        unnumbered: list[StatementRow] = []
        for r in side_rows:
            key = norm_doc_key(r.doc_no)
            if not r.doc_no.strip() or key == "0":
                unnumbered.append(r)
            else:
                g.setdefault(key, []).append(r)
        return g, unnumbered

    ours_g, ours_nr = _groups(ours)
    cp_g, cp_nr = _groups(counterparty)

    # --- unnumbered rows can't join anything --------------------------------
    for side, nr_rows in (("ours", ours_nr), ("cp", cp_nr)):
        for r in nr_rows:
            rows.append(
                CongnoRow(
                    status=CongnoStatus.NEEDS_REVIEW,
                    severity="warn",
                    source=f"nr:{side}:{r.source_file}:L{r.row_no}",
                    line_refs=(line_id(side, r),),
                    sources=(r.source_file,),
                    detail=(
                        f"{r.source_file} dòng {r.row_no}: thiếu số "
                        "chứng từ — không đối chiếu được"
                    ),
                    flags=("unnumbered",),
                    our_amount=(
                        signed_amount(r, "ours", params.cp_same_direction)
                        if side == "ours" else None
                    ),
                    cp_amount=(
                        signed_amount(r, "cp", params.cp_same_direction)
                        if side == "cp" else None
                    ),
                    our_period=r.period if side == "ours" else "",
                    cp_period=r.period if side == "cp" else "",
                    our_date=r.doc_date if side == "ours" else "",
                    cp_date=r.doc_date if side == "cp" else "",
                    currency=r.currency,
                )
            )

    # --- duplicate groups: same key repeated on ONE side --------------------
    def _dup_members(side, key, group):
        for r in group:
            peers = sorted(
                f"{x.source_file}:L{x.row_no}" for x in group if x is not r
            )
            rows.append(
                CongnoRow(
                    status=CongnoStatus.DUPLICATE,
                    severity="fail",
                    source=f"dup:{side}:{r.source_file}:L{r.row_no}",
                    line_refs=(line_id(side, r),),
                    sources=(r.source_file,),
                    detail=(
                        f"số chứng từ {r.doc_no} lặp {len(group)} lần "
                        f"trên bảng {'của ta' if side == 'ours' else 'đối tác'}"
                        f" — cùng nhóm: {', '.join(peers)}"
                    ),
                    flags=("duplicate",),
                    doc_no=r.doc_no,
                    our_amount=(
                        signed_amount(r, "ours", params.cp_same_direction)
                        if side == "ours" else None
                    ),
                    cp_amount=(
                        signed_amount(r, "cp", params.cp_same_direction)
                        if side == "cp" else None
                    ),
                    our_period=r.period if side == "ours" else "",
                    cp_period=r.period if side == "cp" else "",
                    our_date=r.doc_date if side == "ours" else "",
                    cp_date=r.doc_date if side == "cp" else "",
                    currency=r.currency,
                )
            )

    dup_ours = {k: g for k, g in ours_g.items() if len(g) > 1}
    dup_cp = {k: g for k, g in cp_g.items() if len(g) > 1}
    for key, group in sorted(dup_ours.items()):
        _dup_members("ours", key, group)
    for key, group in sorted(dup_cp.items()):
        _dup_members("cp", key, group)

    # --- pair / missing / ambiguous ----------------------------------------
    for key in sorted(set(ours_g) | set(cp_g)):
        o_group = ours_g.get(key, [])
        c_group = cp_g.get(key, [])
        if len(o_group) > 1 or len(c_group) > 1:
            # the dup side's members are already flagged; the singleton
            # on the honest side can't pair against an ambiguous group
            lone = o_group[0] if len(o_group) == 1 else (
                c_group[0] if len(c_group) == 1 else None
            )
            if lone is not None:
                side = "ours" if len(o_group) == 1 else "cp"
                rows.append(
                    CongnoRow(
                        status=CongnoStatus.NEEDS_REVIEW,
                        severity="warn",
                        source=f"amb:{side}:{lone.source_file}:L{lone.row_no}",
                        line_refs=(line_id(side, lone),),
                        sources=(lone.source_file,),
                        detail=(
                            f"{lone.doc_no}: phía "
                            f"{'đối tác' if side == 'ours' else 'của ta'} "
                            "ghi trùng số chứng từ — không pair được"
                        ),
                        flags=("ambiguous_match",),
                        doc_no=lone.doc_no,
                        our_amount=(
                            signed_amount(
                                lone, "ours", params.cp_same_direction
                            )
                            if side == "ours" else None
                        ),
                        cp_amount=(
                            signed_amount(
                                lone, "cp", params.cp_same_direction
                            )
                            if side == "cp" else None
                        ),
                        our_period=lone.period if side == "ours" else "",
                        cp_period=lone.period if side == "cp" else "",
                        our_date=lone.doc_date if side == "ours" else "",
                        cp_date=lone.doc_date if side == "cp" else "",
                        currency=lone.currency,
                    )
                )
            continue
        if not o_group:
            c = c_group[0]
            rows.append(
                CongnoRow(
                    status=CongnoStatus.MISSING_OURS,
                    severity="fail",
                    source=f"cp:{key}",
                    line_refs=(line_id("cp", c),),
                    sources=(c.source_file,),
                    detail=(
                        f"{c.doc_no}: đối tác ghi "
                        f"{signed_amount(c, 'cp', params.cp_same_direction)} "
                        f"{c.currency} — bảng của ta không có chứng từ này"
                    ),
                    flags=("missing_ours",),
                    doc_no=c.doc_no,
                    cp_amount=signed_amount(
                        c, "cp", params.cp_same_direction
                    ),
                    cp_period=c.period,
                    cp_date=c.doc_date,
                    currency=c.currency,
                )
            )
            continue
        if not c_group:
            o = o_group[0]
            rows.append(
                CongnoRow(
                    status=CongnoStatus.MISSING_COUNTERPARTY,
                    severity="fail",
                    source=f"ours:{key}",
                    line_refs=(line_id("ours", o),),
                    sources=(o.source_file,),
                    detail=(
                        f"{o.doc_no}: ta ghi "
                        f"{signed_amount(o, 'ours', params.cp_same_direction)} "
                        f"{o.currency} — đối tác không ghi chứng từ này"
                    ),
                    flags=("missing_counterparty",),
                    doc_no=o.doc_no,
                    our_amount=signed_amount(
                        o, "ours", params.cp_same_direction
                    ),
                    our_period=o.period,
                    our_date=o.doc_date,
                    currency=o.currency,
                )
            )
            continue
        o, c = o_group[0], c_group[0]
        status, flags, severity, our_signed, cp_signed = eval_pair(
            o, c, params
        )
        rows.append(
            CongnoRow(
                status=status,
                severity=severity,
                source=f"doc:{key}",
                line_refs=(line_id("ours", o), line_id("cp", c)),
                sources=tuple(
                    dict.fromkeys((o.source_file, c.source_file))
                ),
                detail=_pair_detail(o, c, status, our_signed, cp_signed),
                flags=flags,
                doc_no=o.doc_no,
                our_amount=our_signed,
                cp_amount=cp_signed,
                our_period=o.period,
                cp_period=c.period,
                our_date=o.doc_date,
                cp_date=c.doc_date,
                currency=o.currency,
            )
        )

    totals = {
        "ours": {
            "debit": sum((r.debit for r in ours), Decimal("0")),
            "credit": sum((r.credit for r in ours), Decimal("0")),
            "net": sum(
                (signed_amount(r, "ours", params.cp_same_direction)
                 for r in ours),
                Decimal("0"),
            ),
        },
        "counterparty": {
            "debit": sum((r.debit for r in counterparty), Decimal("0")),
            "credit": sum((r.credit for r in counterparty), Decimal("0")),
            "net": sum(
                (signed_amount(r, "cp", params.cp_same_direction)
                 for r in counterparty),
                Decimal("0"),
            ),
        },
    }
    totals["net_diff"] = totals["ours"]["net"] - totals["counterparty"]["net"]

    return CongnoResult(
        rows=tuple(rows), verdict=_verdict(rows), params=params,
        totals=totals,
    )


def _pair_detail(
    o: StatementRow, c: StatementRow,
    status: CongnoStatus, our_signed: Decimal, cp_signed: Decimal,
) -> str:
    """One-line VN explanation for the accountant review pane."""
    amt = f"ta {our_signed} / đối tác {cp_signed} {o.currency}"
    if status is CongnoStatus.MATCHED:
        return f"{o.doc_no}: khớp ({amt})"
    _LABELS = {
        CongnoStatus.CURRENCY_MISMATCH: "tiền tệ không đồng nhất",
        CongnoStatus.AMOUNT_DIFF: "số tiền chênh lệch",
        CongnoStatus.TIMING_DIFF: "khác kỳ ghi nhận",
        CongnoStatus.NEEDS_REVIEW: "cần xem xét",
    }
    extra = (
        f" — kỳ ta {o.period or '—'} / đối tác {c.period or '—'}"
        if status is CongnoStatus.TIMING_DIFF else ""
    )
    return f"{o.doc_no}: {_LABELS[status]} ({amt}{extra})"
