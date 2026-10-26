"""A4a read-only HTTP client for the ERP (Frappe) site.

Config comes ONLY from env (`EWCP_ERP_BASE_URL`, `EWCP_ERP_API_KEY`,
`EWCP_ERP_API_SECRET`) — never hardcoded, never defaulted to a live
host. Missing config raises `ErpConfigError` (fail-closed); the pack
never fabricates a response.

Contract findings baked in (docs/A4A_RUNTIME_EVIDENCE.md):
- Correlation: Frappe monitor only accepts X-Frappe-Request-Id values
  matching ``[0-9a-fA-F-]{8,64}`` fullmatch — a kernel ``wr-<hex>``
  workrun id is dropped (non-hex letters). We therefore send a fresh
  UUID-hex per call and record it in evidence so the join survives.
- Limits: the raw ERP honors arbitrary ``limit`` (no server cap) —
  the client clamps to MAX_LIMIT so a caller cannot drain a table.
- Errors: 403/404 both expose existence (403 names the company).
  The pack maps them to stable error classes; whether to collapse
  403 into `permission_denied` for the caller is the pack's surface,
  not a change to the ERP response.
- Writes: this client only issues GET plus POST /api/method calls
  against read-only whitelisted methods (report run, whoami).
"""
from __future__ import annotations

import os
import uuid
from dataclasses import dataclass, field
from typing import Any, Mapping

import httpx

ENV_BASE_URL = "EWCP_ERP_BASE_URL"
ENV_API_KEY = "EWCP_ERP_API_KEY"
ENV_API_SECRET = "EWCP_ERP_API_SECRET"

DEFAULT_LIMIT = 20
# R8: ERP itself accepts limit=10000 — the clamp is OUR obligation.
MAX_LIMIT = 100

_READ_ONLY_METHODS = frozenset({"GET"})


class ErpConfigError(Exception):
    """Site config absent/invalid — the pack must fail, not fake."""


class ErpApiError(Exception):
    """ERP answered with an error. `error_class` is stable:

    unauthenticated (401) | permission_denied (403) | not_found (404)
    | schema_invalid (422) | upstream_error (5xx/other)
    """

    def __init__(self, error_class: str, status: int, detail: str = ""):
        super().__init__(f"{error_class} ({status}): {detail[:200]}")
        self.error_class = error_class
        self.status = status
        self.detail = detail


@dataclass(frozen=True)
class ErpCall:
    """One issued request — sealed into evidence.json."""

    method: str
    path: str
    status: int
    correlation_id: str


def _error_class(status: int) -> str:
    return {
        401: "unauthenticated",
        403: "permission_denied",
        404: "not_found",
        417: "permission_denied",
        422: "schema_invalid",
    }.get(status, "upstream_error")


def _first_error_message(payload: Any) -> str:
    try:
        errs = payload.get("errors") if isinstance(payload, dict) else None
        if errs and isinstance(errs, list):
            e0 = errs[0]
            return str(e0.get("message") or e0.get("type") or "")
        if isinstance(payload, dict):
            return str(
                payload.get("_error_message") or payload.get("exception") or ""
            )
    except Exception:
        return ""
    return ""


