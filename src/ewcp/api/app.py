"""M-1 intake API — governed WorkRuns over HTTP.

Endpoints:
  GET    /outcomes                   registered outcome specs (wire view)
  POST   /outcomes/{type}/run        direct run — generated per spec
  GET    /workruns                   workrun_status list projection
                                     (tenant-scoped; ?workrun_ids=a,b)
  GET    /workruns/{id}              run status + deliverables + ingest errors
  GET    /workruns/{id}/deliverables/{did}  download a produced artifact
  POST   /workruns/{id}/decisions    human approval -> close -> manifest
  GET    /metrics/summary            P1.5 telemetry: involvement x in-lane
  GET    /metrics/cost-per-accepted-outcome  North-Star $/accepted (§11/§16)
  GET    /workruns/{id}/manifest     sealed manifest once VERIFIED
  GET    /workruns/{id}/evidence     evidence export (manifest + digests)
  GET    /workruns/{id}/evidence.zip evidence + deliverables as one zip
  GET    /verify/{manifest_hash}     public seal permalink (no auth)
  POST   /verify                     verify-by-them: evidence + files
  DELETE /workruns/{id}              retention delete (run + artifacts)
  POST   /schedules                  create a recurring governed intake
  GET    /schedules[/{id}]           tenant's schedules
  DELETE /schedules/{id}             remove a schedule
  POST   /intake/email               inbound email -> governed intake
                                     (raw RFC822 from the tenant's relay)

P0 demo hardening (demo-council-2026-10):
- Tenant auth: when `tenant_keys` (api_key -> tenant_id) is configured,
  every endpoint derives the tenant from `X-Api-Key` — a claimed
  tenant_id can never cross tenants (IDOR closed). With no keys the app
  runs dev-mode: callers claim `tenant_id` as before.
- Upload caps: per-file byte caps + zip entry count + total uncompressed
  size (zip-bomb). Violations -> 413.
- Rate limit: slowapi per api-key (fallback client IP).
- Async execution: engine.run is dispatched on a worker thread so the
  event loop is never blocked by ingest/recon CPU work. (Full
  202-persist-before-dispatch is kernel-council cluster 3 — deferred.)
- General-lane intake is fully async: POST /tasks persists the run
  RUNNING (pre-dispatch stub — kill-honest like M-EA4) and hands the
  attempt drive to a background thread, so the response never waits
  on port.turn. Packs stay sync (fast; their 422/missing-input
  contracts depend on the immediate result).
- ingest_errors/skipped are persisted per run (run_summary.json) and
  surfaced on run views — failures are visible, not silent.
- Reconcile-on-boot (lifespan): a run persisted as `running` means the
  last process died mid-attempt — it is closed FAILED at startup
  ('interrupted by process restart') so the UI never spins forever.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import io
import json
import logging
import os
import re
import shutil
import sqlite3
import threading
import time
import unicodedata
import uuid
import zipfile
from collections import Counter
from collections.abc import Mapping
from contextlib import asynccontextmanager
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi import Body, FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware
from slowapi.util import get_remote_address
from starlette.concurrency import run_in_threadpool

from ewcp.kernel.errors import (
    BudgetAdmissionStateError,
    BudgetCapMismatch,
    BudgetExceeded,
    KernelError,
    TenantBudgetExceeded,
)
from ewcp.kernel.evidence import (
    compute_seal,
    CheckResult,
    StateCheck,
    VerificationManifest,
)
from ewcp.capability.descriptor import (
    CAPABILITY_CONTRACT_VERSION,
    capability_id,
    descriptor_for,
)
from ewcp.foundation.invoke import _KERNEL_CTX_KEYS
from ewcp.kernel.errors import KernelError
from ewcp.kernel.gateway import CapabilityGateway
from ewcp.kernel.models import (
    DecisionOption,
    DecisionStatus,
    HumanDecision,
    InvalidTransition,
    TaskMode,
    TaskRequest,
    TaskStatus,
    WorkRun,
)
from ewcp.kernel.outcome import (
    GENERAL_OUTCOME_TYPE,
    CheckContext,
    InputReq,
    OutcomeRegistry,
    OutcomeSpec,
)
from ewcp.kernel.email_ingest import (
    map_attachments,
    message_id_key,
    parse_allowlist,
    parse_email_tokens,
    parse_mime,
    sender_allowed,
    sender_hash,
)
from ewcp.kernel.persistence import SqliteStore
from ewcp.kernel.finance_mandate import (
    MandateError,
    MandateResolver,
    authorize_financial_action,
)
from ewcp.kernel.proposed_action import (
    ProposalError,
    bind_approval,
    canonical_json,
    canonical_payload,
    check_approval_allowed,
    mark_invalid,
    mark_rejected,
    payload_hash_of,
    sweep_expired,
    validate_proposed_action,
    verify_executable,
)
from ewcp.kernel.source_events import (
    DENY_USE_DISPOSITIONS,
    SourceEventError,
    event_fingerprint,
    event_view,
    validate_source_event,
)
from ewcp.kernel.write_dispatch import (
    WriteBridgeError,
    execute_governed_write,
    record_write_outcome,
)
from ewcp.kernel.run import WorkRunEngine
from ewcp.kernel.schedule import Schedule, Scheduler, next_fire, parse_cron
from ewcp.kernel.strategy import ExecutionStrategy, ExecutorRegistry
from ewcp.outcomes.dossier_check.spec import SPEC as DOSSIER_SPEC
from ewcp.outcomes.invoice_recon.spec import SPEC
from ewcp.outcomes.three_way_match.spec import SPEC as THREE_WAY_SPEC
from ewcp.outcomes.congno_doi_chieu.spec import SPEC as CONGNO_SPEC
from ewcp.outcomes.erp_reads.spec import SPEC as ERP_READS_SPEC
from ewcp.outcomes.erp_reads.source_refs import AP_CAPABILITY, AP_REPORT
from ewcp.outcomes.erp_writes.spec import SPEC as ERP_WRITE_PO_SPEC
from ewcp.runtime.deterministic import DeterministicExecutor
from ewcp.runtime.gemini_client import GeminiClient
from ewcp.runtime.llm_gateway import BudgetGuard, LLMGateway
from ewcp.runtime.router import route_intent

# zip members with no entry_accept on the InputReq are treated as docs
_DOC_SUFFIXES = {".xml", ".pdf", ".txt"}
# headroom for multipart boundaries/headers when pre-checking Content-Length
_MULTIPART_OVERHEAD = 1024 * 1024

# Run-view `counts` wire keys: int fields a pack's spec.summarize emits
# pass through, with the `n_` counter prefix stripped for the wire
# (n_pos -> pos, n_invoices -> invoices). Counters a pack does not emit
# stay absent rather than zero-filled.
def _count_key(k: str) -> str:
    return k[2:] if k.startswith("n_") else k


# --- WP-A5a governed-invoke contract ----------------------------------
# Context keys the kernel owns — stripped from caller-supplied form
# fields BEFORE context validation on the invoke route: the in-process
# invoker's reserved set (foundation/invoke.py:70-80) plus the invoke
# subtree and the request correlation fields (kernel-stamped, never
# caller-bound) plus grant/scope-looking fields — inert by construction
# (grants are minted from executor required_scopes, run.py:81-106) but
# stripped anyway so nothing caller-shaped reaches run state.
_INVOKE_CTX_STRIP = _KERNEL_CTX_KEYS | frozenset(
    {
        "invoke",
        "capability_id",
        "contract_version",
        "invocation_id",
        "execution_run_id",
        "granted_scopes",
        "grant",
        "capability_grant",
        # A5b: the governed-write subtree is kernel-minted (validated +
        # hashed by the invoke route) — a caller-supplied
        # `proposed_action` context key is stripped, never bound
        "proposed_action",
    }
)

# Stable error codes per docs/specs/006 — the wire body is
# {detail, error, message, ...extra}: `detail` keeps the plain-HTTP
# contract FastAPI clients already parse; `error` is the machine code.
_INVOKE_STATUS_ERRORS = {
    401: "unauthenticated",
    403: "tenant_mismatch",
    404: "unknown_capability",
    409: "conflict",
    413: "payload_too_large",
    422: "invalid_request",
}


class _InvokeHTTPError(HTTPException):
    """HTTPException carrying a stable machine `code` — raised by the
    invoke-path helpers so the route can emit the structured contract
    shape; on other routes it degrades to the plain HTTPException body."""

    def __init__(self, status_code: int, detail: str, code: str = ""):
        super().__init__(status_code=status_code, detail=detail)
        self.code = code


def _invoke_error(status: int, code: str, message: str, **extra):
    return JSONResponse(
        status_code=status,
        content={
            "detail": message,
            "error": code,
            "message": message,
            **extra,
        },
    )


def _invoke_exc(exc: HTTPException):
    """Map an HTTPException from a shared helper to the contract body —
    a tagged _InvokeHTTPError keeps its code; anything else maps by
    status so callers never see the bare {detail} shape on this route."""
    code = getattr(exc, "code", None) or _INVOKE_STATUS_ERRORS.get(
        exc.status_code, "invalid_request"
    )
    return _invoke_error(exc.status_code, code, str(exc.detail))


# Correlation ids are per-attempt metadata, not semantic payload: the
# kernel stamps them on the run and strips them from run context
# (_INVOKE_CTX_STRIP), so a retried attempt that mints a fresh
# invocation_id is the SAME request for dedup purposes — otherwise any
# client that generates per-attempt correlation ids could never replay
# (ADR 0006).
_FINGERPRINT_EXCLUDED_FIELDS = frozenset({"invocation_id", "execution_run_id"})


def _request_fingerprint(
    capability: str,
    form,
    uploads: dict[str, list[tuple[str, bytes]]],
    field_overrides: dict[str, str] | None = None,
) -> str:
    """sha256 over the semantic request: capability id + every non-file,
    non-correlation form field (post-parse) + per-slot sorted
    (sha256, name) members. Zip slots fingerprint their members, not the
    container bytes — the same docs re-zipped bind the same key.
    `field_overrides` replaces a field's raw text with its canonical
    form (A5b: `proposed_action` binds its normalized payload, so a
    replay re-encoded differently still matches)."""
    overrides = field_overrides or {}
    fields: dict[str, list[str]] = {}
    for k, v in form.multi_items():
        if isinstance(v, UploadFile) or k in _FINGERPRINT_EXCLUDED_FIELDS:
            continue
        fields.setdefault(k, []).append(str(overrides.get(k, v)))
    canon = {
        "capability_id": capability,
        "fields": {k: sorted(vs) for k, vs in sorted(fields.items())},
        "files": {
            slot: sorted(
                [hashlib.sha256(d).hexdigest(), n]
                for n, d in members
            )
            for slot, members in sorted(uploads.items())
        },
    }
    return hashlib.sha256(
        json.dumps(canon, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


logger = logging.getLogger(__name__)


class DecisionIn(BaseModel):
    # self-declared display name only — the audit identity derives from
    # the authenticated principal, never the body
    decided_by: str | None = None
    answer: str  # approve | reject | request_changes, or an ask-back option
    decision_id: str | None = None  # answering a specific pending decision


class BudgetAdmissionIn(BaseModel):
    """POST /budget/admissions — the product lane's pre-call budget gate
    (A3 Task 5 contract; docs/vnext/A3_BUDGET_ADMISSION.md).

    `cap_usd` is pinned at the account's first admission and immutable
    after; `reserve_usd` is the caller's worst-case estimate for the one
    physical call this admission covers. Money fields are Decimal —
    pydantic accepts str|float|int, and the API echoes them as strings."""

    tenant_id: str | None = None  # dev mode only (no tenant keys)
    execution_run_id: str
    cap_usd: Decimal
    reserve_usd: Decimal


class BudgetSettleIn(BaseModel):
    """Metered result of the admitted call — charged into the ledger
    under the admission's execution_run_id."""

    tokens: int
    usd: Decimal
    model: str = ""


class AcceptIn(BaseModel):
    # POST /workruns/{id}/accept — self-declared display name only; it
    # is NOT identity evidence. The audit principal derives from the
    # authenticated tenant key (and X-Ewcp-Actor when a trusted peer
    # asserts it) — see accept_outcome for the trust levels.
    # No free-text field: metric_events is append-only telemetry that
    # survives run deletion (hashes/ids only — never customer text).
    accepted_by: str | None = None


class ScheduleIn(BaseModel):
    """POST /schedules body — the recurring-intake contract. `context`
    is validated against the outcome's context_schema/required_context
    at create time; `input_bindings` is a pane hint the kernel stores
    verbatim (v1 assigns it no semantics)."""

    outcome_type: str
    cron: str
    timezone: str = "UTC"
    context: dict = {}
    input_bindings: dict = {}
    enabled: bool = True
    tenant_id: str | None = None  # dev mode only (no tenant keys)


def _manifest_view(m: VerificationManifest) -> dict:
    return {
        "workrun_id": m.workrun_id,
        "manifest_hash": m.manifest_hash,
        "seal": m.seal,
        "key_id": m.key_id,
        "deliverables": [dict(d) for d in m.deliverables],
        "checks": [
            {
                "name": c.name,
                "result": c.result.value,
                "detail": c.detail,
                "validator_ref": c.validator_ref,
                "evidence_hash": c.evidence_hash,
            }
            for c in m.checks
        ],
    }


def _redacted_manifest_view(m: VerificationManifest) -> dict:
    """Public projection of a sealed manifest (founder Q6): existence +
    verdict + seal only. Drops check `detail` (approver principals,
    verdict data), `evidence_hash`, `validator_ref` and `deliverables`
    (artifact names are business data). The full manifest requires
    `?full=1` + a valid tenant key on GET /verify/{hash}."""
    return {
        "workrun_id": m.workrun_id,
        "manifest_hash": m.manifest_hash,
        "seal": m.seal,
        "key_id": m.key_id,
        "checks": [
            {"name": c.name, "result": c.result.value}
            for c in m.checks
        ],
        "redacted": True,
    }


def _approval_check(decision: HumanDecision) -> StateCheck:
    """Bind the approver identity into the sealed manifest — a sealed
    result must name who approved it."""
    evidence = hashlib.sha256(
        json.dumps(
            {
                "decision_id": decision.decision_id,
                "workrun_id": decision.workrun_id,
                "decided_by": decision.decided_by,
                "answer": decision.answer,
                "decided_at": decision.decided_at,
            },
            sort_keys=True,
        ).encode()
    ).hexdigest()
    return StateCheck(
        name="human_approval",
        result=CheckResult.PASS,
        detail=json.dumps(
            {"decided_by": decision.decided_by, "answer": decision.answer},
            ensure_ascii=False,
        ),
        validator_ref="api:decision:v1",
        evidence_hash=evidence,
    )


def _intent_hash(intent: str) -> str:
    """sha256[:16] of the normalized intent — per-intent demand
    telemetry without persisting the raw text (PII-free). NFC +
    lowercase so rephrasing case/diacritic variants group together."""
    norm = unicodedata.normalize("NFC", intent.strip().lower())
    return hashlib.sha256(norm.encode()).hexdigest()[:16]


def _prefix_hash(intent: str) -> str:
    """sha256[:16] of the intent's normalized first-32-chars prefix —
    clusters demands that share an opening ("báo cáo công nợ cho khách
    A/B…") so the pack roadmap sees recurring need, not one-off
    phrasing. Stored, never the prefix itself (PII)."""
    norm = unicodedata.normalize("NFC", intent.strip().lower())
    return hashlib.sha256(norm[:32].encode()).hexdigest()[:16]


# Trusted M2M actor assertion: `user:<id>`-style principal names a
# trusted peer may forward on X-Ewcp-Actor (see _actor). Bounded so the
# header cannot smuggle structure into the audit principal.
_ACTOR_HEADER = re.compile(r"[a-z][a-z0-9_]*:[A-Za-z0-9][A-Za-z0-9_.@-]{0,127}")


def _tenant_keys_from_env() -> dict[str, str]:
    """`EWCP_TENANT_KEYS` as JSON {"api_key": "tenant_id"} or a
    comma-separated "key:tenant" list."""
    raw = os.environ.get("EWCP_TENANT_KEYS", "").strip()
    if not raw:
        return {}
    if raw.startswith("{"):
        return dict(json.loads(raw))
    return {
        k.strip(): t.strip()
        for k, t in (pair.split(":", 1) for pair in raw.split(","))
    }


def _external_write_allowlist_from_env() -> frozenset[str]:
    """`EWCP_EXTERNAL_WRITE_ALLOWLIST` — comma-separated outcome_types
    allowed to register as `external_write` (A5b plan §7). Unset/empty =
    deny-all, exactly today's fail-closed behavior; the unlock is a
    founder-set config surface, never a deleted check."""
    raw = os.environ.get("EWCP_EXTERNAL_WRITE_ALLOWLIST", "")
    return frozenset(
        t.strip() for t in raw.split(",") if t.strip()
    )


def _write_approvers_from_env() -> frozenset[str]:
    """`EWCP_WRITE_APPROVERS` — optional allowlist of principals
    (`user:<u>@tenant:<t>`) permitted to approve governed writes. Empty
    = any authenticated principal may approve (C05 policy surface —
    plan §12 Q1 leaves the role shape to the founder)."""
    raw = os.environ.get("EWCP_WRITE_APPROVERS", "")
    return frozenset(
        t.strip() for t in raw.split(",") if t.strip()
    )


