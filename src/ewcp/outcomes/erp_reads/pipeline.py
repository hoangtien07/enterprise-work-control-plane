"""erp_reads pipeline — fetch governed read(s) over HTTP -> export
result + evidence as deterministic steps.

One fetch step (requires ("read", "erp/<capability>/<scope>") — minted
by the engine like every pack grant) performs the capability's ERP
call(s); the export step seals `erp_read_result.json` + `evidence.json`
naming source_doc_ids / principal / erp_snapshot_time / correlation ids.

No file inputs — parameters arrive via task.context (typed
context_schema fields); the ERP site itself is env config
(EWCP_ERP_*), absent env -> ErpConfigError (fail-closed).
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from datetime import date as _date_cls
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from ewcp.kernel.models import Deliverable, TaskRequest

from .client import ErpClient, ErpConfigError, ErpApiError
from .source_refs import (
    AP_CAPABILITY,
    AP_REPORT,
    SourceRefConfigError,
    ap_row_identities,
    build_result_refs,
    canonical_site_origin,
    is_ap_non_document_row,
    scope_binding,
)

CAP_READ_DOC = "erp_read_doc"
CAP_READ_LIST = "erp_read_list"
CAP_RECEIVABLES = "erp_receivables_lookup"
CAP_META = "erp_meta"
CAP_PAYABLES = AP_CAPABILITY
CAPABILITIES = (CAP_READ_DOC, CAP_READ_LIST, CAP_RECEIVABLES, CAP_META,
                CAP_PAYABLES)

# erp_payables_observe: ONE native report, as_of single-supplier only.
# The report name is a fixed enum value — never caller-supplied (model
# output is a choice, not code). Filters are constructed here; caller
# `filters`/`report`/`user`/`name` params are never forwarded.
_AP_ROW_FIELDS = frozenset({
    "party", "voucher_type", "voucher_no", "posting_date", "due_date",
    "invoiced", "paid", "credit_note", "outstanding", "currency",
    "party_account", "supplier_group",
})


def parse_ap_report(rep, requested_fields) -> tuple[list[dict], list[dict], dict]:
    """Accounts Payable envelope → (pre-projection rows, projected rows, axes).

    ONE parser shared by the producer and the use-time re-authorization, so the
    positional-total contract cannot drift between writing and re-reading a
    stored result. Prepared/pending and malformed envelopes stay typed
    ``ErpApiError`` failures — never a successful empty.
    """
    msg = (rep or {}).get("message") or {}
    res = msg.get("result")
    if not isinstance(res, list):
        if isinstance(msg.get("status"), str) and (
            msg.get("status") in ("queued", "pending")
            or "queue_position" in msg
        ):
            raise ErpApiError(
                "unsupported", 0,
                "Accounts Payable returned a prepared/pending "
                "response — inline result required",
            )
        raise ErpApiError(
            "malformed_response", 0,
            "Accounts Payable envelope lacks a message.result list",
        )
    rows = list(res)
    dropped = 0
    total_kind = None
    flagged = bool(msg.get("add_total_row"))
    # Only the TRAILING entry may be the wrapper's positional total row; a
    # non-object row anywhere else is malformed data, never silently dropped.
    if any(not isinstance(r, dict) for r in rows[:-1]):
        raise ErpApiError(
            "malformed_response", 0,
            "Accounts Payable returned a non-object row",
        )
    if rows and not isinstance(rows[-1], dict):
        if not _is_native_total_row(
                rows[-1], msg.get("columns"), rows[0], msg):
            raise ErpApiError(
                "malformed_response", 0,
                "Accounts Payable returned an unsupported positional row",
            )
        rows = rows[:-1]
        dropped = 1
        total_kind = "positional"
    # Source-derived dict subtotal (existing source-proved shape) — a real
    # final data row is NEVER dropped: only the flagged subtotal marker is.
    marker_last = (
        bool(rows) and isinstance(rows[-1], dict)
        and is_ap_non_document_row(rows[-1])
    )
    if flagged and marker_last:
        rows = rows[:-1]
        dropped += 1
        total_kind = "marker"
    pre_rows = rows
    allow = set(requested_fields) or set(_AP_ROW_FIELDS)
    projected = [{k: r.get(k) for k in allow if k in r} for r in pre_rows]
    # Honest axes: a single bounded inline run is a DECLARED coverage claim
    # only — no independent enumeration proof; no atomic snapshot; ledger
    # data revision unknown (the package version is software, not data).
    axes = {
        "purpose": "as_of",
        "coverage": "declared",
        "temporal_consistency": "unknown",
        "data_revision": None,
        "software_revision": None,
        "total_rows_dropped": dropped,
        "total_row_kind": total_kind,
        # F4: a marker-shaped trailing row without the envelope flag is kept
        # (never blindly dropped) and recorded so the unverified variant is
        # visible, not silently misread.
        "total_row_flag_absent": bool(marker_last and not flagged),
    }
    return pre_rows, projected, axes


# frappe.desk.query_report.add_total_row (installed source): the wrapper
# appends a positional total row only when the report's add_total_row is
# truthy, the result is non-empty and skip_total_row is falsy. That row is
# [""] * len(columns); numeric fieldtypes are summed, Link/Currency cells
# copy the first data row's value, and only a non-numeric/date/time first
# column receives a translated label.
_NATIVE_TOTAL_NUMERIC = frozenset(
    {"Currency", "Int", "Float", "Percent", "Duration"})
_NATIVE_TOTAL_NO_LABEL = frozenset(
    {"Currency", "Int", "Float", "Percent", "Date", "Datetime", "Time"})


def _is_native_total_row(row, columns, first_row, msg) -> bool:
    """Recognise ONLY the trailing positional total row the Frappe wrapper
    appends. Any ambiguity (flags, column metadata, length, identity or
    non-numeric cells) returns False so the caller fails closed."""
    if not msg.get("add_total_row") or msg.get("skip_total_row"):
        return False
    if not isinstance(columns, list) or not columns:
        return False
    if any(not isinstance(col, dict) for col in columns):
        return False
    names = [col.get("fieldname") for col in columns]
    if any(not isinstance(name, str) or not name for name in names):
        return False
    if len(set(names)) != len(names):
        return False
    if not isinstance(row, (list, tuple)) or len(row) != len(columns):
        return False
    if not isinstance(first_row, dict):
        return False
    for idx, (col, value) in enumerate(zip(columns, row)):
        blank = value is None or value == ""
        fieldtype = col.get("fieldtype")
        if fieldtype in _NATIVE_TOTAL_NUMERIC:
            if blank:
                continue
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                return False
            continue
        if fieldtype == "Link" and col.get("options") == "Currency":
            if value != first_row.get(col["fieldname"]):
                return False
            continue
        if idx == 0 and fieldtype not in _NATIVE_TOTAL_NO_LABEL:
            if blank:
                continue
            if not isinstance(value, str) or not value.strip():
                return False
            continue
        if not blank:
            return False
    return True


# A4a surface: only these DocTypes are read-listable / doc-readable in
# the skeleton. The allowlist is a *pack* choice (matches the contract's
# read surface); ERP-side role perms still apply underneath.
_DOC_ALLOWLIST = frozenset(
    {"Sales Invoice", "Purchase Invoice", "Payment Ledger Entry",
     "Customer", "Supplier", "Item", "Company"}
)
_REPORT_ALLOWLIST = frozenset({"Accounts Receivable"})

_ERP_TS_RE = re.compile(r"[0-9a-fA-F-]{8,64}")


class ErpRequestError(Exception):
    """Invalid capability params — the caller's schema problem, not
    ERP's. Raised before any HTTP so a bad call costs zero requests."""

    def __init__(self, message: str):
        super().__init__(message)
        self.error_class = "schema_invalid"


