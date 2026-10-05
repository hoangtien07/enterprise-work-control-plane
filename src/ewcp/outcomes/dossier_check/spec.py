"""dossier_check OutcomeSpec + golden-free contract validators.

Validators verify report-vs-input conservation — every uploaded doc is
accounted for by the check rows (partition), the verdict actually
follows from the check rows (verdict_recompute), and every doc's
recorded hash is well-formed (traceability). They do NOT re-judge
business consistency (check_dossier already did that).
"""
from __future__ import annotations

import hashlib
import json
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

from .checks import CheckRowStatus, check_dossier
from .model import DossierResult, ShipmentDoc


def _pipeline_factory(task, run_input: Path, out_parent: Path, run_id=None):
    from .pipeline import DossierCheckPipeline

    return DossierCheckPipeline(
        run_input / "dossier", out_parent, run_id=run_id
    )


def _ask_back(run, pipeline) -> list[HumanDecision]:
    """Dossier ask-backs: FAIL checks must be dispositioned (submit
    with warnings vs. supply more docs); WARNs need confirmation."""
    rows = pipeline.result.rows if pipeline.result else []
    fails = [r for r in rows if r.status is CheckRowStatus.FAIL]
    warns = [r for r in rows if r.status is CheckRowStatus.WARN]
    out: list[HumanDecision] = []
    if fails:
        out.append(
            HumanDecision(
                workrun_id=run.workrun_id,
                prompt=(
                    f"{len(fails)} check thất bại "
                    f"({', '.join(r.check for r in fails)}) "
                    "— xử lý thế nào?"
                ),
                options=(
                    DecisionOption(
                        "submit_with_warnings",
                        "vẫn trình duyệt kèm cảnh báo",
                        # explicit human disposition of a failed dossier —
                        # recorded on the task context so the seal can bind
                        # it: the manifest outcome check reads verdict=fail
                        # + disposed=true instead of unexplained all-green
                        action="set_context",
                        context_patch={"dossier_disposed": True},
                    ),
                    DecisionOption(
                        "supplement_docs_rerun",
                        "bổ sung chứng từ rồi chạy lại",
                        # pause for a corrected/extended zip — the dossier
                        # slot is replaced wholesale on resume
                        action="await_input",
                        follow_up_prompt=(
                            "Upload zip chứng từ đã bổ sung (dossier_zip)"
                        ),
                    ),
                ),
                kind="option_choice",
            )
        )
    if warns:
        out.append(
            HumanDecision(
                workrun_id=run.workrun_id,
                prompt=(
                    f"{len(warns)} cảnh báo trong hồ sơ "
                    "— xác nhận chấp nhận?"
                ),
                options=(
                    DecisionOption("confirm_accept", "xác nhận chấp nhận"),
                    DecisionOption(
                        "mark_manual_review", "đánh dấu xem xét thủ công"
                    ),
                ),
                kind="anomaly_confirm",
            )
        )
    return out


def _recorded_hashes(out_dir) -> dict[str, str] | None:
    """file→sha256 recorded in the exported dossier_result.json — the
    sealed deliverable. A rebuilt pipeline re-ingests CURRENT bytes,
    so d.source_sha256 alone can't catch post-run input edits; the
    report's recorded hashes can. None => fall back to doc hashes."""
    try:
        js = json.loads(
            (Path(out_dir) / "dossier_result.json").read_text()
        )
        docs = js["documents"]
        return {d["file"]: d["sha256"] for d in docs}
    except Exception:
        return None


def _summarize(pipeline) -> dict:
    return {"n_docs": len(pipeline.docs)}


VALIDATOR_VERSION = "dossier:v1"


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


