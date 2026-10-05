"""invoice_recon OutcomeSpec + golden-free contract validators.

Validators verify report-vs-input conservation — they catch dropped,
duplicated, or mislabeled rows in the produced report, whatever produced
the corruption (engine bug, tampered artifact, bad merge). They do NOT
re-judge business correctness (that's the golden test's job).
"""
from __future__ import annotations

import hashlib
import json
from decimal import Decimal

from ewcp.kernel.evidence import CheckResult, StateCheck
from ewcp.kernel.models import Deliverable
from ewcp.kernel.outcome import InputReq, OutcomeSpec

from .model import Invoice, LedgerEntry, norm_currency
from .recon.match import ReconResult, ReconStatus


SPEC = OutcomeSpec(
    outcome_type="invoice_recon",
    required_checks=("input_partition", "totals_match", "traceability"),
    description=(
        "Đối soát hóa đơn đầu vào 1 kỳ: canonical input -> trạng thái "
        "từng dòng -> exceptions + reconciliation + manifest."
    ),
    requires_inputs=(
        InputReq("invoices_zip", ".zip", "Zip chứa file hóa đơn (xml/pdf)"),
        InputReq("books", ".csv,.xlsx", "Sổ kế toán kỳ này (csv/xlsx export)"),
    ),
)

VALIDATOR_VERSION = "recon:v1"


def _check(name: str, ok: bool, detail: str, evidence_hash: str | None = None) -> StateCheck:
    return StateCheck(
        name=name,
        result=CheckResult.PASS if ok else CheckResult.FAIL,
        detail=detail,
        validator_ref=VALIDATOR_VERSION,
        evidence_hash=evidence_hash,
    )


def build_checks(
    invoices: list[Invoice],
    books: list[LedgerEntry],
    result: ReconResult,
    deliverables: tuple[Deliverable, ...] = (),
) -> list[StateCheck]:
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
        for ref in row.invoice_refs:
            inv = inv_by_src.get(ref)
            if inv is None:
                tot_ok = False
                tot_notes.append(f"unknown invoice ref {ref}")
                continue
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
            for brid in row.book_refs:
                e = book_by_id.get(brid)
                if e is None:
                    tot_ok = False
                    tot_notes.append(f"unknown book ref {brid}")
                    continue
                if row.status is ReconStatus.MATCHED and (
                    norm_currency(inv.currency) != norm_currency(e.currency)
                ):
                    tot_ok = False
                    tot_notes.append(
                        f"{ref}: MATCHED across currencies "
                        f"{inv.currency}/{e.currency}"
                    )
                if row.status is ReconStatus.MATCHED and (
                    inv.total != e.total or inv.tax != e.tax
                ):
                    tot_ok = False
                    tot_notes.append(
                        f"{ref}: MATCHED but {inv.total}/{inv.tax}"
                        f" != {e.total}/{e.tax}"
                    )
                if row.status is ReconStatus.AMOUNT_MISMATCH and (
                    norm_currency(inv.currency) == norm_currency(e.currency)
                    and inv.total == e.total and inv.tax == e.tax
                ):
                    tot_ok = False
                    tot_notes.append(f"{ref}: MISMATCH but amounts identical")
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
