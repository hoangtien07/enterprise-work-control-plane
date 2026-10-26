"""A5b governed-write HTTP client for the G1′ ERP bridge.

Implements the kernel's ``WriteClient`` protocol
(`src/ewcp/kernel/write_dispatch.py`) over the live
``erp_enterprise_app.integrations.ewcp_bridge.write.create_draft_po``
whitelisted method (`erp-enterprise-app@60ceede`, docs/A5B_BRIDGE.md).

Config comes ONLY from env — ``EWCP_ERP_BASE_URL`` / ``EWCP_ERP_API_KEY``
/ ``EWCP_ERP_API_SECRET`` (same convention as `erp_reads.ErpClient`) —
never hardcoded, never defaulted to a live host. Missing config raises
``ErpConfigError`` (fail-closed); the pack never fabricates a response.

Wire semantics mapped to the kernel contract:

- ``create`` POSTs ``{"payload": <ProposedAction-wire>}`` to the
  whitelisted method and returns the ``message`` read-back
  (``{po_name, docstatus, ewcp_idempotency_key, ewcp_payload_hash,
  replayed}``) — never the request echo.
- ``lookup`` reconciles by ``GET /api/resource/Purchase Order``
  filtered on ``ewcp_idempotency_key`` — the §6 read-back oracle.
- transport timeout / mid-request network failure → ``BridgeTimeout``
  (commit state indeterminate — the kernel reconciles, never retries
  blind).
- deterministic bridge rejects → ``WriteRejected`` carrying the
  bridge's ``errcode`` (``schema_invalid``, ``not_found``,
  ``permission_denied``, ``policy_violation``, ``proposal_expired``,
  ``proposal_hash_mismatch``, ``draft_violation``).
- ``idempotency_payload_mismatch`` (409) converges by read-back like
  the bridge's own race path: the stored row is returned so the kernel
  records ``mismatch`` with the winner's ``po_name`` in evidence.
- ``X-Frappe-Request-Id`` rides verbatim from the kernel-minted
  ``request_id`` (uuid4-hex per attempt — the monitor's
  ``[0-9a-fA-F-]{8,64}`` fullmatch drops anything else).
"""

from __future__ import annotations

import json
import os
import uuid
from typing import Any, Mapping
from urllib.parse import quote

import httpx

from ewcp.kernel.write_dispatch import (
    BridgeTimeout,
    WriteBridgeError,
    WriteRejected,
)

ENV_BASE_URL = "EWCP_ERP_BASE_URL"
ENV_API_KEY = "EWCP_ERP_API_KEY"
ENV_API_SECRET = "EWCP_ERP_API_SECRET"

CREATE_PATH = (
    "/api/method/erp_enterprise_app.integrations.ewcp_bridge.write.create_draft_po"
)
LOOKUP_DOCTYPE = "Purchase Order"
LOOKUP_PATH = f"/api/resource/{LOOKUP_DOCTYPE}"
IDEMPOTENCY_FIELD = "ewcp_idempotency_key"

LOOKUP_FIELDS = [
    "name",
    "docstatus",
    "ewcp_idempotency_key",
    "ewcp_payload_hash",
    "ewcp_requester",
    "ewcp_approved_by",
    "ewcp_workrun_id",
    "company",
    "supplier",
    "transaction_date",
    "grand_total",
]

# exc_type (serialized class name in the Frappe error body) → the
# stable contract errcode. Frappe-native classes map onto the same
# kernel vocabulary; anything unrecognized falls through to the
# status-class default.
_EXC_TYPE_CODES = {
    "SchemaInvalid": "schema_invalid",
    "NotFound": "not_found",
    "PermissionDenied": "permission_denied",
    "PolicyViolation": "policy_violation",
    "ProposalExpired": "proposal_expired",
    "IdempotencyConflict": "idempotency_payload_mismatch",
    "DefectAlarm": "draft_violation",
    "AuthenticationError": "unauthenticated",
    "PermissionError": "permission_denied",
    "DoesNotExistError": "not_found",
    "LinkValidationError": "not_found",
    "UniqueValidationError": "idempotency_payload_mismatch",
    "DuplicateEntryError": "idempotency_payload_mismatch",
}