def build_checks(
    canonicals: Mapping[str, object],
    result: DossierResult,
    deliverables: tuple[Deliverable, ...] = (),
    context: CheckContext | None = None,
) -> list[StateCheck]:
    """G2 canonical signature: `canonicals` is the pipeline's slot-keyed
    input map ({"dossier": [...]}); `context` supplies the bound task
    context (the dossier_disposed disposition lives there), the input
    slot paths (traceability re-hashes current bytes) and the run's
    out_dir (recorded hashes come from the sealed export)."""
    docs = list(canonicals.get("dossier") or ())
    context = context or CheckContext()
    source_dir = context.input_paths.get("dossier")
    # recorded: file->sha256 as written into the exported dossier_result.json
    #   (the sealed deliverable). A rebuilt pipeline re-ingests CURRENT
    #   bytes, so d.source_sha256 alone can't catch post-run input edits;
    #   the report's recorded hashes can. Fall back to the docs' hashes
    #   when no export exists (unit callers).
    recorded = _recorded_hashes(context.out_dir)
    if recorded is None:
        recorded = {d.source_file: d.source_sha256 for d in docs}
    # disposed: a human explicitly chose "vẫn trình duyệt kèm cảnh báo" —
    #   their disposition upgrades verdict fail->warn for sealing. A fail
    #   verdict that was never dispositioned must NOT seal.
    disposed = bool(context.task_context.get("dossier_disposed"))

    # --- doc_partition: every input doc is covered by at least one check
    #     row (or named in a detail) — nothing silently dropped. ---
    covered: dict[str, int] = {}
    for row in result.rows:
        for ref in row.doc_refs:
            covered[ref] = covered.get(ref, 0) + 1
        for m in re_find_mentioned(docs, row.detail):
            covered[m] = covered.get(m, 0) + 1
    missing = [d.source_file for d in docs if covered.get(d.source_file, 0) == 0]
    part_ok = not missing
    part_detail = json.dumps(
        {"expected": len(docs), "uncovered": sorted(missing)},
        ensure_ascii=False,
    )

    # --- verdict_recompute: re-derive verdict from the rows and re-run
    #     the check engine on the docs — both must agree with the report.
    recomputed = check_dossier(docs)
    verdict_ok = result.verdict == recomputed.verdict
    status_map_r = {(r.check, r.status.value) for r in result.rows}
    status_map_c = {(r.check, r.status.value) for r in recomputed.rows}
    statuses_ok = status_map_r == status_map_c
    vr_ok = verdict_ok and statuses_ok
    vr_detail = json.dumps(
        {
            "reported_verdict": result.verdict,
            "recomputed_verdict": recomputed.verdict,
            "status_mismatches": sorted(
                (status_map_r - status_map_c)
                | (status_map_c - status_map_r)
            ),
        },
        ensure_ascii=False,
    )

    # --- traceability: every doc's recorded source hash is a real
    #     sha256 AND (when the input dir is available) still matches
    #     the bytes on disk — a doc edited post-ingest breaks the
    #     binding rather than passing on a stale hash. ---
    tr_ok = True
    tr_notes: list[str] = []
    for fname, expected_sha in sorted(recorded.items()):
        if len(expected_sha) != 64:
            tr_ok = False
            tr_notes.append(f"{fname}: invalid source hash")
            continue
        if source_dir is not None:
            import pathlib

            fp = pathlib.Path(source_dir) / fname
            try:
                actual = hashlib.sha256(fp.read_bytes()).hexdigest()
            except OSError:
                tr_ok = False
                tr_notes.append(f"{fname}: input missing on disk")
                continue
            if actual != expected_sha:
                tr_ok = False
                tr_notes.append(
                    f"{fname}: input changed since ingest"
                )
    inputs_canonical = json.dumps(
        sorted(recorded.values())
    ).encode()
    tr_detail = json.dumps({"notes": tr_notes}, ensure_ascii=False)

    checks = [
        _check("doc_partition", part_ok, part_detail),
        _check("verdict_recompute", vr_ok, vr_detail),
        _check(
            "traceability",
            tr_ok,
            tr_detail,
            evidence_hash=hashlib.sha256(inputs_canonical).hexdigest(),
        ),
        # outcome gate: a fail verdict cannot seal unless a human
        # explicitly dispositioned it ("vẫn trình duyệt kèm cảnh báo").
        # When disposed, the sealed check still SAYS verdict=fail +
        # disposed=true — the approval, not a rewritten verdict, is the
        # override.
        _check(
            "dossier_outcome",
            result.verdict != "fail" or disposed,
            json.dumps(
                {"verdict": result.verdict, "disposed": disposed},
                ensure_ascii=False,
            ),
        ),
    ]
    if deliverables:
        checks.append(_deliverable_integrity(deliverables, result))
    return checks


def re_find_mentioned(docs: list[ShipmentDoc], text: str) -> set[str]:
    return {d.source_file for d in docs if d.source_file in text}


def _deliverable_integrity(
    deliverables: tuple[Deliverable, ...],
    result: DossierResult,
) -> StateCheck:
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
            notes.append(f"{d.deliverable_id}: hash mismatch")
        if d.kind == "dossier_json":
            try:
                disk = json.loads(p.read_text())
            except json.JSONDecodeError:
                ok = False
                notes.append(f"{d.deliverable_id}: unreadable json")
                continue
            disk_statuses = sorted(
                (r["check"], r["status"]) for r in disk["rows"]
            )
            mem_statuses = sorted(
                (r.check, r.status.value) for r in result.rows
            )
            if disk_statuses != mem_statuses:
                ok = False
                notes.append(
                    f"{d.deliverable_id}: disk rows diverge from result"
                )
    return _check(
        "deliverable_integrity",
        ok,
        json.dumps({"notes": notes}, ensure_ascii=False),
    )


SPEC = OutcomeSpec(
    outcome_type="dossier_check",
    required_checks=("doc_partition", "verdict_recompute", "traceability"),
    description=(
        "Kiểm tra hồ sơ chứng từ lô hàng: canonical docs -> check "
        "nhất quán chéo (HAWB/CI/số lượng/trọng lượng/bên mua) -> "
        "exceptions + verdict + manifest."
    ),
    requires_inputs=(
        InputReq(
            "dossier_zip",
            ".zip",
            "Zip chứa chứng từ lô hàng (txt/pdf/xml)",
            entry_accept=".xml,.pdf,.txt",
        ),
    ),
    # dossier must outrank recon on a mixed intent — "hồ sơ hóa đơn lô
    # hàng" is a dossier task (the invoice docs live inside it)
    route=RouteInfo(
        patterns=(
            r"hồ sơ|chứng từ|dossier|lô hàng|tờ khai|packing|manifest|hawb",
        ),
        priority=10,
        label="kiểm tra hồ sơ chứng từ lô hàng",
        example="kiểm tra hồ sơ chứng từ lô hàng",
        description=(
            "kiểm tra hồ sơ chứng từ của một lô hàng (CI, PKL, HAWB "
            "manifest, tờ khai hải quan, debit note)"
        ),
    ),
    intent_template="Kiểm tra hồ sơ chứng từ lô hàng",
    pipeline_factory=_pipeline_factory,
    ask_back=_ask_back,
    build_checks=build_checks,
    summarize=_summarize,
    correction_prompt="Upload zip chứng từ đã sửa (dossier_zip)",
    result_basename="dossier_result.json",
    # a disposition binds the attempt it answered — a fresh run must
    # re-earn it, not inherit an approval of different failures
    reset_context_keys=("dossier_disposed",),
)

