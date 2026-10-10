"""erp_write_po OutcomeSpec — the A5b governed-write capability.

ONE contract capability (`pack:erp_write_po`, method `create_draft_po`)
creating a draft Purchase Order in the ERP through the governed-write
contract: propose → payload-hash-bound approval → `POST …/execute`
dispatch → exactly-once reconcile — sealed with a manifest that joins
the write evidence.

`side_effect_class="external_write"` — register() denies it unless the
deployment allowlists `erp_write_po` via `EWCP_EXTERNAL_WRITE_ALLOWLIST`
(ADR 0007 §7: the unlock is a founder-set config surface; empty env =
deny-all, the capability 404s like it never existed).

The pack has NO pipeline: invoke parks AWAITING_APPROVAL and dispatch
goes through `write_client_factory` (the real `ErpWriteClient` over
the G1′ bridge). `build_checks` therefore reads the bound task context
(`task.context["proposed_action"]` — payload + hash + decision +
`write` reconcile evidence), not a pipeline's canonicals.
"""
from __future__ import annotations

import json
import re
from typing import Mapping

from ewcp.kernel.evidence import CheckResult, StateCheck
from ewcp.kernel.outcome import CheckContext, OutcomeSpec
from ewcp.kernel.proposed_action import canonical_payload, payload_hash_of

from .client import ErpWriteClient

_REQ_ID_RE = re.compile(r"[0-9a-fA-F-]{8,64}")

WRITE_CREATED = "created"
WRITE_REPLAYED = "replayed"


def _write_client_factory(spec) -> ErpWriteClient:
    """The kernel calls this ONLY on the execute path, after the bound
    approval re-verifies. Missing ERP env config raises ErpConfigError
    — the app surfaces it as a configure fault, never a fake success."""
    return ErpWriteClient.from_env()


