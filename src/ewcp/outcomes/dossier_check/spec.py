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

from ewcp.kernel.evidence import CheckResult, StateCheck
from ewcp.kernel.models import Deliverable
from ewcp.kernel.outcome import InputReq, OutcomeSpec

from .checks import CheckRowStatus, check_dossier
from .model import DossierResult, ShipmentDoc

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
        ),
    ),
)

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
    docs: list[ShipmentDoc],
    result: DossierResult,
    deliverables: tuple[Deliverable, ...] = (),
    source_dir=None,
    recorded: dict[str, str] | None = None,
    disposed: bool = False,
) -> list[StateCheck]:
    # recorded: file->sha256 as written into the exported dossier_result.json
    #   (the sealed deliverable). Pass it whenever the pipeline may have
    #   been rebuilt — re-ingest recomputes d.source_sha256 from the
    #   *current* bytes, so a doc edited between the original run and a
    #   restart would otherwise re-bless itself. Fall back to the docs'
    #   recorded hashes when no export exists (unit callers).
    if recorded is None:
        recorded = {d.source_file: d.source_sha256 for d in docs}
    # disposed: a human explicitly chose "vẫn trình duyệt kèm cảnh báo" —
    #   their disposition upgrades verdict fail->warn for sealing. A fail
    #   verdict that was never dispositioned must NOT seal.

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