def create_app(
    store_dir: Path | str = "var/ewcp",
    work_dir: Path | str = "var/work",
    *,
    tenant_keys: dict[str, str] | None = None,
    rate_limit: str = "240/minute",
    run_rate_limit: str = "30/minute",
    max_zip_bytes: int = 50 * 1024 * 1024,
    max_books_bytes: int = 10 * 1024 * 1024,
    max_zip_entries: int = 1000,
    max_unpacked_bytes: int = 200 * 1024 * 1024,
    retention_days: int | None = None,
    idempotency_ttl_s: float = 24 * 3600,
    clarify_ttl_s: float | None = None,
    abandoned_ttl_s: float | None = None,
    scheduler_poll_s: float | None = None,
    retention_sweep_s: float | None = None,
    require_auth: bool | None = None,
    email_tokens: dict[str, str] | None = None,
    email_senders: dict[str, tuple[str, ...] | list[str]] | None = None,
    email_max_bytes: int | None = None,
    email_max_attachments: int | None = None,
    email_max_text: int | None = None,
    llm_api_key: str | None = None,
    llm_model: str = "gemini-3.5-flash",
    llm_budget_usd: float = 0.50,
    budget_admission_ttl_s: float = 300.0,
    tenant_daily_cap_usd: Decimal | None = None,
    tenant_monthly_cap_usd: Decimal | None = None,
    run_cap_usd: Decimal | None = None,
    extra_specs: tuple[OutcomeSpec, ...] = (),
    foundation_port=None,
    foundation_cfg=None,
    auto_accept_verified: bool | None = None,
    external_write_allowlist: frozenset[str] | set[str] | None = None,
    write_approvers: frozenset[str] | set[str] | None = None,
    write_allow_self_approval: bool | None = None,
    mandate_resolver: MandateResolver | None = None,
) -> FastAPI:
    store_dir = Path(store_dir)
    work_dir = Path(work_dir)
    store_dir.mkdir(parents=True, exist_ok=True)
    store = SqliteStore(store_dir / "runs.db")
    if tenant_keys is None:
        tenant_keys = _tenant_keys_from_env()
    if require_auth is None:
        require_auth = os.environ.get("EWCP_REQUIRE_AUTH", "").lower() in {
            "1", "true", "yes",
        }
    if require_auth and not tenant_keys:
        # a keyed deploy with a forgotten env would silently run fully
        # open — refuse to boot instead
        raise RuntimeError(
            "require_auth is set but no tenant keys are configured"
        )
    if auto_accept_verified is None:
        # A2′ acceptance policy: default ON only in pure dev mode (no
        # tenant keys — nothing is authenticated). Any keyed deployment
        # must opt in via EWCP_AUTO_ACCEPT_VERIFIED=1; otherwise the
        # accepted denominator stays honest and waits for POST /accept.
        _auto_env = os.environ.get("EWCP_AUTO_ACCEPT_VERIFIED", "").lower()
        auto_accept_verified = (
            _auto_env in {"1", "true", "yes"} if _auto_env else not tenant_keys
        )
    if external_write_allowlist is None:
        external_write_allowlist = _external_write_allowlist_from_env()
    if write_approvers is None:
        write_approvers = _write_approvers_from_env()
    if write_allow_self_approval is None:
        # approver ≠ requester enforced BY DEFAULT (policy layer); the
        # demo lane opts out explicitly — plan §12 Q1 records the demo
        # self-approval default as a founder call
        write_allow_self_approval = os.environ.get(
            "EWCP_WRITE_ALLOW_SELF_APPROVAL", ""
        ).lower() in {"1", "true", "yes"}
    if retention_days is None:
        retention_days = int(os.environ.get("EWCP_RETENTION_DAYS", "30"))
    if clarify_ttl_s is None:
        # a clarify with no routed follow-up inside this window counts
        # as a conversion fail (dead) at read time
        clarify_ttl_s = float(
            os.environ.get("EWCP_CLARIFY_TTL_S", str(24 * 3600))
        )
    if abandoned_ttl_s is None:
        # a governed run untouched past this window counts as abandoned
        abandoned_ttl_s = float(
            os.environ.get("EWCP_ABANDONED_TTL_S", str(24 * 3600))
        )
    if scheduler_poll_s is None:
        # due-schedule poll interval; <=0 disables the background loop
        # (single-shot deploys, tests driving tick() manually)
        scheduler_poll_s = float(
            os.environ.get("EWCP_SCHEDULER_POLL_S", "30")
        )
    if retention_sweep_s is None:
        # periodic retention sweep cadence inside the lifespan loop
        # (M-EA5); <=0 disables the periodic pass — the request-time
        # sweeps on POST /tasks|/outcomes|/email still apply
        retention_sweep_s = float(
            os.environ.get("EWCP_RETENTION_SWEEP_S", "3600")
        )

    # Email intake (P2a): fail-closed — no EWCP_EMAIL_TOKENS means the
    # endpoint does not exist (404); a tenant with no EWCP_EMAIL_SENDERS
    # entry denies every sender (403).
    if email_tokens is None:
        email_tokens = parse_email_tokens(
            os.environ.get("EWCP_EMAIL_TOKENS", "")
        )
    if email_senders is None:
        email_senders = parse_allowlist(
            os.environ.get("EWCP_EMAIL_SENDERS", "")
        )
    email_senders = {
        t: tuple(str(s).strip().lower() for s in pats)
        for t, pats in email_senders.items()
    }
    if email_max_bytes is None:
        email_max_bytes = int(
            os.environ.get("EWCP_EMAIL_MAX_BYTES", str(25 * 1024 * 1024))
        )
    if email_max_attachments is None:
        email_max_attachments = int(
            os.environ.get("EWCP_EMAIL_MAX_ATTACHMENTS", "20")
        )
    if email_max_text is None:
        # subject+body chars offered to the intent router — the LLM only
        # ever sees this intent string, never raw MIME or headers
        email_max_text = int(
            os.environ.get("EWCP_EMAIL_MAX_TEXT", "4000")
        )

    # HMAC key sealing manifests: without it /verify can only prove file
    # integrity, not that this service produced the manifest. Deploys
    # enforcing auth must also seal — otherwise verification is theater.
    seal_key_raw = os.environ.get("EWCP_SEAL_KEY", "").strip()
    if require_auth and not seal_key_raw:
        raise RuntimeError(
            "require_auth is set but EWCP_SEAL_KEY is missing"
        )
    seal_key = seal_key_raw.encode() if seal_key_raw else None
    # rotation bookkeeping (M-EA5): EWCP_SEAL_KEY_ID names the current
    # signing key on new manifests; EWCP_SEAL_KEY_PREVIOUS keeps retired
    # keys in a verify-only ring — "kid=secret,kid2=secret2". See
    # docs/ops/SEAL_KEY_ROTATION.md.
    seal_key_id = os.environ.get("EWCP_SEAL_KEY_ID", "").strip() or None
    seal_ring: list[tuple[str | None, bytes]] = (
        [(seal_key_id, seal_key)] if seal_key is not None else []
    )
    for entry in os.environ.get("EWCP_SEAL_KEY_PREVIOUS", "").split(","):
        entry = entry.strip()
        if not entry:
            continue
        kid, sep, key = entry.partition("=")
        if not sep:
            raise RuntimeError(
                "EWCP_SEAL_KEY_PREVIOUS entries must be 'key_id=secret'"
            )
        seal_ring.append((kid.strip() or None, key.strip().encode()))

    def _seal_ok(manifest_hash: str, seal: str | None) -> bool | None:
        """Recompute the HMAC over every configured key — true when any
        matches (the rotation window keeps retired keys usable);
        None when no key is configured at all."""
        if not seal_ring:
            return None
        return any(
            hmac.compare_digest(
                compute_seal(manifest_hash or "", k) or "",
                seal or "",
            )
            for _, k in seal_ring
        )

    outcomes = OutcomeRegistry(
        external_write_allowlist=external_write_allowlist
    )
    outcomes.register(SPEC)
    outcomes.register(DOSSIER_SPEC)
    outcomes.register(THREE_WAY_SPEC)
    outcomes.register(CONGNO_SPEC)
    outcomes.register(ERP_READS_SPEC)
    if ERP_WRITE_PO_SPEC.outcome_type in external_write_allowlist:
        # the A5b unlock (ADR 0007 §7): the deployment's founder-set
        # allowlist admits this ONE external_write spec — the registry's
        # own deny stays as the structural net, but an unconfigured
        # deploy must still boot (fail-closed = capability absent →
        # 404 unknown_capability, never a boot crash)
        outcomes.register(ERP_WRITE_PO_SPEC)
    for _spec in extra_specs:
        # pack seam: a new outcome registers here — no other app.py
        # line (factory/grants/ask-back/decisions/router) needs it
        outcomes.register(_spec)
    engine = WorkRunEngine(
        ExecutorRegistry(), outcomes=outcomes, store=store,
        seal_key=seal_key, seal_key_id=seal_key_id,
        auto_accept_verified=auto_accept_verified,
    )

    # Foundation lane (spec 005): an unmapped intent falls back to the
    # governed general agent when a port is wired — never to a clarify
    # dead-end. No port → the historical clarify response stands.
    foundation_executor = None
    # the provider key serves both the intent router and the general
    # lane's ModelBroker — read once, used by both blocks below
    llm_key = llm_api_key or os.environ.get("EWCP_LLM_API_KEY")

    # P1 cost controls: tenant day/month ceilings over the shared
    # ledger + a server-side floor on every execution run's cap.
    # Unset = no cap (pre-P1 behavior). An invalid value refuses boot
    # — a malformed cap must never read as "unlimited".
    def _cap_env(name: str, fallback: Decimal | None) -> Decimal | None:
        raw = os.environ.get(name, "").strip()
        if not raw:
            return fallback
        cap = Decimal(raw)
        if cap < 0:
            raise ValueError(f"{name} must be >= 0 (got {raw!r})")
        return cap

    run_cap = _cap_env("EWCP_RUN_CAP_USD", run_cap_usd)
    tenant_window_caps: tuple[tuple[str, float, Decimal], ...] = tuple(
        (name, secs, cap)
        for name, secs, cap in (
            (
                "day",
                86400.0,
                _cap_env(
                    "EWCP_TENANT_DAILY_CAP_USD", tenant_daily_cap_usd
                ),
            ),
            (
                "month",
                30 * 86400.0,
                _cap_env(
                    "EWCP_TENANT_MONTHLY_CAP_USD",
                    tenant_monthly_cap_usd,
                ),
            ),
        )
        if cap is not None
    )

    foundation_ws_base = None
    foundation_broker = None
    if foundation_port is not None:
        from ewcp.capability.registry import (
            CapabilityRegistry,
            register_builtin_tools,
            register_pack_capabilities,
        )
        from ewcp.foundation.executor import FoundationAgentExecutor
        from ewcp.foundation.invoke import CapabilityInvoker
        from ewcp.foundation.port import FoundationConfig
        from ewcp.policy.egress import DataEgressPolicy
        from ewcp.runtime.model_broker import ModelBroker, set_broker
        from ewcp.sandbox.exec_wrapper import ensure_wrapper

        if foundation_cfg is None:
            foundation_cfg = FoundationConfig.from_env()
        if foundation_cfg.net_mode not in ("deny_all", "allowlist"):
            raise ValueError(
                f"net_mode {foundation_cfg.net_mode!r} must be "
                "deny_all|allowlist"
            )
        capabilities = CapabilityRegistry()
        register_builtin_tools(capabilities)
        register_pack_capabilities(capabilities, outcomes)
        # wrapper + jail scripts live outside every workspace — the
        # agent cannot write them (spec §4.1)
        from ewcp.sandbox.jail import (
            ensure_egress_forwarder,
            ensure_jail,
            ensure_jail_etc,
        )

        ensure_wrapper(work_dir / "_sandbox_bin")
        ensure_jail(work_dir / "_sandbox_bin")
        ensure_jail_etc(work_dir / "_sandbox_bin")
        ensure_egress_forwarder(work_dir / "_sandbox_bin")
        foundation_ws_base = (
            Path(foundation_cfg.workspace_base)
            if foundation_cfg.workspace_base
            else work_dir / "_general_ws"
        )
        # M-EA2 governed invoke: the invoker's run dispatch is wired
        # below (after _post_run_decisions exists) — until then it is
        # inert and reports invoke_unavailable, fail-closed.
        foundation_invoker = CapabilityInvoker(
            store=store,
            outcomes=outcomes,
            work_dir=work_dir,
            idem_ttl_s=idempotency_ttl_s,
        )
        # M-EA3: the lane's paid model calls are governed by a broker
        # minting per-WorkRun virtual keys over the gateway. No provider
        # key -> no broker -> the adapter fails closed before any call.
        if llm_key:
            # Q38/M-EA5: every governed call checks the tenant's
            # data-egress classification before payload leaves the
            # runtime — EWCP_TENANT_DATA_CLASS wires the map.
            # P1: EWCP_RUN_CAP_USD floors the pane run cap too (env
            # only tightens, never loosens) and tenant day/month
            # ceilings check every governed call (best-effort reads).
            _broker_cap = Decimal(str(foundation_cfg.budget_usd))
            if run_cap is not None:
                _broker_cap = min(_broker_cap, run_cap)
            foundation_broker = ModelBroker(
                client=GeminiClient(api_key=llm_key),
                price_per_mtok_usd=Decimal(
                    str(foundation_cfg.token_usd_per_mtok)
                ),
                cap_usd=_broker_cap,
                max_output_tokens=foundation_cfg.max_output_tokens,
                store=store,
                egress_policy=DataEgressPolicy.from_env(os.environ),
                window_caps=tenant_window_caps,
            )
        foundation_executor = FoundationAgentExecutor(
            port=foundation_port,
            cfg=foundation_cfg,
            store=store,
            gateway=CapabilityGateway(),
            workspace_base=foundation_ws_base,
            input_root=work_dir,
            capabilities=capabilities,
            invoker=foundation_invoker,
            model_broker=foundation_broker,
        )
        # publish for the in-process adapter (extension resolves it
        # lazily through ewcp.runtime.model_broker.get_broker)
        set_broker(foundation_broker)
    else:
        # no general lane -> no broker may serve this process
        from ewcp.runtime.model_broker import set_broker

        set_broker(None)

    # LLM intent router (spec 002): egress = intent text only, every call
    # metered through LLMGateway with a per-task budget cap (invariant 7).
    # No key → keyword fallback only; the gateway never sees file bytes.
    llm_gateway = None
    if llm_key:
        llm_gateway = LLMGateway(
            client=GeminiClient(api_key=llm_key),
            price_per_1k_tokens_usd=Decimal(
                os.environ.get("EWCP_LLM_PRICE_PER_1K", "0.0004")
            ),
            store=store,
        )
    llm_model = os.environ.get("EWCP_LLM_MODEL", llm_model)
    llm_budget = Decimal(
        os.environ.get("EWCP_LLM_BUDGET_USD", str(llm_budget_usd))
    )

    @asynccontextmanager
    async def _lifespan(_app: FastAPI):
        # reconcile-on-boot: rows still `running` belong to attempts the
        # last process took down with it — fail them before serving, so
        # the UI shows a terminal state instead of an infinite spinner.
        # Paused statuses resume via decisions/inputs — left untouched.
        for r in engine.reconcile_interrupted():
            _record_run_resolution(
                r,
                "interrupted"
                if r.status is TaskStatus.INTERRUPTED
                else "failed",
            )
            if r.status is TaskStatus.INTERRUPTED:
                _post_resume_decision(r.workrun_id)
        # #111: a run sealed VERIFIED under auto_accept policy but whose
        # process died before the policy emit gets its RECORDED intent
        # replayed here (via='policy-reconcile') — never a forged human
        # acceptance, idempotent across restarts.
        engine.reconcile_unaccepted_policy()
        # scheduler loop: one immediate tick catches up runs missed
        # while the process was down (catch-up-once policy), then polls.
        # The same loop drives the periodic retention sweep (M-EA5):
        # when schedules are disabled the sweep still runs at its own
        # cadence — retention is hygiene, not a scheduler feature.
        sched_task: asyncio.Task | None = None
        poll = (
            scheduler_poll_s
            if scheduler_poll_s > 0
            else retention_sweep_s
        )
        if poll > 0:
            stop = asyncio.Event()
            last_sweep = 0.0

            async def _sched_loop() -> None:
                nonlocal last_sweep
                while not stop.is_set():
                    if scheduler_poll_s > 0:
                        try:
                            # sync sqlite + pipeline work stays off the
                            # event loop, same as request-dispatched runs
                            await run_in_threadpool(scheduler.tick)
                        except Exception:
                            logger.exception("scheduler tick failed")
                    if (
                        retention_sweep_s > 0
                        and time.time() - last_sweep >= retention_sweep_s
                    ):
                        try:
                            await run_in_threadpool(_sweep_retention)
                        except Exception:
                            logger.exception("retention sweep failed")
                        last_sweep = time.time()
                    try:
                        await asyncio.wait_for(
                            stop.wait(), timeout=poll
                        )
                    except TimeoutError:
                        pass

            sched_task = asyncio.create_task(_sched_loop())
        try:
            yield
        finally:
            if sched_task is not None:
                stop.set()
                sched_task.cancel()
                await asyncio.gather(sched_task, return_exceptions=True)

    def _post_resume_decision(workrun_id: str) -> None:
        """M-EA4: an INTERRUPTED general run is resumable — surface it
        as a pending question so the operator (not the boot) decides
        when to re-drive; auto-resume on boot would spend LLM budget
        unannounced. Deduped: a still-pending question stays."""
        if any(
            d.kind == "resume_interrupted"
            for d in store.list_pending_decisions(workrun_id)
        ):
            return
        store.save_decision(
            HumanDecision(
                workrun_id=workrun_id,
                kind="resume_interrupted",
                prompt=(
                    "Run bị gián đoạn khi process restart — "
                    "chạy lại từ checkpoint gần nhất?"
                ),
                options=(
                    DecisionOption(
                        id="resume_run",
                        label="Chạy lại",
                        action="resume_run",
                    ),
                ),
            )
        )

    app = FastAPI(title="EWCP intake", version="0.2", lifespan=_lifespan)
    # pipelines hold ingest/recon context needed to build close() checks;
    # when absent (restart) decide() rebuilds it from the persisted inputs.
    app.state.pipelines = {}
    from ewcp.delegated_site import UnavailableSiteConfig, load_delegated_site_config

    delegated_erp_site_config = load_delegated_site_config()
    if isinstance(delegated_erp_site_config, UnavailableSiteConfig):
        logging.getLogger("ewcp.api").error("delegated_erp_site_config_unavailable")
    app.state.delegated_erp_site_config = delegated_erp_site_config

    # key_func param must be named `request` — slowapi inspects the
    # signature to decide whether to pass it. Only *valid* keys get a
    # per-key bucket — bogus/rotating keys share the client-IP bucket,
    # so they can't mint fresh quotas to brute-force or bypass limits.
    def _api_key(request: Request) -> str:
        """Tenant key from X-Ewcp-Api-Key (extension contract) or the
        legacy X-Api-Key name direct clients still use."""
        return request.headers.get("x-ewcp-api-key") or request.headers.get(
            "x-api-key", ""
        )

    limiter = Limiter(
        key_func=lambda request: (
            _api_key(request)
            if _api_key(request) in tenant_keys
            else get_remote_address(request)
        ),
        default_limits=[rate_limit],
    )
    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
    app.add_middleware(SlowAPIMiddleware)

    @app.get("/", include_in_schema=False)
    def index():
        return FileResponse(
            Path(__file__).parent / "static" / "index.html"
        )

    def _auth_tenant(request: Request) -> str | None:
        """Authenticated tenant from X-Api-Key; None in dev mode (no keys
        configured) where callers claim tenant_id themselves."""
        if not tenant_keys:
            return None
        tenant = tenant_keys.get(_api_key(request))
        if tenant is None:
            raise HTTPException(401, "missing or invalid X-Api-Key")
        return tenant

    def _actor(request: Request, declared: str | None) -> str:
        """The deciding principal — derived from the authenticated
        tenant key, never trusted from the request body. The body's
        `decided_by` is kept as decider_label (display text) and logged
        when it disagrees with the principal.

        A trusted M2M peer holding the tenant key (the product's
        extension) may assert the acting product user through the
        `X-Ewcp-Actor` header, recorded as `<actor>@tenant:<tenant>` so
        the audit principal binds the individual user under the tenant
        credential. The header is only honored alongside tenant-key
        auth; a malformed value falls back to the tenant principal."""
        tenant = _auth_tenant(request)
        if tenant is not None:
            asserted = request.headers.get("x-ewcp-actor")
            if asserted is not None:
                asserted = asserted.strip()
                if _ACTOR_HEADER.fullmatch(asserted):
                    if declared and declared != asserted:
                        logger.info(
                            "decision declared_by %r recorded as label — "
                            "audit identity is %r@tenant:%s",
                            declared,
                            asserted,
                            tenant,
                        )
                    return f"{asserted}@tenant:{tenant}"
                logger.warning(
                    "decision ignored malformed X-Ewcp-Actor %r — "
                    "falling back to tenant principal",
                    asserted,
                )
            principal = f"tenant:{tenant}"
            if declared and declared != principal:
                logger.info(
                    "decision declared_by %r recorded as label — "
                    "audit identity is %r",
                    declared,
                    principal,
                )
            return principal
        return declared or "dev:anonymous"

    def _load_scoped(workrun_id: str, request: Request):
        """Load a run, hiding cross-tenant existence behind 404."""
        try:
            run = store.load_run(workrun_id)
        except Exception:
            raise HTTPException(404, f"unknown workrun {workrun_id}")
        tenant = _auth_tenant(request)
        if tenant is not None and run.task.tenant_id != tenant:
            raise HTTPException(404, f"unknown workrun {workrun_id}")
        return run

    def _guard_personal_erp_run_read(
        run: WorkRun,
        request: Request,
        *,
        allow_write_status_view: bool = False,
    ) -> None:
        """Re-authorize stored personal ERP content at use time.

        Reads require the owner/tenant/actor match, the accepted V4 typed
        delegated identity (duplicate/site/kind checked), per-attempt
        artifact/SHA/principal binding, canonical source refs + tenant
        tombstones, and a fresh current-Frappe doc/list re-read before any
        stored bytes are served. Writes never expose result bytes; only a
        requester-bound status view is allowed (and redacted downstream).
        """
        if run.task.outcome_type == "erp_write_po":
            tenant = _auth_tenant(request)
            actor = request.headers.get("x-ewcp-actor", "")
            pa = run.task.context.get("proposed_action")
            requester = pa.get("requester") if isinstance(pa, dict) else None
            if (
                tenant is None
                or not isinstance(requester, str)
                or not _ACTOR_HEADER.fullmatch(actor)
                or requester != f"{actor}@tenant:{tenant}"
            ):
                raise HTTPException(404, f"unknown workrun {run.workrun_id}")
            if allow_write_status_view:
                return
            raise HTTPException(403, "personal ERP result unavailable")
        if run.task.outcome_type != "erp_reads":
            return

        tenant = _auth_tenant(request)
        owner = run.task.context.get("delegated_erp_owner")
        actor = request.headers.get("x-ewcp-actor", "")
        if (
            tenant is None
            or not isinstance(owner, str)
            or not _ACTOR_HEADER.fullmatch(actor)
            or actor != owner
        ):
            raise HTTPException(404, f"unknown workrun {run.workrun_id}")

        from ewcp.delegated_site import GuardAccept, evaluate_delegated_guard

        site_config = getattr(app.state, "delegated_erp_site_config", None)
        accepted = evaluate_delegated_guard(
            list(request.headers.raw),
            site_config,
            route="erp_reads",
            tenant_mode="configured",
        )
        if not isinstance(accepted, GuardAccept) or accepted.actor != actor:
            raise HTTPException(403, "personal ERP result unavailable")

        def unavailable() -> HTTPException:
            return HTTPException(403, "personal ERP result unavailable")

        def load_bound_json(deliverable, expected_kind: str):
            if deliverable.kind != expected_kind or not deliverable.uri:
                raise unavailable()
            task_dir = (work_dir / run.task.task_id).resolve()
            path = Path(deliverable.uri).resolve()
            try:
                path.relative_to(task_dir)
            except ValueError as exc:
                raise unavailable() from exc
            try:
                content = path.read_bytes()
                if hashlib.sha256(content).hexdigest() != deliverable.sha256:
                    raise unavailable()
                return json.loads(content)
            except (OSError, ValueError) as exc:
                raise unavailable() from exc

        # Every attempt's result must be paired with its exact evidence
        # digest; historical attempts remain reachable in WorkRun views.
        attempt_bindings: list[tuple[dict, dict]] = []
        if not run.attempts:
            raise unavailable()
        for attempt in run.attempts:
            evidence_refs = [
                d for d in attempt.deliverables
                if d.deliverable_id == "erp-read-evidence"
            ]
            result_refs = [
                d for d in attempt.deliverables
                if d.deliverable_id == "erp-read-result"
            ]
            if len(evidence_refs) != 1 or len(result_refs) != 1:
                raise unavailable()
            evidence = load_bound_json(evidence_refs[0], "evidence_json")
            result = load_bound_json(result_refs[0], "result_json")
            if not isinstance(evidence, dict) or not isinstance(result, dict):
                raise unavailable()
            attempt_bindings.append((evidence, result))

        context = run.task.context
        capability = context.get("capability")
        # AP (report-based) is served through its own provenance/re-read branch
        # below; it is NOT a doc/list capability and never borrows their
        # validation. Every other report/AR/meta capability stays denied.
        if capability not in {"erp_read_doc", "erp_read_list", AP_CAPABILITY}:
            raise unavailable()
        principals = [e.get("principal") for e, _ in attempt_bindings]
        if (
            not principals
            or any(not isinstance(value, str) or not value for value in principals)
            or len(set(principals)) != 1
            or accepted.subject != principals[0]
        ):
            raise unavailable()

        from ewcp.outcomes.erp_reads.source_refs import require_source_refs

        expected_site = getattr(site_config, "base", None)
        if not isinstance(expected_site, str) or not expected_site:
            raise unavailable()
        try:
            require_source_refs(
                tenant_id=run.task.tenant_id,
                context=context,
                attempt_bindings=attempt_bindings,
                expected_site=expected_site,
                store=store,
            )
        except Exception as exc:  # noqa: BLE001 — any provenance deny is fixed
            raise unavailable() from exc

        from ewcp.erp_delegation import delegated_erp_call
        from ewcp.outcomes.erp_reads import ErpClient
        from ewcp.outcomes.erp_reads.pipeline import _as_dict, _as_list

        def _ap_current_result(client, evidence: dict) -> dict:
            """Fresh native Accounts Payable read → the CURRENT projected view.

            Same fixed report and constructed query as the producer, parsed by
            the SAME ``parse_ap_report`` normalization (one positional-total
            contract) and reduced by the SAME ``ap_row_identities`` rule. The
            current ordered pre-projection identities, the retained
            non-document row count and the projected view must equal the stored
            evidence/result — any identity/order/multiplicity/field/value/
            disappearance difference denies. Zero rows is an honest empty view,
            not a denial.
            """
            from ewcp.outcomes.erp_reads.pipeline import parse_ap_report
            from ewcp.outcomes.erp_reads.source_refs import ap_row_identities

            company = str(context.get("company") or "")
            supplier = str(context.get("supplier") or "")
            report_date = str(context.get("report_date") or "")
            if not company or not supplier or not report_date:
                raise unavailable()
            rep = client.run_report(
                AP_REPORT,
                {
                    "company": company,
                    "report_date": report_date,
                    "party_type": "Supplier",
                    "party": [supplier],
                },
            )
            pre_rows, current_rows, _axes = parse_ap_report(
                rep, _as_list(context.get("requested_fields"))
            )
            current = ap_row_identities(
                str(evidence.get("erp_site_id") or ""), pre_rows
            )
            if (
                current.names != evidence.get("source_doc_ids")
                or current.refs != evidence.get("source_refs")
                or current.identityless != evidence.get("identityless_rows")
            ):
                raise unavailable()
            return {
                "report_result": current_rows,
                "row_count": len(current_rows),
            }

        try:
            with delegated_erp_call(
                auth_kind=accepted.auth_kind,
                material=accepted.material,
                site=accepted.site,
                request_base=expected_site,
                expected_frappe_user=accepted.subject,
                tenant_id=run.task.tenant_id,
                actor=actor,
                workrun_id=run.workrun_id,
            ):
                client = ErpClient.from_env()
                try:
                    for evidence, stored_result in attempt_bindings:
                        refs = evidence["source_doc_ids"]
                        doctype = evidence["doctype"]
                        if capability == AP_CAPABILITY:
                            current_result = _ap_current_result(client, evidence)
                        elif capability == "erp_read_doc":
                            requested_name = context.get("name")
                            stored_document = stored_result.get("document")
                            if (
                                not isinstance(requested_name, str)
                                or refs != [requested_name]
                                or not isinstance(stored_document, dict)
                                or stored_document.get("name") != requested_name
                            ):
                                raise unavailable()
                            current_document = client.read_doc(
                                doctype,
                                requested_name,
                                _as_list(context.get("fields")) or None,
                            )
                            current_result = {"document": current_document}
                        else:
                            stored_rows = stored_result.get("rows")
                            if not isinstance(stored_rows, list):
                                raise unavailable()
                            row_names = [
                                row.get("name")
                                for row in stored_rows
                                if isinstance(row, dict)
                            ]
                            if (
                                len(row_names) != len(stored_rows)
                                or not all(
                                    isinstance(name, str) and name
                                    for name in row_names
                                )
                                or len(set(row_names)) != len(row_names)
                                or refs != row_names
                            ):
                                raise unavailable()
                            page = client.list_docs(
                                doctype,
                                fields=_as_list(context.get("fields")) or ["name"],
                                filters=_as_dict(context.get("filters")) or None,
                                limit=int(context.get("limit") or 20),
                            )
                            current_rows = page.get("data") or []
                            current_names = [
                                row.get("name")
                                for row in current_rows
                                if isinstance(row, dict)
                            ]
                            if (
                                len(current_names) != len(current_rows)
                                or current_names != refs
                            ):
                                raise unavailable()
                            current_result = {
                                "rows": current_rows,
                                "has_next_page": bool(page.get("has_next_page")),
                            }
                        if current_result != stored_result:
                            raise unavailable()
                finally:
                    client._http.close()
        except HTTPException:
            raise
        except Exception as exc:  # noqa: BLE001 — fixed local denial
            raise unavailable() from exc

    def _denied_source_error(tenant: str, pa) -> ProposalError | None:
        """R2-07 deny-use gate: a governed write whose declared
        `source_refs.source_doc_ids` intersect a deny-use tombstone is
        refused before any dispatch. The check runs at propose AND
        re-runs at execute so an invalidation landing mid-flight still
        blocks the effect.

        `source_refs.source_namespace` scopes the lookup; when it is
        absent the check can only be meaningful if the tenant has no
        tombstones at all — otherwise the proposal fails closed and the
        caller must declare the namespace.

        Honest limits: enforcement is against the CALLER-DECLARED
        identity — `source_refs` sits inside the approval-bound hash so
        the approver/policy is the check against mis-declaration, not
        this gate. And the execute-time re-check narrows but does not
        eliminate the TOCTOU window to bridge dispatch (a tombstone
        landing in the gap dispatches anyway — the contract promises
        re-check-at-execute, not atomicity)."""
        refs = pa.get("source_refs") if isinstance(pa, dict) else None
        ids = (refs or {}).get("source_doc_ids") or []
        if not ids:
            return None
        namespace = (refs or {}).get("source_namespace")
        if namespace is None:
            if store.tenant_has_tombstones(tenant):
                return ProposalError(
                    "source_namespace_required",
                    "source_refs.source_namespace is required while "
                    "deny-use tombstones exist for this tenant",
                    status=422,
                )
            return None
        for nid in ids:
            hit = store.source_tombstone_hit(tenant, namespace, nid)
            if hit is not None and hit["disposition"] in DENY_USE_DISPOSITIONS:
                return ProposalError(
                    "source_invalidated",
                    f"source {namespace}:{nid} is denied for reuse "
                    f"(event {hit['event_id']}, disposition "
                    f"{hit['disposition']})",
                    status=409,
                )
        return None

    def _summary_path(task_id: str) -> Path:
        return work_dir / task_id / "run_summary.json"

    def _write_summary(task_id: str, task_outcome: str, pipeline) -> None:
        """Persist ingest outcome so errors/skipped survive restarts and
        are visible on the run view. Counts come from the pack's
        spec.summarize — the app only owns ingest_errors/skipped."""
        spec = outcomes.get(task_outcome)
        summary = {
            "ingest_errors": getattr(pipeline, "ingest_errors", []),
            "skipped": getattr(pipeline, "skipped", []),
        }
        if spec.summarize is not None:
            summary.update(spec.summarize(pipeline))
        p = _summary_path(task_id)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(summary, ensure_ascii=False))

    # -- P1.5 telemetry: emit-only events feeding GET /metrics/summary --

    def _record_clarify(tenant: str, intent: str, via: str) -> None:
        """An intake that fell through to clarify. Writes the matching
        demand_intents row — unmapped demand is logged whether or not
        an assist lane ever exists (breadth-council 03, "giá trị phụ
        rẻ nhất") — and resolves the previous open clarify (still
        inside its answer window) as 'reclarified' — its follow-up
        failed to route too. Only hashes + length are persisted."""
        intent_hash = _intent_hash(intent)
        prev = store.open_clarify_intake(
            tenant, time.time() - clarify_ttl_s
        )
        # one transaction: the intake event and its demand row must
        # commit together or the summary undercounts demand forever
        store.save_clarify_intake(
            tenant,
            intent_hash=intent_hash,
            prefix_hash=_prefix_hash(intent),
            intent_len=len(intent),
            route_via=via,
        )
        if prev is not None:
            store.save_metric_event(
                tenant,
                "clarify",
                resolution="reclarified",
                intent_hash=prev[1],
                detail={"intake_id": prev[0]},
            )

    def _record_routed(
        tenant: str,
        intent_hash: str,
        via: str,
        outcome: str,
        workrun_id: str,
    ) -> None:
        """An intake that routed into a governed lane — resolving any
        open clarify as 'converted' (the follow-up found its lane)."""
        prev = store.open_clarify_intake(
            tenant, time.time() - clarify_ttl_s
        )
        store.save_metric_event(
            tenant,
            "intake",
            intent_hash=intent_hash,
            route_via=via,
            outcome=outcome,
            workrun_id=workrun_id,
        )
        if prev is not None:
            store.save_metric_event(
                tenant,
                "clarify",
                resolution="converted",
                intent_hash=prev[1],
                outcome=outcome,
                workrun_id=workrun_id,
                detail={"intake_id": prev[0]},
            )

    def _record_run_resolution(
        run: WorkRun, resolution: str, detail: dict | None = None
    ) -> None:
        store.save_metric_event(
            run.task.tenant_id,
            "run",
            workrun_id=run.workrun_id,
            outcome=run.task.outcome_type,
            resolution=resolution,
            detail=detail,
        )

    _STEP_LABELS = {
        "received": "Đã nhận yêu cầu",
        "running": "Đang xử lý…",
        "awaiting_input": "Chờ thêm đầu vào",
        "awaiting_approval": "Chờ phê duyệt",
        "candidate_complete": "Kết quả chờ duyệt",
        "verified": "Đã xác minh và niêm phong",
        "failed": "Lỗi",
        "cancelled": "Đã hủy",
        "interrupted": "Bị gián đoạn (restart) — chờ chạy lại",
    }

    def _spend_view(run) -> dict:
        """Ledger-derived spend for the run view — $ is the invariant-7
        surface (tokens counted, usd priced, calls = ledger rows)."""
        ledger = store.load_ledger(run.workrun_id)
        out = {
            "tokens": sum(e.tokens for e in ledger),
            "usd": float(sum(e.usd for e in ledger)),
            "calls": len(ledger),
        }
        if foundation_broker is not None:
            out["cap_usd"] = float(foundation_broker.cap_usd)
        return out

    def _decide_write(run, pending, body, opt, request):
        """Answer a write-approval decision (A5b §3/§4). `approve`
        enforces the approval policy at decision time — approver ≠
        requester (unless the deployment opts out), the approver
        allowlist when configured, and proposal freshness — so a denied
        approver leaves the decision PENDING rather than burning it.
        `reject` is the requester's or anyone's right (no role gate);
        it cancels the run. The bound payload_hash rides on the decision
        row AND into proposed_action.decision for the execute gate."""
        pa = run.task.context.get("proposed_action")
        if not isinstance(pa, dict):
            raise HTTPException(
                409, "run holds no proposed_action to bind"
            )
        if opt is None or opt.id not in {"approve", "reject"}:
            raise HTTPException(
                422,
                f"answer {body.answer!r} not in declared options "
                "['approve', 'reject']",
            )
        actor = _actor(request, body.decided_by)
        now = time.time()
        if opt.id == "approve":
            try:
                authorize_financial_action(pa, mandate_resolver, now=now)
                check_approval_allowed(
                    pa,
                    actor,
                    allow_self_approval=write_allow_self_approval,
                    approver_allowlist=write_approvers,
                    now=now,
                )
            except ProposalError as exc:
                raise HTTPException(
                    exc.status, f"{exc.code}: {exc}"
                )
            except MandateError as exc:
                raise HTTPException(exc.status, f"{exc.code}: {exc}")
        try:
            decided = pending.decide(
                by=actor, answer=opt.id, label=body.decided_by
            )
        except (ValueError, InvalidTransition) as exc:
            raise HTTPException(422, str(exc))
        pa2 = (
            bind_approval(
                pa,
                decision_id=decided.decision_id,
                approved_by=decided.decided_by,
                approved_at=decided.decided_at,
            )
            if opt.id == "approve"
            else mark_rejected(run, pa)
        )
        run.task = replace(
            run.task,
            context={**run.task.context, "proposed_action": pa2},
        )
        if opt.id == "reject":
            # the write is dead — CANCELLED with the rejection bound;
            # no amount of later `execute` posts revives it (already
            # terminal, e.g. an expiry sweep raced in, is fine)
            try:
                run._transition(TaskStatus.CANCELLED)
            except InvalidTransition:
                pass
        store.save_run(run)
        store.save_decision(decided)
        return _run_view(run)

    def _write_approval_prompt(pa: dict) -> str:
        """The write-approval ask — the human-readable summary §2.3
        requires (what the hash covers) plus the bound payload_hash."""
        items = pa.get("items") or []
        total = "?"
        try:
            from decimal import Decimal

            total = str(
                sum(
                    Decimal(i["qty"]) * Decimal(i["rate"]) for i in items
                )
            )
        except Exception:
            pass
        return (
            f"Phê duyệt ghi draft Purchase Order vào ERP: "
            f"{pa.get('supplier')} @ {pa.get('company')} — "
            f"{len(items)} dòng, tổng ~{total} {pa.get('currency')} "
            f"(method {pa.get('method')}, hết hạn "
            f"{pa.get('expires_at'):.0f}) — payload_hash "
            f"{pa.get('payload_hash')}"
        )

    def _pa_view(run) -> dict | None:
        """The run's governed-write proposal on the wire — None on
        non-write runs. `write.state` is the reconcile label (created/
        replayed/mismatch/rejected/defect/unknown) — `unknown` means the
        commit status was indeterminate at last reconcile (plan §6),
        never a silent success; `defect` means the read-back violated
        the write contract (missing anchors, non-draft, incoherent
        binding) — a deterministic negative, not a success."""
        pa = run.task.context.get("proposed_action")
        if not isinstance(pa, dict):
            return None
        keys = (
            "capability_id",
            "action_type",
            "method",
            "tenant_id",
            "requester",
            "idempotency_key",
            "payload_hash",
            "expires_at",
            "proposed_at",
            "status",
            "decision",
            "write",
            "last_error",
        )
        out = {k: pa.get(k) for k in keys if k in pa}
        # the hashed subtree verbatim — any client can recompute
        # sha256(canonical_json(payload)) and compare payload_hash
        out["payload"] = canonical_payload(pa)
        return out

    def _run_view(run, *, redact_personal_erp_write_result: bool = False) -> dict:
        # WP-A5a correlation echo: the invoke route stamps this subtree
        # at dispatch; on every other intake (/tasks, schedule, email)
        # it is absent and the echo fields read None rather than
        # leaking a stale caller claim
        invoke_ctx = run.task.context.get("invoke")
        if not isinstance(invoke_ctx, dict):
            invoke_ctx = {}
        view = {
            "workrun_id": run.workrun_id,
            "tenant_id": run.task.tenant_id,
            "outcome_type": run.task.outcome_type,
            "status": run.status.value,
            "step_label": _STEP_LABELS.get(
                run.status.value, run.status.value
            ),
            "intent": run.task.intent,
            "capability_id": invoke_ctx.get("capability_id"),
            "contract_version": invoke_ctx.get("contract_version"),
            "invocation_id": invoke_ctx.get("invocation_id"),
            "execution_run_id": invoke_ctx.get("execution_run_id"),
            "thread_id": run.task.context.get("thread_id"),
            # G5: which optional inputs this attempt ran without
            "input_flags": list(run.task.context.get("input_flags") or ()),
            # general lane bookkeeping is shown verbatim (phase,
            # attempt counters, sandbox mode, rejections) — the pane
            # renders whatever the executor recorded
            "general": run.task.context.get("general"),
            "sandbox_net": (
                run.task.context.get("general") or {}
            ).get("sandbox_net"),
            "sandbox_fs": (
                run.task.context.get("general") or {}
            ).get("sandbox_fs"),
            # A5b governed write: the ProposedAction subtree compact —
            # payload stays in context (evidence join); the view shows
            # binding + lifecycle + the UNKNOWN reconcile label (plan §6)
            "proposed_action": _pa_view(run),
            # M-EA3: $ visibility — ledger-derived spend for the pane
            "spend": _spend_view(run),
            "pending_questions": [
                {
                    "decision_id": d.decision_id,
                    "kind": d.kind,
                    "prompt": d.prompt,
                    # A5b: the bound payload_hash marks a write-approval
                    # (None on ordinary ask-back questions)
                    "payload_hash": d.payload_hash,
                    # wire labels — legacy panes post the label string
                    # back verbatim as `answer` (mapped to the option id)
                    "options": [o.label for o in d.options],
                    # slug-aware contract: stable ids are the dispatch
                    # key — new clients post options_v2[i].id
                    "options_v2": [
                        {"id": o.id, "label": o.label}
                        for o in d.options
                    ],
                }
                for d in store.list_pending_decisions(run.workrun_id)
            ],
            "deliverables": [
                {
                    "deliverable_id": d.deliverable_id,
                    "kind": d.kind,
                    "sha256": d.sha256,
                    "uri": d.uri,
                    "name": Path(d.uri).name if d.uri else "",
                }
                # the outputs under review are the current attempt's —
                # earlier attempts' versions stay reachable under
                # `attempts` (lineage, never silently overwritten)
                for d in (
                    run.current_attempt.deliverables
                    if run.current_attempt
                    else run.deliverables
                )
            ],
            # attempt lineage: v1/v2/v3 of a correction chain — each
            # attempt carries its own status, outputs, receipt events
            # and the findings measured against it
            "attempts": [
                {
                    "seq": a.seq,
                    "attempt_id": a.attempt_id,
                    "status": a.status.value,
                    "deliverables": [
                        {
                            "deliverable_id": d.deliverable_id,
                            "kind": d.kind,
                            "sha256": d.sha256,
                            "uri": d.uri,
                            "name": Path(d.uri).name if d.uri else "",
                        }
                        for d in a.deliverables
                    ],
                    "findings": [
                        {
                            "name": f.name,
                            "result": f.result.value,
                            "detail": f.detail,
                        }
                        for f in a.findings
                    ],
                    "receipt": (
                        a.receipt.events if a.receipt is not None else []
                    ),
                }
                for a in run.attempts
            ],
            "ingest_errors": [],
            "skipped": [],
        }
        decided = max(
            (
                d
                for d in store.list_decisions(run.workrun_id)
                if d.status is DecisionStatus.DECIDED
            ),
            key=lambda d: (d.decided_at or 0, d.created_at),
            default=None,
        )
        if decided is not None:
            view["decision"] = {
                "answer": decided.answer,
                "decided_by": decided.decided_by,
                "decider_label": decided.decider_label,
            }
        p = _summary_path(run.task.task_id)
        if p.is_file():
            try:
                summary = json.loads(p.read_text())
                view["ingest_errors"] = summary.get("ingest_errors", [])
                view["skipped"] = summary.get("skipped", [])
                # counters are pack-owned (spec.summarize) — emit only
                # what the pack actually counted instead of zero-filling
                # counters it does not have; n_* keys are stripped of
                # the summarize() prefix for the wire.
                counts: dict[str, int] = {}
                for k, v in summary.items():
                    if isinstance(v, int) and not isinstance(v, bool):
                        counts[_count_key(k)] = v
                view["counts"] = counts
            except (OSError, json.JSONDecodeError):
                pass
        if run.status in (TaskStatus.FAILED, TaskStatus.INTERRUPTED) and (
            run.receipt is not None
        ):
            throws = [
                e for e in run.receipt.events if e.get("type") == "throw"
            ]
            if throws:
                view["error"] = throws[-1].get("error")
        pa = run.task.context.get("proposed_action")
        pending_write_proposal = (
            run.task.outcome_type == "erp_write_po"
            and run.status is TaskStatus.AWAITING_APPROVAL
            and not run.attempts
            and isinstance(pa, dict)
            and pa.get("write") is None
        )
        if (
            redact_personal_erp_write_result
            and run.task.outcome_type == "erp_write_po"
            and not pending_write_proposal
        ):
            # Only a known pre-execute proposal/approval view carries its
            # payload. Post-execution, legacy, or ambiguous runs expose
            # lifecycle status only, never stored ERP content.
            view["proposed_action"] = {
                "status": pa.get("status") if isinstance(pa, dict) else None,
                "result_redacted": True,
            }
            view["deliverables"] = []
            view["attempts"] = []
            view = {
                key: value
                for key, value in view.items()
                if key
                in {
                    "workrun_id",
                    "tenant_id",
                    "outcome_type",
                    "status",
                    "step_label",
                    "capability_id",
                    "contract_version",
                    "invocation_id",
                    "execution_run_id",
                    "thread_id",
                    "proposed_action",
                    "spend",
                    "deliverables",
                    "attempts",
                }
            }
        return view

    def _read_zip_payloads(
        zbytes: bytes, name: str, suffixes: frozenset[str] | set[str]
    ) -> list[tuple[str, bytes]]:
        """Validate caps + read member files out of an uploaded zip.
        Everything stays in memory until all checks pass — a rejected
        upload leaves no orphaned input files behind."""
        if len(zbytes) > max_zip_bytes:
            raise HTTPException(
                413, f"{name} exceeds {max_zip_bytes} bytes"
            )
        try:
            z = zipfile.ZipFile(io.BytesIO(zbytes))
        except zipfile.BadZipFile as exc:
            raise HTTPException(400, f"{name}: not a zip ({exc})")
        with z:
            infos = [i for i in z.infolist() if not i.filename.endswith("/")]
            if len(infos) > max_zip_entries:
                raise HTTPException(
                    413,
                    f"{name} has {len(infos)} entries "
                    f"> cap {max_zip_entries}",
                )
            if sum(i.file_size for i in infos) > max_unpacked_bytes:
                raise HTTPException(
                    413, f"{name} uncompressed size exceeds cap"
                )
            doc_entries = [
                n
                for n in z.namelist()
                if not n.endswith("/")
                and Path(n).suffix.lower() in suffixes
            ]
            if not doc_entries:
                raise HTTPException(
                    400,
                    f"{name}: no {'/'.join(sorted(suffixes))} files inside",
                )
            return [(n, z.read(n)) for n in doc_entries]

    def _input_reqs() -> dict[str, InputReq]:
        """Union of every registered spec's declared inputs — the
        multipart field names an intake request may legally carry."""
        out: dict[str, InputReq] = {}
        for s in outcomes.specs():
            for r in s.requires_inputs:
                out[r.name] = r
        return out

    def _context_keys() -> set[str]:
        """Union of every spec's context field names — form fields an
        intake request may carry next to intent."""
        keys: set[str] = set()
        for s in outcomes.specs():
            keys.update(s.required_context)
            keys.update(f.name for f in s.context_schema)
            if s.route is not None:
                keys.update(s.route.context_keys)
        return keys

    _CTX_BOOL_TRUE = {"1", "true", "yes", "y", "on"}
    _CTX_BOOL_FALSE = {"0", "false", "no", "n", "off"}

    def _validate_context(spec: OutcomeSpec, ctx: dict) -> dict:
        """G6: apply the spec's context_schema — coerce declared fields
        to their type, fill declared defaults, 422 on a missing
        required field or an uncoercible value. Undeclared context keys
        pass through (pack-private free-form context stays legal)."""
        if not spec.context_schema:
            return ctx
        out = dict(ctx)
        for f in spec.context_schema:
            raw = out.get(f.name)
            if raw is None or raw == "":
                if f.required:
                    raise _InvokeHTTPError(
                        422,
                        f"missing context field: {f.name}",
                        code="missing_required_input",
                    )
                if f.default is not None:
                    out[f.name] = f.default
                continue
            try:
                if f.type == "int":
                    out[f.name] = int(raw)
                elif f.type == "float":
                    out[f.name] = float(raw)
                elif f.type == "bool":
                    s = str(raw).strip().lower()
                    if s in _CTX_BOOL_TRUE:
                        out[f.name] = True
                    elif s in _CTX_BOOL_FALSE:
                        out[f.name] = False
                    else:
                        raise ValueError(raw)
                else:
                    out[f.name] = str(raw)
            except (TypeError, ValueError):
                raise _InvokeHTTPError(
                    422,
                    f"context field {f.name} must be {f.type} "
                    f"(got {raw!r})",
                    code="schema_invalid",
                )
        return out

    async def _collect_uploads(request: Request) -> dict:
        """Parse the multipart body once -> {input_name: [(member, bytes)]}.
        Zip slots yield their member list; file/multi slots yield one
        (filename, bytes) per uploaded file. Caps are enforced per
        declared input kind; at most one zip slot per request (they
        share the upload/disk allowance). A slot without `multiple`
        rejects >1 file — silently dropping the extras would corrupt
        the input set."""
        form = await request.form()
        uploads: dict[str, list[tuple[str, bytes]]] = {}
        zip_fields: list[str] = []
        for name, req in _input_reqs().items():
            files = [
                f for f in form.getlist(name)
                if getattr(f, "filename", None)
            ]
            if not files:
                continue
            if len(files) > 1 and not req.multiple:
                raise _InvokeHTTPError(
                    422,
                    f"{name} chỉ nhận một file "
                    f"({len(files)} file được gửi)",
                    code="schema_invalid",
                )
            cap = max_zip_bytes if req.is_zip else max_books_bytes
            members: list[tuple[str, bytes]] = []
            total = 0
            for f in files:
                data = await f.read(cap + 1)
                if len(data) > cap:
                    raise _InvokeHTTPError(
                        413,
                        f"{name} exceeds {cap} bytes",
                        code="payload_too_large",
                    )
                total += len(data)
                if req.is_zip:
                    zip_fields.append(name)
                    if len(zip_fields) > 1:
                        # one zip archive per request — accepting two
                        # doubles the upload/disk allowance
                        raise _InvokeHTTPError(
                            400,
                            "chỉ nhận một zip mỗi yêu cầu "
                            f"({' hoặc '.join(sorted(set(zip_fields)))})",
                            code="schema_invalid",
                        )
                    members.extend(
                        _read_zip_payloads(
                            data, name, req.entry_suffixes or _DOC_SUFFIXES
                        )
                    )
                else:
                    members.append((f.filename or "", data))
            if len(files) > 1 and total > max_unpacked_bytes:
                raise _InvokeHTTPError(
                    413,
                    f"{name} combined upload exceeds cap",
                    code="payload_too_large",
                )
            uploads[name] = members
        return uploads

    def _write_slot(
        task_id: str, req: InputReq, members: list[tuple[str, bytes]]
    ) -> None:
        """Persist one provided input into the task's input dir. Slots
        are independent (ask-back supplies only the missing slot): a
        fresh upload of a slot replaces that slot's contents wholesale
        so a corrected zip/csv never stacks on its predecessor."""
        if not members:
            return
        run_input = work_dir / task_id / "input"
        if req.is_multi:
            # dir slot — zip members or N uploaded files; index-prefixed
            # basenames so same-named files can't overwrite each other
            slot_dir = run_input / req.slot_name
            if slot_dir.is_dir():
                shutil.rmtree(slot_dir)
            slot_dir.mkdir(parents=True, exist_ok=True)
            for i, (name, data) in enumerate(members):
                base = Path(name).name or f"file-{i}"
                (slot_dir / f"{i:04d}-{base}").write_bytes(data)
        else:
            run_input.mkdir(parents=True, exist_ok=True)
            (run_input / req.slot_name).write_bytes(members[0][1])

    def _write_uploads(task_id: str, uploads: dict) -> None:
        reqs = _input_reqs()
        for name, members in uploads.items():
            _write_slot(task_id, reqs[name], members)

    async def _collect_uploads_general(request: Request):
        """Free-form uploads for the general lane — one fixed
        `files` multipart key (the lane declares no input slots).
        Per-file cap max_books_bytes, aggregate max_unpacked_bytes."""
        form = await request.form()
        members: list[tuple[str, bytes]] = []
        total = 0
        for f in form.getlist("files"):
            if not getattr(f, "filename", None):
                continue
            data = await f.read(max_books_bytes + 1)
            if len(data) > max_books_bytes:
                raise HTTPException(
                    413, f"{f.filename} exceeds {max_books_bytes} bytes"
                )
            total += len(data)
            if total > max_unpacked_bytes:
                raise HTTPException(
                    413, "combined upload exceeds upload caps"
                )
            members.append((f.filename or "", data))
        return members

    def _write_general_inputs(task_id: str, files) -> None:
        """Persist general-lane uploads under work/<task>/input as
        index-prefixed basenames — the kernel re-stages them into the
        thread workspace's uploads/ at every attempt."""
        if not files:
            return
        run_input = work_dir / task_id / "input"
        run_input.mkdir(parents=True, exist_ok=True)
        for i, (name, data) in enumerate(files):
            base = Path(name).name or f"file-{i}"
            (run_input / f"{i:04d}-{base}").write_bytes(data)

    def _slot_present(run_input: Path, req: InputReq) -> bool:
        """On-disk presence for an input slot — supply_inputs decides
        resumability from the persisted bytes, never from memory."""
        p = run_input / req.slot_name
        if req.is_multi:
            return p.is_dir() and any(p.iterdir())
        return p.is_file() and p.stat().st_size > 0

    def _engine_for(
        task: TaskRequest, pipeline
    ) -> WorkRunEngine:
        executor = DeterministicExecutor(
            steps=pipeline.steps(),
            gateway=CapabilityGateway(),
            # no caller-side grant: the kernel mints the attempt's grant
            # at dispatch from the executor's declared required_scopes
        )
        # per-request registry + engine — mutating a shared registry
        # here lets a concurrent upload replace this request's executor
        # before its dispatch (cross-wired runs/artifacts)
        req_registry = ExecutorRegistry()
        req_registry.register(ExecutionStrategy.DETERMINISTIC, executor)
        return WorkRunEngine(
            req_registry,
            outcomes=outcomes,
            store=store,
            auto_accept_verified=auto_accept_verified,
        )

    def _pipeline_for(task: TaskRequest, run_id: str | None = None):
        """Build the pack's pipeline through its spec-declared factory —
        the app only owns the canonical input/out dir layout."""
        spec = outcomes.get(task.outcome_type)
        if spec.pipeline_factory is None:
            raise HTTPException(
                422, f"{spec.outcome_type} declares no pipeline_factory"
            )
        return spec.pipeline_factory(
            task,
            work_dir / task.task_id / "input",
            work_dir / task.task_id / "out",
            run_id=run_id,
        )

    def _input_flags(task: TaskRequest) -> list[str]:
        """G5: missing optional inputs with on_missing="flag" stamp
        their flag_value — recomputed from the on-disk slots at every
        dispatch so a resupplied slot clears it. The flag binds the
        attempt (task.context) — the seal then attests it."""
        spec = outcomes.get(task.outcome_type)
        run_input = work_dir / task.task_id / "input"
        return sorted(
            r.flag_value
            for r in spec.requires_inputs
            if r.missing_semantics == "flag"
            and not _slot_present(run_input, r)
        )

    def _stamp_input_flags(task: TaskRequest) -> TaskRequest:
        flags = _input_flags(task)
        if task.context.get("input_flags") == flags:
            return task
        return replace(
            task, context={**task.context, "input_flags": flags}
        )

    def _sync_execute(
        task: TaskRequest, workrun_id: str | None = None
    ) -> tuple[WorkRun, object]:
        task = _stamp_input_flags(task)
        pipeline = _pipeline_for(task)
        req_engine = _engine_for(task, pipeline)
        try:
            run = req_engine.run(
                task, ExecutionStrategy.DETERMINISTIC,
                workrun_id=workrun_id,
            )
        except Exception:
            # the engine already persisted the run FAILED — count it
            wid = workrun_id
            if wid is None and req_engine.runs():
                wid = req_engine.runs()[-1].workrun_id
            store.save_metric_event(
                task.tenant_id,
                "run",
                workrun_id=wid,
                outcome=task.outcome_type,
                resolution="failed",
            )
            raise
        return run, pipeline

    def _sync_resume(run: WorkRun) -> tuple[WorkRun, object]:
        run.task = _stamp_input_flags(run.task)
        store.save_run(run)
        pipeline = _pipeline_for(run.task)
        req_engine = _engine_for(run.task, pipeline)
        try:
            req_engine.resume(run, ExecutionStrategy.DETERMINISTIC)
        except Exception:
            _record_run_resolution(run, "failed")
            raise
        return run, pipeline

    def _spec_view(run) -> OutcomeSpec:
        """OutcomeSpec for a run — packs resolve through the registry;
        `general` is built per-run from the store so the latest
        approved contract governs its required checks (spec 005 §2.3)."""
        if run.task.outcome_type == GENERAL_OUTCOME_TYPE:
            from ewcp.foundation.spec import build_general_spec

            return build_general_spec(store, run.workrun_id)
        return outcomes.get(run.task.outcome_type)

    def _engine_for_general() -> WorkRunEngine:
        # per-request registry + engine for the same reason packs get
        # one — a shared mutable registry can cross-wire concurrent
        # dispatches. The executor itself is shared (it is stateless
        # across runs: workspace/store/cfg only).
        req_registry = ExecutorRegistry()
        req_registry.register(
            ExecutionStrategy.FOUNDATION_AGENT, foundation_executor
        )
        return WorkRunEngine(
            req_registry,
            outcomes=outcomes,
            store=store,
            auto_accept_verified=auto_accept_verified,
        )

    def _sync_execute_general(
        task: TaskRequest, workrun_id: str | None = None
    ) -> WorkRun:
        """_sync_execute without the pipeline — the general lane's
        driver: run attempt 1, then keep resuming while the executor
        reports RUNNING (continuation turns within max_attempts)."""
        req_engine = _engine_for_general()
        try:
            run = req_engine.run(
                task, ExecutionStrategy.FOUNDATION_AGENT,
                workrun_id=workrun_id,
            )
        except Exception:
            wid = workrun_id
            if wid is None and req_engine.runs():
                wid = req_engine.runs()[-1].workrun_id
            store.save_metric_event(
                task.tenant_id,
                "run",
                workrun_id=wid,
                outcome=GENERAL_OUTCOME_TYPE,
                resolution="failed",
            )
            raise
        while run.status is TaskStatus.RUNNING:
            try:
                run = req_engine.resume(
                    run, ExecutionStrategy.FOUNDATION_AGENT
                )
            except Exception:
                _record_run_resolution(run, "failed")
                raise
        return run

    def _sync_resume_general(run: WorkRun) -> WorkRun:
        """Resume a general run after an answer landed — same as
        _sync_resume minus _pipeline_for, strategy FOUNDATION_AGENT,
        and the RUNNING driver loop (continuation turns)."""
        store.save_run(run)
        req_engine = _engine_for_general()
        try:
            run = req_engine.resume(run, ExecutionStrategy.FOUNDATION_AGENT)
        except Exception:
            _record_run_resolution(run, "failed")
            raise
        while run.status is TaskStatus.RUNNING:
            try:
                run = req_engine.resume(
                    run, ExecutionStrategy.FOUNDATION_AGENT
                )
            except Exception:
                _record_run_resolution(run, "failed")
                raise
        return run

    def _drive_general(task: TaskRequest, workrun_id: str) -> None:
        """Background driver for async general intake — the work the
        old sync intake did in-request: engine.run + the RUNNING
        continuation-resume loop, then the candidate's ask-back chain
        (nobody else will post it). The engine persists every verdict
        at dispatch, so a throw here leaves an honest run row, never
        a silent one."""
        try:
            run = _sync_execute_general(task, workrun_id)
        except Exception:
            logger.exception(
                "general run %s background drive failed", workrun_id
            )
            return
        if run.status is TaskStatus.CANDIDATE_COMPLETE:
            _post_run_decisions(run, None)

    def _post_run_decisions(
        run: WorkRun, pipeline
    ) -> None:
        """Ask-back chain (spec 002): after a candidate completes, open
        pending decisions before the approval ask.

        Every call site is immediately after a fresh pipeline run — any
        still-pending non-missing_input decision therefore refers to a
        *previous* attempt's result. Supersede them (the new result
        either re-flags the same issue in a fresh question or it's
        gone), then post questions for the new result: a stale warning
        must never mask new failures."""
        spec = _spec_view(run)
        for d in store.list_pending_decisions(run.workrun_id):
            if d.kind != "missing_input":
                store.save_decision(
                    replace(
                        d,
                        status=DecisionStatus.DECIDED,
                        decided_by="system:rerun",
                        answer="superseded (đã chạy lại)",
                        decided_at=time.time(),
                    )
                )
        # a disposition binds the attempt it answered — the pack names
        # the context keys a fresh run must not inherit
        if spec.reset_context_keys and any(
            run.task.context.get(k) for k in spec.reset_context_keys
        ):
            run.task = replace(
                run.task,
                context={
                    k: v
                    for k, v in run.task.context.items()
                    if k not in spec.reset_context_keys
                },
            )
            store.save_run(run)
        # unreadable inputs are surfaced for a human call instead of
        # silently counted out of the result — continue means the run
        # stands with the files that did parse, fix pauses for a
        # corrected upload
        errs = list(getattr(pipeline, "ingest_errors", None) or [])
        if errs:
            store.save_decision(
                HumanDecision(
                    workrun_id=run.workrun_id,
                    prompt=(
                        f"{len(errs)} file không đọc được "
                        f"({'; '.join(errs[:3])}"
                        f"{'…' if len(errs) > 3 else ''}) "
                        "— xử lý thế nào?"
                    ),
                    options=(
                        DecisionOption(
                            "continue_skip_errors",
                            "tiếp tục bỏ qua file lỗi",
                        ),
                        DecisionOption(
                            "fix_inputs_rerun",
                            "dừng lại sửa file rồi chạy lại",
                            action="await_input",
                            follow_up_prompt=spec.correction_prompt,
                        ),
                    ),
                    kind="option_choice",
                )
            )
        # pack-owned questions (option_choice/anomaly_confirm) — the
        # spec decides what its result must ask about
        if spec.ask_back is not None:
            for d in spec.ask_back(run, pipeline):
                store.save_decision(d)

    def _invoke_run_governed(task: TaskRequest, workrun_id: str) -> WorkRun:
        """Sub-run dispatch for invoke_capability (M-EA2) — the SAME
        governed path POST /tasks takes, minus HTTP: pipeline → engine
        → summary → ask-back chain. Synchronous inside the parent's
        post-turn drain; a throw propagates to the invoker, which
        records the sub-run's terminal status honestly."""
        run, pipeline = _sync_execute(task, workrun_id)
        _write_summary(task.task_id, task.outcome_type, pipeline)
        app.state.pipelines[run.workrun_id] = pipeline
        _post_run_decisions(run, pipeline)
        return run

    if foundation_executor is not None:
        foundation_invoker.run_governed = _invoke_run_governed

    def _fire_schedule(sched: Schedule) -> str:
        """Scheduler fire — build the governed TaskRequest a tenant's
        cron asks for and route it through the same intake lane as
        POST /tasks, minus routing: the outcome is already chosen and
        the context is the schedule's validated binding.

        Scheduled runs carry no uploads: a pack with required inputs
        lands AWAITING_INPUT + missing_input (the nhắc-nhịp use case —
        the run exists so the tenant only supplies files, not intent).
        A pack with no required inputs executes end-to-end and posts
        its ask-back chain like any fresh run."""
        spec = outcomes.get(sched.outcome_type)
        ctx = _validate_context(spec, dict(sched.context))
        try:
            intent = spec.intent_template.format(**ctx)
        except Exception:
            intent = spec.intent_template or spec.description
        ctx = {
            **ctx,
            "router_via": "schedule",
            "scheduled_by": sched.schedule_id,
            "thread_id": "",  # filled with task_id below — intake parity
        }
        task = TaskRequest(
            intent=intent,
            mode=TaskMode.GOVERNED_OUTCOME,
            outcome_type=sched.outcome_type,
            tenant_id=sched.tenant_id,
            context=ctx,
        )
        task = replace(
            task, context={**task.context, "thread_id": task.task_id}
        )
        run = WorkRun(task=task)
        # intake telemetry: scheduled demand counts like manual demand —
        # but a machine fire must not resolve a human's open clarify,
        # so this emits a plain intake row, not _record_routed
        store.save_metric_event(
            sched.tenant_id,
            "intake",
            intent_hash=_intent_hash(intent),
            route_via="schedule",
            outcome=sched.outcome_type,
            workrun_id=run.workrun_id,
        )
        run_input = work_dir / task.task_id / "input"
        missing = [
            i
            for i in spec.requires_inputs
            if i.required and not _slot_present(run_input, i)
        ]
        if missing:
            run.mark_awaiting_input()
            store.save_run(run)
            store.save_decision(
                HumanDecision(
                    workrun_id=run.workrun_id,
                    prompt=(
                        "Lịch chạy đến hạn: thiếu đầu vào — "
                        + ", ".join(i.label_vn for i in missing)
                    ),
                    options=("provided",),
                    kind="missing_input",
                )
            )
            return run.workrun_id
        run, pipeline = _sync_execute(task, run.workrun_id)
        _write_summary(task.task_id, sched.outcome_type, pipeline)
        app.state.pipelines[run.workrun_id] = pipeline
        _post_run_decisions(run, pipeline)
        return run.workrun_id

    scheduler = Scheduler(store, fire=_fire_schedule)
    app.state.scheduler = scheduler

    def _rebuild_pipeline(run):
        """Reconstruct the ingest/analysis context of a candidate run
        from its persisted input dir (restart-safe recovery)."""
        if run.task.outcome_type == GENERAL_OUTCOME_TYPE:
            # no pipeline exists — contract checks rebuild from the
            # workspace and the store instead (spec.build_checks)
            return None
        spec = outcomes.get(run.task.outcome_type)
        run_input = work_dir / run.task.task_id / "input"
        if any(
            r.required and not _slot_present(run_input, r)
            for r in spec.requires_inputs
        ):
            return None
        # out_dir must equal the dir the deliverable uris point at —
        # deliverable_integrity re-hashes those exact files
        current = (
            run.current_attempt.deliverables if run.current_attempt else []
        )
        run_id = Path(current[0].uri).parent.name if current else None
        pipeline = _pipeline_for(run.task, run_id=run_id)
        pipeline.ingest()
        pipeline.analyze()
        return pipeline

    def _thread_dir(tenant: str, wid: str) -> Path | None:
        """The run's canonical thread workspace dir (its user-data
        root's parent) — None when the general lane isn't wired."""
        if foundation_ws_base is None:
            return None
        from ewcp.workspace.primitive import Workspace

        return Workspace.for_run(
            foundation_ws_base, tenant, wid, "_"
        ).root.parent

    def _sweep_thread_dirs(cutoff: float) -> None:
        """Orphan/stale thread workspace dirs — the separate job
        spec 005 §3.1 NOTE calls for. A dir is deletable when its mtime
        is past cutoff AND its run row is gone or dead; a live run's
        dir is never touched however old it looks."""
        if foundation_ws_base is None:
            return
        for d in foundation_ws_base.glob("users/*/threads/ewcp-*"):
            if not d.is_dir():
                continue
            try:
                if d.stat().st_mtime >= cutoff:
                    continue
            except OSError:
                continue
            try:
                run = store.load_run(d.name[len("ewcp-"):])
            except Exception:
                run = None  # row gone — orphan
            if run is not None and (
                run.status.value not in store._SWEEPABLE_STATUSES
            ):
                continue
            try:
                shutil.rmtree(d)
            except OSError:
                continue

    def _sweep_expired_proposals(now: float | None = None) -> None:
        """A5b stale-proposal sweep (plan §12 Q2: die visibly, not just
        reject at execute): a ProposedAction past `expires_at` cancels
        its run and expires the pending write-approval decision — the
        dead state is a stored verdict, not a read-time guess. Only
        AWAITING_APPROVAL runs can hold a live proposal, so the scan
        stays cheap."""
        now = time.time() if now is None else now
        for wid in store.runs_with_status(TaskStatus.AWAITING_APPROVAL.value):
            try:
                run = store.load_run(wid)
            except KernelError:
                continue
            pa = run.task.context.get("proposed_action")
            if not isinstance(pa, dict):
                continue
            dead = sweep_expired(run, pa, now)
            if dead is None:
                continue
            run.task = replace(
                run.task,
                context={**run.task.context, "proposed_action": dead},
            )
            run._transition(TaskStatus.CANCELLED)
            store.save_run(run)
            for d in store.list_pending_decisions(wid):
                if d.payload_hash is not None:
                    store.save_decision(
                        replace(
                            d,
                            status=DecisionStatus.EXPIRED,
                            decided_by="system:expiry",
                            answer="expired",
                            decided_at=now,
                        )
                    )

    def _sweep_retention() -> None:
        """Demo/public instances have no operator to empty the volume —
        sweep DEAD runs past retention so uploads can never fill the
        disk (M-EA5: status-gated — a live run paused on a human
        question is never swept). Artifacts first, rows second: a
        removal failure keeps the run deletable on the next sweep
        instead of orphaning its files."""
        if retention_days < 0:
            return
        cutoff = time.time() - retention_days * 86400
        for wid, tid, tenant in store.sweepable_runs(cutoff):
            try:
                shutil.rmtree(work_dir / tid)
            except FileNotFoundError:
                pass
            except OSError:
                continue
            tdir = _thread_dir(tenant, wid)
            if tdir is not None:
                shutil.rmtree(tdir, ignore_errors=True)
            store.delete_run(wid)
            app.state.pipelines.pop(wid, None)
        _sweep_thread_dirs(cutoff)
        store.sweep_idempotency_keys(time.time() - idempotency_ttl_s)

    @app.get("/outcomes")
    def list_outcomes(request: Request):
        """The registry as wire data — panes render the available
        outcome types + their declared input slots without a copy of
        the spec."""
        _auth_tenant(request)
        return [
            {
                "outcome_type": s.outcome_type,
                "description": s.description,
                "required_checks": list(s.required_checks),
                "requires_inputs": [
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
                    for i in s.requires_inputs
                ],
                "context_schema": [
                    {
                        "name": f.name,
                        "type": f.type,
                        "required": f.required,
                        "default": f.default,
                        "label_vn": f.label_vn,
                    }
                    for f in s.context_schema
                ],
                # WP-A5a: the invoke contract's descriptor rides along
                # so a consumer discovers callable shape and governance
                # metadata in one listing (spec 006 §2)
                "capability": descriptor_for(
                    s, idempotency_ttl_s=idempotency_ttl_s
                ),
            }
            for s in outcomes.specs()
        ]

    @app.get("/outcomes/{outcome_type}")
    def get_outcome_descriptor(outcome_type: str, request: Request):
        """WP-A5a: the CapabilityDescriptor for one outcome — the
        machine-readable invoke contract (spec 006 §2)."""
        try:
            _auth_tenant(request)
        except HTTPException as exc:
            return _invoke_exc(exc)
        try:
            spec = outcomes.get(outcome_type)
        except Exception:
            return _invoke_error(
                404,
                "unknown_capability",
                f"unknown outcome {outcome_type!r}",
            )
        return descriptor_for(spec, idempotency_ttl_s=idempotency_ttl_s)

    @app.post("/outcomes/{outcome_type}/run")
    @limiter.limit(run_rate_limit)
    async def run_outcome(outcome_type: str, request: Request):
        """The governed invoke path (WP-A5a, spec 006 §3): upload the
        spec's declared inputs + context fields -> one governed run.
        `Idempotency-Key` replays are bound to a payload fingerprint —
        same key + different request bytes is a 409 conflict. Every
        failure carries the structured {detail,error,message} body."""
        try:
            spec = outcomes.get(outcome_type)
        except Exception:
            return _invoke_error(
                404,
                "unknown_capability",
                f"unknown outcome {outcome_type!r}",
            )
        try:
            tenant = _auth_tenant(request)
        except HTTPException as exc:
            return _invoke_exc(exc)
        delegated_erp_token = None
        delegated_erp_subject = None
        actor = ""
        _delegated_accept = None
        if outcome_type == "erp_reads":
            from ewcp.delegated_site import (
                GuardAccept,
                evaluate_delegated_guard,
            )

            _guard = evaluate_delegated_guard(
                list(request.headers.raw),
                getattr(app.state, "delegated_erp_site_config", None),
                route="erp_reads",
                tenant_mode="dev" if tenant is None else "configured",
            )
            if not isinstance(_guard, GuardAccept):
                _fixed = {
                    "delegated_erp_requires_tenant_auth": "personal ERP reads require a tenant-authenticated P-to-K request",
                    "delegated_erp_identity_required": "ERP read requires a server-bound user and delegated Frappe identity",
                    "delegated_erp_auth_kind_unsupported": "delegated_erp_auth_kind_unsupported: the delegated ERP auth kind is not supported",
                    "delegated_erp_site_mismatch": "delegated_erp_site_mismatch: the asserted ERP site does not match this deployment",
                    "delegated_erp_unavailable": "delegated_erp_unavailable: the delegated ERP destination is unavailable",
                }[(_guard).code]
                return _invoke_error((_guard).status, (_guard).code, _fixed)
            _delegated_accept = _guard
            delegated_erp_token = _guard.material
            delegated_erp_subject = _guard.subject
            actor = _guard.actor
        _sweep_retention()
        _sweep_expired_proposals()
        # cheap pre-check before multipart parsing spools the body
        cl = request.headers.get("content-length")
        try:
            if cl is not None and int(cl) > (
                sum(
                    max_unpacked_bytes
                    if r.multiple
                    else (max_zip_bytes if r.is_zip else max_books_bytes)
                    for r in spec.requires_inputs
                )
                + _MULTIPART_OVERHEAD
            ):
                return _invoke_error(
                    413,
                    "payload_too_large",
                    "request body exceeds upload caps",
                )
        except ValueError:
            pass

        form = await request.form()
        # declared tenant must agree with the authenticated key before
        # anything else honors the body (budget admit parity @2610);
        # tenant_id is a kernel-owned ctx key — stripped from context
        # regardless (never honored as caller state)
        declared_tenant = form.get("tenant_id")
        if (
            tenant is not None
            and declared_tenant
            and str(declared_tenant) != tenant
        ):
            return _invoke_error(
                403,
                "tenant_mismatch",
                "tenant_id does not match the authenticated key",
            )
        if tenant is None:
            tenant = str(declared_tenant) if declared_tenant else ""
            if not tenant:
                return _invoke_error(
                    422,
                    "missing_required_input",
                    "tenant_id required when no api keys are configured",
                    missing=["tenant_id"],
                )

        # contract version gate — v1 is the only wire; an explicit
        # mismatch conflicts rather than silently degrades
        contract_version = (str(form.get("contract_version") or "")).strip()
        if contract_version and contract_version != CAPABILITY_CONTRACT_VERSION:
            return _invoke_error(
                409,
                "unsupported_version",
                f"contract_version {contract_version!r} unsupported "
                f"(this kernel speaks {CAPABILITY_CONTRACT_VERSION!r})",
                supported=[CAPABILITY_CONTRACT_VERSION],
            )

        # correlation fields — honored as opaque caller metadata,
        # kernel-stamped into the reserved ctx["invoke"] subtree
        invocation_id = (str(form.get("invocation_id") or "")).strip()
        if len(invocation_id) > 255:
            return _invoke_error(
                422, "invalid_request", "invocation_id exceeds 255 chars"
            )
        if not invocation_id:
            invocation_id = f"inv-{uuid.uuid4().hex}"
        execution_run_id = (str(form.get("execution_run_id") or "")).strip()
        if len(execution_run_id) > 255:
            return _invoke_error(
                422, "invalid_request", "execution_run_id exceeds 255 chars"
            )
        execution_run_id = execution_run_id or None

        # pack-owned context fields arrive as plain form fields —
        # kernel-reserved names are stripped before validation so a
        # caller can never bind thread_id/intent/invoke/etc.
        ctx: dict = {}
        ctx_keys = set(spec.required_context)
        ctx_keys.update(f.name for f in spec.context_schema)
        if spec.route is not None:
            ctx_keys.update(spec.route.context_keys)
        for k in sorted(ctx_keys):
            if k in _INVOKE_CTX_STRIP:
                continue
            v = form.get(k)
            if v:
                ctx[k] = str(v)
        try:
            ctx = _validate_context(spec, ctx)
        except HTTPException as exc:
            return _invoke_exc(exc)
        missing_ctx = [k for k in spec.required_context if k not in ctx]
        if missing_ctx:
            return _invoke_error(
                422,
                "missing_required_input",
                "missing context fields: " + ", ".join(missing_ctx),
                missing=missing_ctx,
            )

        try:
            uploads = await _collect_uploads(request)
        except HTTPException as exc:
            return _invoke_exc(exc)
        missing = [
            i
            for i in spec.requires_inputs
            if i.required and i.name not in uploads
        ]
        if missing:
            return _invoke_error(
                422,
                "missing_required_input",
                "missing inputs: "
                + ", ".join(i.label_vn for i in missing),
                missing=[i.name for i in missing],
            )

        idem_key = (request.headers.get("idempotency-key") or "").strip()
        if len(idem_key) > 255:
            return _invoke_error(
                422, "invalid_request", "Idempotency-Key too long (max 255 chars)"
            )

        cap_id = capability_id(spec)

        # --- A5b governed write: propose, never direct-dispatch -------
        # an external_write invoke carries `proposed_action` (JSON) —
        # the kernel validates it against THIS capability + tenant +
        # caller principal, mints the payload hash, and parks the run
        # behind a bound write-approval decision instead of running the
        # pipeline (red matrix row 12: no bound approval, no dispatch)
        pa_ctx = None
        fp_overrides = None
        if spec.side_effect_class == "external_write":
            raw_pa = form.get("proposed_action")
            if raw_pa is None or isinstance(raw_pa, UploadFile):
                return _invoke_error(
                    422,
                    "missing_required_input",
                    "external_write invoke requires a proposed_action "
                    "payload",
                    missing=["proposed_action"],
                )
            try:
                raw_pa = json.loads(str(raw_pa))
            except (ValueError, TypeError):
                return _invoke_error(
                    422, "schema_invalid", "proposed_action is not valid JSON"
                )
            try:
                pa_ctx = validate_proposed_action(
                    raw_pa,
                    capability_id=cap_id,
                    tenant_id=tenant,
                    requester=_actor(request, None),
                    now=time.time(),
                )
                # deny-use tombstone gate precedes mandate auth, same
                # order as the execute-route re-check
                denied = _denied_source_error(tenant, pa_ctx)
                if denied is not None:
                    raise denied
                authorize_financial_action(
                    pa_ctx, mandate_resolver, now=time.time()
                )
            except ProposalError as exc:
                return _invoke_error(
                    exc.status, exc.code, str(exc), **exc.extra
                )
            except MandateError as exc:
                return _invoke_error(exc.status, exc.code, str(exc))
            # replay binds the CANONICAL payload — a re-encoded but
            # semantically identical proposed_action still matches
            fp_overrides = {
                "proposed_action": canonical_json(
                    canonical_payload(pa_ctx)
                )
            }
        fingerprint = _request_fingerprint(
            cap_id, form, uploads, field_overrides=fp_overrides
        )

        try:
            intent = spec.intent_template.format(**ctx)
        except Exception:
            intent = spec.intent_template or spec.description
        if pa_ctx is not None:
            ctx["proposed_action"] = pa_ctx
        ctx["invoke"] = {
            "capability_id": cap_id,
            "contract_version": CAPABILITY_CONTRACT_VERSION,
            "invocation_id": invocation_id,
            "execution_run_id": execution_run_id,
            "fingerprint": fingerprint,
        }
        if outcome_type == "erp_reads":
            # This is an ownership label from the authenticated P-to-K
            # channel, not ERP authority. Never persist the delegated token.
            ctx["delegated_erp_owner"] = actor
        task = TaskRequest(
            intent=intent,
            mode=TaskMode.GOVERNED_OUTCOME,
            outcome_type=outcome_type,
            tenant_id=tenant,
            context=ctx,
        )

        # pre-allocate the run so the idempotency claim names it before
        # dispatch — claim+stub persist atomically, then the engine
        # reuses the workrun_id (/tasks parity @3032). A losing claim
        # means the request is a replay: conflict on a mismatched
        # fingerprint, else the stored run's view + Idempotent-Replay.
        run = WorkRun(task=task)
        # ERP reads are never replayed from a stored result: each use must
        # reach Frappe again so token validity and current User Permissions
        # are re-evaluated by the source system.
        if idem_key and outcome_type != "erp_reads":
            claimed_wid = store.claim_idempotency_key(
                tenant, idem_key, run, idempotency_ttl_s
            )
            if claimed_wid != run.workrun_id:
                existing = store.load_run(claimed_wid)
                prior_ctx = existing.task.context.get("invoke")
                prior = (
                    prior_ctx.get("fingerprint")
                    if isinstance(prior_ctx, dict)
                    else None
                )
                if prior is not None and prior != fingerprint:
                    return _invoke_error(
                        409,
                        "idempotency_payload_mismatch",
                        "Idempotency-Key already used with a different "
                        "payload",
                        capability_id=cap_id,
                    )
                return JSONResponse(
                    _run_view(existing),
                    headers={"Idempotent-Replay": "true"},
                )

        if pa_ctx is not None:
            # W3 — stamp the kernel's own workrun_id into the hashed
            # `source_refs`: the ERP row's `ewcp_workrun_id` then names
            # THIS run. Kernel-authoritative — a caller-supplied value
            # is overwritten; the stamp lands inside the hashed subtree
            # so the bound approval covers it. It happens AFTER the
            # replay fingerprint was computed (which binds the
            # un-stamped caller payload) and only on the claim winner —
            # a same-key replay keeps the first run's stamp.
            pa_ctx["source_refs"]["workrun_id"] = run.workrun_id
            pa_ctx["payload_hash"] = payload_hash_of(
                canonical_payload(pa_ctx)
            )

        own_inputs = {r.name for r in spec.requires_inputs}
        _write_uploads(
            task.task_id,
            {k: v for k, v in uploads.items() if k in own_inputs},
        )
        if pa_ctx is not None:
            # the write parks AWAITING_APPROVAL behind a payload-bound
            # decision — dispatch is the separate `POST …/execute` act,
            # which re-verifies the binding before any pipeline step runs
            run.mark_awaiting_approval()
            store.save_run(run)
            store.save_decision(
                HumanDecision(
                    workrun_id=run.workrun_id,
                    prompt=_write_approval_prompt(pa_ctx),
                    options=("approve", "reject"),
                    kind="approval",
                    payload_hash=pa_ctx["payload_hash"],
                )
            )
            return _run_view(run)
        call_scope = None
        if outcome_type == "erp_reads":
            from ewcp.erp_delegation import delegated_erp_call

            call_scope = delegated_erp_call(
                auth_kind=_delegated_accept.auth_kind,
                material=delegated_erp_token,
                site=_delegated_accept.site,
                request_base=getattr(
                    getattr(app.state, "delegated_erp_site_config", None),
                    "base",
                    None,
                ),
                expected_frappe_user=delegated_erp_subject,
                tenant_id=tenant,
                actor=actor,
                workrun_id=run.workrun_id,
            )
            call_scope.__enter__()
        pipeline = None
        try:
            pipeline = _pipeline_for(task)
            # worker thread — ingest/analysis CPU must not stall the loop
            run, pipeline = await run_in_threadpool(
                _sync_execute, task, run.workrun_id
            )
        except Exception as exc:
            from ewcp.erp_delegation import DelegatedErpRedirectDenied
            from ewcp.outcomes.erp_reads.client import ErpApiError

            if isinstance(exc, DelegatedErpRedirectDenied) or isinstance(
                getattr(exc, "__cause__", None), DelegatedErpRedirectDenied
            ):
                return _invoke_error(
                    503,
                    "delegated_erp_unavailable",
                    "delegated_erp_unavailable: the delegated ERP destination is unavailable",
                )
            # A delegated read denied by native ERP permission (or an
            # unauthenticated delegated grant) is a typed authorization
            # denial — a safe 403 machine code, not a generic run
            # failure. The native payload stays kernel-side; only the
            # stable error_class drives the status.
            _erp_exc = exc if isinstance(exc, ErpApiError) else getattr(
                exc, "__cause__", None
            )
            if isinstance(_erp_exc, ErpApiError) and _erp_exc.error_class in {
                "permission_denied",
                "unauthenticated",
            }:
                return _invoke_error(
                    403,
                    "permission_denied",
                    "permission_denied: the delegated ERP read was denied",
                )
            return _invoke_error(
                422,
                "run_failed",
                f"pipeline failed: {type(exc).__name__}",
            )
        finally:
            if pipeline is not None:
                _write_summary(task.task_id, outcome_type, pipeline)
            if call_scope is not None:
                call_scope.__exit__(None, None, None)
        app.state.pipelines[run.workrun_id] = pipeline
        _post_run_decisions(run, pipeline)
        return _run_view(run)

    # --- R2-07 durable source-state events ---------------------------
    #
    # Authenticated-tenant surface for the source-invalidation contract:
    # producers POST events (idempotent on (tenant, event_id)); consumers
    # replay the feed with a durable `seq` cursor and query the derived
    # tombstone view before reusing source-derived state. Events are
    # audit-spine rows — retention sweeps and run deletion never touch
    # them. The kernel records policy provenance; it does not choose
    # retention durations or audit exceptions.

    @app.post("/source-events", status_code=201)
    async def ingest_source_event(request: Request):
        """Record a tenant-scoped source-state decision.

        Idempotent on (tenant_id, event_id): a byte-identical replay
        returns the stored row with `Idempotent-Replay: true`; the same
        id with a different payload is a 409 conflict — an event id is
        write-once."""
        try:
            tenant = _auth_tenant(request)
        except HTTPException as exc:
            return _invoke_exc(exc)
        if tenant is None:
            return _invoke_error(
                403,
                "unauthenticated",
                "source events require a tenant key — the dev-anon "
                "surface cannot publish durable invalidations",
            )
        try:
            body = await request.json()
        except Exception:
            return _invoke_error(
                422, "schema_invalid", "request body is not valid JSON"
            )
        try:
            event = validate_source_event(body, tenant)
        except SourceEventError as exc:
            return _invoke_error(exc.status, exc.code, str(exc))
        outcome, row = store.record_source_event(
            event, event_fingerprint(event), time.time()
        )
        view = {"event": event_view(row)}
        if outcome == "conflict":
            return _invoke_error(
                409,
                "source_event_conflict",
                "event_id is already recorded with a different payload",
                event_id=event["event_id"],
            )
        if outcome == "replayed":
            view["replayed"] = True
            return JSONResponse(
                view, headers={"Idempotent-Replay": "true"}
            )
        view["replayed"] = False
        return JSONResponse(view, status_code=201)

    @app.get("/source-events")
    def list_source_events(
        request: Request,
        since_seq: str = Query(default="0"),
        limit: str = Query(default="100"),
    ):
        """The replay feed: tenant events with `seq > since_seq` in
        cursor order. Consumers persist `next_since_seq` and resume
        after restarts — delivery is at-least-once, consumption must be
        idempotent (event_id dedup)."""
        try:
            tenant = _auth_tenant(request)
        except HTTPException as exc:
            return _invoke_exc(exc)
        if tenant is None:
            return _invoke_error(
                403,
                "unauthenticated",
                "source events require a tenant key",
            )
        # manual int parse so bad params return the contract envelope
        # instead of FastAPI's default 422 detail-list shape
        try:
            seq_cur = int(since_seq)
            lim = int(limit)
        except (TypeError, ValueError):
            return _invoke_error(
                422,
                "schema_invalid",
                "since_seq and limit must be integers",
            )
        if seq_cur < 0 or not 1 <= lim <= 500:
            return _invoke_error(
                422,
                "schema_invalid",
                "since_seq must be >= 0 and limit within 1..500",
            )
        since_seq = seq_cur
        limit = lim
        rows = store.list_source_events(tenant, since_seq, limit)
        events = [event_view(r) for r in rows]
        return {
            "events": events,
            "next_since_seq": events[-1]["seq"] if events else since_seq,
            "has_more": len(events) == limit,
        }

    @app.get("/source-tombstones")
    def list_source_tombstones(request: Request):
        """Current deny-use view: the newest event per source identity
        whose disposition denies reuse."""
        try:
            tenant = _auth_tenant(request)
        except HTTPException as exc:
            return _invoke_exc(exc)
        if tenant is None:
            return _invoke_error(
                403,
                "unauthenticated",
                "source tombstones require a tenant key",
            )
        tombstoned = [
            event_view(r)
            for r in store.latest_source_states(tenant)
            if r["disposition"] in DENY_USE_DISPOSITIONS
        ]
        return {"tombstones": tombstoned}

    @app.post("/source-tombstones/check")
    async def check_source_tombstones(request: Request):
        """Batch deny-use lookup for consumers (e.g. the product
        adapter before reusing derived state). Answers per identity:
        the newest recorded disposition and whether it denies reuse."""
        try:
            tenant = _auth_tenant(request)
        except HTTPException as exc:
            return _invoke_exc(exc)
        if tenant is None:
            return _invoke_error(
                403,
                "unauthenticated",
                "source tombstones require a tenant key",
            )
        try:
            body = await request.json()
        except Exception:
            return _invoke_error(
                422, "schema_invalid", "request body is not valid JSON"
            )
        sources = body.get("sources") if isinstance(body, dict) else None
        if (
            not isinstance(sources, list)
            or len(sources) > 500
            or any(
                not isinstance(s, Mapping)
                or set(s) != {"namespace", "native_id"}
                or not isinstance(s.get("namespace"), str)
                or not isinstance(s.get("native_id"), str)
                # tombstones exist only in canonical stripped form —
                # non-canonical input can only mean "miss", so reject
                # it rather than silently answering denied=false
                or s["namespace"] != s["namespace"].strip()
                or not s["namespace"]
                or s["native_id"] != s["native_id"].strip()
                or not s["native_id"]
                for s in sources
            )
        ):
            return _invoke_error(
                422,
                "schema_invalid",
                "sources must be a list of at most 500 "
                "{namespace, native_id} objects with canonical "
                "(stripped) identity strings",
            )
        results = []
        for s in sources:
            hit = store.source_tombstone_hit(
                tenant, s["namespace"], s["native_id"]
            )
            results.append(
                {
                    "namespace": s["namespace"],
                    "native_id": s["native_id"],
                    "denied": (
                        hit is not None
                        and hit["disposition"] in DENY_USE_DISPOSITIONS
                    ),
                    "disposition": (
                        hit["disposition"] if hit is not None else None
                    ),
                    "event_id": (
                        hit["event_id"] if hit is not None else None
                    ),
                    "seq": hit["seq"] if hit is not None else None,
                }
            )
        return {"results": results}

    # --- R5-05 artifact release gate ---------------------------------
    #
    # Opt-in per-artifact gate: a tenant declares a release policy
    # (required named checks + policy_version) for a content-addressed
    # artifact sha; releases bind sha + policy_version + approver
    # principal + check evidence. Content edits produce a different
    # sha -> a fresh `none` state (approval/checks can never be
    # re-attributed to altered bytes). Artifacts with no declared gate
    # read `status: none` — general/non-finance outputs carry no
    # ceremony by construction.

    from ewcp.kernel.release_gate import (
        ReleaseGateError,
        release_view,
        validate_check_record,
        validate_release_policy,
        validate_sha,
    )

    def _release_tenant(request: Request) -> str | None | JSONResponse:
        try:
            t = _auth_tenant(request)
        except HTTPException as exc:
            return _invoke_exc(exc)
        return t

    @app.put("/artifacts/{artifact_sha}/release-policy")
    def declare_release_policy(
        request: Request, artifact_sha: str, body: dict = Body(...)
    ):
        """Declare the gate for one artifact (operator input — the
        kernel does not choose WHICH checks a policy needs)."""
        t = _release_tenant(request)
        if isinstance(t, JSONResponse):
            return t
        if t is None:
            return _invoke_error(
                403, "unauthenticated", "release policies require a tenant key"
            )
        try:
            sha = validate_sha(artifact_sha)
            policy = validate_release_policy(body)
        except ReleaseGateError as exc:
            return _invoke_error(exc.status, exc.code, str(exc))
        row = store.declare_release_policy(
            t, sha, policy["required_checks"], policy["policy_version"],
            time.time(),
        )
        if row == "released":
            return _invoke_error(
                409,
                "release_sealed",
                "artifact is released — the binding is sealed; a new "
                "policy binds a new artifact revision (new sha)",
            )
        return release_view(row)

    @app.post("/artifacts/{artifact_sha}/checks", status_code=201)
    def record_release_check(
        request: Request, artifact_sha: str, body: dict = Body(...)
    ):
        """Append one check result — {name, passed, verifier} — to the
        gate evidence. `verifier` labels the producer; the release
        principal is the authenticated actor at /release, not this."""
        t = _release_tenant(request)
        if isinstance(t, JSONResponse):
            return t
        if t is None:
            return _invoke_error(
                403, "unauthenticated", "release checks require a tenant key"
            )
        try:
            sha = validate_sha(artifact_sha)
            rec = validate_check_record(body)
        except ReleaseGateError as exc:
            return _invoke_error(exc.status, exc.code, str(exc))
        row = store.record_release_check(t, sha, rec, time.time())
        if row is None:
            return _invoke_error(
                422,
                "release_policy_absent",
                "artifact has no declared release policy — a check "
                "without a gate is meaningless",
            )
        if row == "released":
            return _invoke_error(
                409,
                "release_sealed",
                "artifact is released — the binding's check evidence is "
                "immutable; declare a new artifact revision",
            )
        if row == "checks_full":
            return _invoke_error(
                422,
                "release_checks_full",
                "check evidence limit reached",
            )
        return release_view(row)

    @app.post("/artifacts/{artifact_sha}/release")
    def release_artifact(request: Request, artifact_sha: str):
        """Release only when every required check passed — the binding
        records sha + policy_version + approver + evidence; a missing
        policy or unsatisfied check is a deterministic 409."""
        t = _release_tenant(request)
        if isinstance(t, JSONResponse):
            return t
        if t is None:
            return _invoke_error(
                403, "unauthenticated", "releases require a tenant key"
            )
        try:
            sha = validate_sha(artifact_sha)
        except ReleaseGateError as exc:
            return _invoke_error(exc.status, exc.code, str(exc))
        actor = _actor(request, None)
        outcome, payload = store.try_release(
            t, sha, actor, time.time()
        )
        if outcome == "absent":
            return _invoke_error(
                422,
                "release_policy_absent",
                "artifact has no declared release policy — an approved "
                "label cannot be minted without an operator gate",
            )
        if outcome == "missing":
            return _invoke_error(
                409,
                "release_checks_unsatisfied",
                f"required checks missing or failed: {payload}",
                missing=payload,
            )
        # "released" stamps; "already" replays the sealed binding —
        # either way the wire shows the SAME original release record
        return release_view(payload)

    @app.get("/artifacts/{artifact_sha}/release")
    def artifact_release_status(request: Request, artifact_sha: str):
        """`none` when the artifact never got a gate — non-finance
        outputs read this without ceremony by construction."""
        t = _release_tenant(request)
        if isinstance(t, JSONResponse):
            return t
        if t is None:
            return _invoke_error(
                403, "unauthenticated", "release status requires a tenant key"
            )
        try:
            sha = validate_sha(artifact_sha)
        except ReleaseGateError as exc:
            return _invoke_error(exc.status, exc.code, str(exc))
        return release_view(store.get_artifact_release(t, sha))

    # --- R5-06 audit lineage -----------------------------------------
    #
    # Tenant-scoped audit surface: the hash-chained transition feed,
    # the lineage trace for one workrun, and the integrity check that
    # re-verifies chain links + evidence-store digests. All payloads
    # are refs/digests/principals — prompts, intent text, source
    # payloads and secrets never leave the store through this surface.

    def _audit_tenant(request: Request) -> str | None | JSONResponse:
        try:
            t = _auth_tenant(request)
        except HTTPException as exc:
            return _invoke_exc(exc)
        return t

    @app.get("/audit/events")
    def audit_events_feed(
        request: Request,
        since_seq: str = Query(default="0"),
        limit: str = Query(default="200"),
    ):
        """The tenant's chained audit events with seq > since_seq —
        cursor paged like /source-events."""
        t = _audit_tenant(request)
        if isinstance(t, JSONResponse):
            return t
        if t is None:
            return _invoke_error(
                403, "unauthenticated", "audit events require a tenant key"
            )
        try:
            seq_cur = int(since_seq)
            lim = int(limit)
        except (TypeError, ValueError):
            return _invoke_error(
                422,
                "schema_invalid",
                "since_seq and limit must be integers",
            )
        if seq_cur < 0 or not 1 <= lim <= 500:
            return _invoke_error(
                422,
                "schema_invalid",
                "since_seq must be >= 0 and limit within 1..500",
            )
        events = store.audit_feed(t, seq_cur, lim)
        return {
            "events": events,
            "next_since_seq": (
                events[-1]["seq"] if events else seq_cur
            ),
            "has_more": len(events) == lim,
        }

    @app.get("/audit/trace/{workrun_id}")
    def audit_trace(request: Request, workrun_id: str):
        """Lineage trace parent→op→decision→effect→revision→readback
        for one workrun; purged segments read `purged` with their
        attesting events."""
        t = _audit_tenant(request)
        if isinstance(t, JSONResponse):
            return t
        if t is None:
            return _invoke_error(
                403, "unauthenticated", "audit trace requires a tenant key"
            )
        trace = store.audit_trace(t, workrun_id)
        if trace is None:
            return _invoke_error(
                404,
                "workrun_not_found",
                "no run or audit history under that workrun_id",
            )
        segments = trace.get("segments")
        parent = segments.get("parent") if isinstance(segments, dict) else None
        outcome_type = (
            parent.get("outcome_type") if isinstance(parent, dict) else None
        )
        if outcome_type == "erp_reads":
            try:
                trace_run = store.load_run(workrun_id)
            except Exception:
                # The audit spine retains `run_saved.outcome_type` after
                # retention but no longer retains enough owner binding to
                # authorize a user. Hide purged personal ERP traces.
                return _invoke_error(
                    404,
                    "workrun_not_found",
                    "no run or audit history under that workrun_id",
                )
            try:
                _guard_personal_erp_run_read(trace_run, request)
            except HTTPException as exc:
                return _invoke_error(
                    exc.status_code,
                    "workrun_not_found"
                    if exc.status_code == 404
                    else "personal_erp_result_unavailable",
                    str(exc.detail),
                )
        return trace

    @app.get("/audit/integrity")
    def audit_integrity(
        request: Request,
        since_seq: str = Query(default="0"),
        limit: str = Query(default="1000"),
    ):
        """Re-verify the tenant chain: seq contiguity, prev_hash links,
        event-hash recompute, and evidence-row digest cross-checks.
        `head` is returned so an operator can anchor it out-of-band —
        tail truncation without a gap is the documented blind spot."""
        t = _audit_tenant(request)
        if isinstance(t, JSONResponse):
            return t
        if t is None:
            return _invoke_error(
                403,
                "unauthenticated",
                "audit integrity requires a tenant key",
            )
        try:
            seq_cur = int(since_seq)
            lim = int(limit)
        except (TypeError, ValueError):
            return _invoke_error(
                422,
                "schema_invalid",
                "since_seq and limit must be integers",
            )
        if seq_cur < 0 or not 1 <= lim <= 10000:
            return _invoke_error(
                422,
                "schema_invalid",
                "since_seq must be >= 0 and limit within 1..10000",
            )
        return store.audit_verify(t, seq_cur, lim)

    @app.get("/workruns")
    def list_runs(
        request: Request,
        tenant_id: str | None = None,
        workrun_ids: str | None = None,
    ):
        """A6-07 `workrun_status` list projection (founder-approved):
        `{workrun_id, status, pending_decision, last_event_at,
        result_class}` per row in ONE batched query — never the per-row
        `_run_view` fan-out. `result_class` is a K classification from
        persisted `outcome_type`, with unknown/legacy types restricted.
        `status` is the raw TaskStatus value; lifecycle vocabulary is
        the consumer's projection (ewcp-product `lifecycleStatus`).
        `?workrun_ids=a,b` scopes the projection to a bound id set.
        `last_event_at` is the read-through freshness bound — kernel
        truth at query time; a stale consumer reconciles by
        `GET /workruns/{id}` on demand, not at list time.
        Full truth stays on `GET /workruns/{id}`."""
        tenant = _auth_tenant(request) or tenant_id
        if not tenant:
            raise HTTPException(
                422, "tenant_id required when no api keys are configured"
            )
        ids = (
            [s.strip() for s in workrun_ids.split(",") if s.strip()]
            if workrun_ids is not None
            else None
        )
        actor = request.headers.get("x-ewcp-actor", "")
        if not _ACTOR_HEADER.fullmatch(actor):
            actor = None
        known_outcome_types = {
            spec.outcome_type for spec in outcomes.specs()
        } | {GENERAL_OUTCOME_TYPE}
        return store.list_run_statuses(
            tenant,
            workrun_ids=ids,
            actor=actor,
            known_outcome_types=known_outcome_types,
        )

    @app.get("/workruns/{workrun_id}")
    def get_run(workrun_id: str, request: Request):
        run = _load_scoped(workrun_id, request)
        _guard_personal_erp_run_read(
            run, request, allow_write_status_view=True
        )
        return _run_view(run, redact_personal_erp_write_result=True)

    @app.get("/metrics/summary")
    def metrics_summary(
        request: Request,
        days: int = Query(30, ge=1, le=365),
        tenant_id: str | None = None,
    ):
        """P1.5 telemetry (breadth-council ROUND2) — raw counts behind
            governed_resolution_rate = involvement_rate x in_lane_success
        plus diagnostics: clarify conversion, per-intent unmapped
        ranking, misroute signals. Tenant-scoped like every other read;
        no dashboard, just numbers in a ?days=N window.

        Definitions (pinned by tests/test_intake_metrics.py):
        - intake: every POST /tasks reaching the router. clarify =
          fall-through (outcome NULL). involvement_rate = routed/total.
        - clarify: converted = follow-up intake routed inside the TTL;
          reclarified = follow-up fell through again; dead = no
          follow-up inside clarify_ttl_s; pending = still open.
        - runs: per-run latest class — sealed_approved (VERIFIED),
          rejected / resubmit (latest approval decision), failed,
          cancelled, abandoned (untouched past abandoned_ttl_s), open.
          in_lane_success = sealed_approved / runs-in-window.
        - decision_events: approval decisions by answer in the window
          (misroute signals — reject/request_changes after a candidate).
        """
        tenant = _auth_tenant(request) or tenant_id
        if not tenant:
            raise HTTPException(
                422, "tenant_id required when no api keys are configured"
            )
        now = time.time()
        since = now - days * 86400

        intakes = store.list_metric_events(
            tenant, kind="intake", since_ts=since
        )
        clarify_rows = [e for e in intakes if e["outcome"] is None]
        res_map = store.clarify_resolutions(tenant)
        clar = {
            "opened": len(clarify_rows),
            "converted": 0,
            "reclarified": 0,
            "dead": 0,
            "pending": 0,
        }
        for e in clarify_rows:
            res = res_map.get(e["id"])
            if res == "converted":
                clar["converted"] += 1
            elif res == "reclarified":
                clar["reclarified"] += 1
            elif e["ts"] < now - clarify_ttl_s:
                clar["dead"] += 1
            else:
                clar["pending"] += 1
        clar_done = clar["converted"] + clar["reclarified"] + clar["dead"]
        clar["conversion_rate"] = (
            clar["converted"] / clar_done if clar_done else None
        )

        demand_rows = store.list_demand_intents(tenant, since_ts=since)
        run_rows = store.runs_created_since(tenant, since)
        runs = {
            k: 0
            for k in (
                "sealed_approved", "rejected", "resubmit", "failed",
                "cancelled", "abandoned", "open",
            )
        }
        decision_events: dict[str, int] = {
            "approve": 0, "reject": 0, "request_changes": 0,
        }
        for wid, status, _created, updated in run_rows:
            decided = [
                d
                for d in store.list_decisions(wid)
                if d.kind == "approval"
                and d.status is DecisionStatus.DECIDED
            ]
            for d in decided:
                if (
                    d.decided_at is not None
                    and d.decided_at >= since
                    and d.answer in decision_events
                ):
                    decision_events[d.answer] += 1
            if status == TaskStatus.VERIFIED.value:
                runs["sealed_approved"] += 1
            elif status == TaskStatus.FAILED.value:
                runs["failed"] += 1
            elif status == TaskStatus.CANCELLED.value:
                runs["cancelled"] += 1
            else:
                latest = decided[-1].answer if decided else None
                if latest == "reject":
                    runs["rejected"] += 1
                elif latest == "request_changes":
                    runs["resubmit"] += 1
                elif updated < now - abandoned_ttl_s:
                    runs["abandoned"] += 1
                else:
                    runs["open"] += 1

        involvement = (
            (len(intakes) - len(clarify_rows)) / len(intakes)
            if intakes
            else None
        )
        in_lane = (
            runs["sealed_approved"] / len(run_rows) if run_rows else None
        )
        return {
            "tenant_id": tenant,
            "window_days": days,
            "generated_at": now,
            "since_ts": since,
            "clarify_ttl_s": clarify_ttl_s,
            "abandoned_ttl_s": abandoned_ttl_s,
            "intake": {
                "total": len(intakes),
                "routed": len(intakes) - len(clarify_rows),
                "clarify": len(clarify_rows),
                "involvement_rate": involvement,
                "by_via": dict(
                    Counter(e["route_via"] for e in intakes)
                ),
                "top_unmapped_intents": [
                    {"intent_hash": h, "count": n}
                    for h, n in Counter(
                        e["intent_hash"] for e in clarify_rows
                    ).most_common(10)
                ],
            },
            "clarify": clar,
            "demand": {
                # unmapped intents logged on the clarify path — the
                # pack-roadmap signal behind a future assist lane
                "unmapped_intents": len(demand_rows),
                "top_clusters": [
                    {"prefix_hash": h, "count": n}
                    for h, n in Counter(
                        r["prefix_hash"] for r in demand_rows
                    ).most_common(10)
                ],
            },
            "runs": {
                "total": len(run_rows),
                **runs,
                "decision_events": decision_events,
                "in_lane_success": in_lane,
            },
            "governed_resolution_rate": (
                involvement * in_lane
                if involvement is not None and in_lane is not None
                else None
            ),
        }

    @app.get("/metrics/cost-per-accepted-outcome")
    def cost_per_accepted_outcome(
        request: Request,
        days: int = Query(30, ge=1, le=365),
        tenant_id: str | None = None,
    ):
        """North-Star $/accepted-outcome (spec §11/§16; glossary
        "$/verified-outcome") — every $ the tenant burns inside the
        window amortized over the runs whose outcomes were ACCEPTED.

        - verified_outcomes: distinct runs with an 'outcome' event
          (resolution='verified') in the window — emitted once per seal
          by save_run_accepted (event ts = verified_at, detail carries
          cost_coverage for which spend classes `usd` covers).
        - accepted_outcomes: distinct runs with resolution='accepted'
          in the window — the acceptance event written by
          save_outcome_accepted (POST …/accept or the
          auto_accept_verified policy), ts = accepted_at. A sealed run
          nobody accepted is verified but NOT in this denominator.
          Interpretation limits: acceptance events span three trust
          levels (tenant-key M2M `tenant:<t>`, trusted-peer user
          assertion `user:<u>@tenant:<t>`, and `policy:`/`dev:` with no
          human in the loop — see accept_outcome). This denominator
          counts all of them; it is NOT a verified-human-acceptance
          count until the delegated-identity work lands (A3/A5).
        - total_usd: every ledger entry with at >= since across ALL
          the tenant's runs — failed/cancelled/abandoned spend is real
          cost and stays in the numerator (that's what "cost per
          accepted" amortizes).
        - productive_usd: the subset of total_usd spent by accepted
          runs — same window rule, so productive_usd <= total_usd
          always. unproductive_usd = the rest (failed/open work).
        - cost_per_accepted_outcome = total_usd / accepted_outcomes;
          productive_cost_per_accepted = productive_usd / accepted.

        Edge (documented): a run created before the window and sealed
        inside it counts its acceptance but only its in-window spend —
        windowed cost, not lifetime cost. Tenant-scoped like every
        other read; pinned by tests/test_cost_per_accepted_outcome.py.

        Scope: this is GOVERNED CpAO — the kernel's ledger only meters
        what flows through it (LLM-gateway calls on governed lanes).
        Native DeerFlow runs neither seal nor write kernel ledger rows,
        so they contribute nothing here; platform-wide CpAO (native +
        governed) is deferred to the cost-attribution work (A3/A6,
        docs/strategy/COST_ATTRIBUTION_PLAN.md).
        """
        tenant = _auth_tenant(request) or tenant_id
        if not tenant:
            raise HTTPException(
                422, "tenant_id required when no api keys are configured"
            )
        now = time.time()
        since = now - days * 86400

        verified: dict[str, dict] = {}
        accepted: dict[str, dict] = {}
        for e in store.list_metric_events(
            tenant, kind="outcome", since_ts=since
        ):
            # read-side dedup on top of the write-side guarantee — the
            # denominators are sets of runs, not counts of rows.
            # 'verified' = seal emitted at close (ts = verified_at);
            # 'accepted' = user/policy acceptance (ts = accepted_at)
            if e["resolution"] == "verified" and e["workrun_id"]:
                verified.setdefault(e["workrun_id"], e)
            elif e["resolution"] == "accepted" and e["workrun_id"]:
                accepted.setdefault(e["workrun_id"], e)

        total_usd = Decimal(0)
        per_run: dict[str, Decimal] = {}
        by_type: dict[str, dict] = {}

        def _bucket(outcome_type):
            return by_type.setdefault(
                outcome_type or "(none)",
                {
                    "verified": 0,
                    "accepted": 0,
                    "productive_usd": Decimal(0),
                    "total_usd": Decimal(0),
                },
            )

        for row in store.spend_since(tenant, since):
            usd = Decimal(row["usd"])
            total_usd += usd
            per_run[row["workrun_id"]] = (
                per_run.get(row["workrun_id"], Decimal(0)) + usd
            )
            _bucket(row["outcome_type"])["total_usd"] += usd

        for e in verified.values():
            _bucket(e["outcome"])["verified"] += 1

        productive_usd = Decimal(0)
        for wid, e in accepted.items():
            run_usd = per_run.get(wid, Decimal(0))
            productive_usd += run_usd
            b = _bucket(e["outcome"])
            b["accepted"] += 1
            b["productive_usd"] += run_usd

        n = len(accepted)
        return {
            "tenant_id": tenant,
            "window_days": days,
            "generated_at": now,
            "since_ts": since,
            "verified_outcomes": len(verified),
            "accepted_outcomes": n,
            "total_usd": float(total_usd),
            "productive_usd": float(productive_usd),
            "unproductive_usd": float(total_usd - productive_usd),
            "cost_per_accepted_outcome": (
                float(total_usd / n) if n else None
            ),
            "productive_cost_per_accepted": (
                float(productive_usd / n) if n else None
            ),
            "by_outcome_type": {
                t: {
                    "verified": b["verified"],
                    "accepted": b["accepted"],
                    "productive_usd": float(b["productive_usd"]),
                    "total_usd": float(b["total_usd"]),
                    "cost_per_accepted_outcome": (
                        float(b["total_usd"] / b["accepted"])
                        if b["accepted"]
                        else None
                    ),
                }
                for t, b in sorted(by_type.items())
            },
        }

    @app.get("/workruns/{workrun_id}/deliverables/{deliverable_id}")
    def get_deliverable(
        workrun_id: str, deliverable_id: str, request: Request
    ):
        run = _load_scoped(workrun_id, request)
        _guard_personal_erp_run_read(run, request)
        d = next(
            (x for x in run.deliverables
             if x.deliverable_id == deliverable_id),
            None,
        )
        if d is None or not d.uri:
            raise HTTPException(404, f"unknown deliverable {deliverable_id}")
        p = Path(d.uri).resolve()
        try:
            p.relative_to((work_dir / run.task.task_id).resolve())
        except ValueError:
            raise HTTPException(403, "deliverable outside work boundary")
        if not p.is_file():
            raise HTTPException(404, "deliverable file missing")
        return FileResponse(p, filename=p.name)

    @app.post("/workruns/{workrun_id}/decisions")
    async def decide(workrun_id: str, body: DecisionIn, request: Request):
        run = _load_scoped(workrun_id, request)

        if body.decision_id:
            # ask-back answer — the pending decision carries its own
            # options/kind; the run may be awaiting input or candidate
            try:
                pending = store.load_decision(body.decision_id)
            except Exception:
                raise HTTPException(
                    404, f"unknown decision {body.decision_id}"
                )
            if pending.workrun_id != workrun_id:
                raise HTTPException(404, "decision does not belong to run")
            # answers dispatch on the resolved option — its stable id
            # and kernel action, never the display label (an old pane
            # posting the label resolves once, with a warn)
            opt = pending.resolve_option(body.answer)
            try:
                decided = pending.decide(
                    by=_actor(request, body.decided_by),
                    answer=body.answer,
                    label=body.decided_by,
                )
            except (ValueError, InvalidTransition) as exc:
                # 422: answer outside declared options; replaying an
                # already-DECIDED row is a caller conflict, not a crash
                raise HTTPException(422, str(exc))
            if opt is not None and body.answer != opt.id:
                logger.warning(
                    "decision %s answered by label %r — clients should "
                    "post the option id %r",
                    pending.decision_id,
                    body.answer,
                    opt.id,
                )
            if pending.payload_hash is not None:
                # A5b governed write — the decision IS the binding:
                # answering binds approver + payload_hash onto the
                # stored proposal; the separate `execute` act
                # re-verifies before dispatch
                return _decide_write(
                    run, pending, body, opt, request
                )
            store.save_decision(decided)
            spec = _spec_view(run)
            if opt is not None and opt.action == "approve_contract":
                # spec 005 §7.3: the human signed off on the draft —
                # bind the deciding decision into the contract, write
                # the approved contract.json for the agent, resume into
                # the EXECUTE phase
                if pending.kind != "contract_approval":
                    raise HTTPException(
                        422,
                        "approve_contract on a non-contract decision",
                    )
                contract = store.load_contract(workrun_id)
                if contract is None:
                    raise HTTPException(
                        409, "no contract draft to approve"
                    )
                contract = replace(
                    contract, approved_by=decided.decision_id
                )
                store.save_contract(contract)
                from ewcp.workspace.primitive import Workspace

                ws = Workspace.for_run(
                    foundation_ws_base,
                    run.task.tenant_id,
                    workrun_id,
                    run.task.task_id,
                )
                ws.ensure()
                ws.write_contract(contract)
                # resume marker for the next attempt's prompt
                gen = dict(run.task.context.get("general") or {})
                gen["resume_kind"] = "contract_approved"
                run.task = replace(
                    run.task,
                    context={**run.task.context, "general": gen},
                )
                run = await run_in_threadpool(_sync_resume_general, run)
                if run.status is TaskStatus.CANDIDATE_COMPLETE:
                    _post_run_decisions(run, None)
                return _run_view(run)
            if opt is not None and opt.action == "await_input":
                # pause for corrected inputs — the slot dir is replaced
                # wholesale on resume
                run.mark_awaiting_input()
                store.save_run(run)
                store.save_decision(
                    HumanDecision(
                        workrun_id=workrun_id,
                        prompt=(
                            opt.follow_up_prompt or spec.correction_prompt
                        ),
                        options=("provided",),
                        kind="missing_input",
                    )
                )
                return _run_view(run)
            if opt is not None and opt.action == "set_context":
                # the option carries its own context patch (e.g. a
                # dossier disposition the seal later binds)
                run.task = replace(
                    run.task,
                    context={**run.task.context, **opt.context_patch},
                )
                store.save_run(run)
                return _run_view(run)
            if opt is not None and opt.action == "exclude_rerun":
                if spec.exclusion_context is None:
                    raise HTTPException(
                        422,
                        f"{spec.outcome_type} has no exclusion semantics",
                    )
                pipeline = app.state.pipelines.get(
                    workrun_id
                ) or _rebuild_pipeline(run)
                if pipeline is None or pipeline.result is None:
                    raise HTTPException(
                        409, "cannot rebuild result for exclusion re-run"
                    )
                run.task = replace(
                    run.task,
                    context={
                        **run.task.context,
                        **spec.exclusion_context(pipeline),
                    },
                )
                try:
                    run, pipeline = await run_in_threadpool(
                        _sync_resume, run
                    )
                except Exception as exc:
                    raise HTTPException(
                        422, f"pipeline failed: {type(exc).__name__}",
                    )
                finally:
                    _write_summary(
                        run.task.task_id, run.task.outcome_type, pipeline
                    )
                app.state.pipelines[run.workrun_id] = pipeline
                _post_run_decisions(run, pipeline)
                return _run_view(run)
            if opt is not None and opt.action == "resume_run":
                # M-EA4: a reconciled general run resumes through the
                # normal resume path — a fresh attempt on the lineage
                if pending.kind != "resume_interrupted":
                    raise HTTPException(
                        422, "resume_run on a non-resume decision"
                    )
                if run.status is not TaskStatus.INTERRUPTED:
                    raise HTTPException(
                        409,
                        f"run is {run.status.value} — only "
                        "interrupted runs resume",
                    )
                # resume markers for the fresh attempt's first prompt:
                # the kind + the question the operator answered
                gen = dict(run.task.context.get("general") or {})
                gen["resume_kind"] = "interrupted"
                gen["resume_note"] = pending.prompt
                run.task = replace(
                    run.task,
                    context={**run.task.context, "general": gen},
                )
                run = await run_in_threadpool(_sync_resume_general, run)
                if run.status is TaskStatus.CANDIDATE_COMPLETE:
                    _post_run_decisions(run, None)
                return _run_view(run)
            if (
                run.task.outcome_type == GENERAL_OUTCOME_TYPE
                and run.status is TaskStatus.AWAITING_INPUT
            ):
                # every answered pending on an awaiting general run is
                # a resume signal — the answer rides in context so the
                # next turn's prompt carries it to the agent
                gen = dict(run.task.context.get("general") or {})
                gen["resume_kind"] = "answer_received"
                gen["resume_note"] = (
                    f"{pending.prompt} -> {decided.answer}"
                )
                run.task = replace(
                    run.task,
                    context={**run.task.context, "general": gen},
                )
                run = await run_in_threadpool(_sync_resume_general, run)
                if run.status is TaskStatus.CANDIDATE_COMPLETE:
                    _post_run_decisions(run, None)
            return _run_view(run)

        # decisions only exist on a candidate awaiting review — terminal
        # or in-flight runs cannot accumulate decisions
        if run.status is not TaskStatus.CANDIDATE_COMPLETE:
            raise HTTPException(
                409,
                f"run is {run.status.value} — only candidate runs "
                "accept decisions",
            )
        if any(
            d.status is DecisionStatus.PENDING
            for d in store.list_pending_decisions(workrun_id)
        ):
            # ask-back questions first — the approval only opens once
            # every question in the chain is answered
            raise HTTPException(409, "run has unanswered questions")
        # only the *latest* approval-kind decision gates: a reject may
        # be superseded by request_changes (new attempt) — an older
        # reject must not wedge the corrected run forever. reject still
        # blocks approve/request_changes… except request_changes itself
        # stays reachable so a rejected result can be corrected at all.
        decided_approvals = [
            d
            for d in store.list_decisions(workrun_id)
            if d.status is DecisionStatus.DECIDED
            and d.kind == "approval"
        ]
        if (
            decided_approvals
            and decided_approvals[-1].answer == "reject"
            and body.answer != "request_changes"
        ):
            raise HTTPException(409, "run already rejected")
        try:
            decision = HumanDecision(
                workrun_id=workrun_id,
                prompt="Duyệt kết quả outcome",
                options=("approve", "reject", "request_changes"),
            ).decide(
                by=_actor(request, body.decided_by),
                answer=body.answer,
                label=body.decided_by,
            )
        except ValueError as exc:
            raise HTTPException(422, str(exc))
        store.save_decision(decision)

        spec = _spec_view(run)
        if body.answer == "request_changes":
            # correction = new attempt on the same run (spec 002 AC3):
            # pause for fixed inputs instead of opening a fresh run
            run.mark_awaiting_input()
            store.save_run(run)
            store.save_decision(
                HumanDecision(
                    workrun_id=workrun_id,
                    prompt=spec.correction_prompt,
                    options=("provided",),
                    kind="missing_input",
                )
            )
            _record_run_resolution(run, "resubmit")
            return _run_view(run)
        if body.answer != "approve":
            # rejected: run stays candidate, decision recorded — and a
            # misroute signal (candidate rejected = deliverable refused)
            _record_run_resolution(run, "rejected")
            return {**_run_view(run), "decision": decision.status.value}
        if run.task.outcome_type == GENERAL_OUTCOME_TYPE:
            # no pipeline exists — the contract checks evaluate against
            # the workspace files and the store (decisions for
            # human_approval), through the spec's build_checks
            from ewcp.workspace.primitive import Workspace

            ws = Workspace.for_run(
                foundation_ws_base,
                run.task.tenant_id,
                workrun_id,
                run.task.task_id,
            )
            ws.ensure()
            checks = spec.build_checks(
                None,
                None,
                tuple(
                    run.current_attempt.deliverables
                    if run.current_attempt
                    else ()
                ),
                CheckContext(
                    task_context=run.task.context,
                    input_paths={},
                    out_dir=work_dir / run.task.task_id / "out" / workrun_id,
                    workspace=ws,
                    run=run,
                    store=store,
                ),
            )
        elif spec.pipeline_factory is None:
            # external_write / pipeline-less specs: the write itself was
            # the side effect (dispatched via /execute + ERP read-back) —
            # there is no ingest/analysis pipeline to rebuild. Contract
            # checks re-measure the bound task context
            # (proposed_action + write evidence) instead.
            checks = (
                spec.build_checks(
                    None,
                    None,
                    tuple(
                        run.current_attempt.deliverables
                        if run.current_attempt
                        else ()
                    ),
                    CheckContext(
                        task_context=run.task.context,
                        input_paths={},
                        out_dir=work_dir / run.task.task_id / "out" / workrun_id,
                        run=run,
                        store=store,
                    ),
                )
                if spec.build_checks is not None
                else []
            )
        else:
            pipeline = app.state.pipelines.get(
                workrun_id
            ) or _rebuild_pipeline(run)
            if pipeline is None:
                raise HTTPException(
                    409, "pipeline inputs not persisted — cannot rebuild"
                )
            # the pack owns its close() checks — the app hands it the
            # pipeline's canonicals + the context bound to this attempt,
            # never pipeline internals or the run object (G2)
            run_input = work_dir / run.task.task_id / "input"
            checks = (
                spec.build_checks(
                    pipeline.canonicals(),
                    pipeline.result,
                    tuple(
                        run.current_attempt.deliverables
                        if run.current_attempt
                        else ()
                    ),
                    CheckContext(
                        task_context=run.task.context,
                        input_paths={
                            r.slot_name: run_input / r.slot_name
                            for r in spec.requires_inputs
                        },
                        out_dir=pipeline.out_dir,
                    ),
                )
                if spec.build_checks is not None
                else []
            )
        checks.append(_approval_check(decision))
        try:
            manifest = engine.close(run, checks)
        except Exception as exc:
            raise HTTPException(422, f"close failed: {exc}")
        _record_run_resolution(run, "sealed_approved")
        out = _run_view(run)
        out["manifest_hash"] = manifest.manifest_hash
        return out

    @app.post("/workruns/{workrun_id}/execute")
    async def execute_write(workrun_id: str, request: Request):
        """A5b governed-write dispatch — the SEPARATE act after the
        approval binds (§2.3: dispatch is a separate act, never part of
        the ask). Re-verifies the whole chain against the stored row:
        proposal alive + approved, decision covers this payload_hash,
        payload unchanged (approval for H invalid for H′), not expired.
        Dispatch goes through the bridge client with reconcile-by-key
        semantics (§6): timeout → lookup → bounded second attempt →
        lookup → UNKNOWN, never a blind retry."""
        _sweep_expired_proposals()
        run = _load_scoped(workrun_id, request)
        pa = run.task.context.get("proposed_action")
        if not isinstance(pa, dict):
            raise HTTPException(
                409, "run holds no proposed_action to execute"
            )
        spec = outcomes.get(run.task.outcome_type)
        if spec is None or spec.side_effect_class != "external_write":
            raise HTTPException(
                409,
                "execute applies to external_write runs only — "
                "governed outcomes run their pipeline on invoke",
            )
        delegated_erp_token = None
        delegated_erp_subject = None
        delegated_actor = request.headers.get("x-ewcp-actor", "")
        if run.task.outcome_type == "erp_write_po":
            try:
                authenticated_tenant = _auth_tenant(request)
            except HTTPException as exc:
                raise exc
            if authenticated_tenant is None:
                raise HTTPException(
                    503,
                    "delegated_erp_requires_tenant_auth: personal ERP writes require a tenant-authenticated P-to-K request",
                )
            from ewcp.delegated_site import GuardAccept, evaluate_delegated_guard

            _guard = evaluate_delegated_guard(
                list(request.headers.raw),
                getattr(app.state, "delegated_erp_site_config", None),
                route="erp_write_po",
                tenant_mode="configured",
            )
            if not isinstance(_guard, GuardAccept):
                _fixed = {
                    "delegated_erp_requires_tenant_auth": "delegated_erp_requires_tenant_auth: personal ERP writes require a tenant-authenticated P-to-K request",
                    "delegated_erp_identity_required": "delegated_erp_identity_required: a server-bound user and delegated Frappe identity are required",
                    "delegated_erp_auth_kind_unsupported": "delegated_erp_auth_kind_unsupported: the delegated ERP auth kind is not supported",
                    "delegated_erp_site_mismatch": "delegated_erp_site_mismatch: the asserted ERP site does not match this deployment",
                    "delegated_erp_unavailable": "delegated_erp_unavailable: the delegated ERP destination is unavailable",
                }[_guard.code]
                raise HTTPException(_guard.status, _fixed)
            _delegated_accept = _guard
            delegated_erp_token = _guard.material
            delegated_erp_subject = _guard.subject
            delegated_actor = _guard.actor
        dec = next(
            (
                d
                for d in store.list_decisions(workrun_id)
                if d.payload_hash is not None
            ),
            None,
        )
        try:
            verify_executable(pa, dec, now=time.time())
            denied = _denied_source_error(
                run.task.tenant_id or "", pa
            )
            if denied is not None:
                raise denied
        except ProposalError as exc:
            if exc.code in {"proposal_hash_mismatch", "approval_invalid"}:
                # a drifted or forged binding is terminal — the proposal
                # can never execute; fail the run honestly, don't park it
                run.task = replace(
                    run.task,
                    context={
                        **run.task.context,
                        "proposed_action": mark_invalid(
                            run, pa, exc.code
                        ),
                    },
                )
                try:
                    run._transition(TaskStatus.FAILED)
                except InvalidTransition:
                    pass
                store.save_run(run)
            raise HTTPException(exc.status, f"{exc.code}: {exc}")
        try:
            authorize_financial_action(pa, mandate_resolver, now=time.time())
        except MandateError as exc:
            raise HTTPException(exc.status, f"{exc.code}: {exc}")
        factory = getattr(spec, "write_client_factory", None)
        if not callable(factory):
            raise HTTPException(
                422,
                "invalid_request: spec has no write_client_factory — "
                "the bridge client the pack calls is not wired",
            )
        try:
            if run.task.outcome_type == "erp_write_po":
                from ewcp.erp_delegation import delegated_erp_call

                with delegated_erp_call(
                    auth_kind=_delegated_accept.auth_kind,
                    material=delegated_erp_token,
                    site=_delegated_accept.site,
                    request_base=getattr(
                        getattr(app.state, "delegated_erp_site_config", None),
                        "base",
                        None,
                    ),
                    expected_frappe_user=delegated_erp_subject,
                    tenant_id=run.task.tenant_id,
                    actor=delegated_actor,
                    workrun_id=run.workrun_id,
                ):
                    client = factory(spec)
            else:
                client = factory(spec)
        except Exception as exc:
            # e.g. ErpConfigError — the deployment allowlisted the write
            # but never pointed it at a bridge; a configure fault, never
            # a fabricated failure of the write itself
            raise HTTPException(
                422,
                f"write_client_unconfigured: {type(exc).__name__}: {exc}",
            )
        run.start_attempt()
        store.save_run(run)
        try:
            if run.task.outcome_type == "erp_write_po":
                from ewcp.erp_delegation import delegated_erp_call

                with delegated_erp_call(
                    auth_kind=_delegated_accept.auth_kind,
                    material=delegated_erp_token,
                    site=_delegated_accept.site,
                    request_base=getattr(
                        getattr(app.state, "delegated_erp_site_config", None),
                        "base",
                        None,
                    ),
                    expected_frappe_user=delegated_erp_subject,
                    tenant_id=run.task.tenant_id,
                    actor=delegated_actor,
                    workrun_id=run.workrun_id,
                ):
                    out = await run_in_threadpool(
                        execute_governed_write, client, pa
                    )
            else:
                out = await run_in_threadpool(
                    execute_governed_write, client, pa
                )
        except Exception as exc:
            from ewcp.erp_delegation import DelegatedErpRedirectDenied

            if isinstance(exc, DelegatedErpRedirectDenied):
                raise HTTPException(
                    503,
                    "delegated_erp_unavailable: the delegated ERP destination is unavailable",
                ) from exc
            if isinstance(exc, WriteBridgeError):
                raise HTTPException(
                    502, f"bridge_unavailable: {exc}"
                ) from exc
            raise
        run = record_write_outcome(run, out)
        store.save_run(run)
        return _run_view(run)

    @app.post("/workruns/{workrun_id}/accept")
    def accept_outcome(workrun_id: str, body: AcceptIn, request: Request):
        """Outcome acceptance (A2′ semantic fix): a VERIFIED run's
        outcome accepted by a user or automated policy — distinct from
        the seal itself, which emits 'verified'. This is the event the
        North-Star denominator actually counts. Idempotent per run —
        a replayed accept returns the first accepted_at.

        Acceptance trust levels — read `detail.actor` accordingly:
        - `tenant:<t>`: tenant/service-level acceptance — the tenant
          API key authenticated, but no end-user is bound. A machine or
          integration holding the key can produce this event.
        - `user:<u>@tenant:<t>`: the trusted M2M peer asserted which
          product user accepted (X-Ewcp-Actor) — a trusted-channel
          assertion, not end-user-verified auth.
        - `policy:auto_accept_verified` / `dev:anonymous`: no human in
          the loop at all.
        Genuine human-identity acceptance (end-user auth + delegation)
        is NOT implemented here — deferred to the product identity work
        tracked for A3/A5. Interpreting CpAO: `accepted_outcomes` mixes
        all three levels; it is NOT a verified-human-acceptance count."""
        run = _load_scoped(workrun_id, request)
        try:
            result = store.save_outcome_accepted(
                run,
                actor=_actor(request, body.accepted_by),
                via="api",
            )
        except KernelError as exc:
            raise HTTPException(409, str(exc))
        return {
            "workrun_id": workrun_id,
            "status": run.status.value,
            "accepted": True,
            "accepted_at": result["accepted_at"],
            "idempotent_replay": result["replay"],
        }

    @app.get("/workruns/{workrun_id}/manifest")
    def manifest(workrun_id: str, request: Request):

        run = _load_scoped(workrun_id, request)
        _guard_personal_erp_run_read(run, request)
        try:
            return _manifest_view(store.load_manifest(run.workrun_id))
        except Exception:
            raise HTTPException(404, f"no manifest for workrun {workrun_id}")

    @app.delete("/workruns/{workrun_id}", status_code=204)
    def delete_run(workrun_id: str, request: Request):
        """Retention: drop the run's content rows + persisted artifacts.
        The audit spine stays by policy (A7a-8): the sealed manifest
        and its decision rows survive so `/verify/{manifest_hash}`
        keeps resolving after the content is gone — a tenant delete is
        a retention act, never an audit escape hatch."""
        run = _load_scoped(workrun_id, request)
        # files first, rows second — if removal fails the run still
        # exists so the delete can be retried (no silent orphans).
        # An absent artifact dir is not a failure: nothing was
        # persisted (or it was already removed). Real filesystem
        # errors still propagate — the delete stays retryable rather
        # than silently orphaning files.
        try:
            shutil.rmtree(work_dir / run.task.task_id)
        except FileNotFoundError:
            pass
        tdir = _thread_dir(run.task.tenant_id, workrun_id)
        if tdir is not None:
            shutil.rmtree(tdir, ignore_errors=True)
        store.delete_run(workrun_id)
        app.state.pipelines.pop(workrun_id, None)
        return Response(status_code=204)

    # -- scheduler endpoints (P2a: nhịp kế toán định kỳ) ---------------------
    #
    # A schedule is a recurring governed intake: when its cron is due the
    # lifespan loop fires one TaskRequest through the normal lane. The API
    # owns CRUD + validation; `kernel.schedule` owns timing and claims.

    def _schedule_view(s: Schedule) -> dict:
        return {
            "schedule_id": s.schedule_id,
            "tenant_id": s.tenant_id,
            "outcome_type": s.outcome_type,
            "cron": s.cron,
            "timezone": s.timezone,
            "context": s.context,
            "input_bindings": s.input_bindings,
            "enabled": s.enabled,
            "next_run_at": s.next_run_at,
            "last_run_at": s.last_run_at,
            "last_workrun_id": s.last_workrun_id,
            "created_at": s.created_at,
        }

    def _load_schedule_scoped(schedule_id: str, request: Request):
        try:
            s = store.load_schedule(schedule_id)
        except Exception:
            raise HTTPException(404, f"unknown schedule {schedule_id}")
        tenant = _auth_tenant(request)
        if tenant is not None and s.tenant_id != tenant:
            # cross-tenant existence hides behind 404 — same rule as
            # workruns (IDOR)
            raise HTTPException(404, f"unknown schedule {schedule_id}")
        return s

    # --- Budget admission (A3 Task 5) --------------------------------
    # The kernel is the hard-cap authority for product-lane paid model
    # calls: the product's MODEL_PHYSICAL middleware admits (precheck +
    # reserve) BEFORE the provider is invoked, settles the metered
    # charge after, and releases on call failure. `usd` fields round-
    # trip as strings — money never goes through REAL.

    def _budget_detail(exc: KernelError, error: str, **extra) -> dict:
        return {"error": error, "message": str(exc), **extra}

    def _tenant_window_breach(tenant_id: str):
        """First breached tenant window as (name, spend, cap) — None
        when no ceiling is configured or none is breached. Read-only:
        callers pick the failure posture — the governed admission path
        fails closed inside `admit_spend`'s transaction; the intake
        lanes degrade to no-LLM routing on breach and stay best-effort
        on store errors (pane convention)."""
        now = time.time()
        for name, secs, cap in tenant_window_caps:
            spend = store.tenant_spend(tenant_id, now - secs)
            if spend >= cap:
                return (name, spend, cap)
        return None

    def _route_governed(tenant_id: str, intent: str):
        """LLM intent routing behind the P1 tenant ceilings: a real
        breach degrades to keyword routing (no paid call — the
        fail-closed direction); a failed cap read stays best-effort
        on these non-admission lanes, same convention as a provider
        error below. The metered call itself is unchanged."""
        if tenant_window_caps:
            try:
                breach = _tenant_window_breach(tenant_id)
            except Exception:
                breach = None  # best-effort read, proceed
            if breach is not None:
                logger.warning(
                    "tenant %s %s-window spend $%s at cap $%s — "
                    "keyword routing only (no paid call)",
                    tenant_id,
                    breach[0],
                    breach[1],
                    breach[2],
                )
                return route_intent(intent, outcomes)
        guard = BudgetGuard(
            workrun_id=f"intent:{tenant_id}:{time.time_ns()}",
            cap_usd=llm_budget,
        )
        try:
            return route_intent(
                intent,
                outcomes,
                llm=llm_gateway,
                guard=guard,
                model=llm_model,
            )
        except Exception:
            # budget exhausted / provider down — degrade to keyword
            return route_intent(intent, outcomes)

    @app.post("/budget/admissions", status_code=201)
    @limiter.limit(rate_limit)
    def admit_budget(body: BudgetAdmissionIn, request: Request):
        """precheck + reserve in one transaction. Deny (402) happens
        BEFORE the provider call; `Idempotency-Key` dedupes client
        retries (replay returns the same reservation)."""
        auth_tenant = _auth_tenant(request)
        tenant = auth_tenant or body.tenant_id
        if not tenant:
            raise HTTPException(
                422, "tenant_id required when no api keys are configured"
            )
        if (
            auth_tenant is not None
            and body.tenant_id is not None
            and body.tenant_id != auth_tenant
        ):
            raise HTTPException(
                403, "tenant_id does not match the authenticated key"
            )
        idem_key = (request.headers.get("idempotency-key") or "").strip()
        if len(idem_key) > 255:
            raise HTTPException(
                422, "Idempotency-Key too long (max 255 chars)"
            )
        # The dedupe identity is (tenant, execution_run_id, key) — a
        # key names one logical call of ONE run: re-using a key under
        # a different run is a distinct call that must face its own
        # cap precheck, never borrow the first run's pending
        # reservation (which would skip that run's deny-before-call
        # check and misattribute the settled charge). Length-prefix
        # on the run id keeps the composite unambiguous — both fields
        # are caller-controlled, so a bare separator is forgeable.
        admission_key = (
            f"{len(body.execution_run_id)}:{body.execution_run_id}:"
            f"{idem_key}"
            if idem_key
            else None
        )
        try:
            result = store.admit_spend(
                tenant_id=tenant,
                execution_run_id=body.execution_run_id,
                cap_usd=body.cap_usd,
                reserve_usd=body.reserve_usd,
                admission_key=admission_key,
                ttl_s=budget_admission_ttl_s,
                run_cap_usd=run_cap,
                tenant_window_caps=tenant_window_caps,
            )
        except TenantBudgetExceeded as exc:
            raise HTTPException(
                402,
                _budget_detail(
                    exc,
                    "tenant_budget_exceeded",
                    tenant_id=exc.tenant_id,
                    window=exc.window,
                    spend_usd=str(exc.spend_usd),
                    cap_usd=str(exc.cap_usd),
                ),
            )
        except BudgetExceeded as exc:
            view = store.budget_account_view(tenant, body.execution_run_id)
            raise HTTPException(
                402,
                _budget_detail(
                    exc,
                    "budget_exceeded",
                    spent_usd=(
                        str(view["spent_usd"]) if view else None
                    ),
                    reserved_usd=(
                        str(view["reserved_usd"]) if view else None
                    ),
                    cap_usd=str(view["cap_usd"]) if view else None,
                ),
            )
        except BudgetCapMismatch as exc:
            view = store.budget_account_view(tenant, body.execution_run_id)
            raise HTTPException(
                409,
                _budget_detail(
                    exc,
                    "cap_mismatch",
                    cap_usd=str(view["cap_usd"]) if view else None,
                ),
            )
        except KernelError as exc:
            raise HTTPException(422, str(exc))
        if result["replayed"]:
            # a replay binds the FIRST request's reservation — money
            # params that drifted on retry are a caller conflict
            # (invoke-path parity: 409 idempotency_payload_mismatch),
            # never a silent re-bind to different terms
            if result["cap_usd"] != body.cap_usd:
                raise HTTPException(
                    409,
                    _budget_detail(
                        BudgetCapMismatch(
                            f"{body.execution_run_id}: replayed key "
                            f"declares cap {body.cap_usd} != recorded "
                            f"cap {result['cap_usd']}"
                        ),
                        "cap_mismatch",
                        cap_usd=str(result["cap_usd"]),
                    ),
                )
            if result["reserve_usd"] != body.reserve_usd:
                raise HTTPException(
                    409,
                    _budget_detail(
                        KernelError(
                            "Idempotency-Key already used with a "
                            "different reserve_usd"
                        ),
                        "idempotency_payload_mismatch",
                        admission_id=result["admission_id"],
                        reserve_usd=str(result["reserve_usd"]),
                    ),
                )
        payload = {
            "admission_id": result["admission_id"],
            "execution_run_id": body.execution_run_id,
            "cap_usd": str(result["cap_usd"]),
            "spent_usd": str(result["spent_usd"]),
            "reserved_usd": str(result["reserved_usd"]),
            "reserve_usd": str(result["reserve_usd"]),
            "expires_at": result["expires_at"],
        }
        if result["replayed"]:
            return JSONResponse(
                payload,
                status_code=200,
                headers={"Idempotent-Replay": "true"},
            )
        return payload

    def _load_admission_scoped(admission_id: str, request: Request):
        """Resolve an admission to its tenant, hiding cross-tenant
        existence — same 404 rule as workruns/schedules."""
        tenant_of_record = store.admission_tenant(admission_id)
        if tenant_of_record is None:
            raise HTTPException(404, f"unknown admission {admission_id}")
        tenant = _auth_tenant(request)
        if tenant is not None and tenant_of_record != tenant:
            raise HTTPException(404, f"unknown admission {admission_id}")
        return tenant_of_record

    @app.post("/budget/admissions/{admission_id}/settle")
    @limiter.limit(rate_limit)
    def settle_budget(
        admission_id: str, body: BudgetSettleIn, request: Request
    ):
        """Charge the metered cost and close the reservation. Idempotent:
        a replay returns the recorded charge without double-writing."""
        _load_admission_scoped(admission_id, request)
        try:
            result = store.settle_admission(
                admission_id=admission_id,
                usd=body.usd,
                tokens=body.tokens,
                model=body.model,
            )
        except BudgetAdmissionStateError as exc:
            raise HTTPException(409, str(exc))
        except KernelError as exc:
            raise HTTPException(422, str(exc))
        return {
            "admission_id": result["admission_id"],
            "settled": True,
            "replayed": result["replayed"],
            "charged_usd": str(result["charged_usd"]),
            "tokens": result["tokens"],
            "spent_usd": str(result["spent_usd"]),
            "overshoot": result["overshoot"],
        }

    @app.post("/budget/admissions/{admission_id}/release")
    @limiter.limit(rate_limit)
    def release_budget(admission_id: str, request: Request):
        """Close a pending reservation with no charge — the admitted
        call failed before metering. Idempotent on released rows."""
        _load_admission_scoped(admission_id, request)
        try:
            result = store.release_admission(admission_id=admission_id)
        except BudgetAdmissionStateError as exc:
            raise HTTPException(409, str(exc))
        return {
            "admission_id": result["admission_id"],
            "released": result["released"],
        }

    @app.get("/budget/accounts/{execution_run_id}")
    @limiter.limit(rate_limit)
    def budget_account(execution_run_id: str, request: Request):
        """Audit view: the run's pinned cap, ledger spend, and open
        reservations. Tenant-scoped like every other read."""
        tenant = _auth_tenant(request)
        if tenant is None:
            raise HTTPException(
                422, "tenant_id required when no api keys are configured"
            )
        view = store.budget_account_view(tenant, execution_run_id)
        if view is None:
            raise HTTPException(
                404, f"unknown budget account {execution_run_id}"
            )
        return {
            "execution_run_id": view["execution_run_id"],
            "tenant_id": view["tenant_id"],
            "cap_usd": str(view["cap_usd"]),
            "spent_usd": str(view["spent_usd"]),
            "reserved_usd": str(view["reserved_usd"]),
            "created_at": view["created_at"],
        }

    @app.post("/schedules")
    @limiter.limit(rate_limit)
    def create_schedule(body: ScheduleIn, request: Request):
        """Register a recurring intake. `Idempotency-Key` names the
        schedule durably within the tenant: replaying the key returns
        the existing schedule (200 + Idempotent-Replay) rather than a
        duplicate — there is no TTL; the key IS the resource identity."""
        tenant = _auth_tenant(request) or body.tenant_id
        if not tenant:
            raise HTTPException(
                422, "tenant_id required when no api keys are configured"
            )
        try:
            spec = outcomes.get(body.outcome_type)
        except Exception:
            raise HTTPException(
                422,
                f"unknown outcome_type {body.outcome_type!r} — "
                f"registered: {sorted(s.outcome_type for s in outcomes)}",
            )
        try:
            fields = parse_cron(body.cron)
        except ValueError as exc:
            raise HTTPException(422, f"invalid cron: {exc}")
        try:
            ZoneInfo(body.timezone)
        except Exception:
            raise HTTPException(
                422, f"unknown timezone {body.timezone!r} (IANA name)"
            )
        ctx = _validate_context(spec, dict(body.context))
        missing_ctx = [k for k in spec.required_context if k not in ctx]
        if missing_ctx:
            raise HTTPException(
                422,
                "missing context fields: " + ", ".join(missing_ctx),
            )
        now = time.time()
        try:
            # resolves the first fire — also proves the cron isn't a
            # never-firing shape (e.g. Feb 31)
            nxt = next_fire(fields, now, body.timezone)
        except ValueError as exc:
            raise HTTPException(422, f"invalid cron: {exc}")

        idem_key = (
            request.headers.get("idempotency-key") or ""
        ).strip() or None
        if idem_key is not None:
            existing = store.schedule_by_idem(tenant, idem_key)
            if existing is not None:
                return JSONResponse(
                    _schedule_view(existing),
                    headers={"Idempotent-Replay": "true"},
                )
        sched = Schedule(
            schedule_id=f"sch-{uuid.uuid4().hex[:12]}",
            tenant_id=tenant,
            outcome_type=body.outcome_type,
            cron=body.cron.strip(),
            context=ctx,
            input_bindings=dict(body.input_bindings),
            enabled=body.enabled,
            timezone=body.timezone,
            next_run_at=nxt,
            idem_key=idem_key,
            created_at=now,
        )
        try:
            store.insert_schedule(sched)
        except sqlite3.IntegrityError:
            # lost the race to an identical (tenant, idem_key) — the
            # winner's row is the resource; replay it
            if idem_key is not None:
                existing = store.schedule_by_idem(tenant, idem_key)
                if existing is not None:
                    return JSONResponse(
                        _schedule_view(existing),
                        headers={"Idempotent-Replay": "true"},
                    )
            raise HTTPException(409, "schedule_id conflict")
        return _schedule_view(sched)

    @app.get("/schedules")
    def list_schedules(request: Request, tenant_id: str | None = None):
        tenant = _auth_tenant(request) or tenant_id
        if not tenant:
            raise HTTPException(
                422, "tenant_id required when no api keys are configured"
            )
        return [_schedule_view(s) for s in store.list_schedules(tenant)]

    @app.get("/schedules/{schedule_id}")
    def get_schedule(schedule_id: str, request: Request):
        return _schedule_view(
            _load_schedule_scoped(schedule_id, request)
        )

    @app.delete("/schedules/{schedule_id}", status_code=204)
    def delete_schedule(schedule_id: str, request: Request):
        """Hard delete (the spec's 'or disable' — pausing = delete +
        recreate; `enabled` remains for a future PATCH if needed)."""
        s = _load_schedule_scoped(schedule_id, request)
        store.delete_schedule(s.schedule_id)
        return Response(status_code=204)

    # -- request-agent endpoints (spec 002) ---------------------------------

    @app.post("/tasks")
    @limiter.limit(run_rate_limit)
    async def create_task(request: Request):
        """User request intake: free-text VN intent -> router -> governed
        run, or AWAITING_INPUT + a missing_input question when required
        inputs are absent. Multipart fields are read generically — the
        specs' declared inputs/context keys are the whole schema.

        `Idempotency-Key` (optional header): a repeat request carrying
        the same key under the same tenant returns the run minted by the
        first request (200 + `Idempotent-Replay: true`) instead of
        spawning a duplicate — keys expire after `idempotency_ttl_s`.
        Requests without a key are never deduped: identical intents
        minutes apart may be legitimate repeat work."""
        form = await request.form()
        tenant = _auth_tenant(request) or form.get("tenant_id")
        if not tenant:
            raise HTTPException(
                422, "tenant_id required when no api keys are configured"
            )
        intent = str(form.get("intent") or "").strip()
        if not intent:
            raise HTTPException(422, "intent is empty")
        intent_h = _intent_hash(intent)
        idem_key = (request.headers.get("idempotency-key") or "").strip()
        if len(idem_key) > 255:
            raise HTTPException(
                422, "Idempotency-Key too long (max 255 chars)"
            )
        if idem_key:
            wid = store.lookup_idempotency_key(
                tenant, idem_key, idempotency_ttl_s
            )
            if wid is not None:
                try:
                    run = store.load_run(wid)
                except Exception:
                    run = None  # stale key — run deleted under it
                if run is not None:
                    store.save_metric_event(
                        tenant,
                        "intake",
                        intent_hash=intent_h,
                        route_via="idempotent_replay",
                        outcome=run.task.outcome_type,
                        workrun_id=wid,
                    )
                    return JSONResponse(
                        _run_view(run),
                        headers={"Idempotent-Replay": "true"},
                    )
        _sweep_retention()

        routed = _route_governed(tenant, intent)
        if routed.outcome_type is None:
            # demand telemetry stays either way (spec 005 §2.1)
            _record_clarify(tenant, intent, routed.via)
            if foundation_executor is not None:
                # general lane: the unmapped intent is itself the task —
                # uploads arrive under the fixed `files` key
                uploads = await _collect_uploads_general(request)
                ctx = {
                    "thread_id": "",  # filled with task_id below
                    "intent": intent,
                    "router_via": routed.via,
                    "general": {"phase": "plan"},
                }
                task = TaskRequest(
                    intent=intent,
                    mode=TaskMode.GOVERNED_OUTCOME,
                    outcome_type=GENERAL_OUTCOME_TYPE,
                    tenant_id=tenant,
                    context=ctx,
                )
                task = replace(
                    task,
                    context={**task.context, "thread_id": task.task_id},
                )
                run = WorkRun(task=task)
                if idem_key:
                    claimed_wid = store.claim_idempotency_key(
                        tenant, idem_key, run, idempotency_ttl_s
                    )
                    if claimed_wid != run.workrun_id:
                        store.save_metric_event(
                            tenant,
                            "intake",
                            intent_hash=intent_h,
                            route_via="idempotent_replay",
                            outcome=GENERAL_OUTCOME_TYPE,
                            workrun_id=claimed_wid,
                        )
                        return JSONResponse(
                            _run_view(store.load_run(claimed_wid)),
                            headers={"Idempotent-Replay": "true"},
                        )
                _record_routed(
                    tenant, intent_h, routed.via,
                    GENERAL_OUTCOME_TYPE, run.workrun_id,
                )
                _write_general_inputs(task.task_id, uploads)
                # async intake: persist the RUNNING stub pre-dispatch
                # (a kill in the gap reconciles INTERRUPTED — same
                # honesty as the engine's persist-early), then hand
                # the attempt drive to a background thread so the
                # response never waits on port.turn
                run.start_attempt()
                store.save_run(run)
                threading.Thread(
                    target=_drive_general,
                    args=(task, run.workrun_id),
                    daemon=True,
                    name=f"ewcp-general-{run.workrun_id}",
                ).start()
                return _run_view(run)
            return {
                "status": "clarify",
                "clarify_question": routed.clarify_question
                or "Anh mô tả lại việc cần làm?",
                "router_via": routed.via,
                # assist lane chưa build (breadth-council 03: sau
                # ≥3–4 governed packs) — field giữ chỗ hợp đồng wire
                "assist_available": False,
            }

        uploads = await _collect_uploads(request)
        spec = outcomes.get(routed.outcome_type)
        missing = [
            i
            for i in spec.requires_inputs
            if i.required and i.name not in uploads
        ]
        ctx = {
            "thread_id": "",  # filled with task_id below
            "intent": intent,
            "router_via": routed.via,
            **routed.context,
        }
        # declared context keys arrive as form fields (explicit form
        # values override whatever the router extracted from the intent)
        for k in sorted(_context_keys()):
            v = form.get(k)
            if v:
                ctx[k] = str(v)
        ctx = _validate_context(spec, ctx)
        task = TaskRequest(
            intent=intent,
            mode=TaskMode.GOVERNED_OUTCOME,
            outcome_type=routed.outcome_type,
            tenant_id=tenant,
            context=ctx,
        )
        task = replace(task, context={**task.context, "thread_id": task.task_id})

        # pre-allocate the run so an idempotency claim can name it
        # before dispatch: claim+stub persist is one transaction, so a
        # concurrent same-key request always finds a loadable run row
        # behind the key (insert-first-wins on the UNIQUE constraint).
        run = WorkRun(task=task)
        if idem_key:
            claimed_wid = store.claim_idempotency_key(
                tenant, idem_key, run, idempotency_ttl_s
            )
            if claimed_wid != run.workrun_id:
                store.save_metric_event(
                    tenant,
                    "intake",
                    intent_hash=intent_h,
                    route_via="idempotent_replay",
                    outcome=routed.outcome_type,
                    workrun_id=claimed_wid,
                )
                return JSONResponse(
                    _run_view(store.load_run(claimed_wid)),
                    headers={"Idempotent-Replay": "true"},
                )
        _record_routed(
            tenant, intent_h, routed.via, routed.outcome_type,
            run.workrun_id,
        )

        # persist whatever was already supplied, whether or not the run
        # can start yet: a partial upload must still be on disk when the
        # remaining inputs arrive or the run can never resume
        # (supply_inputs checks the slot dirs, not memory)
        _write_uploads(task.task_id, uploads)
        if missing:
            # intake pauses — the run exists so the thread survives
            # restarts, but no attempt has started
            run.mark_awaiting_input()
            store.save_run(run)
            store.save_decision(
                HumanDecision(
                    workrun_id=run.workrun_id,
                    prompt="Thiếu đầu vào: "
                    + ", ".join(i.label_vn for i in missing),
                    options=("provided",),
                    kind="missing_input",
                )
            )
            return _run_view(run)

        pipeline = _pipeline_for(task)
        try:
            run, pipeline = await run_in_threadpool(
                _sync_execute, task, run.workrun_id
            )
        except Exception as exc:
            raise HTTPException(
                422, f"pipeline failed: {type(exc).__name__}"
            )
        finally:
            _write_summary(task.task_id, routed.outcome_type, pipeline)
        app.state.pipelines[run.workrun_id] = pipeline
        _post_run_decisions(run, pipeline)
        return _run_view(run)

    @app.post("/tasks/{workrun_id}/inputs")
    @limiter.limit(run_rate_limit)
    async def supply_inputs(workrun_id: str, request: Request):
        """Ask-back continuation: upload the missing inputs, then resume
        the same run (attempt #2 — thread keeps one run id)."""
        run = _load_scoped(workrun_id, request)
        if run.status is not TaskStatus.AWAITING_INPUT:
            raise HTTPException(
                409, f"run is {run.status.value} — not awaiting input"
            )
        pending = next(
            (
                d
                for d in store.list_pending_decisions(workrun_id)
                if d.kind == "missing_input"
            ),
            None,
        )
        if pending is None:
            raise HTTPException(409, "no input request pending")

        if run.task.outcome_type == GENERAL_OUTCOME_TYPE:
            # the lane declares no input slots — files arrive under
            # `files`; a contract revision rides as `revision_note`
            form = await request.form()
            uploads = await _collect_uploads_general(request)
            revision_note = str(
                form.get("revision_note") or ""
            ).strip()[:4000]
            if not uploads and not revision_note:
                raise HTTPException(422, "no inputs supplied")
            _write_general_inputs(run.task.task_id, uploads)
            gen = dict(run.task.context.get("general") or {})
            gen["resume_kind"] = "inputs_provided"
            if revision_note:
                gen["revision_note"] = revision_note
            run.task = replace(
                run.task,
                context={**run.task.context, "general": gen},
            )
            store.save_run(run)
            store.save_decision(
                pending.decide(by=run.task.tenant_id, answer="provided")
            )
            try:
                run = await run_in_threadpool(_sync_resume_general, run)
            except Exception as exc:
                raise HTTPException(
                    422, f"resume failed: {type(exc).__name__}"
                )
            if run.status is TaskStatus.CANDIDATE_COMPLETE:
                _post_run_decisions(run, None)
            return _run_view(run)

        uploads = await _collect_uploads(request)
        if not uploads:
            raise HTTPException(422, "no inputs supplied")
        _write_uploads(run.task.task_id, uploads)

        # a partial delivery keeps the run paused — the question stays
        # pending until every required input is on disk
        spec = outcomes.get(run.task.outcome_type)
        run_input = work_dir / run.task.task_id / "input"
        if any(
            i.required and not _slot_present(run_input, i)
            for i in spec.requires_inputs
        ):
            return _run_view(run)

        store.save_decision(
            pending.decide(by=run.task.tenant_id, answer="provided")
        )
        pipeline = _pipeline_for(run.task)
        try:
            run, pipeline = await run_in_threadpool(_sync_resume, run)
        except Exception as exc:
            raise HTTPException(
                422, f"pipeline failed: {type(exc).__name__}"
            )
        finally:
            _write_summary(
                run.task.task_id, run.task.outcome_type, pipeline
            )
        app.state.pipelines[run.workrun_id] = pipeline
        _post_run_decisions(run, pipeline)
        return _run_view(run)

    @app.get("/tasks/{thread_id}")
    def get_thread(thread_id: str, request: Request):
        """Thread view: every run of one user request + open questions —
        the UI's single poll target."""
        tenant = _auth_tenant(request) or request.query_params.get(
            "tenant_id", ""
        )
        runs = store.list_runs_by_thread(tenant, thread_id)
        if not runs:
            raise HTTPException(404, f"unknown thread {thread_id}")
        for run in runs:
            _guard_personal_erp_run_read(
                run, request, allow_write_status_view=True
            )
        return {
            "thread_id": thread_id,
            "runs": [
                _run_view(r, redact_personal_erp_write_result=True)
                for r in runs
            ],
        }

    @app.post("/intake/email")
    @limiter.limit(run_rate_limit)
    async def intake_email(request: Request):
        """Email -> governed intake (P2a spike). One RFC822 message per
        call, POSTed by the tenant's mail relay (Postfix pipe, Stalwart
        webhook, Mailgun `body-mime`, SES) as `message/rfc822`, or as a
        `mime`/`body-mime` form field when the relay can't set the
        content type.

        Auth: the X-Ewcp-Email-Token / Bearer credential maps to a
        tenant (EWCP_EMAIL_TOKENS — same dual format as TENANT_KEYS);
        EWCP_EMAIL_SENDERS is the per-tenant sender allowlist (exact
        address or `*@domain`). Both fail closed.

        Attachments land on the routed spec's declared input slots via
        kernel.email_ingest.map_attachments — deterministic name or
        unique-extension matches only; ambiguous/foreign files come
        back in `unmapped_attachments`, never silently dropped or
        guessed into a slot. Missing required inputs pause the run
        AWAITING_INPUT + missing_input — the email path never bypasses
        governance. Message-ID dedupes relay redelivery through the
        same idempotency store as /tasks (digest only — no PII)."""
        if not email_tokens:
            raise HTTPException(404, "email intake is not configured")
        token = (
            request.headers.get("x-ewcp-email-token") or ""
        ).strip()
        if not token:
            auth = request.headers.get("authorization", "")
            if auth.lower().startswith("bearer "):
                token = auth[7:].strip()
        tenant = next(
            (
                t
                for k, t in email_tokens.items()
                if hmac.compare_digest(k, token)
            ),
            None,
        )
        if tenant is None:
            raise HTTPException(401, "invalid email intake token")
        _sweep_retention()

        ctype = (
            (request.headers.get("content-type") or "")
            .split(";")[0]
            .strip()
            .lower()
        )
        if ctype == "message/rfc822":
            raw = await request.body()
        elif ctype in (
            "multipart/form-data",
            "application/x-www-form-urlencoded",
        ):
            form = await request.form()
            v = form.get("mime") or form.get("body-mime")
            if v is None:
                raise HTTPException(
                    400,
                    "no mime payload (message/rfc822 body or "
                    "'mime'/'body-mime' form field)",
                )
            raw = (
                await v.read()
                if hasattr(v, "read")
                else str(v).encode()
            )
        else:
            raise HTTPException(
                415,
                "expected message/rfc822 body or mime/body-mime form "
                "field",
            )
        if len(raw) > email_max_bytes:
            raise HTTPException(
                413, f"email exceeds {email_max_bytes} bytes"
            )

        parsed = parse_mime(raw)
        if not parsed.sender:
            raise HTTPException(400, "unparseable email (missing From)")
        if not sender_allowed(
            parsed.sender, email_senders.get(tenant, ())
        ):
            raise HTTPException(403, "sender not allowed for tenant")
        if len(parsed.attachments) > email_max_attachments:
            raise HTTPException(
                413,
                f"{len(parsed.attachments)} attachments > "
                f"cap {email_max_attachments}",
            )
        if sum(len(d) for _, d in parsed.attachments) > (
            max_unpacked_bytes
        ):
            raise HTTPException(413, "attachments exceed total cap")

        idem_key = (
            message_id_key(parsed.message_id)
            if parsed.message_id
            else ""
        )
        intent = (parsed.subject + "\n" + parsed.text).strip()[
            :email_max_text
        ]
        intent_h = _intent_hash(intent) if intent else ""
        if idem_key:
            wid = store.lookup_idempotency_key(
                tenant, idem_key, idempotency_ttl_s
            )
            if wid is not None:
                try:
                    run = store.load_run(wid)
                except Exception:
                    run = None  # stale key — run deleted under it
                if run is not None:
                    store.save_metric_event(
                        tenant,
                        "intake",
                        intent_hash=intent_h,
                        route_via="idempotent_replay",
                        outcome=run.task.outcome_type,
                        workrun_id=wid,
                    )
                    return JSONResponse(
                        _run_view(run),
                        headers={"Idempotent-Replay": "true"},
                    )
        if not intent:
            raise HTTPException(
                422, "email carries no intent (empty subject and body)"
            )

        routed = _route_governed(tenant, intent)
        if routed.outcome_type is None:
            _record_clarify(tenant, intent, "email")
            return {
                "status": "clarify",
                "clarify_question": routed.clarify_question
                or "Anh mô tả lại việc cần làm?",
                "router_via": routed.via,
                "assist_available": False,  # assist lane chưa build
            }

        spec = outcomes.get(routed.outcome_type)
        reqs = {r.name: r for r in spec.requires_inputs}
        uploads, unmapped = map_attachments(
            spec, parsed.attachments
        )
        # materialize mapped attachments under slot rules — the same
        # caps the multipart lane enforces, per input kind
        for name, members in list(uploads.items()):
            req = reqs[name]
            if len(members) > 1 and not (req.is_multi):
                raise HTTPException(
                    422,
                    f"{name} chỉ nhận một file "
                    f"({len(members)} file được gửi)",
                )
            out: list[tuple[str, bytes]] = []
            for fname, data in members:
                if req.is_zip:
                    out.extend(
                        _read_zip_payloads(
                            data,
                            fname,
                            req.entry_suffixes or _DOC_SUFFIXES,
                        )
                    )
                else:
                    if len(data) > max_books_bytes:
                        raise HTTPException(
                            413,
                            f"{fname} exceeds {max_books_bytes} bytes",
                        )
                    out.append((fname, data))
            uploads[name] = out

        ctx = {
            "thread_id": "",  # filled with task_id below
            "intent": intent,
            "router_via": routed.via,
            "intake_via": "email",
            "email_sender_hash": sender_hash(parsed.sender),
            **routed.context,
        }
        ctx = _validate_context(spec, ctx)
        task = TaskRequest(
            intent=intent,
            mode=TaskMode.GOVERNED_OUTCOME,
            outcome_type=routed.outcome_type,
            tenant_id=tenant,
            context=ctx,
        )
        task = replace(
            task, context={**task.context, "thread_id": task.task_id}
        )
        # pre-allocate the run so the Message-ID claim names it before
        # dispatch — replay-safe against relay redelivery
        run = WorkRun(task=task)
        if idem_key:
            claimed_wid = store.claim_idempotency_key(
                tenant, idem_key, run, idempotency_ttl_s
            )
            if claimed_wid != run.workrun_id:
                store.save_metric_event(
                    tenant,
                    "intake",
                    intent_hash=intent_h,
                    route_via="idempotent_replay",
                    outcome=routed.outcome_type,
                    workrun_id=claimed_wid,
                )
                return JSONResponse(
                    _run_view(store.load_run(claimed_wid)),
                    headers={"Idempotent-Replay": "true"},
                )
        # email is human-originated demand: a routed intake resolves an
        # open clarify as 'converted' (unlike a machine cron fire)
        _record_routed(
            tenant,
            intent_h,
            "email",
            routed.outcome_type,
            run.workrun_id,
        )
        _write_uploads(task.task_id, uploads)
        missing = [
            i
            for i in spec.requires_inputs
            if i.required and i.name not in uploads
        ]
        if missing:
            run.mark_awaiting_input()
            store.save_run(run)
            store.save_decision(
                HumanDecision(
                    workrun_id=run.workrun_id,
                    prompt="Thiếu đầu vào: "
                    + ", ".join(i.label_vn for i in missing),
                    options=("provided",),
                    kind="missing_input",
                )
            )
            view = _run_view(run)
            if unmapped:
                view["unmapped_attachments"] = unmapped
            return view

        pipeline = _pipeline_for(task)
        try:
            run, pipeline = await run_in_threadpool(
                _sync_execute, task, run.workrun_id
            )
        except Exception as exc:
            raise HTTPException(
                422, f"pipeline failed: {type(exc).__name__}"
            )
        finally:
            _write_summary(task.task_id, routed.outcome_type, pipeline)
        app.state.pipelines[run.workrun_id] = pipeline
        _post_run_decisions(run, pipeline)
        view = _run_view(run)
        if unmapped:
            view["unmapped_attachments"] = unmapped
        return view

    @app.get("/workruns/{workrun_id}/outcome")
    def outcome_detail(workrun_id: str, request: Request):
        """Structured outcome result for the studio pane: dossier
        verdict+checks+documents or recon rows — served only through the
        run's DECLARED deliverables (never a directory scan), inside the
        work boundary."""
        run = _load_scoped(workrun_id, request)
        _guard_personal_erp_run_read(run, request)
        # general lane resolves via _spec_view (synthesized, not in
        # the registry) — its spec has no result_basename → clean 404
        want = _spec_view(run).result_basename or None
        # the result under review is the CURRENT attempt's — a stale
        # earlier-attempt result must never be served post-correction
        current = (
            run.current_attempt.deliverables if run.current_attempt else []
        )
        d = next(
            (
                x
                for x in current
                if x.uri and Path(x.uri).name == want
            ),
            None,
        ) if want else None
        if d is None:
            raise HTTPException(404, "no outcome result for run")
        p = Path(d.uri).resolve()
        try:
            # bound to THIS task's dir — a shared work_dir ancestor must
            # not let a declared URI serve another run's result
            p.relative_to((work_dir / run.task.task_id).resolve())
        except ValueError:
            raise HTTPException(403, "outcome outside work boundary")
        if not p.is_file():
            raise HTTPException(404, "outcome file missing")
        try:
            result = json.loads(p.read_text())
        except (OSError, json.JSONDecodeError):
            raise HTTPException(500, "outcome unreadable")
        return {"outcome_type": run.task.outcome_type, "result": result}

    def _evidence_view(run: WorkRun) -> dict:
        """Evidence export — what a verifier needs to check the result
        independently: sealed manifest + declared digests of every
        deliverable (spec 002 AC4)."""
        m = store.load_manifest(run.workrun_id)  # raises -> caller 404s
        return {
            "workrun_id": run.workrun_id,
            "intent": run.task.intent,
            "outcome_type": run.task.outcome_type,
            "manifest": _manifest_view(m),
            "deliverables": [
                {
                    "deliverable_id": d.deliverable_id,
                    "kind": d.kind,
                    "sha256": d.sha256,
                    "name": Path(d.uri).name if d.uri else "",
                }
                for d in (
                    run.current_attempt.deliverables
                    if run.current_attempt
                    else ()
                )
            ],
        }

    @app.get("/workruns/{workrun_id}/evidence")
    def evidence(workrun_id: str, request: Request):
        run = _load_scoped(workrun_id, request)
        _guard_personal_erp_run_read(run, request)
        try:
            return _evidence_view(run)
        except Exception:
            raise HTTPException(
                404, f"no manifest for workrun {workrun_id}"
            )

    @app.get("/workruns/{workrun_id}/evidence.zip")
    def evidence_zip(workrun_id: str, request: Request):
        """Evidence bundle as a downloadable zip: `evidence.json`
        (identical to GET /evidence) plus every declared deliverable
        under `deliverables/` — the one-shot export an auditor feeds to
        POST /verify. Tenant-scoped like the other workrun reads; a
        declared uri resolving outside this task's work dir -> 403
        (same containment rule as the outcome/deliverable endpoints)."""
        run = _load_scoped(workrun_id, request)
        _guard_personal_erp_run_read(run, request)
        try:
            ev = _evidence_view(run)
        except Exception:
            raise HTTPException(
                404, f"no manifest for workrun {workrun_id}"
            )
        task_dir = (work_dir / run.task.task_id).resolve()
        buf = io.BytesIO()
        used: set[str] = set()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr(
                "evidence.json",
                json.dumps(ev, ensure_ascii=False, indent=2),
            )
            for d in (
                run.current_attempt.deliverables
                if run.current_attempt
                else ()
            ):
                if not d.uri:
                    continue
                p = Path(d.uri).resolve()
                try:
                    p.relative_to(task_dir)
                except ValueError:
                    raise HTTPException(
                        403, "deliverable outside work boundary"
                    )
                if not p.is_file():
                    # declared but missing on disk — the bundle must not
                    # pretend it exists; verify-by-them reports it absent
                    continue
                name = p.name
                if name in used:
                    name = f"{d.deliverable_id}-{p.name}"
                used.add(name)
                z.write(p, f"deliverables/{name}")
        return Response(
            content=buf.getvalue(),
            media_type="application/zip",
            headers={
                "Content-Disposition": (
                    f'attachment; filename="evidence-{workrun_id}.zip"'
                )
            },
        )

    @app.get("/verify/{manifest_hash}")
    @limiter.limit(rate_limit)
    def verify_permalink(
        manifest_hash: str, request: Request, full: bool = False
    ):
        """Verify permalink — proves a sealed manifest EXISTS for this
        hash without any upload. Public response is REDACTED by founder
        decision (Q6): hash, workrun id, seal + key_id, `seal_ok` (the
        HMAC recomputed server-side; null when no seal key is
        configured) and the per-check verdict (name + result) — never
        check `detail` (approver principals, verdict data), never
        `deliverables` (artifact names). The hash stays the capability
        for existence+verdict; it no longer exposes principals or
        business fields.

        `?full=1` returns the stored manifest in full — tenant-scoped
        to the manifest's owner: the caller's key must resolve to the
        tenant of the workrun the manifest seals (manifests carry no
        `tenant_id`; ownership is resolved through `workruns`). A
        manifest whose run was purged (audit carve-out) has no
        verifiable owner left — `full` denies rather than trusting a
        tenant it cannot prove. Dev mode (no keys configured) leaves
        `full` open — dev has no isolation anyway.

        Scope: this attests a seal exists for the manifest — it does
        NOT verify the deliverables' bytes. Byte-integrity still
        requires the POST /verify upload path (evidence.json + files)."""
        if full:
            tenant = _auth_tenant(request)  # 401 keyed; dev → None
        try:
            m = store.load_manifest_by_hash(manifest_hash)
        except Exception:
            raise HTTPException(
                404, f"unknown manifest hash {manifest_hash}"
            )
        if full and tenant_keys:
            owner = store.tenant_of_workrun(m.workrun_id)
            if owner is None or tenant != owner:
                raise HTTPException(
                    403, "manifest belongs to another tenant"
                )
        if full:
            try:
                manifest_run = store.load_run(m.workrun_id)
            except Exception as exc:
                raise HTTPException(
                    403, "manifest owner unavailable"
                ) from exc
            _guard_personal_erp_run_read(manifest_run, request)
        return {
            "manifest": (
                _manifest_view(m) if full else _redacted_manifest_view(m)
            ),
            "seal_ok": _seal_ok(m.manifest_hash, m.seal),
            "workrun_id": m.workrun_id,
        }

    @app.post("/verify")
    @limiter.limit(rate_limit)
    async def verify(
        request: Request,
        evidence_json: UploadFile = File(...),
        files: list[UploadFile] = File(...),
    ):
        """Public verify-by-them: upload an evidence export + the
        artifacts it declares. PASS = every declared digest matches a
        supplied file AND the sealed manifest_hash recomputes AND the
        manifest's HMAC seal verifies (when a seal key is configured —
        without it, anyone can fabricate a consistent manifest). No auth
        — verification must work without trusting this service."""
        cl = request.headers.get("content-length")
        try:
            if cl is not None and int(cl) > max_unpacked_bytes + (
                _MULTIPART_OVERHEAD
            ):
                raise HTTPException(413, "request body exceeds upload caps")
        except ValueError:
            pass
        if len(files) > max_zip_entries:
            raise HTTPException(
                413, f"{len(files)} files > cap {max_zip_entries}"
            )
        try:
            ev_bytes = await evidence_json.read(max_unpacked_bytes + 1)
            ev = json.loads(ev_bytes)
        # ValueError covers JSONDecodeError + UnicodeDecodeError + the
        # int-digit-limit raw ValueError on oversized integer tokens;
        # RecursionError covers adversarially deep nesting
        except (ValueError, RecursionError) as exc:
            raise HTTPException(400, f"evidence_json: not json ({exc})")
        # per-file caps alone can't bound a many-file request — track
        # aggregate so chunked-without-Content-Length uploads stop at
        # the same combined limit
        total_read = len(ev_bytes)
        supplied: dict[str, tuple[str, str]] = {}
        for f in files:
            data = await f.read(max_unpacked_bytes + 1)
            total_read += len(data)
            if total_read > max_unpacked_bytes:
                raise HTTPException(
                    413, "combined upload exceeds upload caps"
                )
            supplied[f.filename or ""] = (
                hashlib.sha256(data).hexdigest(),
                f.filename or "",
            )
        # declared digests come from the *manifest* (sealed + hashed),
        # not the evidence bundle's loose array — a substituted
        # deliverable declaration cannot survive the seal. Names only
        # steer diagnostics (missing vs tampered), never the verdict —
        # the loose array may supply them for manifests sealed before
        # name was recorded.
        # uploads are attacker-controlled — deliverable entries may be
        # dicts OR positional tuples [id, sha256, kind, uri] (the recon
        # write shape). Normalize before .get() so a malformed upload
        # yields a FAIL verdict / validation error, never a 500.
        def _deliv_ref(d):
            if isinstance(d, dict):
                return d
            if isinstance(d, (list, tuple)) and len(d) >= 2:
                return {
                    "deliverable_id": d[0],
                    "sha256": d[1],
                    "kind": d[2] if len(d) > 2 else None,
                    "name": None,
                }
            return {"deliverable_id": None, "sha256": None, "kind": None, "name": None}

        def _check_ref(c):
            return c if isinstance(c, dict) else {}

        def _as_list(v):
            return v if isinstance(v, list) else []

        def _hashable_id(v):
            # an attacker can upload dict/list deliverable_ids — truthy
            # but unhashable, so they crash the dict comprehensions below
            return v if isinstance(v, (str, int, float, bool)) else None

        def _echo_scalar(v):
            # fields echoed into the JSON response must be flat scalars —
            # a nested attacker value can RecursionError during
            # jsonable_encoder/json.dumps outside our try/except
            if v is None or isinstance(v, (str, int, float, bool)):
                return v
            return str(type(v).__name__)

        if not isinstance(ev, dict):
            raise HTTPException(400, "evidence_json must be a JSON object")
        man_pre = ev.get("manifest", {})
        if not isinstance(man_pre, dict):
            man_pre = {}
        loose_names = {
            dd["deliverable_id"]: dd.get("name")
            for d in _as_list(ev.get("deliverables"))
            if _hashable_id((dd := _deliv_ref(d)).get("deliverable_id")) is not None
        }
        declared = {
            dd["deliverable_id"]: (
                dd.get("sha256", ""),
                dd.get("name")
                or loose_names.get(dd["deliverable_id"])
                or dd["deliverable_id"],
            )
            for d in _as_list(man_pre.get("deliverables")) or _as_list(ev.get("deliverables"))
            if (dd := _deliv_ref(d)).get("deliverable_id")
            and _hashable_id(dd["deliverable_id"]) is not None
        }
        artifacts = []
        for did, (want_sha, want_name) in declared.items():
            got = next(
                (
                    (name, sha)
                    for name, (sha, _) in supplied.items()
                    if name == want_name or sha == want_sha
                ),
                None,
            )
            artifacts.append(
                {
                    "deliverable_id": did,
                    "name": _echo_scalar(want_name),
                    "expected_sha256": _echo_scalar(want_sha),
                    "got_sha256": got[1] if got else None,
                    "ok": bool(got and got[1] == want_sha),
                    # distinct from a digest mismatch: nothing to compare
                    # when the file simply was not uploaded
                    "missing": got is None,
                }
            )
        # manifest_hash recomputed over the sealed view's canonical form
        man = ev.get("manifest", {})
        if not isinstance(man, dict):
            man = {}
        checks = man.get("checks")
        try:
            canonical = json.dumps(
                {
                    "workrun_id": man.get("workrun_id") or ev.get("workrun_id"),
                    "checks": [
                        [
                            (cc := _check_ref(c)).get("name"),
                            cc.get("result"),
                            cc.get("detail"),
                            cc.get("validator_ref"),
                            cc.get("evidence_hash"),
                        ]
                        for c in _as_list(checks)
                    ],
                    "deliverables": [
                        [
                            (dd := _deliv_ref(d)).get("deliverable_id"),
                            dd.get("kind"),
                            dd.get("sha256"),
                        ]
                        for d in _as_list(man.get("deliverables"))
                    ],
                },
                sort_keys=True,
                separators=(",", ":"),
            ).encode()
        except RecursionError:
            raise HTTPException(400, "evidence_json: manifest too deeply nested")
        manifest_ok = (
            hashlib.sha256(canonical).hexdigest()
            == man.get("manifest_hash")
        )
        # authenticity: the seal is an HMAC over the hash — only a
        # configured seal key can mint one (the rotation ring keeps
        # retired keys usable until removed). When a key is configured a
        # manifest without a valid seal fails closed; without a key
        # (dev) authenticity is unprovable and reported as such
        # coerce to str — manifest_hash/seal come from the upload and may
        # be non-str (42, {}, []) which AttributeError/TypeError inside
        # compute_seal / hmac.compare_digest
        try:
            seal_ok = _seal_ok(
                str(man.get("manifest_hash")) if man.get("manifest_hash") is not None else None,
                str(man.get("seal")) if man.get("seal") is not None else None,
            )
        except (ValueError, TypeError, RecursionError):
            seal_ok = False
        ok = (
            manifest_ok
            and seal_ok is not False
            and bool(artifacts)
            and all(a["ok"] for a in artifacts)
        )
        return {
            "verdict": "PASS" if ok else "FAIL",
            "manifest_ok": manifest_ok,
            "seal_ok": seal_ok,
            "manifest_hash": _echo_scalar(man.get("manifest_hash")),
            "recomputed_hash": hashlib.sha256(canonical).hexdigest(),
            "artifacts": artifacts,
        }

    # -- demo fixtures ------------------------------------------------------
    # Public sample data so a first-time user can drive the whole flow
    # (ask-back -> decision -> seal -> verify) without their own files.
    # An allowlist maps names to repo-bundled fixture dirs/files — no
    # path traversal, nothing tenant-scoped, nothing secret (the data
    # ships in the public repo anyway).
    _fixture_env = os.environ.get("EWCP_FIXTURES_DIR")
    if _fixture_env:
        _fixtures_root = Path(_fixture_env)
    else:
        # installed/package deployments have no repo-relative fixtures —
        # fall back to the working dir (Docker WORKDIR /app has them)
        _fixtures_root = next(
            (
                p
                for p in (
                    Path(__file__).resolve().parents[3] / "fixtures",
                    Path.cwd() / "fixtures",
                )
                if p.is_dir()
            ),
            Path(__file__).resolve().parents[3] / "fixtures",
        )

    def _zip_dir(src: Path, skip_prefixes: tuple[str, ...] = ()) -> bytes:
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for p in sorted(src.rglob("*")):
                if not p.is_file():
                    continue
                if p.name.startswith(("_", "README")) or any(
                    p.name.startswith(s) for s in skip_prefixes
                ):
                    continue
                z.write(p, str(p.relative_to(src)))
        return buf.getvalue()

    def _fixture_entry(name: str) -> tuple[bytes, str, str] | None:
        """(content, media_type, filename) for allowlisted names."""
        recon = _fixtures_root / "recon"
        three_way = _fixtures_root / "three_way"
        table: dict[
            str, tuple[str, Path, tuple[str, ...]]
        ] = {
            "invoices": ("zip", recon / "invoices", ()),
            "invoices_corrupt": (
                "zip", recon / "demo_corrupt" / "invoices", ()
            ),
            "books": ("file", recon / "books" / "misa_export.csv", ()),
            "books_corrupt": (
                "file", recon / "demo_corrupt" / "misa_export.csv", ()
            ),
            "dossier": (
                "zip", recon / "real_anonymized", ("Hồ_Sơ_TT",)
            ),
            "dossier_sea": ("zip", _fixtures_root / "dossier_sea", ()),
            # three_way_match — exception-rich batch (every match status
            # lands: matched, variances, NO_PO, DUPLICATE, DORMANT_PO),
            # an all-MATCHED clean set, and a corrupt PO for the
            # quarantine path. File slots get the raw csv; the zip slot
            # gets the invoice bundle.
            "three_way_po": (
                "file", three_way / "po" / "po_batch.csv", ()
            ),
            "three_way_receipts": (
                "file", three_way / "receipts" / "receipts_main.csv", ()
            ),
            "three_way_invoices": ("zip", three_way / "invoices", ()),
            "three_way_po_clean": (
                "file", three_way / "clean" / "po" / "po_clean.csv", ()
            ),
            "three_way_receipts_clean": (
                "file",
                three_way / "clean" / "receipts" / "rcpt_clean.csv",
                (),
            ),
            "three_way_invoices_clean": (
                "zip", three_way / "clean" / "invoices", ()
            ),
            "three_way_po_corrupt": (
                "file", three_way / "corrupt_po" / "po_bad.csv", ()
            ),
        }
        entry = table.get(name)
        if entry is None:
            return None
        kind, src, skips = entry
        if not src.exists():
            return None
        if kind == "zip":
            return (
                _zip_dir(src, skips),
                "application/zip",
                f"{name}.zip",
            )
        return (
            src.read_bytes(),
            "text/csv",
            src.name,
        )

    @app.get("/demo/fixtures/{name}")
    def demo_fixture(name: str):
        got = _fixture_entry(name)
        if got is None:
            raise HTTPException(404, f"unknown fixture {name!r}")
        content, media_type, fname = got
        return Response(
            content=content,
            media_type=media_type,
            headers={
                "Content-Disposition": (
                    f'attachment; filename="{fname}"'
                )
            },
        )

    return app


def main() -> None:  # pragma: no cover
    import uvicorn

    uvicorn.run(create_app(), host="0.0.0.0", port=8080)


__all__ = ["create_app", "main"]