def build_checks(
    canonicals: Mapping[str, object] | None,
    result,
    deliverables: tuple = (),
    context: CheckContext | None = None,
) -> list[StateCheck]:
    """Seal-time checks for the governed write — the manifest evidence
    join (plan §9): the sealed rows must name the ProposedAction
    payload+hash, the bound approval (decision_id/approved_by), the ERP
    record (po_name + idempotency key + stored hash + docstatus 0), and
    every per-call request id.

    Evidence source is the stored `proposed_action` subtree on the
    task context — written by the kernel's dispatch (`record_write_outcome`),
    re-measured here, never trusted from a pipeline self-report."""
    checks: list[StateCheck] = []
    ctx = (context.task_context if context else {}) or {}
    pa = ctx.get("proposed_action") if isinstance(ctx, dict) else None
    pa = pa if isinstance(pa, dict) else {}
    write = pa.get("write") if isinstance(pa.get("write"), dict) else {}
    decision = (
        pa.get("decision") if isinstance(pa.get("decision"), dict) else {}
    )
    vref = "erp-writes:v1"

    # write_reconciled — the dispatch ended on a landed-write verdict
    # (created|replayed) naming a real PO. unknown/rejected/mismatch can
    # never seal: this check fails closed.
    state = str(write.get("state") or "")
    po_name = write.get("po_name")
    ok = (
        state in (WRITE_CREATED, WRITE_REPLAYED)
        and bool(po_name)
        and pa.get("status") == "executed"
    )
    checks.append(
        StateCheck(
            name="write_reconciled",
            result=CheckResult.PASS if ok else CheckResult.FAIL,
            detail=json.dumps(
                {
                    "state": state or None,
                    "po_name": po_name,
                    "pa_status": pa.get("status"),
                    "last_error": pa.get("last_error"),
                },
                ensure_ascii=False,
            ),
            validator_ref=vref,
        )
    )

    # approval_binding — the sealed record must prove the approval that
    # executed covers THIS payload: decision.payload_hash == the hash
    # over the canonical payload, both recomputed from stored bytes.
    payload_hash = str(pa.get("payload_hash") or "")
    recomputed = (
        payload_hash_of(canonical_payload(pa)) if payload_hash else ""
    )
    dec_hash = decision.get("payload_hash")
    ok = (
        bool(payload_hash)
        and recomputed == payload_hash
        and dec_hash == payload_hash
        and bool(decision.get("decision_id"))
        and bool(decision.get("approved_by"))
    )
    checks.append(
        StateCheck(
            name="approval_binding",
            result=CheckResult.PASS if ok else CheckResult.FAIL,
            detail=json.dumps(
                {
                    "payload_hash": payload_hash,
                    "decision_payload_hash": dec_hash,
                    "recomputed": recomputed,
                    "decision_id": decision.get("decision_id"),
                    "approved_by": decision.get("approved_by"),
                    "approved_at": decision.get("approved_at"),
                },
                ensure_ascii=False,
            ),
            validator_ref=vref,
        )
    )

    # evidence_join — per-call correlation ids (X-Frappe-Request-Id)
    # present and monitor-joinable, and the ERP anchor fields OBSERVED
    # on the stored row (the `write.observed` read-back the dispatch
    # recorded — never the proposal's expected values as a stand-in):
    # ewcp_idempotency_key + ewcp_payload_hash bound to THIS proposal,
    # docstatus 0, the named PO.
    events = (
        write.get("events") if isinstance(write.get("events"), list) else []
    )
    create_ids = [
        e.get("request_id")
        for e in events
        if isinstance(e, dict) and e.get("kind") == "create"
    ]
    ids_ok = bool(create_ids) and all(
        _REQ_ID_RE.fullmatch(str(rid or "")) for rid in create_ids
    )
    observed = (
        write.get("observed")
        if isinstance(write.get("observed"), dict)
        else {}
    )
    obs_hash = observed.get("ewcp_payload_hash")
    obs_key = observed.get("ewcp_idempotency_key")
    obs_docstatus = observed.get("docstatus")
    obs_po = observed.get("po_name") or observed.get("name")
    # W3 — the stored row's `ewcp_workrun_id` must equal the
    # kernel-stamped `source_refs.workrun_id`: the ERP record then
    # provably names THIS run. Both sides are reported — the stamped
    # expectation and the observed value, never averaged.
    src = pa.get("source_refs") if isinstance(pa.get("source_refs"), dict) else {}
    stamped_wid = src.get("workrun_id")
    obs_wid = observed.get("ewcp_workrun_id")
    ok = (
        bool(events)
        and ids_ok
        and bool(pa.get("idempotency_key"))
        and obs_hash == payload_hash
        and bool(payload_hash)
        and obs_key == pa.get("idempotency_key")
        and obs_docstatus == 0
        and bool(obs_po)
        and obs_po == po_name
        and bool(stamped_wid)
        and obs_wid == stamped_wid
    )
    checks.append(
        StateCheck(
            name="evidence_join",
            result=CheckResult.PASS if ok else CheckResult.FAIL,
            detail=json.dumps(
                {
                    "po_name": obs_po,
                    "ewcp_idempotency_key": obs_key,
                    "ewcp_payload_hash": obs_hash,
                    "docstatus": obs_docstatus,
                    "workrun_id": stamped_wid,
                    "ewcp_workrun_id": obs_wid,
                    "requester": pa.get("requester"),
                    "company": pa.get("company"),
                    "supplier": pa.get("supplier"),
                    "request_ids": create_ids,
                    "events": len(events),
                },
                ensure_ascii=False,
            ),
            validator_ref=vref,
        )
    )
    return checks


SPEC = OutcomeSpec(
    outcome_type="erp_write_po",
    required_checks=(
        "write_reconciled",
        "approval_binding",
        "evidence_join",
    ),
    description=(
        "Governed write: tạo draft Purchase Order trong ERP — propose "
        "→ approve (bound to payload hash) → execute → exactly-once "
        "reconcile (A5b, draft-only)"
    ),
    requires_inputs=(),
    route=None,  # invoke-only via /outcomes/{t}/run — a chat intent can
    # never carry a proposed_action payload
    required_context=(),
    context_schema=(),
    intent_template="governed write: draft purchase order (erp_write_po)",
    pipeline_factory=None,
    build_checks=build_checks,
    result_basename="",
    side_effect_class="external_write",
    write_client_factory=_write_client_factory,
)
