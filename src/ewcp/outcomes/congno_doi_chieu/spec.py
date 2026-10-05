"""congno_doi_chieu OutcomeSpec + golden-free contract validators.

Validators verify report-vs-input conservation — partition (every input
line covered exactly once), amount conservation (each pair row's
status/amounts and the two-side totals re-derived from the canonical
rows it consumed), verdict recompute (re-run the engine on canonical
inputs), traceability (recorded input hashes still match live bytes) —
they do NOT re-judge business calls the engine already made.

The spec is the whole pack contract (P0): routing, pipeline construction,
ask-back questions, disposition semantics and manifest checks all live
here — the API layer dispatches on these fields without knowing the pack
exists.
"""
from __future__ import annotations

import hashlib
import json
import re
from decimal import Decimal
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
    CongnoResult,
    CongnoStatus,
    MatchParams,
    eval_pair,
    run_match,
)
from .model import line_id, norm_doc_key, signed_amount

_KY_RE = re.compile(
    r"(\d{4})-(\d{1,2})|(\d{1,2})[/\-](\d{4})|"
    r"(?:tháng|kỳ|ky)\s*(\d{1,2})(?!\d)(?:\s*năm?\s*(\d{4}))?",
    re.IGNORECASE,
)
_MST_RE = re.compile(r"\b\d{10,13}\b")


def _extract_context(intent: str) -> dict:
    """ky/partner-MST pulled from free-text intent — 'đối chiếu công nợ
    kỳ 2025-09 với MST 0102345678' -> {'ky','mst_doi_tac'}. partner_name
    stays a form field (a regex guessing a company name writes garbage
    into the sealed context)."""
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
        ctx["mst_doi_tac"] = mst.group(0)
    return ctx


def _pipeline_factory(task, run_input: Path, out_parent: Path, run_id=None):
    from .pipeline import CongnoPipeline

    return CongnoPipeline(
        run_input / "our_statement",
        run_input / "counterparty_statement",
        out_parent,
        run_id=run_id,
        ky=task.context.get("ky", ""),
        partner_name=task.context.get("partner_name", ""),
        mst_doi_tac=task.context.get("mst_doi_tac", ""),
        amount_tolerance=float(
            task.context.get("amount_tolerance") or 0
        ),
        counterparty_same_direction=bool(
            task.context.get("counterparty_same_direction")
        ),
    )


