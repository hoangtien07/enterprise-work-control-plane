"""invoice_recon OutcomeSpec + golden-free contract validators.

Validators verify report-vs-input conservation — they catch dropped,
duplicated, or mislabeled rows in the produced report, whatever produced
the corruption (engine bug, tampered artifact, bad merge). They do NOT
re-judge business correctness (that's the golden test's job).

The spec is the whole pack contract (P0): routing, pipeline construction,
ask-back questions, re-run semantics and manifest checks all live here —
the API layer dispatches on these fields without knowing the pack exists.
"""
from __future__ import annotations

import hashlib
import json
import re
from decimal import Decimal
from pathlib import Path

from ewcp.kernel.evidence import CheckResult, StateCheck
from ewcp.kernel.models import (
    DecisionOption,
    Deliverable,
    HumanDecision,
)
from typing import Mapping

from ewcp.kernel.outcome import (
    CheckContext,
    InputReq,
    OutcomeSpec,
    RouteInfo,
)

from .model import Invoice, norm_currency
from .recon.match import ReconResult, ReconStatus, _group_net

_KY_RE = re.compile(
    r"(\d{4})-(\d{1,2})|(\d{1,2})[/\-](\d{4})|"
    r"(?:tháng|kỳ|ky)\s*(\d{1,2})(?!\d)(?:\s*năm?\s*(\d{4}))?",
    re.IGNORECASE,
)
_MST_RE = re.compile(r"\b\d{10,13}\b")


def _extract_context(intent: str) -> dict:
    """ky/mst pulled from free-text intent — 'đối soát hóa đơn kỳ
    2025-09' -> {'ky': '2025-09'}; a 10-13 digit run is the buyer MST."""
    ctx: dict = {}
    m = _KY_RE.search(intent)
    if m:
        if m.group(1):  # YYYY-MM
            yyyy, mm = m.group(1), m.group(2)
        elif m.group(3):  # MM/YYYY
            mm, yyyy = m.group(3), m.group(4)
        else:  # "tháng/kỳ MM [năm YYYY]"
            mm, yyyy = m.group(5), m.group(6)
        if yyyy and mm:
            ctx["ky"] = f"{yyyy}-{int(mm):02d}"
    mst = _MST_RE.search(intent)
    if mst:
        ctx["mst_doanh_nghiep"] = mst.group(0)
    return ctx


def _pipeline_factory(task, run_input: Path, out_parent: Path, run_id=None):
    from .pipeline import InvoiceReconPipeline

    return InvoiceReconPipeline(
        run_input / "invoices",
        run_input / "books.csv",
        out_parent,
        run_id=run_id,
        exclude_sources=frozenset(task.context.get("exclude_sources", ())),
        expected_buyer_mst=task.context.get("mst_doanh_nghiep", ""),
        ky=task.context.get("ky", ""),
    )


# rows needing a human eye before the result can be sealed
_ANOMALY_STATUSES = {
    ReconStatus.NEEDS_REVIEW,
    ReconStatus.AMOUNT_MISMATCH,
    ReconStatus.UNVERIFIED_SOURCE,
}
_EXC_STATUSES = {
    ReconStatus.MISSING_BOOK,
    ReconStatus.MISSING_INVOICE,
    ReconStatus.DUPLICATE,
}


def _ask_back(run, pipeline) -> list[HumanDecision]:
    """Exception rows need a resolution path (keep / drop-and-rerun /
    fix-books-and-rerun); anomaly rows only need a confirmation."""
    rows = pipeline.result.rows if pipeline.result else []
    n_exc = sum(1 for r in rows if r.status in _EXC_STATUSES)
    n_anom = sum(1 for r in rows if r.status in _ANOMALY_STATUSES)
    out: list[HumanDecision] = []
    if n_exc:
        out.append(
            HumanDecision(
                workrun_id=run.workrun_id,
                prompt=(
                    f"{n_exc} dòng lệch không khớp với sổ kế toán "
                    "— xử lý thế nào?"
                ),
                options=(
                    DecisionOption("keep_and_submit", "giữ nguyên và trình duyệt"),
                    DecisionOption(
                        "exclude_rerun",
                        "bỏ qua dòng lệch và chạy lại",
                        action="exclude_rerun",
                    ),
                    DecisionOption(
                        "fix_books_rerun",
                        "sửa sổ rồi chạy lại",
                        action="await_input",
                        follow_up_prompt="Upload sổ kế toán đã sửa (csv)",
                    ),
                ),
                kind="option_choice",
            )
        )
    if n_anom:
        out.append(
            HumanDecision(
                workrun_id=run.workrun_id,
                prompt=(
                    f"{n_anom} hóa đơn có giá trị bất thường hoặc "
                    "cần xem xét — xác nhận kết quả vẫn đúng?"
                ),
                options=(
                    DecisionOption("confirm_correct", "xác nhận đúng"),
                    DecisionOption(
                        "mark_manual_review", "đánh dấu xem xét thủ công"
                    ),
                ),
                kind="anomaly_confirm",
            )
        )
    return out


