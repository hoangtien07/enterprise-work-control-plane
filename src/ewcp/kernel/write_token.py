"""Kernel-side write-token mint — inert plumbing for the ERP write guard.

Design: ``docs/program/ERP_WRITE_GUARD_DESIGN.md`` (PR #148) §1–§3.

Stage S1 of the §5 rollout: this module is the MINT side only. It is NOT
called by ``execute_governed_write``, not exposed on any endpoint, and
nothing imports it from live paths yet — the only caller-facing seam is
``mint_write_token``, gated behind an explicit ``allow_mint`` flag that
defaults OFF. Wiring it into the approved-execution seam (inside
``execute_governed_write``, after ``verify_executable``) is a later,
founder-gated change.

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

# Deploy env names (§3.4/§3.5) — declared here so the later wiring and
# the deploy templates reference one source of truth.
ENV_TOKEN_SECRET = "EWCP_ERP_WRITE_TOKEN_SECRET"
ENV_TOKEN_KEY_ID = "EWCP_ERP_WRITE_TOKEN_KEY_ID"
ENV_TOKEN_TTL_S = "EWCP_WRITE_TOKEN_TTL_S"
ENV_SITE_ID = "EWCP_ERP_SITE_ID"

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
