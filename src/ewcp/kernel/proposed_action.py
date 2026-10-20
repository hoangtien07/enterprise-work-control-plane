"""ProposedAction — the A5b governed-write contract (plan §2–§3).

A governed write is proposed, approved, executed, and proven. The kernel
binds the approval to the exact payload hash: `payload_hash` is computed
by the kernel at proposal time over the canonical payload, recorded on
the write-approval HumanDecision row, and recomputed at execution — a
post-approval mutation rejects with `proposal_hash_mismatch` before any
ERP call ("approval for H invalid for H′", plan §2.3).

Canonical hash (plan §2.2): sha256 over canonical JSON — sorted keys,
compact separators, `ensure_ascii=False` — of every §2.1 field except
`payload_hash` and `decision`. Decimal fields travel as strings so the
hash is stable across JSON parsers (plan §12 Q8 answer).

The action lives in `task.context["proposed_action"]` — a
kernel-reserved subtree (`_INVOKE_CTX_STRIP` member, caller-stripped) —
and the approval binding lives on the decision record's `payload_hash`
column. No new TaskStatus: the run parks AWAITING_APPROVAL behind the
decision; a `POST /workruns/{id}/execute` re-verifies and dispatches.

Wire errors follow the spec-006 convention ({detail,error,message}):
binding violations are 403 (`tenant_mismatch`, `requester_mismatch`,
`capability_mismatch`), shape violations 422 (`schema_invalid`),
lifecycle conflicts 409 (`proposal_expired`, `proposal_not_approved`,
`proposal_hash_mismatch`, `approval_invalid`, `proposal_dead`), and the
contract version follows the A5a rule (`unsupported_version`, 409).
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from dataclasses import replace
from decimal import Decimal, InvalidOperation
from typing import Any, Mapping

from .errors import KernelError
from .models import (
    DecisionStatus,
    HumanDecision,
    TaskStatus,
    WorkRun,
)

PROPOSED_ACTION_VERSION = "2"
SUPPORTED_PROPOSED_ACTION_VERSIONS = frozenset({"1", "2"})
# plan §12 Q2 demo default — the founder may override per deployment;
# `expires_at` in the payload always wins when supplied
PROPOSED_ACTION_TTL_S = 24 * 3600

# The single action/method admitted in A5b (plan §2.1, §10 "no second
# write method") — extend only with a reviewed contract change.
WRITE_ACTION_TYPES = frozenset({"erp.draft_po"})
WRITE_METHODS = frozenset({"create_draft_po"})

MAX_IDEMPOTENCY_KEY_CHARS = 140
MAX_ITEMS = 100  # plan §4.2 bound

# §2.1 fields that enter the hash — everything except `payload_hash`
# and `decision`. Kernel bookkeeping keys (status, proposed_at, write,
# last_error) live alongside but are not hashed.
PAYLOAD_FIELDS = (
    "version",
    "action_type",
    "capability_id",
    "method",
    "tenant_id",
    "company",
    "supplier",
    "items",
    "currency",
    "transaction_date",
    "source_refs",
    "requester",
    "permission_policy",
    "idempotency_key",
    "expires_at",
    # Version 2 binds the trusted mandate reference and the brief revision
    # (when relevant) into the same approval digest as the action payload.
    "mandate",
    "brief_revision",
)

_ITEM_FIELDS = frozenset(
    {"item_code", "qty", "uom", "rate", "schedule_date", "warehouse"}
)
_SOURCE_REF_FIELDS = frozenset(
    {
        "workrun_id",
        "invocation_id",
        "execution_run_id",
        "source_doc_ids",
        "source_namespace",
        "source_revision",
    }
)
_CURRENCY_RE = re.compile(r"^[A-Z]{3}$")  # ISO 4217 alpha-3
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class ProposalError(KernelError):
    """A governed-write reject — `code` is the stable machine error the
    wire emits (spec-006 envelope), `status` the HTTP status."""

    def __init__(
        self, code: str, message: str, status: int = 422, **extra: Any
    ) -> None:
        super().__init__(message)
        self.code = code
        self.status = status
        self.extra = extra


# --- canonical hash ---------------------------------------------------


def canonical_json(value: Any) -> str:
    """The canonical JSON form — sorted keys, compact separators,
    UTF-8 text. Same convention as `_request_fingerprint` (app.py)."""
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )


def canonical_payload(pa: Mapping[str, Any]) -> dict:
    """The hashed subtree: exactly the §2.1 fields, nothing else —
    bookkeeping keys never enter the digest."""
    return {k: pa[k] for k in PAYLOAD_FIELDS if k in pa}


def payload_hash_of(canonical: Mapping[str, Any]) -> str:
    return hashlib.sha256(canonical_json(canonical).encode()).hexdigest()


def recompute_hash(pa: Mapping[str, Any]) -> str:
    """H′ — the hash over the CURRENT stored payload. Compared against
    the approval's bound `payload_hash` at execution; drift means the
    approval no longer covers this payload."""
    return payload_hash_of(canonical_payload(pa))


# --- validation -------------------------------------------------------


def _decimal_string(value: Any, field: str, item_idx: int) -> str:
    """qty/rate ride the wire as decimal *strings* (plan §12 Q8) so the
    canonical hash is parser-stable. Anything else is a shape error."""
    if not isinstance(value, str):
        raise ProposalError(
            "schema_invalid",
            f"items[{item_idx}].{field} must be a decimal string",
        )
    try:
        Decimal(value)
    except InvalidOperation:
        raise ProposalError(
            "schema_invalid",
            f"items[{item_idx}].{field} is not a decimal: {value!r}",
        ) from None
    return value


def _nonempty_str(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ProposalError(
            "schema_invalid", f"{field} must be a non-empty string"
        )
    # Store the canonical stripped form — source identity fields are
    # matched exactly at the bridge/precondition boundary, so padding
    # must not create a silently-missed lookup.
    return value.strip()


def _validate_items(raw: Any) -> list[dict]:
    if not isinstance(raw, list) or not raw or len(raw) > MAX_ITEMS:
        raise ProposalError(
            "schema_invalid",
            f"items must be a non-empty array of at most {MAX_ITEMS} rows",
        )
    out = []
    for i, row in enumerate(raw):
        if not isinstance(row, Mapping):
            raise ProposalError(
                "schema_invalid", f"items[{i}] must be an object"
            )
        extra = set(row) - _ITEM_FIELDS
        if extra:
            # allowlist, not passthrough (plan §4.2) — a caller sneaking
            # docstatus/item_tax_rate into a line item is a shape error
            raise ProposalError(
                "schema_invalid",
                f"items[{i}] carries undeclared fields: {sorted(extra)}",
            )
        for k in row:
            if not isinstance(row[k], (str, int, float, bool)):
                raise ProposalError(
                    "schema_invalid",
                    f"items[{i}].{k}: unsupported value type",
                )
        qty = Decimal(_decimal_string(row.get("qty"), "qty", i))
        rate = Decimal(_decimal_string(row.get("rate"), "rate", i))
        if qty <= 0:
            raise ProposalError(
                "schema_invalid", f"items[{i}].qty must be > 0"
            )
        if rate < 0:
            raise ProposalError(
                "schema_invalid", f"items[{i}].rate must be >= 0"
            )
        item = {
            "item_code": _nonempty_str(row.get("item_code"), f"items[{i}].item_code"),
            "qty": row["qty"],
            "rate": row["rate"],
        }
        for opt in ("uom", "schedule_date", "warehouse"):
            if opt in row and row[opt] is not None:
                item[opt] = _nonempty_str(row[opt], f"items[{i}].{opt}")
        out.append(item)
    return out


def _validate_source_refs(raw: Any) -> dict:
    if not isinstance(raw, Mapping):
        raise ProposalError(
            "schema_invalid", "source_refs must be an object"
        )
    extra = set(raw) - _SOURCE_REF_FIELDS
    if extra:
        raise ProposalError(
            "schema_invalid",
            f"source_refs carries undeclared fields: {sorted(extra)}",
        )
    out: dict[str, Any] = {}
    # explicit null on a declared key is rejected, never silently skipped
    for k in (
        "workrun_id",
        "invocation_id",
        "execution_run_id",
        "source_namespace",
        "source_revision",
    ):
        if k in raw:
            out[k] = _nonempty_str(raw[k], f"source_refs.{k}")
    if "source_doc_ids" in raw:
        ids = raw["source_doc_ids"]
        if (
            not isinstance(ids, list)
            or not ids
            or len(ids) > 100
            or not all(
                isinstance(s, str) and s.strip() for s in ids
            )
        ):
            raise ProposalError(
                "schema_invalid",
                "source_refs.source_doc_ids must be a non-empty string "
                "array of at most 100 entries",
            )
        out["source_doc_ids"] = [s.strip() for s in ids]
    # a declared revision is meaningless without the identity it
    # binds — require the full (namespace + doc ids) tuple
    if "source_revision" in out and (
        "source_namespace" not in out or not out.get("source_doc_ids")
    ):
        raise ProposalError(
            "schema_invalid",
            "source_refs.source_revision requires source_namespace "
            "and source_doc_ids",
        )
    return out


def _validate_permission_policy(raw: Any) -> dict:
    if not isinstance(raw, Mapping):
        raise ProposalError(
            "schema_invalid", "permission_policy must be an object"
        )
    role = _nonempty_str(raw.get("role"), "permission_policy.role")
    ups = raw.get("user_permissions")
    if not isinstance(ups, Mapping):
        raise ProposalError(
            "schema_invalid",
            "permission_policy.user_permissions must be an object",
        )
    norm_ups: dict[str, list[str]] = {}
    for dt, names in ups.items():
        if not isinstance(dt, str) or not isinstance(names, list) or not all(
            isinstance(n, str) for n in names
        ):
            raise ProposalError(
                "schema_invalid",
                "permission_policy.user_permissions maps doctype -> "
                "string array",
            )
        norm_ups[dt] = list(names)
    strict = raw.get("strict_user_permissions")
    if not isinstance(strict, bool):
        raise ProposalError(
            "schema_invalid",
            "permission_policy.strict_user_permissions must be a bool",
        )
    return {
        "role": role,
        "user_permissions": norm_ups,
        "strict_user_permissions": strict,
    }


def validate_proposed_action(
    raw: Any,
    *,
    capability_id: str,
    tenant_id: str,
    requester: str,
    now: float | None = None,
) -> dict:
    """Validate a caller-supplied ProposedAction payload and mint the
    stored record: normalized §2.1 fields + computed `payload_hash` +
    `status: "proposed"` + `proposed_at`.

    Binding rules enforced here (before any run exists):
      version      == PROPOSED_ACTION_VERSION   → 409 unsupported_version
      tenant_id    == authenticated tenant       → 403 tenant_mismatch
      capability_id == the invoked spec's        → 403 capability_mismatch
      requester    == the calling principal      → 403 requester_mismatch
      expires_at   in the future (default now+24h) → 409 proposal_expired
    Everything else is `schema_invalid` (422) — the schema is an
    allowlist, never a passthrough.
    """
    now = time.time() if now is None else now
    if not isinstance(raw, Mapping):
        raise ProposalError(
            "schema_invalid", "proposed_action must be a JSON object"
        )
    version = raw.get("version")
    if version not in SUPPORTED_PROPOSED_ACTION_VERSIONS:
        raise ProposalError(
            "unsupported_version",
            f"proposed_action.version {version!r} unsupported "
            f"(supported: {sorted(SUPPORTED_PROPOSED_ACTION_VERSIONS)!r})",
            status=409,
            supported=sorted(SUPPORTED_PROPOSED_ACTION_VERSIONS),
        )
    action_type = raw.get("action_type")
    if action_type not in WRITE_ACTION_TYPES:
        raise ProposalError(
            "schema_invalid",
            f"action_type must be one of {sorted(WRITE_ACTION_TYPES)}",
        )
    cap = raw.get("capability_id")
    if cap != capability_id:
        raise ProposalError(
            "capability_mismatch",
            f"proposed_action.capability_id {cap!r} does not match the "
            f"invoked capability {capability_id!r}",
            status=403,
        )
    method = raw.get("method")
    if method not in WRITE_METHODS:
        raise ProposalError(
            "schema_invalid",
            f"method must be one of {sorted(WRITE_METHODS)}",
        )
    pa_tenant = raw.get("tenant_id")
    if pa_tenant != tenant_id:
        raise ProposalError(
            "tenant_mismatch",
            "proposed_action.tenant_id does not match the "
            "authenticated key",
            status=403,
        )
    req = raw.get("requester")
    if req != requester:
        raise ProposalError(
            "requester_mismatch",
            "proposed_action.requester must equal the calling "
            "principal (X-Ewcp-Actor)",
            status=403,
        )
    idem = raw.get("idempotency_key")
    if (
        not isinstance(idem, str)
        or not idem
        or len(idem) > MAX_IDEMPOTENCY_KEY_CHARS
    ):
        raise ProposalError(
            "schema_invalid",
            f"idempotency_key must be a non-empty string "
            f"(<= {MAX_IDEMPOTENCY_KEY_CHARS} chars)",
        )
    expires_at = raw.get("expires_at")
    if expires_at is None:
        expires_at = now + PROPOSED_ACTION_TTL_S
    elif not isinstance(expires_at, (int, float)) or isinstance(
        expires_at, bool
    ):
        raise ProposalError(
            "schema_invalid", "expires_at must be a unix timestamp"
        )
    if float(expires_at) <= now:
        raise ProposalError(
            "proposal_expired",
            "proposed_action.expires_at is in the past",
            status=409,
        )
    currency = _nonempty_str(raw.get("currency"), "currency")
    if not _CURRENCY_RE.fullmatch(currency):
        raise ProposalError(
            "schema_invalid", "currency must be ISO 4217 alpha-3"
        )
    tx_date = _nonempty_str(
        raw.get("transaction_date"), "transaction_date"
    )
    if not _DATE_RE.fullmatch(tx_date):
        raise ProposalError(
            "schema_invalid", "transaction_date must be YYYY-MM-DD"
        )
    try:
        # calendar-valid, not just shape (Feb-30 must not enter a hash
        # the ERP side will later re-derive)
        import datetime as _dt

        _dt.date.fromisoformat(tx_date)
    except ValueError:
        raise ProposalError(
            "schema_invalid", f"transaction_date {tx_date!r} is not a real date"
        ) from None

    pa: dict[str, Any] = {
        "version": version,
        "action_type": action_type,
        "capability_id": cap,
        "method": method,
        "tenant_id": pa_tenant,
        "company": _nonempty_str(raw.get("company"), "company"),
        "supplier": _nonempty_str(raw.get("supplier"), "supplier"),
        "items": _validate_items(raw.get("items")),
        "currency": currency,
        "transaction_date": tx_date,
        "source_refs": _validate_source_refs(raw.get("source_refs")),
        "requester": req,
        "permission_policy": _validate_permission_policy(
            raw.get("permission_policy")
        ),
        "idempotency_key": idem,
        "expires_at": expires_at,
    }
    if version == "2":
        mandate = raw.get("mandate")
        if not isinstance(mandate, Mapping) or set(mandate) != {"id", "version"}:
            raise ProposalError(
                "schema_invalid", "version 2 requires mandate {id, version}"
            )
        for field in ("id", "version"):
            if not isinstance(mandate.get(field), str) or not mandate[field].strip():
                raise ProposalError(
                    "schema_invalid", f"mandate.{field} must be a non-empty string"
                )
        pa["mandate"] = {"id": mandate["id"], "version": mandate["version"]}
        brief_revision = raw.get("brief_revision")
        if brief_revision is not None:
            pa["brief_revision"] = _nonempty_str(
                brief_revision, "brief_revision"
            )
    pa["payload_hash"] = payload_hash_of(canonical_payload(pa))
    pa["status"] = "proposed"
    pa["proposed_at"] = now
    pa["decision"] = None
    pa["write"] = None
    return pa


# --- lifecycle --------------------------------------------------------


def bind_approval(
    pa: Mapping[str, Any],
    *,
    decision_id: str,
    approved_by: str,
    approved_at: float | None,
) -> dict:
    """Record the approval onto the stored action — `decision` is the
    unhashed binding (§2.1): its `payload_hash` is the H the approver
    signed, frozen here and on the decision row."""
    out = dict(pa)
    out["decision"] = {
        "decision_id": decision_id,
        "approved_by": approved_by,
        "approved_at": approved_at,
        "payload_hash": pa["payload_hash"],
    }
    out["status"] = "approved"
    return out


def check_approval_allowed(
    pa: Mapping[str, Any],
    approver: str,
    *,
    allow_self_approval: bool,
    approver_allowlist: frozenset[str] | None = None,
    now: float | None = None,
) -> None:
    """Approval-time policy gate (plan §3.3): the proposal must be live
    and unexpired, and the approver must satisfy policy — the allowlist
    when configured, and approver ≠ requester unless the deployment
    opts into self-approval (plan §12 Q1: demo default allows it;
    the invariant here is enforcement-by-default)."""
    now = time.time() if now is None else now
    if pa.get("status") != "proposed":
        raise ProposalError(
            "proposal_dead",
            f"proposed action is {pa.get('status')!r} — "
            "only 'proposed' accepts an approval",
            status=409,
        )
    if float(pa.get("expires_at") or 0) <= now:
        raise ProposalError(
            "proposal_expired",
            "proposed action expired — a stale proposal cannot be "
            "approved",
            status=409,
        )
    if approver_allowlist and approver not in approver_allowlist:
        raise ProposalError(
            "approver_not_allowed",
            f"principal {approver!r} is not in the write-approver "
            "allowlist",
            status=403,
        )
    if not allow_self_approval and approver == pa.get("requester"):
        raise ProposalError(
            "approver_is_requester",
            "approver must differ from requester "
            "(EWCP_WRITE_ALLOW_SELF_APPROVAL=1 opts out for the demo "
            "lane)",
            status=403,
        )


def verify_executable(
    pa: Mapping[str, Any],
    decision: HumanDecision | None,
    *,
    now: float | None = None,
) -> None:
    """The execute-time gate (plan §2.3): before any ERP call, prove the
    approval still binds the CURRENT stored payload.

      1. status must be "approved" with a recorded decision — a bare
         invoke can never execute (red matrix row 12).
      2. the decision row must exist, be DECIDED 'approve', and its
         stored payload_hash must equal the hash recorded on the action
         (cross-store check — ctx tampering can't forge the row).
      3. H′ == decision.payload_hash — any post-approval mutation of
         the payload (second agent turn, context tamper) rejects with
         `proposal_hash_mismatch`.
      4. expires_at must still be in the future — a stale proposal dies
         even after approval.
    """
    now = time.time() if now is None else now
    if pa.get("status") != "approved" or not isinstance(
        pa.get("decision"), Mapping
    ):
        raise ProposalError(
            "proposal_not_approved",
            "no approved ProposedAction is bound to this run",
            status=409,
        )
    dec = pa["decision"]
    if (
        decision is None
        or decision.decision_id != dec.get("decision_id")
        or decision.status is not DecisionStatus.DECIDED
        or decision.answer != "approve"
        or decision.decided_by != dec.get("approved_by")
    ):
        raise ProposalError(
            "approval_invalid",
            "the bound approval decision is missing, superseded, or "
            "not an approve",
            status=409,
        )
    if not decision.payload_hash or decision.payload_hash != dec.get(
        "payload_hash"
    ):
        raise ProposalError(
            "proposal_hash_mismatch",
            "decision payload_hash does not match the approved binding",
            status=409,
        )
    recomputed = recompute_hash(pa)
    if recomputed != decision.payload_hash:
        raise ProposalError(
            "proposal_hash_mismatch",
            "stored payload drifted after approval — approval bound "
            f"{decision.payload_hash[:16]}… but the current payload "
            f"hashes to {recomputed[:16]}…",
            status=409,
        )
    if float(pa.get("expires_at") or 0) <= now:
        raise ProposalError(
            "proposal_expired",
            "proposed action expired after approval — stale approvals "
            "never execute",
            status=409,
        )


def mark_rejected(run: WorkRun, pa: Mapping[str, Any]) -> dict:
    """Human rejected the proposal — it can never execute; the run
    cancels (nothing was ever written)."""
    out = dict(pa)
    out["status"] = "rejected"
    return out


def mark_invalid(
    run: WorkRun, pa: Mapping[str, Any], error_code: str
) -> dict:
    """Execute-gate reject (hash drift, dead approval) — the proposal is
    invalid forever; the run fails honestly."""
    out = dict(pa)
    out["status"] = "invalid"
    out["last_error"] = error_code
    return out


def sweep_expired(
    run: WorkRun, pa: Mapping[str, Any], now: float
) -> dict | None:
    """Expiry sweep (plan §12 Q2 answer): a stale proposal dies VISIBLY —
    pa.status -> 'expired'. The caller marks the run CANCELLED and the
    pending write-approval decision EXPIRED. Returns the updated action
    dict or None when live."""
    exp = pa.get("expires_at")
    if exp is None or float(exp) > now:
        return None
    out = dict(pa)
    out["status"] = "expired"
    return out
