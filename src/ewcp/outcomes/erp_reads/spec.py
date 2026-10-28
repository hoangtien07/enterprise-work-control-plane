"""erp_reads OutcomeSpec — A4a governed read surface over the ERP.

ONE pack, five contract capabilities (`capability` context field):
  erp_read_doc | erp_read_list | erp_receivables_lookup | erp_meta |
  erp_payables_observe

side_effect_class="read_only" — the pack performs HTTP GET plus
read-only whitelisted POST /api/method calls only; register()'s
external_write gate is untouched.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Mapping

from ewcp.kernel.evidence import CheckResult, StateCheck
from ewcp.kernel.models import Deliverable
from ewcp.kernel.outcome import (
    CheckContext,
    ContextField,
    OutcomeSpec,
    RouteInfo,
)

from .pipeline import (
    CAPABILITIES,
    CAP_META,
    CAP_PAYABLES,
    CAP_READ_DOC,
    CAP_RECEIVABLES,
    ErpReadsPipeline,
)

_TRACE_RE = re.compile(r"[0-9a-fA-F-]{8,64}")

# --- routing: explicit intent only — service pack, not a chat outcome ---
_DOCTYPE_WORDS = {
    "sales invoice": "Sales Invoice",
    "purchase invoice": "Purchase Invoice",
    "payment ledger entry": "Payment Ledger Entry",
    "customer": "Customer",
    "supplier": "Supplier",
    "item": "Item",
    "company": "Company",
}


def _extract_context(intent: str) -> dict:
    """Pull capability/doctype hints out of explicit intents like
    'erp read doc Sales Invoice ACC-SINV-2026-00001'."""
    low = intent.lower()
    ctx: dict = {}
    if "payable" in low or "phải trả" in low:
        ctx["capability"] = CAP_PAYABLES
    elif "receivable" in low or "công nợ" in low:
        ctx["capability"] = CAP_RECEIVABLES
    elif "meta" in low:
        ctx["capability"] = CAP_META
    elif "list" in low:
        ctx["capability"] = "erp_read_list"
    elif "doc" in low or "đọc" in low or "read" in low:
        ctx["capability"] = CAP_READ_DOC
    for word, dt in _DOCTYPE_WORDS.items():
        if word in low:
            ctx["doctype"] = dt
            break
    m = re.search(r"\b(ACC-[A-Z]+-\d{4}-\d+|ACC-\w+)\b", intent)
    if m:
        ctx["name"] = m.group(1)
    m = re.search(r"(?:company|công ty)\s+([A-B]\b|\w+)", intent)
    if m:
        ctx["company"] = f"EWCP Dev Company {m.group(1).upper()}"
    return ctx


def _pipeline_factory(task, run_input: Path, out_parent: Path, run_id=None):
    return ErpReadsPipeline(
        task=task,
        run_input=Path(run_input),
        out_parent=Path(out_parent),
        run_id=run_id,
    )


def _summarize(pipeline) -> dict:
    """run_summary counters — kernel contract is
    `summarize(pipeline) -> dict` (n_* int fields surface on the run
    view's `counts` prefix-stripped). A wrong shape 500s the invoke
    route AFTER the run completes."""
    result = getattr(pipeline, "result", None)
    if not isinstance(result, dict):
        return {}
    if "rows" in result:
        return {"n_rows": len(result["rows"])}
    if "report_result" in result:
        return {"n_rows": len(result["report_result"])}
    if "document" in result:
        return {"n_docs": 1}
    if "meta" in result:
        meta = result["meta"]
        return {
            "n_fields": len(
                meta.get("fields") or [] if isinstance(meta, dict) else []
            )
        }
    return {}


def build_checks(
    canonicals: Mapping[str, object],
    result,
    deliverables: tuple[Deliverable, ...] = (),
    context: CheckContext | None = None,
) -> list[StateCheck]:
    """Seal-time checks re-read the persisted evidence — they verify
    the run's self-report, not trust it."""
    checks: list[StateCheck] = []
    out_dir = context.out_dir if context else None
    evidence: dict = {}
    ev_path = Path(out_dir) / "evidence.json" if out_dir else None
    if ev_path and ev_path.exists():
        try:
            evidence = json.loads(ev_path.read_text())
        except ValueError:
            evidence = {}

    # evidence_sealed: required keys present + parseable + every call
    # carried a monitor-safe correlation id (R6/F8).
    calls = evidence.get("calls") or []
    keys_ok = all(
        evidence.get(k) is not None
        for k in ("capability", "principal", "erp_snapshot_time",
                  "source_doc_ids", "calls")
    )
    corr_ok = bool(calls) and all(
        _TRACE_RE.fullmatch(str(c.get("correlation_id") or ""))
        for c in calls
    )
    checks.append(
        StateCheck(
            name="evidence_sealed",
            result=CheckResult.PASS if (keys_ok and corr_ok) else CheckResult.FAIL,
            detail=json.dumps(
                {"keys_ok": keys_ok, "calls": len(calls),
                 "correlation_ids_ok": corr_ok},
                ensure_ascii=False,
            ),
            validator_ref="erp-reads:v1",
            evidence_hash=_hash(ev_path),
        )
    )

    # params_bound: the evidence records the capability the task
    # actually declared (bind check — a run can't re-label its surface).
    declared = ""
    if context and context.task_context:
        declared = str(context.task_context.get("capability") or "")
    seen = str(evidence.get("capability") or "")
    checks.append(
        StateCheck(
            name="params_bound",
            result=CheckResult.PASS
            if (declared and declared == seen)
            else CheckResult.FAIL,
            detail=json.dumps(
                {"declared": declared, "evidence": seen},
                ensure_ascii=False,
            ),
            validator_ref="erp-reads:v1",
        )
    )

    # read_only_surface: every issued call was GET or read-only
    # /api/method — measured from evidence, not from code shape.
    methods_ok = all(
        c.get("method") == "GET"
        or (
            c.get("method") == "POST"
            and str(c.get("path") or "").startswith("/api/method/")
        )
        for c in calls
    )
    checks.append(
        StateCheck(
            name="read_only_surface",
            result=CheckResult.PASS if methods_ok else CheckResult.FAIL,
            detail=json.dumps(
                {"methods": sorted({c.get("method") for c in calls})},
                ensure_ascii=False,
            ),
            validator_ref="erp-reads:v1",
        )
    )

    # source_docs_named: capabilities that return docs must name them;
    # meta returns no docs by design.
    if seen == CAP_META:
        ok = True
    elif seen == CAP_READ_DOC:
        ok = bool(evidence.get("source_doc_ids"))
    else:
        ok = isinstance(evidence.get("source_doc_ids"), list)
    checks.append(
        StateCheck(
            name="source_docs_named",
            result=CheckResult.PASS if ok else CheckResult.FAIL,
            detail=json.dumps(
                {"count": len(evidence.get("source_doc_ids") or []),
                 "capability": seen},
                ensure_ascii=False,
            ),
            validator_ref="erp-reads:v1",
        )
    )

    # ap_observation_contract: payables observations stay honest —
    # coverage is declared/unknown only (a single bounded inline run is
    # not independent enumeration proof), temporal consistency is
    # unknown (GET gives no atomic snapshot), data revision is never
    # satisfied by a software version or count. Narrow pack rule; it
    # weakens nothing on the shared read guards.
    if seen == CAP_PAYABLES:
        ok = (
            evidence.get("coverage") in ("declared", "unknown")
            and evidence.get("temporal_consistency") == "unknown"
            and evidence.get("data_revision") in (None, "unknown")
        )
        checks.append(
            StateCheck(
                name="ap_observation_contract",
                result=CheckResult.PASS if ok else CheckResult.FAIL,
                detail=json.dumps(
                    {
                        "coverage": evidence.get("coverage"),
                        "temporal_consistency": evidence.get(
                            "temporal_consistency"),
                        "data_revision": evidence.get("data_revision"),
                    },
                    ensure_ascii=False,
                ),
                validator_ref="erp-reads:v1",
            )
        )
    return checks


def _hash(p: Path | None) -> str | None:
    if p is None or not p.exists():
        return None
    import hashlib

    return hashlib.sha256(p.read_bytes()).hexdigest()


SPEC = OutcomeSpec(
    outcome_type="erp_reads",
    required_checks=(
        "evidence_sealed",
        "params_bound",
        "read_only_surface",
        "source_docs_named",
    ),
    description=(
        "Governed read-only access to the ERP: doc/list/report/meta "
        "capabilities over the A4a contract surface"
    ),
    requires_inputs=(),
    route=RouteInfo(
        patterns=(
            r"\berp\b.{0,40}(read|đọc|list|lookup|tra|receivable|công nợ|meta)",
            r"(read|đọc|lookup|tra).{0,30}\berp\b",
        ),
        priority=10,
        label="ERP read",
        example="erp read doc Sales Invoice ACC-SINV-2026-00001",
        description=(
            "Đọc dữ liệu ERP governed: doc, list, công nợ phải thu, "
            "meta — read-only"
        ),
        context_hint=(
            "capability ∈ erp_read_doc|erp_read_list|"
            "erp_receivables_lookup|erp_meta|erp_payables_observe; "
            "doctype; name; company; payables: purpose=as_of, supplier, "
            "report_date (ISO date), requested_fields (comma or JSON "
            "string of allowlisted field names)"
        ),
        context_keys=(
            "capability", "doctype", "name", "company", "report",
            "filters", "fields", "limit", "supplier", "report_date",
            "purpose", "requested_fields",
        ),
    ),
    extract_context=_extract_context,
    required_context=("capability",),
    context_schema=(
        ContextField(
            "capability", "str", required=True,
            label_vn="Capability đọc",
        ),
        ContextField("doctype", "str", label_vn="DocType"),
        ContextField("name", "str", label_vn="Doc name"),
        ContextField("company", "str", label_vn="Company"),
        ContextField("report", "str", label_vn="Report"),
        ContextField("fields", "str", label_vn="Fields"),
        ContextField("filters", "str", label_vn="Filters"),
        ContextField("limit", "int", default=20, label_vn="Limit"),
        ContextField("supplier", "str", label_vn="Supplier"),
        ContextField("report_date", "str", label_vn="As-of date"),
        ContextField("purpose", "str", label_vn="Purpose"),
        ContextField("requested_fields", "str",
                     label_vn="Requested fields"),
    ),
    intent_template=(
        "erp read doc|list|receivables|meta "
        "<doctype> [name|company]…"
    ),
    pipeline_factory=_pipeline_factory,
    build_checks=build_checks,
    summarize=_summarize,
    result_basename="erp_read_result.json",
    side_effect_class="read_only",
)