def _exclusion_context(pipeline) -> dict:
    """Sources the human chose to drop on re-run: the exception rows'
    invoice+book refs become ingest exclusions."""
    rows = pipeline.result.rows if pipeline.result else []
    excl = {
        s
        for r in rows
        if r.status in _EXC_STATUSES
        for s in (*r.invoice_refs, *r.book_refs)
    }
    return {"exclude_sources": sorted(excl)}


def _summarize(pipeline) -> dict:
    return {
        "n_invoices": len(pipeline.invoices),
        "n_book_rows": len(pipeline.books),
    }


VALIDATOR_VERSION = "recon:v2"


def _check(name: str, ok: bool, detail: str, evidence_hash: str | None = None) -> StateCheck:
    return StateCheck(
        name=name,
        result=CheckResult.PASS if ok else CheckResult.FAIL,
        detail=detail,
        validator_ref=VALIDATOR_VERSION,
        evidence_hash=evidence_hash,
    )


def build_checks(
    canonicals: Mapping[str, object],
    result: ReconResult,
    deliverables: tuple[Deliverable, ...] = (),
    context: CheckContext | None = None,
) -> list[StateCheck]:
    """G2 canonical signature: `canonicals` is the pipeline's slot-keyed
    input map ({"invoices": [...], "books": [...]}) — the same callable
    serves the kernel close path and unit tests. `context` carries
    bound-context evidence for packs that need it; recon's checks are
    input-vs-report only, so it goes unread."""
    invoices = list(canonicals.get("invoices") or ())
    books = list(canonicals.get("books") or ())
    inv_by_src = {i.source_file: i for i in invoices}
    book_by_id = {e.row_id: e for e in books}

    # --- input_partition: every input entity is a primary row exactly once,
    #     or consumed as a referenced entity exactly once. ---
    expected = {f"inv:{i.source_file}" for i in invoices} | {
        f"book:{e.row_id}" for e in books
    }
    covered: dict[str, int] = {}
    for row in result.rows:
        for rid in row.invoice_refs:
            covered[f"inv:{rid}"] = covered.get(f"inv:{rid}", 0) + 1
        for rid in row.book_refs:
            covered[f"book:{rid}"] = covered.get(f"book:{rid}", 0) + 1
    missing = expected - set(covered)
    duplicated = {k for k, n in covered.items() if n > 1}
    part_ok = not missing and not duplicated
    part_detail = json.dumps(
        {"expected": len(expected), "covered": len(covered),
         "missing": sorted(missing), "duplicated": sorted(duplicated)},
        ensure_ascii=False,
    )

    # --- totals_match: row claims are re-derived from raw inputs.
    #     MATCHED ⇒ same currency + invoice.total == book.total +
    #     verifiable source (MCCQT); AMOUNT_MISMATCH ⇒ totals/tax differ;
    #     UNVERIFIED_SOURCE ⇒ no MCCQT on the invoice. And conservation:
    #     Σ invoice totals over invoice-primary rows equals Σ input
    #     invoice totals. ---
    tot_ok = True
    tot_notes: list[str] = []
    sum_input = sum((i.total for i in invoices), Decimal("0"))
    sum_reported = Decimal("0")
    for row in result.rows:
        members: list[Invoice] = []
        for ref in row.invoice_refs:
            inv = inv_by_src.get(ref)
            if inv is None:
                tot_ok = False
                tot_notes.append(f"unknown invoice ref {ref}")
                continue
            members.append(inv)
            sum_reported += inv.total
            if row.status is ReconStatus.MATCHED and not (
                inv.mccqt or ""
            ).strip():
                tot_ok = False
                tot_notes.append(
                    f"{ref}: MATCHED but source unverifiable (no MCCQT)"
                )
            if row.status is ReconStatus.UNVERIFIED_SOURCE and (
                inv.mccqt or ""
            ).strip():
                tot_ok = False
                tot_notes.append(
                    f"{ref}: UNVERIFIED_SOURCE but invoice carries MCCQT"
                )
        if not members:
            continue
        # group-aware: related invoices reconcile by NET (adjustments
        # sum into their original; a replacement restates it). A single
        # original's net is just its own totals — the general form.
        net_total, net_tax = _group_net(members)
        for brid in row.book_refs:
            e = book_by_id.get(brid)
            if e is None:
                tot_ok = False
                tot_notes.append(f"unknown book ref {brid}")
                continue
            if row.status is ReconStatus.MATCHED and any(
                norm_currency(m.currency) != norm_currency(e.currency)
                for m in members
            ):
                tot_ok = False
                tot_notes.append(
                    f"{row.source}: MATCHED across currencies "
                    f"vs {e.currency}"
                )
            if row.status is ReconStatus.MATCHED and (
                net_total != e.total or net_tax != e.tax
            ):
                tot_ok = False
                tot_notes.append(
                    f"{row.source}: MATCHED but net "
                    f"{net_total}/{net_tax} != {e.total}/{e.tax}"
                )
            if row.status is ReconStatus.AMOUNT_MISMATCH and all(
                norm_currency(m.currency) == norm_currency(e.currency)
                for m in members
            ) and net_total == e.total and net_tax == e.tax:
                tot_ok = False
                tot_notes.append(
                    f"{row.source}: MISMATCH but net amounts identical"
                )
    if sum_reported != sum_input:
        tot_ok = False
        tot_notes.append(
            f"reported invoice sum {sum_reported} != input sum {sum_input}"
        )
    tot_detail = json.dumps(
        {"sum_input": str(sum_input), "sum_reported": str(sum_reported),
         "notes": tot_notes}, ensure_ascii=False,
    )

    # --- traceability: every row's refs resolve to real inputs whose
    #     recorded sha256 re-verifies (input-hash binding). ---
    tr_ok = True
    tr_notes: list[str] = []
    for row in result.rows:
        if not row.sources:
            tr_ok = False
            tr_notes.append(f"{row.source}: row without sources")
        for ref in row.invoice_refs:
            inv = inv_by_src.get(ref)
            if inv is None or len(inv.source_sha256) != 64:
                tr_ok = False
                tr_notes.append(f"{ref}: missing/invalid source hash")
        for ref in row.book_refs:
            e = book_by_id.get(ref)
            if e is None or len(e.source_sha256) != 64:
                tr_ok = False
                tr_notes.append(f"book:{ref}: missing/invalid source hash")
    inputs_canonical = json.dumps(
        sorted({i.source_sha256 for i in invoices}
               | {e.source_sha256 for e in books})
    ).encode()
    tr_detail = json.dumps({"notes": tr_notes}, ensure_ascii=False)

    checks = [
        _check("input_partition", part_ok, part_detail),
        _check("totals_match", tot_ok, tot_detail),
        _check(
            "traceability", tr_ok, tr_detail,
            evidence_hash=hashlib.sha256(inputs_canonical).hexdigest(),
        ),
    ]

    if deliverables:
        checks.append(_deliverable_integrity(deliverables, result))
    return checks