def _ask_back(run, pipeline) -> list[HumanDecision]:
    """Decision specs per spec 004: exception rows (warn/fail) need a
    resolution path — accept the difference / hold the balance / fix and
    rerun; anomaly rows (NEEDS_REVIEW) only need a confirmation. Slugs
    are the dispatch key; labels are display text."""
    rows = pipeline.result.rows if pipeline.result else []
    n_exc = sum(1 for r in rows if r.severity in ("warn", "fail"))
    n_anom = sum(1 for r in rows if r.status is CongnoStatus.NEEDS_REVIEW)
    out: list[HumanDecision] = []
    if n_exc:
        out.append(
            HumanDecision(
                workrun_id=run.workrun_id,
                prompt=(
                    f"{n_exc} dòng công nợ lệch giữa hai phía "
                    "— xử lý thế nào?"
                ),
                options=(
                    DecisionOption(
                        "accept_difference",
                        "chấp nhận chênh lệch và trình duyệt",
                        # hold_exception effect — the run still seals,
                        # disposition recorded in context the seal binds
                        action="set_context",
                        context_patch={
                            "congno_disposed": True,
                            "congno_disposition": "accept_difference",
                        },
                    ),
                    DecisionOption(
                        "hold_balance",
                        "tạm giữ — chưa xác nhận số dư",
                        action="set_context",
                        context_patch={
                            "congno_disposed": True,
                            "congno_disposition": "hold_balance",
                        },
                    ),
                    DecisionOption(
                        "fix_statement_rerun",
                        "sửa bảng đối chiếu rồi chạy lại",
                        action="await_input",
                        follow_up_prompt=(
                            "Upload bảng đối chiếu đã sửa "
                            "(our_statement / counterparty_statement)"
                        ),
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
        "n_rows_ours": len(pipeline.ours),
        "n_rows_cp": len(pipeline.counterparty),
    }


VALIDATOR_VERSION = "congno:v1"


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
        amount_tolerance=Decimal(
            str(tc.get("amount_tolerance") or 0)
        ),
        ky=str(tc.get("ky") or ""),
        partner_name=str(tc.get("partner_name") or ""),
        mst_doi_tac=str(tc.get("mst_doi_tac") or ""),
        cp_same_direction=bool(tc.get("counterparty_same_direction")),
    )


def _recorded_hashes(out_dir) -> dict[tuple[str, str], str] | None:
    """(slot, file) -> sha256 recorded in the sealed
    congno_result.json — the report attests the bytes it ingested, so
    a post-run input edit breaks the binding instead of passing stale."""
    if out_dir is None:
        return None
    try:
        js = json.loads(
            (Path(out_dir) / "congno_result.json").read_text()
        )
        docs = js["inputs"]["documents"]
        return {(d["slot"], d["file"]): d["sha256"] for d in docs}
    except Exception:
        return None


def build_checks(
    canonicals: Mapping[str, object],
    result: CongnoResult,
    deliverables: tuple[Deliverable, ...] = (),
    context: CheckContext | None = None,
) -> list[StateCheck]:
    """G2 canonical signature: `canonicals` is the pipeline's slot-keyed
    input map ({"ours","counterparty"}); `context` carries the bound
    task context (tolerance, ky, disposition), input slot paths (re-hash
    live bytes) and the run's out_dir (recorded hashes)."""
    ours = list(canonicals.get("ours") or ())
    cp_rows = list(canonicals.get("counterparty") or ())
    context = context or CheckContext()
    params = _ctx_params(context)
    disposed = bool(context.task_context.get("congno_disposed"))

    ours_by_id = {line_id("ours", r): r for r in ours}
    cp_by_id = {line_id("cp", r): r for r in cp_rows}

    # --- input_partition: every input line consumed exactly once, and
    #     every consumed ref is a real input line. An empty input set can
    #     never produce a sealable report. ---
    expected = set(ours_by_id) | set(cp_by_id)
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

    # --- amount_conservation: re-derive each pair row's comparison from
    #     the canonical rows it consumed + the two-side totals. ---
    ac_ok = True
    ac_notes: list[str] = []
    if result.params.as_dict() != params.as_dict():
        ac_ok = False
        ac_notes.append(
            f"report params {result.params.as_dict()} != bound context "
            f"{params.as_dict()}"
        )
    for row in result.rows:
        o_refs = [r for r in row.line_refs if r.startswith("ours:")]
        c_refs = [r for r in row.line_refs if r.startswith("cp:")]
        for ref in row.line_refs:
            idx = ours_by_id if ref.startswith("ours:") else cp_by_id
            if ref not in idx:
                ac_ok = False
                ac_notes.append(f"{row.source}: unknown ref {ref}")
        # a pair row consumes exactly one ours + one cp line; all other
        # row shapes re-verify via verdict_recompute's engine re-run
        if not re.match(r"^doc:.+$", row.source):
            continue
        if len(o_refs) != 1 or len(c_refs) != 1:
            ac_ok = False
            ac_notes.append(
                f"{row.source}: pair row consuming {len(o_refs)} ours "
                f"+ {len(c_refs)} cp lines"
            )
            continue
        if o_refs[0] not in ours_by_id or c_refs[0] not in cp_by_id:
            # already flagged as an unknown ref above — nothing left
            # to re-derive against
            continue
        o, c = ours_by_id[o_refs[0]], cp_by_id[c_refs[0]]
        status, flags, severity, our_signed, cp_signed = eval_pair(
            o, c, params
        )
        if status is not row.status:
            ac_ok = False
            ac_notes.append(
                f"{row.source}: recorded {row.status.value} but inputs "
                f"re-derive {status.value}"
            )
        if set(flags) != set(row.flags):
            ac_ok = False
            ac_notes.append(
                f"{row.source}: recorded flags {sorted(row.flags)} != "
                f"re-derived {sorted(flags)}"
            )
        if severity != row.severity:
            ac_ok = False
            ac_notes.append(
                f"{row.source}: recorded severity {row.severity} != "
                f"re-derived {severity}"
            )
        if row.our_amount != our_signed or row.cp_amount != cp_signed:
            ac_ok = False
            ac_notes.append(
                f"{row.source}: recorded amounts "
                f"({row.our_amount},{row.cp_amount}) != re-derived "
                f"({our_signed},{cp_signed})"
            )
    # two-side totals — "ai nợ ai" must be derivable from the inputs,
    # not from whatever the report asserts
    want_totals = {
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
            "debit": sum((r.debit for r in cp_rows), Decimal("0")),
            "credit": sum((r.credit for r in cp_rows), Decimal("0")),
            "net": sum(
                (signed_amount(r, "cp", params.cp_same_direction)
                 for r in cp_rows),
                Decimal("0"),
            ),
        },
    }
    want_totals["net_diff"] = (
        want_totals["ours"]["net"] - want_totals["counterparty"]["net"]
    )
    for side in ("ours", "counterparty"):
        got = result.totals.get(side) or {}
        for col in ("debit", "credit", "net"):
            if got.get(col) != want_totals[side][col]:
                ac_ok = False
                ac_notes.append(
                    f"totals.{side}.{col}: recorded {got.get(col)} != "
                    f"re-derived {want_totals[side][col]}"
                )
    if result.totals.get("net_diff") != want_totals["net_diff"]:
        ac_ok = False
        ac_notes.append(
            f"totals.net_diff: recorded "
            f"{result.totals.get('net_diff')} != re-derived "
            f"{want_totals['net_diff']}"
        )
    ac_detail = json.dumps({"notes": ac_notes}, ensure_ascii=False)

    # --- verdict_recompute: re-run the engine on canonical inputs —
    #     the report's (source, status) multiset and verdict must be
    #     reproduced exactly. ---
    recomputed = run_match(ours, cp_rows, params)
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
            ("our_statement", r.source_file): r.source_sha256
            for r in ours
        }
        recorded.update(
            {
                ("counterparty_statement", r.source_file): r.source_sha256
                for r in cp_rows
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
        _check("amount_conservation", ac_ok, ac_detail),
        _check("verdict_recompute", vr_ok, vr_detail),
        _check(
            "traceability",
            tr_ok,
            tr_detail,
            evidence_hash=hashlib.sha256(inputs_canonical).hexdigest(),
        ),
        # outcome gate: a fail verdict cannot seal unless a human
        # dispositioned it (accept_difference / hold_balance —
        # recorded in congno_disposition).
        _check(
            "congno_outcome",
            result.verdict != "fail" or disposed,
            json.dumps(
                {
                    "verdict": result.verdict,
                    "disposed": disposed,
                    "disposition": context.task_context.get(
                        "congno_disposition"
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
    result: CongnoResult,
) -> StateCheck:
    """Re-verify exported artifacts: every deliverable re-hashes to its
    declared sha256; the result json's (source, status) multiset and its
    totals equal the in-memory result; doi_chieu.xlsx carries one row
    per result row."""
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
        if d.kind == "congno_json":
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
            want_totals = {
                side: {k: str(v) for k, v in cols.items()}
                for side, cols in result.totals.items()
                if side != "net_diff"
            }
            if disk.get("totals") != want_totals or disk.get(
                "net_diff"
            ) != str(result.totals.get("net_diff", "0")):
                ok = False
                notes.append(
                    f"{d.deliverable_id}: disk totals diverge from result"
                )
        elif d.kind == "doi_chieu_xlsx":
            try:
                from openpyxl import load_workbook

                ws = load_workbook(p, read_only=True)["doi_chieu"]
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
    outcome_type="congno_doi_chieu",
    required_checks=(
        "input_partition",
        "amount_conservation",
        "verdict_recompute",
        "traceability",
    ),
    description=(
        "Đối chiếu công nợ 2 chiều một kỳ: bảng của ta x bảng đối tác "
        "-> trạng thái từng chứng từ + số dư chênh lệch -> "
        "doi_chieu.xlsx + manifest."
    ),
    requires_inputs=(
        InputReq(
            "our_statement",
            ".xlsx,.csv",
            "Bảng đối chiếu công nợ của ta (xlsx/csv)",
            multiple=True,
        ),
        InputReq(
            "counterparty_statement",
            ".xlsx,.csv",
            "Bảng đối chiếu công nợ của đối tác (xlsx/csv)",
            multiple=True,
        ),
    ),
    route=RouteInfo(
        patterns=(
            r"công nợ|cong no|đối chiếu công nợ|bảng đối chiếu|"
            r"số dư đối tác|đối chiếu.*đối tác|ai nợ|reconcil",
        ),
        # above three_way (đối chiếu) but below dossier (hồ sơ)
        priority=7,
        label="đối chiếu công nợ 2 chiều với đối tác",
        example="đối chiếu công nợ với đối tác kỳ 2025-09",
        description=(
            "đối chiếu công nợ hai chiều: bảng của ta với bảng "
            "đối tác gửi"
        ),
        context_hint=(
            'Trích thêm "ky": "YYYY-MM" và "mst_doi_tac" '
            "(10-13 chữ số) khi yêu cầu nêu."
        ),
        context_keys=("ky", "mst_doi_tac"),
    ),
    extract_context=_extract_context,
    required_context=(),
    context_schema=(
        ContextField(
            "partner_name", label_vn="Tên đối tác (khách hàng/NCC)"
        ),
        ContextField("ky", label_vn="Kỳ đối chiếu (YYYY-MM, optional)"),
        ContextField("mst_doi_tac", label_vn="MST đối tác"),
        ContextField(
            "amount_tolerance",
            type="float",
            default=0.0,
            label_vn="Ngưỡng chênh lệch số tiền (đơn vị tiền)",
        ),
        ContextField(
            "counterparty_same_direction",
            type="bool",
            default=False,
            label_vn="Bảng đối tác ghi cùng chiều nợ/có với ta",
        ),
    ),
    intent_template="Đối chiếu công nợ 2 chiều với đối tác",
    pipeline_factory=_pipeline_factory,
    ask_back=_ask_back,
    build_checks=build_checks,
    summarize=_summarize,
    correction_prompt=(
        "Upload bảng đối chiếu đã sửa "
        "(our_statement / counterparty_statement)"
    ),
    result_basename="congno_result.json",
    # a disposition binds the attempt it answered — a fresh run re-earns it
    reset_context_keys=("congno_disposed", "congno_disposition"),
)
