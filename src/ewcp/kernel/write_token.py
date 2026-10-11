"""Kernel-side write-token mint — the ERP write guard's mint half.

Design: ``docs/program/ERP_WRITE_GUARD_DESIGN.md`` (PR #148) §1–§3.

Stage S1 of the §5 rollout, activation-prep lane: ``mint_write_token``
stays gated behind an explicit ``allow_mint`` grant, and the only
live caller is the ``EWCP_WRITE_GUARD_ENABLED`` path inside
``execute_governed_write`` — wired in AFTER ``verify_executable``
re-proves the approval binding, never a public mint surface (§3.1).
The flag defaults OFF and the OFF path is byte-identical to the
pre-guard contract; ERP-side enforcement is still disabled until the
founder arms S5 per the §5 rollout.

Token + claims wire shape (§2.5)::

    token  = "v1.<key_id>.<nonce>.<expires_at>.<hmac64>"
    claims = {v, key_id, workrun_id, action, doctype, docname,
              idempotency_key, payload_hash, erp_doc_hash,
              site_id, tenant_id, nonce, expires_at}
    hmac64 = HMAC_SHA256(keyring[key_id], canonical_json(claims)) as hex

The bearer carries only ``key_id/nonce/expires_at/hmac64``; the signed
claim set travels beside it in the dispatch payload (``write_claims``) —
that is what makes the guard's §2.5.5 claim↔document binding checks
non-vacuous (a presented-claim vs doc-field mismatch is a distinct
failure class from a signature failure) and what §6's per-class errcode
matrix requires. The token alone never attests anything without the
claims it was minted over.

``erp_doc_hash`` (§1.1) is the second digest — over the business
projection of the payload — so the guard recomputes it from stored doc
fields and detects content forgery (the §0.4 hole).

The verify/consumed-token side is specified here only as the kernel's
own conformance oracle (``verify_write_token``) plus the consumption
interface (``WriteTokenRegistry``) the eventual Option-B fallback would
serve; the enforcing implementation lives ERP-side in
``ewcp_bridge.guard``.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import uuid
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Mapping, Protocol

from .errors import KernelError
from .proposed_action import canonical_json

TOKEN_VERSION = "v1"

# §3.4 — one dispatch attempt + reconcile window, not a session.
# Cap of pa.expires_at always applies.
WRITE_TOKEN_TTL_S = 300

# Deploy env names (§3.4/§3.5) — declared here so the wiring and the
# deploy templates reference one source of truth.
ENV_GUARD_ENABLED = "EWCP_WRITE_GUARD_ENABLED"
ENV_TOKEN_KEYS = "EWCP_WRITE_TOKEN_KEYS"
ENV_TOKEN_SECRET = "EWCP_ERP_WRITE_TOKEN_SECRET"
ENV_TOKEN_KEY_ID = "EWCP_ERP_WRITE_TOKEN_KEY_ID"
ENV_TOKEN_TTL_S = "EWCP_WRITE_TOKEN_TTL_S"
ENV_SITE_ID = "EWCP_ERP_SITE_ID"

# Bridge method → §2.5 token verb. v1 admits only ``create_draft_po``
# → ``create`` (``update`` stays reserved); a method outside the map
# fails closed at flag resolution.
METHOD_TO_TOKEN_ACTION = {"create_draft_po": "create"}

_FLAG_TRUTHY = {"1", "true", "yes", "on"}

_TOKEN_PARTS = 5
_HEX64 = frozenset("0123456789abcdef")


class WriteTokenError(KernelError):
    """A mint/verify reject — ``code`` is the stable machine label,
    mirroring the guard-side errcodes of design §2.5 so a deny on either
    side names the same failure class."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


class WriteTokenMintDisabled(WriteTokenError):
    """The mint gate is OFF — nothing minted. Default posture."""

    def __init__(self) -> None:
        super().__init__(
            "ewcp_write_mint_disabled",
            "write-token mint is disabled (allow_mint not granted)",
        )


class WriteTokenConsumed(WriteTokenError):
    """The token's sha256 is already in the consumption registry."""

    def __init__(self, token_sha256: str) -> None:
        super().__init__(
            "ewcp_write_token_consumed",
            f"write token already consumed (token_id {token_sha256})",
        )


