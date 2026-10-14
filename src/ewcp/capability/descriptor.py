"""CapabilityDescriptor — the HTTP projection of an OutcomeSpec (WP-A5a).

A capability is a governed outcome a machine caller can discover and
invoke. The descriptor is derived, never stored: `capability_id` =
`pack:<outcome_type>` (same naming as the in-process catalog,
registry.py:96) and every field reads straight off the spec — or off
the pipeline's declared step `requires`, which is what the kernel mints
the attempt grant from anyway.

There is no per-pack semver: `CAPABILITY_CONTRACT_VERSION` versions the
*contract* (the request/response wire below), not the pack.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ewcp.kernel.models import TaskMode, TaskRequest
from ewcp.kernel.outcome import OutcomeSpec

CAPABILITY_CONTRACT_VERSION = "1"

# Probe anchors: pipeline resources are bound to real task dirs at run
# time; building the factory against these symbolic roots yields the
# stable *shape* of the declared scopes ("<task>/input/<slot>",
# "<task>/out/<run>") instead of a throwaway absolute path.
_PROBE_INPUT = Path("<task>/input")
_PROBE_OUT = Path("<task>/out")
_PROBE_RUN_ID = "<run>"


def capability_id(spec: OutcomeSpec) -> str:
    return f"pack:{spec.outcome_type}"


def _when_to_use(spec: OutcomeSpec) -> str:
    """Same derivation as register_pack_capabilities (registry.py:77-109):
    the route's label + example tell the agent when to pick the pack."""
    hint = ""
    if spec.route is not None:
        example = spec.route.example or ""
        label = spec.route.label or ""
        hint = f" — ví dụ: {example}" if example else ""
        if label:
            hint = f" — {label}{hint}"
    return (
        "khi yêu cầu khớp outcome này — nên dùng pack (governed, có "
        f"checks sẵn) thay vì tự làm{hint}"
    )


def _required_scopes(spec: OutcomeSpec) -> list[list[str]] | None:
    """The scopes the kernel mints at dispatch — derived from the
    pipeline's own step `requires` (deterministic.py:36-39), probed
    against the symbolic task roots. None when the spec has no pipeline
    to probe (informational only — callers never supply grants)."""
    if spec.pipeline_factory is None:
        return None
    probe = TaskRequest(
        intent="capability descriptor probe",
        mode=TaskMode.GOVERNED_OUTCOME,
        outcome_type=spec.outcome_type,
        tenant_id="descriptor-probe",
    )
    try:
        pipeline = spec.pipeline_factory(
            probe, _PROBE_INPUT, _PROBE_OUT, run_id=_PROBE_RUN_ID
        )
        scopes = {
            tuple(s.requires)
            for s in pipeline.steps()
            if getattr(s, "requires", None) is not None
        }
    except Exception:
        return None  # underivable — say so, don't invent scopes
    return sorted((list(s) for s in scopes))


def descriptor_for(
    spec: OutcomeSpec, *, idempotency_ttl_s: float | None = None
) -> dict[str, Any]:
    """The wire descriptor for one registered outcome (WP-A5a §2)."""
    return {
        "capability_id": capability_id(spec),
        "contract_version": CAPABILITY_CONTRACT_VERSION,
        "kind": "pack",
        "summary": spec.description,
        "when_to_use": _when_to_use(spec),
        "input_schema": {
            "inputs": [
                {
                    "name": i.name,
                    "accept": i.accept,
                    "label_vn": i.label_vn,
                    "required": i.required,
                    "multiple": i.multiple,
                    "on_missing": i.missing_semantics,
                    "missing_flag": (
                        i.flag_value
                        if i.missing_semantics == "flag"
                        else None
                    ),
                }
                for i in spec.requires_inputs
            ],
            "context": [
                {
                    "name": f.name,
                    "type": f.type,
                    "required": f.required,
                    "default": f.default,
                    "label_vn": f.label_vn,
                }
                for f in spec.context_schema
            ],
            "required_context": list(spec.required_context),
        },
        # the output IS the governed run view — no separate result
        # envelope; the seal/manifest rides on the manifest route
        "output_schema": {
            "kind": "run_view",
            "description": (
                "Response and GET /workruns/{id} shape — the governed "
                "run view, not a result envelope"
            ),
            "fields": {
                "workrun_id": "str — kernel-side run id",
                "status": (
                    "enum: received|running|awaiting_input|"
                    "awaiting_approval|candidate_complete|verified|"
                    "failed|cancelled|interrupted"
                ),
                "deliverables": (
                    "[{deliverable_id,kind,sha256,uri,name}] — current "
                    "attempt outputs"
                ),
                "manifest_hash": (
                    "str — after seal, via GET /workruns/{id}/manifest"
                ),
                "capability_id": "str — echoed when invoked via contract",
                "contract_version": "str — echoed",
                "invocation_id": "str — echoed",
                "execution_run_id": "str|null — echoed caller correlation",
            },
        },
        "grant_requirements": {
            "transport": "tenant_key",
            "actor_binding": "X-Ewcp-Actor optional",
            "required_scopes": _required_scopes(spec),
        },
        "side_effect_class": spec.side_effect_class,
        # route context_hint carries LLM-facing context guidance (e.g.
        # the pack's allowed capability values) — expose it so invoke
        # clients can pick valid context values without guessing
        "context_hint": (spec.route.context_hint if spec.route else ""),
        "idempotency": {
            "key_header": "Idempotency-Key",
            "ttl_s": idempotency_ttl_s,
            "conflict": "409 idempotency_payload_mismatch",
            "replay": "200 + Idempotent-Replay",
        },
        # declared-only in A5a — nothing enforces a ceiling on the sync
        # invoke path yet (Wave 2 concern); consumers must not rely on it
        "timeout": {"timeout_s": None, "enforced": False},
        "evidence": {
            "manifest_fields": "kernel/evidence.py:58-132",
            "verify_url": "GET /verify/{manifest_hash}",
            "accept_url": "POST /workruns/{id}/accept",
        },
    }
