"""three_way_match OutcomeSpec + golden-free contract validators.

Validators verify report-vs-input conservation — partition (every input
line covered exactly once), line conservation (each PO-line row's
quantities/status re-derived from the canonical lines it consumed),
verdict recompute (re-run the engine on canonical inputs), traceability
(recorded input hashes still match live bytes) — they do NOT re-judge
business calls the engine already made.

The spec is the whole pack contract (P0): routing, pipeline construction,
ask-back questions, disposition semantics and manifest checks all live
here — the API layer dispatches on these fields without knowing the pack
exists.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Mapping

from ewcp.kernel.evidence import CheckResult, StateCheck
from ewcp.kernel.models import (
    DecisionOption,
    Deliverable,
    HumanDecision,
)
from ewcp.kernel.outcome import (
    CheckContext,
    ContextField,
    InputReq,
    OutcomeSpec,
    RouteInfo,
)

from .match.match import (
    MatchParams,
    MatchResult,
    MatchStatus,
    aggs_for_line,
    eval_status,
    run_match,
)
from .model import inv_line_id, po_line_id, rcpt_line_id

_KY_RE = re.compile(
    r"(\d{4})-(\d{1,2})|(\d{1,2})[/\-](\d{4})|"
    r"(?:tháng|kỳ|ky)\s*(\d{1,2})(?!\d)(?:\s*năm?\s*(\d{4}))?",
    re.IGNORECASE,
)
_MST_RE = re.compile(r"\b\d{10,13}\b")


def _extract_context(intent: str) -> dict:
    """ky/mst pulled from free-text intent."""
    ctx: dict = {}
    m = _KY_RE.search(intent)
    if m:
        if m.group(1):
            yyyy, mm = m.group(1), m.group(2)
        elif m.group(3):
            mm, yyyy = m.group(3), m.group(4)
        else:
            mm, yyyy = m.group(5), m.group(6)
        if yyyy and mm:
            ctx["ky"] = f"{yyyy}-{int(mm):02d}"
    mst = _MST_RE.search(intent)
    if mst:
        ctx["mst_doanh_nghiep"] = mst.group(0)
    return ctx


def _pipeline_factory(task, run_input: Path, out_parent: Path, run_id=None):
    from .pipeline import ThreeWayMatchPipeline

    return ThreeWayMatchPipeline(
        run_input / "po_files",
        run_input / "invoices",
        run_input / "receipts",
        out_parent,
        run_id=run_id,
        qty_tolerance_pct=float(
            task.context.get("qty_tolerance_pct") or 0
        ),
        price_tolerance_pct=float(
            task.context.get("price_tolerance_pct") or 0
        ),
        invoice_lead_days=int(task.context.get("invoice_lead_days") or 0),
        expected_buyer_mst=task.context.get("mst_doanh_nghiep", ""),
        ky=task.context.get("ky", ""),
    )


def _ask_back(run, pipeline) -> list[HumanDecision]:
    """Decision specs per spec 003: exception rows need a resolution path
    (accept / hold / fix-and-rerun), NO_PO docs need PO-or-proceed,
    anomaly rows only need a confirmation. Slugs are the dispatch key;
    labels are display text."""
    rows = pipeline.result.rows if pipeline.result else []
    n_exc = sum(1 for r in rows if r.severity in ("warn", "fail"))
    n_no_po = sum(1 for r in rows if r.status is MatchStatus.NO_PO)
    n_anom = sum(1 for r in rows if r.status is MatchStatus.NEEDS_REVIEW)
    out: list[HumanDecision] = []
    if n_exc:
        out.append(
            HumanDecision(
                workrun_id=run.workrun_id,
                prompt=(
                    f"{n_exc} dòng lệch 3 chiều cần xử lý trước khi "
                    "duyệt thanh toán — xử lý thế nào?"
                ),
                options=(
                    DecisionOption(
                        "accept_variance",
                        "chấp nhận lệch và trình duyệt",
                        # hold_exception effect — the run still seals,
                        # disposition recorded in context the seal binds
                        action="set_context",
                        context_patch={
                            "match_disposed": True,
                            "match_disposition": "accept_variance",
                        },
                    ),
                    DecisionOption(
                        "hold_payment",
                        "tạm giữ thanh toán các dòng lệch",
                        action="set_context",
                        context_patch={
                            "match_disposed": True,
                            "match_disposition": "hold_payment",
                        },
                    ),
                    DecisionOption(
                        "fix_inputs_rerun",
                        "sửa chứng từ rồi chạy lại",
                        action="await_input",
                        follow_up_prompt=(
                            "Upload chứng từ đã sửa "
                            "(po_files / invoices_zip / receipts)"
                        ),
                    ),
                ),
                kind="option_choice",
            )
        )
    if n_no_po:
        out.append(
            HumanDecision(
                workrun_id=run.workrun_id,
                prompt=(
                    f"{n_no_po} chứng từ không tham chiếu PO nào trong "
                    "đợt — xử lý thế nào?"
                ),
                options=(
                    DecisionOption(
                        "provide_po_rerun",
                        "bổ sung PO rồi chạy lại",
                        action="await_input",
                        follow_up_prompt=(
                            "Upload lại file PO gồm PO bổ sung (po_files)"
                        ),
                    ),
                    DecisionOption(
                        "flag_no_po_proceed",
                        "ghi nhận không-PO, trình duyệt",
                        action="set_context",
                        context_patch={
                            "match_disposed": True,
                            "match_disposition": "flag_no_po_proceed",
                        },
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
                    f"{n_anom} dòng cần xem xét thủ công — xác nhận "
                    "kết quả vẫn đúng?"
                ),
                options=(
                    DecisionOption("confirm_accurate", "xác nhận đúng"),
                    DecisionOption(
                        "flag_manual_review", "đánh dấu xem xét thủ công"
                    ),
                ),
                kind="anomaly_confirm",
            )
        )
    return out


def _summarize(pipeline) -> dict:
    return {
        "n_pos": len(pipeline.pos),
        "n_receipts": len(pipeline.receipts),
        "n_invoices": len(pipeline.invoices),
    }


VALIDATOR_VERSION = "twm:v1"


def _check(
    name: str, ok: bool, detail: str, evidence_hash: str | None = None
) -> StateCheck:
    return StateCheck(
        name=name,
        result=CheckResult.PASS if ok else CheckResult.FAIL,
        detail=detail,
        validator_ref=VALIDATOR_VERSION,
        evidence_hash=evidence_hash,
    )


def _ctx_params(context: CheckContext) -> MatchParams:
    """The match parameters as bound to this attempt's task context —
    what the pipeline ran under (and what the report must claim)."""
    tc = context.task_context
    return MatchParams(
        qty_tolerance_pct=float(tc.get("qty_tolerance_pct") or 0),
        price_tolerance_pct=float(tc.get("price_tolerance_pct") or 0),
        invoice_lead_days=int(tc.get("invoice_lead_days") or 0),
        buyer_mst=str(tc.get("mst_doanh_nghiep") or ""),
        ky=str(tc.get("ky") or ""),
    )


def _recorded_hashes(out_dir) -> dict[tuple[str, str], str] | None:
    """(slot, file) -> sha256 recorded in the sealed
    three_way_result.json — the report attests the bytes it ingested, so
    a post-run input edit breaks the binding instead of passing stale."""
    if out_dir is None:
        return None
    try:
        js = json.loads(
            (Path(out_dir) / "three_way_result.json").read_text()
        )
        docs = js["inputs"]["documents"]
        return {(d["slot"], d["file"]): d["sha256"] for d in docs}
    except Exception:
        return None


def build_checks(
    canonicals: Mapping[str, object],
    result: MatchResult,
    deliverables: tuple[Deliverable, ...] = (),
    context: CheckContext | None = None,
) -> list[StateCheck]:
    """G2 canonical signature: `canonicals` is the pipeline's slot-keyed
    input map ({"pos","receipts","invoices"}); `context` carries the
    bound task context (tolerances, mst, ky, disposition), input slot
    paths (re-hash live bytes) and the run's out_dir (recorded hashes)."""
    pos = list(canonicals.get("pos") or ())
    receipts = list(canonicals.get("receipts") or ())
    invoices = list(canonicals.get("invoices") or ())
    context = context or CheckContext()
    params = _ctx_params(context)
    disposed = bool(context.task_context.get("match_disposed"))

    # canonical line-id indexes
    po_by_id = {
        po_line_id(po, i): (po, i)
        for po in pos
        for i in range(len(po.lines))
    }
    rc_by_id = {
        rcpt_line_id(gr, i): (gr, i)
        for gr in receipts
        for i in range(len(gr.lines))
    }
    iv_by_id = {
        inv_line_id(inv, i): (inv, i)
        for inv in invoices
        for i in range(len(inv.lines))
    }

    # --- input_partition: every input line consumed exactly once, and
    #     every consumed ref is a real input line. An empty input set can
    #     never produce a sealable report. ---
    expected = set(po_by_id) | set(rc_by_id) | set(iv_by_id)
    covered: dict[str, int] = {}
    for row in result.rows:
        for ref in row.line_refs:
            covered[ref] = covered.get(ref, 0) + 1
    missing = expected - set(covered)
    unknown = set(covered) - expected
    duplicated = {k for k, n in covered.items() if n > 1}
    part_ok = bool(expected) and not missing and not unknown and not duplicated
    part_detail = json.dumps(
        {
            "expected": len(expected),
            "covered": len(covered),
            "missing": sorted(missing),
            "unknown": sorted(unknown),
            "duplicated": sorted(duplicated),
        },
        ensure_ascii=False,
    )

    # --- line_conservation: re-derive each PO-line row's quantities and
    #     status from the canonical lines it consumed; doc rows resolve
    #     their refs (semantics re-covered by verdict_recompute). ---
    lc_ok = True
    lc_notes: list[str] = []
    if result.params.as_dict() != params.as_dict():
        lc_ok = False
        lc_notes.append(
            f"report params {result.params.as_dict()} != bound context "
            f"{params.as_dict()}"
        )
    for row in result.rows:
        po_refs = [r for r in row.line_refs if r.startswith("po:")]
        rc_refs = [r for r in row.line_refs if r.startswith("rcpt:")]
        iv_refs = [r for r in row.line_refs if r.startswith("inv:")]
        for ref in row.line_refs:
            idx = (
                po_by_id if ref.startswith("po:")
                else rc_by_id if ref.startswith("rcpt:")
                else iv_by_id
            )
            if ref not in idx:
                lc_ok = False
                lc_notes.append(f"{row.source}: unknown ref {ref}")
        # a PO-line row is identified by its source `po:{po_no}:L{n}`;
        # doc rows (po:file:po_no, inv:file[:Ln], rcpt:file:doc[:Ln])
        # carry po refs only for dormant-PO consumption — no 3-way line
        # to conserve. Only the source shape separates them: a dormant
        # PO with exactly one line also has one po ref.
        if not re.match(r"^po:.+:L\d+$", row.source):
            continue
        if len(po_refs) != 1:
            lc_ok = False
            lc_notes.append(
                f"{row.source}: line row consuming {len(po_refs)} "
                "po lines"
            )
            continue
        po, j = po_by_id[po_refs[0]]
        rcpts = [rc_by_id[r] for r in rc_refs if r in rc_by_id]
        invs = [iv_by_id[r] for r in iv_refs if r in iv_by_id]
        a = aggs_for_line(po, j, rcpts, invs, params)
        status, flags, severity = eval_status(a, params)
        if status is not row.status:
            lc_ok = False
            lc_notes.append(
                f"{row.source}: recorded {row.status.value} but inputs "
                f"re-derive {status.value}"
            )
        if set(flags) != set(row.flags):
            lc_ok = False
            lc_notes.append(
                f"{row.source}: recorded flags {sorted(row.flags)} != "
                f"re-derived {sorted(flags)}"
            )
        if severity != row.severity:
            lc_ok = False
            lc_notes.append(
                f"{row.source}: recorded severity {row.severity} != "
                f"re-derived {severity}"
            )
        if (
            row.ordered_qty != a.ordered_qty
            or row.received_qty != a.received_qty
            or row.invoiced_qty != a.invoiced_qty
            or (invs and row.invoiced_amount != a.invoiced_amount)
        ):
            lc_ok = False
            lc_notes.append(
                f"{row.source}: recorded quantities "
                f"({row.ordered_qty},{row.received_qty},"
                f"{row.invoiced_qty},{row.invoiced_amount}) != "
                f"re-derived ({a.ordered_qty},{a.received_qty},"
                f"{a.invoiced_qty},{a.invoiced_amount})"
            )
    lc_detail = json.dumps({"notes": lc_notes}, ensure_ascii=False)

    # --- verdict_recompute: re-run the engine on canonical inputs —
    #     the report's (source, status) multiset and verdict must be
    #     reproduced exactly. ---
    recomputed = run_match(pos, receipts, invoices, params)
    r_rows = sorted((r.source, r.status.value) for r in result.rows)
    c_rows = sorted((r.source, r.status.value) for r in recomputed.rows)
    vr_ok = r_rows == c_rows and result.verdict == recomputed.verdict
    vr_detail = json.dumps(
        {
            "reported_verdict": result.verdict,
            "recomputed_verdict": recomputed.verdict,
            "status_mismatches": sorted(
                set(r_rows) ^ set(c_rows)
            )[:50],
        },
        ensure_ascii=False,
    )

    # --- traceability: every row names real input files; recorded
    #     hashes are well-formed and (when slot dirs are supplied) still
    #     match the bytes on disk. ---
    tr_ok = True
    tr_notes: list[str] = []
    recorded = _recorded_hashes(context.out_dir)
    if recorded is None:
        recorded = {
            ("po_files", po.source_file): po.source_sha256 for po in pos
        }
        recorded.update(
            {
                ("invoices", i.source_file): i.source_sha256
                for i in invoices
            }
        )
        recorded.update(
            {
                ("receipts", g.source_file): g.source_sha256
                for g in receipts
            }
        )
    recorded_files = {f for (_slot, f) in recorded}
    for row in result.rows:
        if not row.sources:
            tr_ok = False
            tr_notes.append(f"{row.source}: row without sources")
        for s in row.sources:
            if s not in recorded_files:
                tr_ok = False
                tr_notes.append(
                    f"{row.source}: source {s} not among inputs"
                )
    for (slot, fname), expected_sha in sorted(recorded.items()):
        if len(expected_sha) != 64:
            tr_ok = False
            tr_notes.append(f"{slot}/{fname}: invalid source hash")
            continue
        slot_dir = context.input_paths.get(slot)
        if slot_dir is None:
            continue
        fp = Path(slot_dir) / fname
        try:
            actual = hashlib.sha256(fp.read_bytes()).hexdigest()
        except OSError:
            tr_ok = False
            tr_notes.append(f"{slot}/{fname}: input missing on disk")
            continue
        if actual != expected_sha:
            tr_ok = False
            tr_notes.append(f"{slot}/{fname}: input changed since ingest")
    inputs_canonical = json.dumps(sorted(recorded.values())).encode()
    tr_detail = json.dumps({"notes": tr_notes}, ensure_ascii=False)

    checks = [
        _check("input_partition", part_ok, part_detail),
        _check("line_conservation", lc_ok, lc_detail),
        _check("verdict_recompute", vr_ok, vr_detail),
        _check(
            "traceability",
            tr_ok,
            tr_detail,
            evidence_hash=hashlib.sha256(inputs_canonical).hexdigest(),
        ),
        # outcome gate: a fail verdict cannot seal unless a human
        # dispositioned it (accept_variance / hold_payment /
        # flag_no_po_proceed — recorded in match_disposition).
        _check(
            "match_outcome",
            result.verdict != "fail" or disposed,
            json.dumps(
                {
                    "verdict": result.verdict,
                    "disposed": disposed,
                    "disposition": context.task_context.get(
                        "match_disposition"
                    ),
                },
                ensure_ascii=False,
            ),
        ),
    ]
    if deliverables:
        checks.append(_deliverable_integrity(deliverables, result))
    return checks