_STATUS_CODES = {
    400: "schema_invalid",
    401: "unauthenticated",
    403: "permission_denied",
    404: "not_found",
    417: "permission_denied",
    422: "schema_invalid",
}

_KNOWN_ERRCODES = frozenset(
    {
        "schema_invalid",
        "not_found",
        "permission_denied",
        "policy_violation",
        "proposal_expired",
        "proposal_hash_mismatch",
        "idempotency_payload_mismatch",
        "draft_violation",
        "source_revision_conflict",
        "source_missing",
        "unauthenticated",
        "validation_error",
        "upstream_error",
    }
)


class ErpConfigError(Exception):
    """Site config absent/invalid — the pack must fail, not fake."""


def _server_message_text(payload: Any) -> str:
    """Pull the first server message out of a Frappe error body —
    ``_server_messages`` is a JSON-encoded list of JSON-encoded message
    dicts (or plain strings). The bridge prefixes every message with
    its ``errcode:`` label."""
    try:
        raw = payload.get("_server_messages")
        if raw:
            msgs = json.loads(raw)
            if msgs:
                first = msgs[0]
                try:
                    first = json.loads(first)
                except (TypeError, ValueError):
                    pass
                if isinstance(first, dict):
                    return str(first.get("message") or "")
                return str(first)
    except (TypeError, ValueError, AttributeError):
        pass
    if isinstance(payload, dict):
        return str(payload.get("exception") or payload.get("_error_message") or "")
    return ""


def _error_code(payload: Any, status: int) -> str:
    """Resolve the rejection code: bridge ``exc_type`` first, then the
    ``errcode:`` prefix inside the message text, then the HTTP class."""
    if isinstance(payload, dict):
        exc_type = payload.get("exc_type")
        if exc_type in _EXC_TYPE_CODES:
            return _EXC_TYPE_CODES[exc_type]
        msg = _server_message_text(payload)
        prefix = msg.split(":", 1)[0].strip() if msg else ""
        if prefix in _KNOWN_ERRCODES:
            return prefix
    return _STATUS_CODES.get(status, "upstream_error")