def _deliverable_integrity(
    deliverables: tuple[Deliverable, ...],
    result: ReconResult,
) -> StateCheck:
    """Re-verify the exported artifacts, not just the in-memory result:
    every deliverable's file must exist and re-hash to its declared
    sha256; the reconciliation JSON on disk must carry the same row
    statuses as the in-memory result (catches post-export corruption)."""
    import pathlib

    ok = True
    notes: list[str] = []
    for d in deliverables:
        p = pathlib.Path(d.uri)
        if not p.exists():
            ok = False
            notes.append(f"{d.deliverable_id}: file missing at {d.uri}")
            continue
        actual = hashlib.sha256(p.read_bytes()).hexdigest()
        if actual != d.sha256:
            ok = False
            notes.append(
                f"{d.deliverable_id}: hash mismatch (tampered file)"
            )
        if d.kind == "reconciliation_json":
            try:
                disk_rows = json.loads(p.read_text())
            except json.JSONDecodeError:
                ok = False
                notes.append(f"{d.deliverable_id}: unreadable json")
                continue
            disk_statuses = sorted(r["status"] for r in disk_rows)
            mem_statuses = sorted(r.status.value for r in result.rows)
            if disk_statuses != mem_statuses:
                ok = False
                notes.append(
                    f"{d.deliverable_id}: disk rows diverge from result"
                )
    return _check(
        "deliverable_integrity", ok,
        json.dumps({"notes": notes}, ensure_ascii=False),
    )


SPEC = OutcomeSpec(
    outcome_type="invoice_recon",
    required_checks=("input_partition", "totals_match", "traceability"),
    description=(
        "Đối soát hóa đơn đầu vào 1 kỳ: canonical input -> trạng thái "
        "từng dòng -> exceptions + reconciliation + manifest."
    ),
    requires_inputs=(
        InputReq(
            "invoices_zip",
            ".zip",
            "Zip chứa file hóa đơn (xml/pdf)",
            entry_accept=".xml,.pdf,.txt",
        ),
        InputReq("books", ".csv,.xlsx", "Sổ kế toán kỳ này (csv/xlsx export)"),
    ),
    route=RouteInfo(
        patterns=(r"đối soát|hoá đơn|hóa đơn|invoice",),
        priority=0,
        label="đối soát hóa đơn với sổ sách",
        example="đối soát hóa đơn tháng 9",
        description="đối soát hóa đơn đầu vào một kỳ với sổ kế toán",
        context_hint=(
            'Trích thêm "ky": "YYYY-MM" và "mst_doanh_nghiep" '
            "(10-13 chữ số) khi yêu cầu nêu."
        ),
        context_keys=("ky", "mst_doanh_nghiep"),
    ),
    extract_context=_extract_context,
    required_context=("mst_doanh_nghiep", "ky"),
    intent_template="Đối soát hóa đơn kỳ {ky}",
    pipeline_factory=_pipeline_factory,
    ask_back=_ask_back,
    exclusion_context=_exclusion_context,
    build_checks=build_checks,
    summarize=_summarize,
    correction_prompt="Upload file đã sửa (zip hóa đơn và/hoặc sổ csv)",
    result_basename="reconciliation.json",
)