@dataclass(frozen=True)
class MintedToken:
    """A minted write token and the claim set it was minted over.

    ``token`` is the 5-part bearer ``v1.<key_id>.<nonce>.<expires_at>
    .<hmac64>``; ``claims`` is the signed dict the dispatch payload ships
    beside it as ``write_claims`` — the verifier needs both (the bearer
    alone cannot reproduce the signed claim set).
    """

    token: str
    claims: Mapping[str, Any]


# --- canonical form v1 (§1.1) -------------------------------------------

# Per §1.2 every hash-covered field is caller-explicit — these are
# REQUIRED on the payload because ERPNext would otherwise derive them
# and the doc-side recompute could never distinguish caller intent from
# derivation.
_REQUIRED_ITEM_FIELDS = ("item_code", "qty", "rate", "uom", "warehouse")


def _canon_dec(value: Any, field: str) -> str:
    """§1.1 decimal rule: Decimal(str(v)) → ``f"{d.normalize():f}"`` —
    ``"10"``, ``10.0``, ``"10.00"`` → ``"10"``; ``0.5`` → ``"0.5"``."""
    try:
        d = Decimal(str(value)).normalize()
    except Exception as exc:  # InvalidOperation and friends
        raise WriteTokenError(
            "ewcp_write_projection_invalid",
            f"{field} is not a decimal ({value!r})",
        ) from exc
    return f"{d:f}"