def _deliverable_integrity(
    deliverables: tuple[Deliverable, ...],
    result: MatchResult,
) -> StateCheck:
    """Re-verify exported artifacts: every deliverable re-hashes to its
    declared sha256; the result json's (source, status) multiset equals
    the in-memory result; matching.xlsx carries one row per match row."""
    ok = True
    notes: list[str] = []
    for d in deliverables:
        p = Path(d.uri)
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
        if d.kind == "three_way_json":
            try:
                disk = json.loads(p.read_text())
            except json.JSONDecodeError:
                ok = False
                notes.append(f"{d.deliverable_id}: unreadable json")
                continue
            disk_rows = sorted(
                (r["source"], r["status"]) for r in disk["rows"]
            )
            mem_rows = sorted(
                (r.source, r.status.value) for r in result.rows
            )
            if disk_rows != mem_rows:
                ok = False
                notes.append(
                    f"{d.deliverable_id}: disk rows diverge from result"
                )
        elif d.kind == "matching_xlsx":
            try:
                from openpyxl import load_workbook

                ws = load_workbook(p, read_only=True)["matching"]
                n_rows = sum(1 for _ in ws.iter_rows()) - 1  # minus header
            except Exception:
                ok = False
                notes.append(f"{d.deliverable_id}: unreadable xlsx")
                continue
            if n_rows != len(result.rows):
                ok = False
                notes.append(
                    f"{d.deliverable_id}: {n_rows} xlsx rows != "
                    f"{len(result.rows)} result rows"
                )
    return _check(
        "deliverable_integrity",
        ok,
        json.dumps({"notes": notes}, ensure_ascii=False),
    )