def _res(p: Path) -> str:
    return p.as_posix().lstrip("/")


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


@dataclass
class PipelineStep:
    name: str
    fn: Callable[[], None]
    requires: tuple[str, str] | None = None
    deliverables: tuple[Deliverable, ...] = ()

    def run(self, task: TaskRequest) -> None:
        self.fn()


@dataclass
class ErpReadsPipeline:
    """Deterministic governed read. `client`/`client_factory` are the
    HTTP seam — tests inject a MockTransport-backed ErpClient at the
    boundary; production resolves `ErpClient.from_env` lazily in
    fetch() so a pack instance built for descriptor probing never
    touches env or the network."""

    task: TaskRequest
    run_input: Path
    out_parent: Path
    run_id: str | None = None
    client: ErpClient | None = None
    client_factory: Callable[[], ErpClient] | None = None

    capability: str = ""
    doctype: str = ""
    name: str = ""
    fields: list[str] = field(default_factory=list)
    filters: dict = field(default_factory=dict)
    limit: int = 20
    report: str = ""
    company: str = ""

    def __post_init__(self) -> None:
        ctx = dict(getattr(self.task, "context", {}) or {})
        # in-process invoker stamps context["invoke"]; top-level ctx
        # fields are the spec's context_schema values
        self.capability = str(ctx.get("capability") or "")
        self.doctype = str(ctx.get("doctype") or "")
        self.name = str(ctx.get("name") or "")
        self.report = str(ctx.get("report") or "")
        self.company = str(ctx.get("company") or "")
        self.limit = int(ctx.get("limit") or 20)
        self.fields = _as_list(ctx.get("fields"))
        self.filters = _as_dict(ctx.get("filters"))
        self.supplier = str(ctx.get("supplier") or "")
        self.report_date = str(ctx.get("report_date") or "")
        self.purpose = str(ctx.get("purpose") or "")
        self.requested_fields = _as_list(ctx.get("requested_fields"))
        self._ap_observation: dict = {}
        self._ap_source_refs: list[dict] = []

        self.run_id = self.run_id or "erp-read"
        self.out_dir = self.out_parent / self.run_id
        self.result: dict | None = None
        self.principal = ""
        self.source_doc_ids: list[str] = []
        self.evidence: dict = {}
        self.deliverables: tuple[Deliverable, ...] = ()
        self.ingest_errors: list[str] = []
        self.skipped: list[str] = []

    # -- validation (pre-HTTP) ----------------------------------------------
    def _validate(self) -> None:
        if self.capability not in CAPABILITIES:
            raise ErpRequestError(
                f"capability must be one of {CAPABILITIES} "
                f"(got {self.capability!r})"
            )
        if self.capability == CAP_READ_DOC:
            self._need_doctype()
            if not self.name:
                raise ErpRequestError("erp_read_doc requires `name`")
        elif self.capability == CAP_READ_LIST:
            self._need_doctype()
        elif self.capability == CAP_META:
            self._need_doctype()
        elif self.capability == CAP_RECEIVABLES:
            report = self.report or "Accounts Receivable"
            if report not in _REPORT_ALLOWLIST:
                raise ErpRequestError(
                    f"report {report!r} not in allowlist "
                    f"{sorted(_REPORT_ALLOWLIST)} (F7)"
                )
            if not self.company:
                raise ErpRequestError(
                    "erp_receivables_lookup requires `company`"
                )
        elif self.capability == CAP_PAYABLES:
            # as_of single-supplier observation only — every unsupported
            # scope fails closed BEFORE any HTTP (zero-request denial).
            if self.purpose != "as_of":
                raise ErpRequestError(
                    "erp_payables_observe supports purpose 'as_of' only "
                    f"(got {self.purpose!r})"
                )
            for k in ("company", "supplier", "report_date"):
                if not getattr(self, k):
                    raise ErpRequestError(
                        f"erp_payables_observe requires `{k}`"
                    )
            try:
                _date_cls.fromisoformat(self.report_date)
            except ValueError:
                raise ErpRequestError(
                    f"report_date {self.report_date!r} is not an ISO date"
                )
            bad = [f for f in self.requested_fields
                   if f not in _AP_ROW_FIELDS]
            if bad:
                raise ErpRequestError(
                    f"requested_fields {bad} not in allowlist "
                    f"{sorted(_AP_ROW_FIELDS)}"
                )

    def _need_doctype(self) -> None:
        if not self.doctype:
            raise ErpRequestError(f"{self.capability} requires `doctype`")
        if self.doctype not in _DOC_ALLOWLIST:
            raise ErpRequestError(
                f"doctype {self.doctype!r} not in read allowlist "
                f"{sorted(_DOC_ALLOWLIST)}"
            )

    def _scope(self) -> str:
        """Grant resource — `erp/<cap>/<target>`; spaces are legal in
        canonical resources (only * ? \\ are banned)."""
        if self.capability == CAP_PAYABLES:
            # AP authority names the one native report actually read —
            # caller doctype/report labels never relabel the grant.
            target = AP_REPORT
        else:
            target = self.doctype or self.report or "-"
        return f"erp/{self.capability or '-'}/{target}"

    # -- the HTTP seam --------------------------------------------------------
    def _client(self) -> ErpClient:
        if self.client is not None:
            return self.client
        factory = self.client_factory or ErpClient.from_env
        self.client = factory()
        return self.client

    # -- stage callables ------------------------------------------------------
    def fetch(self) -> None:
        """Run the capability. Raises ErpConfigError / ErpApiError /
        ErpRequestError — fail-closed, never a fabricated payload."""
        self._validate()
        # RB3a: source identity comes only from the accepted delegated
        # request_base snapshot. Missing context fails before any client call.
        try:
            site = canonical_site_origin()
        except SourceRefConfigError as exc:
            raise ErpConfigError(str(exc)) from exc
        try:
            capability, scope_target, scope_params = scope_binding(
                getattr(self.task, "context", {}) or {}
            )
        except (TypeError, ValueError) as exc:
            raise ErpConfigError("ERP read scope context is malformed") from exc
        client = self._client()
        self.principal = client.whoami()
        cap = self.capability

        if cap == CAP_READ_DOC:
            doc = client.read_doc(self.doctype, self.name, self.fields or None)
            self.result = {"document": doc}
            self.source_doc_ids = [doc.get("name") or self.name]
        elif cap == CAP_READ_LIST:
            page = client.list_docs(
                self.doctype,
                fields=self.fields or ["name"],
                filters=self.filters or None,
                limit=self.limit,
            )
            rows = page.get("data") or []
            self.result = {"rows": rows, "has_next_page": bool(
                page.get("has_next_page"))}
            self.source_doc_ids = [
                r.get("name") for r in rows if isinstance(r, dict) and r.get("name")
            ]
        elif cap == CAP_RECEIVABLES:
            filters = dict(self.filters)
            filters["company"] = self.company
            rep = client.run_report(
                self.report or "Accounts Receivable", filters
            )
            # /api/method wraps return under "message"; the report's
            # rows sit at message.result
            res = ((rep or {}).get("message") or {}).get("result") or []
            self.result = {"report_result": res}
            # AR report rows use 'voucher_no'/'name' per section
            self.source_doc_ids = [
                str(r.get("voucher_no") or r.get("name"))
                for r in res
                if isinstance(r, dict) and (r.get("voucher_no") or r.get("name"))
            ]
        elif cap == CAP_PAYABLES:
            # Fixed report + constructed filter scope — caller never
            # widens or renames it (R4: REST ignores unknown js_filters,
            # so the allowlist lives here).
            rep = client.run_report(
                AP_REPORT,
                {
                    "company": self.company,
                    "report_date": self.report_date,
                    "party_type": "Supplier",
                    "party": [self.supplier],
                },
            )
            pre_rows, rows, self._ap_observation = parse_ap_report(
                rep, self.requested_fields
            )
            # Voucher identity is captured BEFORE output projection so
            # requested_fields minimization cannot erase lineage. AP rows
            # identify their own native voucher type + number; an
            # unsupported type fails the run closed rather than minting a
            # canonical ref for a document model this capability never read.
            # A retained non-document row (the unflagged subtotal marker)
            # keeps its place in the view but gets NO fabricated ref: its
            # count is recorded so the lineage is honestly partial, and the
            # guard re-derives the identical identities from the fresh report.
            identities = ap_row_identities(site, pre_rows)
            self._ap_source_refs = identities.refs
            self.source_doc_ids = identities.names
            self._ap_observation.update({
                "identityless_rows": identities.identityless,
                "source_refs_complete": identities.identityless == 0,
            })
            self.result = {"report_result": rows, "row_count": len(rows)}
        else:  # CAP_META
            meta = client.get_meta(self.doctype)
            self.result = {"meta": meta.get("data", meta)}
            self.source_doc_ids = []

        self.evidence = {
            "capability": cap,
            "principal": self.principal,
            "erp_snapshot_time": datetime.now(timezone.utc).isoformat(),
            "source_doc_ids": self.source_doc_ids,
            # AP provenance names the actual fixed read — caller legacy
            # doctype/report labels never describe what was read.
            "doctype": "" if cap == CAP_PAYABLES else self.doctype,
            "report": AP_REPORT if cap == CAP_PAYABLES else self.report,
            "calls": [
                {
                    "method": c.method,
                    "path": c.path,
                    "status": c.status,
                    "correlation_id": c.correlation_id,
                }
                for c in client.calls
            ],
            "workrun_id": getattr(self.task, "context", {}).get("workrun_id")
            or getattr(self.task, "task_id", ""),
        }
        if cap == CAP_PAYABLES:
            self.evidence.update(self._ap_observation)
        _refs_block = build_result_refs(
            site,
            capability,
            scope_target,
            self.source_doc_ids
            if capability in (CAP_READ_DOC, CAP_READ_LIST)
            else [],
            scope_params,
        )
        if cap == CAP_PAYABLES:
            # AP provenance names each row's own native voucher type+number
            # (captured pre-projection); the scope ref above already binds the
            # fixed report and the typed query.
            _refs_block["source_refs"] = list(self._ap_source_refs)
        self.evidence.update(_refs_block)

    def export(self) -> None:
        self.out_dir.mkdir(parents=True, exist_ok=True)
        result_path = self.out_dir / "erp_read_result.json"
        result_path.write_text(
            json.dumps(self.result, ensure_ascii=False, default=str,
                       indent=2)
        )
        evidence_path = self.out_dir / "evidence.json"
        evidence_path.write_text(
            json.dumps(self.evidence, ensure_ascii=False, default=str,
                       indent=2)
        )
        self.deliverables = (
            Deliverable(
                "erp-read-result", _sha(result_path), "result_json",
                str(result_path),
            ),
            Deliverable(
                "erp-read-evidence", _sha(evidence_path), "evidence_json",
                str(evidence_path),
            ),
        )

    # -- pipeline protocol ----------------------------------------------------
    def ingest(self) -> None:
        """No file inputs — params live in context; validation happens
        in fetch() (pre-HTTP). Kept for the protocol."""
        self.ingest_errors = []

    def analyze(self) -> None:
        """The fetch IS the analysis for a read pack — protocol no-op
        when the executor drives steps() instead."""

    def canonicals(self) -> dict:
        return {"evidence": self.evidence, "result": self.result}

    def steps(self) -> list[PipelineStep]:
        export_step = PipelineStep(
            "export", self.export, requires=("write", _res(self.out_dir))
        )
        base_export = self.export

        def run_and_declare() -> None:
            base_export()
            export_step.deliverables = self.deliverables

        export_step.fn = run_and_declare
        return [
            PipelineStep(
                "fetch", self.fetch, requires=("read", self._scope())
            ),
            export_step,
        ]

    def run(self) -> None:
        self.ingest()
        self.fetch()
        self.export()


def _as_list(v) -> list[str]:
    if v is None or v == "":
        return []
    if isinstance(v, (list, tuple)):
        return [str(x) for x in v]
    s = str(v).strip()
    if s.startswith("["):
        try:
            return [str(x) for x in json.loads(s)]
        except ValueError:
            pass
    return [x.strip() for x in s.split(",") if x.strip()]


def _as_dict(v) -> dict:
    if v is None or v == "":
        return {}
    if isinstance(v, dict):
        return dict(v)
    try:
        d = json.loads(str(v))
        return d if isinstance(d, dict) else {}
    except ValueError:
        return {}