class ErpClient:
    """Token-auth read client. `http` is injectable (tests pass an
    httpx.MockTransport-backed Client at the boundary)."""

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
                "ErpClient requires base_url and either delegated identity or "
                "api_key/api_secret "
                "(non-empty)"
            )
        from ewcp.delegated_site import validate_site_base

        validate_site_base(base_url)
        self.base_url = base_url.rstrip("/")
        self._delegated_mode = delegated_token is not None
        self._headers = {
            **({} if delegated_token else {"Authorization": f"token {api_key}:{api_secret}"}),
            "Accept": "application/json",
        }
        self._http = http or httpx.Client(
            base_url=self.base_url, timeout=timeout
        )
        self.calls: list[ErpCall] = []

    @classmethod
    def from_env(
        cls,
        environ: Mapping[str, str] | None = None,
        *,
        http: httpx.Client | None = None,
    ) -> "ErpClient":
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
            env[ENV_API_KEY],   # type: ignore[index]
            env[ENV_API_SECRET],  # type: ignore[index]
            http=http,
        )

    # -- low-level ---------------------------------------------------------
    def _request(
        self, method: str, path: str, **kwargs: Any
    ) -> tuple[Any, ErpCall]:
        if method not in _READ_ONLY_METHODS | {"POST"}:
            raise ErpApiError("upstream_error", 0, f"method {method} banned")
        if method == "POST" and not path.startswith("/api/method/"):
            raise ErpApiError(
                "upstream_error", 0,
                f"POST only allowed on /api/method/* read calls ({path})",
            )
        cid = uuid.uuid4().hex  # monitor-safe: fullmatch [0-9a-fA-F-]
        headers = {**self._headers, "X-Frappe-Request-Id": cid}
        if self._delegated_mode:
            from ewcp.erp_delegation import (
                DelegatedErpIdentityError,
                DelegatedErpRedirectDenied,
                DelegatedErpUnavailableError,
                current_delegated_erp_context,
                verify_delegated_erp_identity,
            )

            context = current_delegated_erp_context()
            if context is None or not context.access_token:
                raise ErpConfigError("delegated ERP token escaped its request scope")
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
            except DelegatedErpIdentityError as exc:
                raise ErpApiError("unauthenticated", 401, "delegated identity rejected") from exc
            except DelegatedErpUnavailableError as exc:
                raise ErpApiError("upstream_error", 502, "delegated identity unavailable") from exc
        kwargs.pop("follow_redirects", None)
        resp = self._http.request(method, path, headers=headers, follow_redirects=False, **kwargs)
        if 300 <= resp.status_code < 400:
            from ewcp.erp_delegation import DelegatedErpRedirectDenied

            raise DelegatedErpRedirectDenied("delegated ERP read was redirected")
        call = ErpCall(
            method=method,
            path=path,
            status=resp.status_code,
            correlation_id=cid,
        )
        self.calls.append(call)
        try:
            payload = resp.json()
        except ValueError:
            payload = {"raw": resp.text[:500]}
        if resp.status_code >= 400:
            raise ErpApiError(
                _error_class(resp.status_code),
                resp.status_code,
                _first_error_message(payload) or resp.text[:200],
            )
        return payload, call

    # -- capabilities -------------------------------------------------------
    def whoami(self) -> str:
        payload, _ = self._request("GET", "/api/method/frappe.auth.get_logged_user")
        return str((payload or {}).get("message") or "")

    def read_doc(
        self, doctype: str, name: str, fields: list[str] | None = None
    ) -> dict:
        params = {"fields": __import__("json").dumps(fields)} if fields else {}
        payload, _ = self._request(
            "GET",
            f"/api/v2/document/{_q(doctype)}/{_q(name)}",
            params=params,
        )
        return payload.get("data", payload)

    def list_docs(
        self,
        doctype: str,
        *,
        fields: list[str] | None = None,
        filters: dict | None = None,
        limit: int = DEFAULT_LIMIT,
        limit_start: int = 0,
    ) -> dict:
        """R8: caller-supplied `limit` is clamped to MAX_LIMIT — the raw
        ERP would honor anything."""
        effective = min(max(int(limit), 0), MAX_LIMIT)
        params: dict[str, Any] = {
            "fields": __import__("json").dumps(fields or ["name"]),
            "limit": effective,
            "limit_start": limit_start,
        }
        if filters:
            params["filters"] = __import__("json").dumps(filters)
        payload, _ = self._request(
            "GET", f"/api/v2/document/{_q(doctype)}", params=params
        )
        return payload

    def run_report(self, report_name: str, filters: dict | None = None) -> dict:
        """Script Report via the read-only report runner. REST callers
        get no `js_filters` filter validation (R4) — the report's own
        user-permission filters are what scope the data."""
        payload, _ = self._request(
            "GET",
            f"/api/method/frappe.desk.query_report.run",
            params={
                "report_name": report_name,
                "filters": __import__("json").dumps(filters or {}),
            },
        )
        return payload

    def get_meta(self, doctype: str) -> dict:
        payload, _ = self._request(
            "GET", f"/api/v2/doctype/{_q(doctype)}/meta"
        )
        return payload


def _q(s: str) -> str:
    from urllib.parse import quote

    return quote(str(s), safe="")