def _canon_str(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise WriteTokenError(
            "ewcp_write_projection_invalid",
            f"{field} must be a non-empty string",
        )
    return value.strip()


def _canon_date(value: Any, field: str) -> str:
    """ISO-date ``YYYY-MM-DD``. Payload-side dates arrive as ISO strings
    already (proposed_action contract); accept them verbatim after a
    shape check rather than round-tripping through a date object."""
    s = _canon_str(value, field)
    if len(s) != 10 or s[4] != "-" or s[7] != "-":
        raise WriteTokenError(
            "ewcp_write_projection_invalid",
            f"{field} must be an ISO date (YYYY-MM-DD), got {value!r}",
        )
    return s


def erp_doc_projection_v1(pa: Mapping[str, Any]) -> dict:
    """The §1.1 ``doc_v1`` projection over a ProposedAction payload.

    Raises WriteTokenError when a REQUIRED-explicit field is absent —
    ``conversion_rate``, item ``uom``/``warehouse`` per §1.2 (the
    derived-fields problem: an absent-but-derived field can never be
    bound). ``schedule_date`` normalizes to ``transaction_date`` — the
    bridge's deterministic default (write.py:280).
    """
    projection: dict[str, Any] = {
        "company": _canon_str(pa.get("company"), "company"),
        "supplier": _canon_str(pa.get("supplier"), "supplier"),
        "currency": _canon_str(pa.get("currency"), "currency"),
        "conversion_rate": _canon_dec(
            pa.get("conversion_rate"), "conversion_rate"
        ),
        "transaction_date": _canon_date(
            pa.get("transaction_date"), "transaction_date"
        ),
    }
    items = pa.get("items")
    if not isinstance(items, list) or not items:
        raise WriteTokenError(
            "ewcp_write_projection_invalid", "items must be a non-empty list"
        )
    rows = []
    for idx, row in enumerate(items):
        if not isinstance(row, Mapping):
            raise WriteTokenError(
                "ewcp_write_projection_invalid",
                f"items[{idx}] must be an object",
            )
        for field in _REQUIRED_ITEM_FIELDS:
            if row.get(field) in (None, ""):
                raise WriteTokenError(
                    "ewcp_write_projection_invalid",
                    f"items[{idx}].{field} is required (§1.2 explicit rule)",
                )
        rows.append(
            {
                "item_code": _canon_str(
                    row["item_code"], f"items[{idx}].item_code"
                ),
                "qty": _canon_dec(row["qty"], f"items[{idx}].qty"),
                "rate": _canon_dec(row["rate"], f"items[{idx}].rate"),
                "uom": _canon_str(row["uom"], f"items[{idx}].uom"),
                "schedule_date": _canon_date(
                    row.get("schedule_date") or projection["transaction_date"],
                    f"items[{idx}].schedule_date",
                ),
                "warehouse": _canon_str(
                    row["warehouse"], f"items[{idx}].warehouse"
                ),
            }
        )
    projection["items"] = rows
    return projection


def erp_doc_hash_v1(pa: Mapping[str, Any]) -> str:
    """``sha256(canonical_json(doc_v1))`` — the business-content digest
    the ERP-side guard recomputes over ``doc.as_dict()``."""
    return hashlib.sha256(
        canonical_json(erp_doc_projection_v1(pa)).encode()
    ).hexdigest()


# --- claims + token (§2.5, §3.2) -----------------------------------------


def build_claims(
    pa: Mapping[str, Any],
    *,
    workrun_id: str,
    action: str,
    doctype: str,
    docname: str,
    key_id: str,
    nonce: str,
    expires_at: int,
    site_id: str,
    tenant_id: str,
) -> dict:
    """The signed claim set — §2.5 verbatim. ``payload_hash`` is the
    approval-binding join; ``erp_doc_hash`` the content binding. These
    are the ``write_claims`` the dispatch payload carries beside the
    ``write_token`` bearer."""
    return {
        "v": TOKEN_VERSION,
        "key_id": key_id,
        "workrun_id": workrun_id,
        "action": action,
        "doctype": doctype,
        "docname": docname,
        "idempotency_key": pa["idempotency_key"],
        "payload_hash": pa["payload_hash"],
        "erp_doc_hash": erp_doc_hash_v1(pa),
        "site_id": site_id,
        "tenant_id": tenant_id,
        "nonce": nonce,
        "expires_at": expires_at,
    }


def _sign(claims: Mapping[str, Any], key_hex: str) -> str:
    return hmac.new(
        bytes.fromhex(key_hex),
        canonical_json(claims).encode(),
        hashlib.sha256,
    ).hexdigest()


def mint_write_token(
    pa: Mapping[str, Any],
    *,
    workrun_id: str,
    action: str,
    doctype: str,
    docname: str = "",
    keyring: Mapping[str, str],
    key_id: str,
    ttl_s: int,
    now: float,
    site_id: str,
    tenant_id: str,
    allow_mint: bool = False,
) -> MintedToken:
    """Mint a single-use HMAC write token for ``pa`` — §3.1.

    Returns :class:`MintedToken` — the 5-part bearer plus the signed
    claim dict the dispatch payload ships as ``write_claims``.

    ``allow_mint`` is the function-level capability check and defaults
    OFF: callers must opt in explicitly. The eventual live caller is the
    execute seam inside ``execute_governed_write`` AFTER
    ``verify_executable`` re-proves the approval binding — this helper
    does not itself check approval state; minting is proof-of-approval
    by call-site construction, not by inspection here.

    ``expires_at`` = ``min(now + ttl_s, pa["expires_at"])`` (§1.4(i)) —
    the token can never outlive the proposal.
    """
    if not allow_mint:
        raise WriteTokenMintDisabled()
    if action not in ("create", "update"):
        raise WriteTokenError(
            "ewcp_write_token_invalid", f"action {action!r} not in v1 verbs"
        )
    if key_id not in keyring:
        raise WriteTokenError(
            "ewcp_write_token_invalid", f"key_id {key_id!r} not in keyring"
        )
    if "." in key_id:
        raise WriteTokenError(
            "ewcp_write_token_invalid",
            "key_id must not contain '.' (token field separator)",
        )
    pa_exp = float(pa["expires_at"])
    expires_at = int(min(now + ttl_s, pa_exp))
    claims = build_claims(
        pa,
        workrun_id=workrun_id,
        action=action,
        doctype=doctype,
        docname=docname,
        key_id=key_id,
        nonce=uuid.uuid4().hex,
        expires_at=expires_at,
        site_id=site_id,
        tenant_id=tenant_id,
    )
    mac = _sign(claims, keyring[key_id])
    token = (
        f"{TOKEN_VERSION}.{key_id}.{claims['nonce']}.{expires_at}.{mac}"
    )
    return MintedToken(token=token, claims=claims)


def parse_write_token(token: str) -> dict:
    """Parse ``v1.<key_id>.<nonce>.<expires_at>.<hmac64>`` into its wire
    fields ``{v, key_id, nonce, expires_at, hmac}`` — shape only; nothing
    here proves authenticity."""
    if not isinstance(token, str):
        raise WriteTokenError("ewcp_write_token_invalid", "token not a string")
    parts = token.split(".")
    if len(parts) != _TOKEN_PARTS or parts[0] != TOKEN_VERSION:
        raise WriteTokenError(
            "ewcp_write_token_invalid", "malformed write token"
        )
    _, key_id, nonce, exp, mac = parts
    try:
        expires_at = int(exp)
    except ValueError as exc:
        raise WriteTokenError(
            "ewcp_write_token_invalid", "expires_at not an integer"
        ) from exc
    if not nonce or len(mac) != 64 or not set(mac) <= _HEX64:
        raise WriteTokenError(
            "ewcp_write_token_invalid", "malformed nonce or hmac"
        )
    return {
        "v": TOKEN_VERSION,
        "key_id": key_id,
        "nonce": nonce,
        "expires_at": expires_at,
        "hmac": mac,
    }


def verify_write_token(
    token: str,
    claims: Mapping[str, Any],
    *,
    keyring: Mapping[str, str],
    now: float,
) -> dict:
    """§2.5 steps 1–4 — the signature-domain checks both sides share:

    1. wire shape → ``ewcp_write_token_invalid``;
    2. keyring/key_id lookup → ``ewcp_write_guard_unconfigured`` /
       ``ewcp_write_token_invalid``;
    3. ``expires_at <= now`` → ``ewcp_write_token_expired``;
    4. ``hmac.compare_digest`` recompute over the presented ``claims`` →
       ``ewcp_write_token_invalid``.

    Also enforces wire↔claims consistency on the four duplicated fields
    (``v``, ``key_id``, ``nonce``, ``expires_at``) — a claims blob that
    doesn't match its own bearer is malformed, not mismatched.

    Returns the claims on success. Step-5 claim↔document binding and
    step-6 consumption are guard-side (they need the live ``doc`` and
    the Frappe-side registry).
    """
    wire = parse_write_token(token)
    if not keyring:
        raise WriteTokenError(
            "ewcp_write_guard_unconfigured",
            "no write-token keyring configured — fail closed (§2.5.2)",
        )
    key_hex = keyring.get(wire["key_id"])
    if key_hex is None:
        raise WriteTokenError(
            "ewcp_write_token_invalid", f"unknown key_id {wire['key_id']!r}"
        )
    if wire["expires_at"] <= now:
        raise WriteTokenError(
            "ewcp_write_token_expired", "write token expired"
        )
    presented = dict(claims)
    for field in ("v", "key_id", "nonce", "expires_at"):
        if presented.get(field) != wire[field]:
            raise WriteTokenError(
                "ewcp_write_token_invalid",
                f"presented claim {field} does not match the bearer",
            )
    mac = _sign(presented, key_hex)
    if not hmac.compare_digest(mac, wire["hmac"]):
        raise WriteTokenError(
            "ewcp_write_token_invalid", "HMAC mismatch"
        )
    return presented


# --- consumed-token check stub interface (§2.3/§3.3) ---------------------


class WriteTokenRegistry(Protocol):
    """Single-use consumption interface — the authoritative
    implementation is the ERP-side ``EWCP Write Guard Token`` DocType
    (§3.3). Kernel-side this seam exists for the Option-B fallback
    endpoint (§2.6) and for tests."""

    def is_consumed(self, token_sha256: str) -> bool:
        """Lookup only — never consumes."""
        ...

    def consume(self, token_sha256: str, claims: Mapping[str, Any]) -> None:
        """Mark ``token_sha256`` consumed. Raises WriteTokenConsumed on
        replay — the unique-PK serialization point of §2.3."""
        ...


class InMemoryTokenRegistry:
    """Test/stub registry — process-local, never durable. Exists so the
    mint/verify round-trip can be exercised without a Frappe site."""

    def __init__(self) -> None:
        self._consumed: dict[str, dict] = {}

    def is_consumed(self, token_sha256: str) -> bool:
        return token_sha256 in self._consumed

    def consume(self, token_sha256: str, claims: Mapping[str, Any]) -> None:
        if token_sha256 in self._consumed:
            raise WriteTokenConsumed(token_sha256)
        self._consumed[token_sha256] = dict(claims)


# --- flag-gated dispatch wiring (S5 activation prep) ---------------------


@dataclass(frozen=True)
class WriteGuardContext:
    """Per-dispatch write-guard inputs — presence IS the flag.

    Built only when ``EWCP_WRITE_GUARD_ENABLED`` resolves truthy
    (:func:`write_guard_from_env`); the endpoint supplies the
    kernel-authoritative ``workrun_id`` and the approval ``decision``
    row it already re-verified. ``keyring`` is DEV/TEST material from
    env plumbing (``EWCP_WRITE_TOKEN_KEYS`` or the single-secret env
    pair) — production keys come from the deploy secret store at
    activation time and are never committed or logged (§3.5).
    """

    keyring: Mapping[str, str]
    key_id: str
    ttl_s: int
    site_id: str
    workrun_id: str
    action: str
    doctype: str
    docname: str
    decision: Any


def _guard_unconfigured(what: str) -> WriteTokenError:
    return WriteTokenError(
        "ewcp_write_guard_unconfigured",
        f"write guard enabled but {what} — fail closed (§2.5.2)",
    )


def _is_hex(value: str) -> bool:
    try:
        bytes.fromhex(value)
    except ValueError:
        return False
    return bool(value)


def _load_keyring(env: Mapping[str, str]) -> dict[str, str]:
    """The synthetic keyring source — ``EWCP_WRITE_TOKEN_KEYS`` as a
    JSON ``{key_id: hex-secret}`` map, or the single-key
    ``EWCP_ERP_WRITE_TOKEN_SECRET`` + ``EWCP_ERP_WRITE_TOKEN_KEY_ID``
    pair (design §3.5). Dev/test only: real key material arrives from
    the deploy secret store at activation. Key VALUES are never echoed
    into errors — only key_ids and env names are."""
    raw = (env.get(ENV_TOKEN_KEYS) or "").strip()
    if raw:
        try:
            data = json.loads(raw)
        except ValueError as exc:
            raise _guard_unconfigured(
                f"{ENV_TOKEN_KEYS} is not valid JSON"
            ) from exc
        if not isinstance(data, dict) or not data:
            raise _guard_unconfigured(
                f"{ENV_TOKEN_KEYS} must be a non-empty "
                "{key_id: hex-secret} map"
            )
        keyring: dict[str, str] = {}
        for key_id, secret in data.items():
            if (
                not isinstance(key_id, str)
                or not isinstance(secret, str)
                or not _is_hex(secret)
            ):
                raise _guard_unconfigured(
                    "keyring entries must be {key_id: hex-secret} "
                    f"(bad entry {key_id!r})"
                )
            keyring[key_id] = secret
        return keyring
    secret = (env.get(ENV_TOKEN_SECRET) or "").strip()
    key_id = (env.get(ENV_TOKEN_KEY_ID) or "").strip()
    if secret and key_id:
        if not _is_hex(secret):
            raise _guard_unconfigured(
                f"{ENV_TOKEN_SECRET} must be a hex secret"
            )
        return {key_id: secret}
    raise _guard_unconfigured(
        f"no write-token keyring (set {ENV_TOKEN_KEYS} or "
        f"{ENV_TOKEN_SECRET}+{ENV_TOKEN_KEY_ID})"
    )


def write_guard_from_env(
    environ: Mapping[str, str] | None = None,
    *,
    workrun_id: str,
    decision: Any,
    action: str | None,
    doctype: str | None,
    docname: str = "",
) -> WriteGuardContext | None:
    """Resolve the ``EWCP_WRITE_GUARD_ENABLED`` feature flag.

    Flag OFF (unset / false-ish) → ``None`` and the dispatch path is
    byte-identical to the unguarded contract. Flag ON → a
    :class:`WriteGuardContext`; ANY missing or malformed input raises
    ``ewcp_write_guard_unconfigured`` — a half-armed guard must never
    degrade silently to unguarded writes (§2.5.2).

    ``decision`` is the HumanDecision row the endpoint already ran
    ``verify_executable`` against — the mint gate re-proves it, so a
    caller that never passed the approval check cannot mint.
    ``action``/``doctype`` are caller-resolved bindings
    (``METHOD_TO_TOKEN_ACTION`` over ``pa["method"]``, the write
    client's governed doctype); a missing value fails closed.
    """
    env = os.environ if environ is None else environ
    raw = (env.get(ENV_GUARD_ENABLED) or "").strip().lower()
    if raw not in _FLAG_TRUTHY:
        return None
    if decision is None:
        raise _guard_unconfigured(
            "no approval decision supplied — mint is approval-gated"
        )
    if action is None:
        raise _guard_unconfigured(
            "unmappable write method — no v1 token verb"
        )
    if doctype is None:
        raise _guard_unconfigured(
            "write client declares no governed doctype"
        )
    keyring = _load_keyring(env)
    key_id = (env.get(ENV_TOKEN_KEY_ID) or "").strip()
    if not key_id:
        if len(keyring) == 1:
            key_id = next(iter(keyring))
        else:
            raise _guard_unconfigured(
                f"{ENV_TOKEN_KEY_ID} unset on a multi-key keyring"
            )
    if key_id not in keyring:
        raise _guard_unconfigured(f"key_id {key_id!r} not in the keyring")
    site_id = (env.get(ENV_SITE_ID) or "").strip()
    if not site_id:
        raise _guard_unconfigured(f"{ENV_SITE_ID} unset")
    try:
        ttl_s = int(
            (env.get(ENV_TOKEN_TTL_S) or "").strip() or WRITE_TOKEN_TTL_S
        )
    except ValueError as exc:
        raise _guard_unconfigured(
            f"{ENV_TOKEN_TTL_S} is not an integer"
        ) from exc
    if ttl_s <= 0:
        raise _guard_unconfigured(f"{ENV_TOKEN_TTL_S} must be positive")
    return WriteGuardContext(
        keyring=keyring,
        key_id=key_id,
        ttl_s=ttl_s,
        site_id=site_id,
        workrun_id=workrun_id,
        action=action,
        doctype=doctype,
        docname=docname,
        decision=decision,
    )


def mint_for_dispatch(
    pa: Mapping[str, Any], guard: WriteGuardContext, *, now: float
) -> MintedToken:
    """The approval-gated mint inside the dispatch seam (§3.1).

    Fail-closed, in order:

    1. ``verify_executable`` re-proves the approval binding against the
       REAL HumanDecision row — the embedded ``pa.decision`` subtree is
       unhashed bookkeeping and is never trusted alone;
    2. the hashed ``pa.source_refs.workrun_id`` must equal the run's
       kernel id (§3.7.1) — a token may never attest a run it is not
       stamped to;
    3. ``mint_write_token`` runs with ``allow_mint=True`` — permitted
       here only because the caller passed both proofs.

    The claims carry ``idempotency_key`` (the workrun's dedupe key) +
    ``workrun_id``, so a replayed dispatch presents an already-consumed
    token → deny (§2.3/§3.3).
    """
    from .proposed_action import verify_executable

    verify_executable(pa, guard.decision, now=now)
    source_refs = pa.get("source_refs")
    stamped_wid = (
        source_refs.get("workrun_id")
        if isinstance(source_refs, Mapping)
        else None
    )
    if stamped_wid != guard.workrun_id:
        raise WriteTokenError(
            "ewcp_write_workrun_mismatch",
            "proposed action is not stamped to this workrun — the token "
            "would attest a run it does not name (§3.7.1)",
        )
    return mint_write_token(
        pa,
        workrun_id=guard.workrun_id,
        action=guard.action,
        doctype=guard.doctype,
        docname=guard.docname,
        keyring=guard.keyring,
        key_id=guard.key_id,
        ttl_s=guard.ttl_s,
        now=now,
        site_id=guard.site_id,
        tenant_id=pa["tenant_id"],
        allow_mint=True,
    )