class ErpWriteClient:
    """Token-auth write client — the real ``write_client_factory``
    product the spec supplies to the kernel dispatch."""

    def __init__(
        self,
        base_url: str,
        api_key: str | None = None,
        api_secret: str | None = None,
        *,
        delegated_token: str | None = None,
        timeout: float = 30.0,
        http: httpx.Client | None = None,
    ) -> None:
        if not base_url or not (delegated_token or (api_key and api_secret)):
            raise ErpConfigError(
                "ErpWriteClient requires base_url and either delegated "
                "identity or api_key/api_secret (non-empty)"
            )
        from ewcp.delegated_site import validate_site_base

        validate_site_base(base_url)
        self.base_url = base_url.rstrip("/")
        self._delegated_mode = delegated_token is not None
        self._headers = {
            **(
                {}
                if delegated_token
                else {"Authorization": f"token {api_key}:{api_secret}"}
            ),
            "Accept": "application/json",
        }
        self._timeout = timeout
        self._http = http or httpx.Client(base_url=self.base_url, timeout=timeout)

    @classmethod
    def from_env(
        cls,
        environ: Mapping[str, str] | None = None,
        *,
        http: httpx.Client | None = None,
    ) -> "ErpWriteClient":
        env = os.environ if environ is None else environ
        from ewcp.erp_delegation import current_delegated_erp_context

        delegated = current_delegated_erp_context()
        if delegated is not None:
            if not delegated.access_token:
                raise ErpConfigError(
                    "personal ERP request requires a bound delegated Frappe identity"
                )
            base = delegated.request_base or env.get(ENV_BASE_URL)
            if not base:
                raise ErpConfigError("ERP site config missing â€” set " + ENV_BASE_URL)
            return cls(
                base,  # type: ignore[arg-type]
                delegated_token=delegated.access_token,
                http=http,
            )
        missing = [
            name
            for name in (ENV_BASE_URL, ENV_API_KEY, ENV_API_SECRET)
            if not env.get(name)
        ]
        if missing:
            raise ErpConfigError(
                "ERP site config missing — set "
                + ", ".join(missing)
                + " (fail-closed, no default site)"
            )
        return cls(
            env[ENV_BASE_URL],  # type: ignore[index]
            env[ENV_API_KEY],  # type: ignore[index]
            env[ENV_API_SECRET],  # type: ignore[index]
            http=http,
        )

    # -- WriteClient protocol ------------------------------------------

    def create(self, payload: dict, *, request_id: str) -> dict:
        """One ``create_draft_po`` call. Returns the bridge's read-back
        row. ``request_id`` is the kernel-minted uuid4-hex sent verbatim
        as ``X-Frappe-Request-Id`` (§6 correlation).

        On ``idempotency_payload_mismatch`` the conflict converges by
        read-back — the stored row comes back so the kernel records
        ``mismatch`` against the real ``po_name`` + stored hash."""
        resp = self._request(
            "POST",
            CREATE_PATH,
            json={"payload": payload},
            request_id=request_id,
        )
        body = self._json(resp)
        if resp.status_code < 400:
            message = body.get("message") if isinstance(body, dict) else None
            if not isinstance(message, dict):
                raise WriteBridgeError(
                    f"create_draft_po 200 without message payload: {body!r:.300}"
                )
            return message
        code = _error_code(body, resp.status_code)
        detail = _server_message_text(body) or resp.text[:300]
        if code == "idempotency_payload_mismatch":
            # the bridge refuses because OUR key already committed under
            # a different hash — converge on the stored row like the
            # bridge's own race path (§5.2.3)
            try:
                row = self.lookup(str(payload.get("idempotency_key") or ""))
            except WriteBridgeError:
                row = None
            if row is not None:
                return row
        if resp.status_code >= 500 and not (
            isinstance(body, dict) and body.get("exc_type")
        ):
            # a non-Frappe 5xx (proxy/gateway page) can't prove the
            # request txn rolled back — indeterminate
            raise BridgeTimeout(detail or f"HTTP {resp.status_code}")
        raise WriteRejected(code, detail)

    def lookup(self, key: str) -> dict | None:
        """Read-back by ``ewcp_idempotency_key`` — None = provably
        absent. Any transport/HTTP/parse failure raises
        ``WriteBridgeError`` (state indeterminate — the kernel labels
        the outcome ``unknown``, never guesses)."""
        try:
            resp = self._request(
                "GET",
                LOOKUP_PATH,
                request_id=uuid.uuid4().hex,
                params={
                    "filters": json.dumps([[IDEMPOTENCY_FIELD, "=", key]]),
                    "fields": json.dumps(LOOKUP_FIELDS),
                    "limit_page_length": 2,
                },
            )
        except WriteBridgeError:
            raise
        except Exception as exc:
            raise WriteBridgeError(f"lookup transport error: {exc}") from exc
        if resp.status_code != 200:
            raise WriteBridgeError(f"lookup HTTP {resp.status_code}: {resp.text[:200]}")
        body = self._json(resp)
        rows = body.get("data") if isinstance(body, dict) else None
        if not isinstance(rows, list):
            raise WriteBridgeError(f"lookup 200 without data rows: {body!r:.300}")
        return rows[0] if rows else None

    def source_state(self, source_refs: Mapping[str, Any]) -> dict | None:
        """R5-04 precondition oracle (kernel ``WriteClient`` extension):
        read the current revision of each bound source doc.

        Mechanism-tier binding contract: ``source_refs.source_namespace``
        is the ERP DocType the write depends on and each
        ``source_doc_ids`` entry is a doc name in it.

        The ``revision`` the proposer declares in
        ``source_refs.source_revision`` must equal what this oracle
        produces: canonical JSON of the sorted ``[name, modified]``
        pairs — ``json.dumps(sorted([[name, modified], ...]),
        separators=(",", ":"), ensure_ascii=False)`` — so arbitrary
        doc-name/modified characters cannot alias a different doc set.
        Missing docs report under ``missing`` (a structured field the
        kernel treats as an unconditional conflict — never foldable
        into a forgeable revision string). Any transport/HTTP/parse
        failure raises ``WriteBridgeError`` — indeterminate, never
        guessed."""
        ns = source_refs.get("source_namespace")
        ids = source_refs.get("source_doc_ids") or []
        if not ns or not ids:
            raise WriteBridgeError(
                "source_state requires source_namespace + source_doc_ids"
            )
        pairs: list[list[str]] = []
        missing: list[str] = []
        for name in ids:
            try:
                resp = self._request(
                    "GET",
                    f"/api/resource/{quote(ns, safe='')}/{quote(name, safe='')}",
                    request_id=uuid.uuid4().hex,
                    params={"fields": json.dumps(["modified"])},
                )
            except Exception as exc:
                raise WriteBridgeError(f"source_state transport error: {exc}") from exc
            if resp.status_code == 404:
                missing.append(name)
                continue
            if resp.status_code != 200:
                raise WriteBridgeError(
                    f"source_state HTTP {resp.status_code}: {resp.text[:200]}"
                )
            body = self._json(resp)
            data = body.get("data") if isinstance(body, dict) else None
            modified = data.get("modified") if isinstance(data, dict) else None
            if not isinstance(modified, str) or not modified:
                raise WriteBridgeError(
                    f"source_state 200 without data.modified for {name!r}"
                )
            pairs.append([name, modified])
        out: dict[str, Any] = {
            "revision": json.dumps(
                sorted(pairs), separators=(",", ":"), ensure_ascii=False
            )
        }
        if missing:
            out["missing"] = missing
        return out

    # -- low-level -------------------------------------------------------

    def _request(
        self,
        method: str,
        path: str,
        *,
        request_id: str,
        **kwargs: Any,
    ) -> httpx.Response:
        headers = {
            **self._headers,
            "X-Frappe-Request-Id": request_id,
        }
        if self._delegated_mode:
            from ewcp.erp_delegation import (
                DelegatedErpRedirectDenied,
                current_delegated_erp_context,
                verify_delegated_erp_identity,
            )

            context = current_delegated_erp_context()
            if context is None or not context.access_token:
                raise WriteBridgeError(
                    "delegated Frappe identity is not available in this request"
                )
            scheme = "token" if context.auth_kind == "frappe_api_key" else "Bearer"
            headers["Authorization"] = f"{scheme} {context.access_token}"
            try:
                verify_delegated_erp_identity(
                    self._http,
                    base_url=self.base_url,
                    context=context,
                    headers=headers,
                )
            except DelegatedErpRedirectDenied:
                raise
            except RuntimeError as exc:
                raise WriteBridgeError(
                    "delegated Frappe identity verification failed"
                ) from exc
        try:
            kwargs.pop("follow_redirects", None)
            resp = self._http.request(
                method,
                path,
                headers=headers,
                follow_redirects=False,
                **kwargs,
            )
            if 300 <= resp.status_code < 400:
                from ewcp.erp_delegation import DelegatedErpRedirectDenied

                raise DelegatedErpRedirectDenied(
                    "delegated ERP write was redirected"
                )
            return resp
        except (
            httpx.TimeoutException,
            httpx.NetworkError,
            httpx.RemoteProtocolError,
        ) as exc:
            # indeterminate — the write may have committed before the
            # connection died; the kernel reconciles by read-back
            raise BridgeTimeout(str(exc) or type(exc).__name__) from exc
        except httpx.HTTPError as exc:
            raise WriteBridgeError(f"bridge transport error: {exc}") from exc

    @staticmethod
    def _json(resp: httpx.Response) -> Any:
        try:
            return resp.json()
        except ValueError:
            return {"raw": resp.text[:500]}