SPEC = OutcomeSpec(
    outcome_type="three_way_match",
    required_checks=(
        "input_partition",
        "line_conservation",
        "verdict_recompute",
        "traceability",
    ),
    description=(
        "Đối chiếu 3 chiều một đợt mua hàng: PO x phiếu nhận x hóa đơn "
        "NCC -> trạng thái từng dòng PO -> exceptions + matching.xlsx "
        "+ manifest."
    ),
    requires_inputs=(
        InputReq(
            "po_files",
            ".pdf,.xlsx,.csv",
            "Đơn đặt hàng / hợp đồng mua (pdf/xlsx/csv)",
            multiple=True,
        ),
        InputReq(
            "invoices_zip",
            ".zip",
            "Zip chứa hóa đơn GTGT nhà cung cấp (xml)",
            entry_accept=".xml,.pdf,.txt",
        ),
        InputReq(
            "receipts",
            ".xlsx,.csv",
            "Phiếu nhập kho / biên bản giao nhận (xlsx/csv)",
            required=False,
            multiple=True,
            # optional-but-flagged: a run without receipts is the classic
            # invoice-without-goods fraud case — flag it, don't block
            on_missing="flag",
            missing_flag="NO_RECEIPT",
        ),
    ),
    route=RouteInfo(
        patterns=(
            r"đối chiếu|three.?way|ba\s*chiều|đơn đặt hàng|purchase order"
            r"|phiếu nhập|phiếu nhận|nhập kho|\bpo\b",
        ),
        # above recon (hóa đơn) but below dossier (hồ sơ chứng từ)
        priority=5,
        label="đối chiếu 3 chiều PO x phiếu nhận x hóa đơn",
        example="đối chiếu 3 chiều PO với phiếu nhận kho và hóa đơn",
        description=(
            "đối chiếu đơn đặt hàng, phiếu nhận kho và hóa đơn nhà "
            "cung cấp"
        ),
        context_hint=(
            'Trích thêm "mst_doanh_nghiep" (10-13 chữ số) và '
            '"ky": "YYYY-MM" khi yêu cầu nêu.'
        ),
        context_keys=("mst_doanh_nghiep", "ky"),
    ),
    extract_context=_extract_context,
    required_context=("mst_doanh_nghiep",),
    context_schema=(
        ContextField(
            "mst_doanh_nghiep",
            required=True,
            label_vn="MST bên mua (doanh nghiệp)",
        ),
        ContextField("ky", label_vn="Kỳ đối chiếu (YYYY-MM, optional)"),
        ContextField(
            "qty_tolerance_pct",
            type="float",
            default=0.0,
            label_vn="Ngưỡng chênh lệch số lượng (%)",
        ),
        ContextField(
            "price_tolerance_pct",
            type="float",
            default=0.0,
            label_vn="Ngưỡng chênh lệch đơn giá (%)",
        ),
        ContextField(
            "invoice_lead_days",
            type="int",
            default=0,
            label_vn="Số ngày hóa đơn được phép trước nhận hàng",
        ),
    ),
    intent_template="Đối chiếu 3 chiều đợt mua hàng (MST {mst_doanh_nghiep})",
    pipeline_factory=_pipeline_factory,
    ask_back=_ask_back,
    build_checks=build_checks,
    summarize=_summarize,
    correction_prompt=(
        "Upload chứng từ đã sửa (po_files / invoices_zip / receipts)"
    ),
    result_basename="three_way_result.json",
    # a disposition binds the attempt it answered — a fresh run re-earns it
    reset_context_keys=("match_disposed", "match_disposition"),
)
