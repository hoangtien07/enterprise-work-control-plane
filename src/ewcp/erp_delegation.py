"""Request-scoped ERP identity, kept out of durable WorkRun state."""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar, Token
from dataclasses import dataclass, field
import logging
import uuid
from typing import Iterator

import httpx


@dataclass(frozen=True)
class DelegatedErpContext:
    auth_kind: str | None
    material: str | None = field(repr=False, default=None)
    expected_frappe_user: str | None = None
    tenant_id: str | None = None
    actor: str | None = None
    workrun_id: str | None = None
    site: str | None = field(repr=False, default=None)  # None only legacy
    request_base: str | None = field(repr=False, default=None)  # immutable
    # factory site-config base — never re-read from env per call

    @property
    def access_token(self) -> str | None:
        """Compatibility alias for ``material`` — never appears in repr."""
        return self.material


_current: ContextVar[DelegatedErpContext | None] = ContextVar(
    "ewcp_delegated_erp_context", default=None
)


class DelegatedErpIdentityError(RuntimeError):
    """The token is invalid or does not match the server binding."""


class DelegatedErpUnavailableError(RuntimeError):
    """Frappe identity could not be checked because the service is unavailable."""


class DelegatedErpRedirectDenied(RuntimeError):
    """CONTRACT_V4 §1.5 dedicated 3xx guard-class denial — surfaces as fixed
    503 delegated_erp_unavailable at both routes; never the 502 transport
    class and never a raw 3xx status."""


@contextmanager
def delegated_erp_call(
    access_token: str | None = None,
    *,
    auth_kind: str | None = None,
    material: str | None = None,
    site: str | None = None,
    request_base: str | None = None,
    expected_frappe_user: str | None = None,
    tenant_id: str | None = None,
    actor: str | None = None,
    workrun_id: str | None = None,
) -> Iterator[None]:
    """Mark an individual ERP operation and scope its bearer to this call.

    ``access_token`` is the legacy positional for ``material``."""
    context = DelegatedErpContext(
        auth_kind=auth_kind,
        material=material if material is not None else access_token,
        expected_frappe_user=expected_frappe_user,
        tenant_id=tenant_id,
        actor=actor,
        workrun_id=workrun_id,
        site=site,
        request_base=request_base,
    )
    token: Token[DelegatedErpContext | None] = _current.set(context)
    try:
        yield
    finally:
        _current.reset(token)


def current_delegated_erp_context() -> DelegatedErpContext | None:
    return _current.get()


def verify_delegated_erp_identity(
    http: httpx.Client,
    *,
    base_url: str,
    context: DelegatedErpContext,
    headers: dict[str, str],
) -> str:
    """Verify the token subject at Frappe and emit a token-free K audit row."""
    if not context.material or not context.expected_frappe_user:
        raise RuntimeError("delegated Frappe identity binding is incomplete")
    verification_request_id = uuid.uuid4().hex
    verification_headers = {
        **headers,
        "X-Frappe-Request-Id": verification_request_id,
    }
    try:
        # §1.5: per-request redirect pin wins over any injected client
        # default; a 3xx is the dedicated guard-class denial, not the
        # 502 transport class.
        response = http.get(
            f"{base_url.rstrip('/')}/api/method/frappe.auth.get_logged_user",
            headers=verification_headers,
            follow_redirects=False,
        )
        if 300 <= response.status_code < 400:
            raise DelegatedErpRedirectDenied(
                "delegated Frappe identity check was redirected"
            )
        response.raise_for_status()
        payload = response.json()
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code in {401, 403}:
            raise DelegatedErpIdentityError("Frappe rejected the delegated identity") from exc
        raise DelegatedErpUnavailableError("Frappe identity verification failed") from exc
    except (httpx.HTTPError, ValueError) as exc:
        raise DelegatedErpUnavailableError("Frappe identity verification failed") from exc
    actual = payload.get("message") if isinstance(payload, dict) else None
    if not isinstance(actual, str) or actual == "Guest":
        raise DelegatedErpIdentityError("Frappe did not return an authenticated delegated user")
    if actual != context.expected_frappe_user:
        raise DelegatedErpIdentityError("delegated Frappe identity does not match its server binding")
    logging.getLogger("ewcp.erp_delegation").info(
        "delegated_erp_identity_verified tenant=%s frappe_identity_request_id=%s workrun=%s",
        context.tenant_id,
        verification_request_id,
        context.workrun_id,
    )
    return actual
