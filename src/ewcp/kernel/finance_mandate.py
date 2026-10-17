"""Kernel-side admission for narrowly scoped consequential actions.

Mandate records are supplied by a trusted policy adapter. Callers can only
reference a record; this module has no operation that creates or widens one.
"""

from __future__ import annotations

import math
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any


class MandateError(Exception):
    """Stable fail-closed policy error suitable for an API error envelope."""

    def __init__(self, code: str, message: str, status: int = 403) -> None:
        super().__init__(message)
        self.code = code
        self.status = status


@dataclass(frozen=True)
class StaleMandateVersion:
    """Trusted resolver result for a known mandate ID with a stale version.

    Resolvers must perform tenant-scoped lookup and return this only when the
    caller is authorized to learn that the ID exists. Unknown and
    cross-tenant IDs must remain indistinguishable as ``None``.
    """


MandateResolver = Callable[
    [str, str, str], Mapping[str, Any] | StaleMandateVersion | None
]
_RECORD_FIELDS = frozenset(
    {
        "tenant_id",
        "subject",
        "action_types",
        "capability_ids",
        "companies",
        "suppliers",
        "not_before",
        "expires_at",
        "revoked_at",
        "brief_revision",
    }
)


def _timestamp(value: Any, field: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise MandateError("mandate_invalid", f"mandate {field} is invalid")
    result = float(value)
    if not math.isfinite(result):
        raise MandateError("mandate_invalid", f"mandate {field} is invalid")
    return result


def _string_set(record: Mapping[str, Any], field: str) -> set[str]:
    values = record.get(field)
    if (
        not isinstance(values, list)
        or not values
        or any(not isinstance(value, str) or not value for value in values)
        or len(set(values)) != len(values)
    ):
        raise MandateError("mandate_invalid", f"mandate {field} is invalid")
    return set(values)


def authorize_financial_action(
    action: Mapping[str, Any],
    resolve: MandateResolver | None,
    *,
    now: float | None = None,
) -> dict[str, str]:
    """Resolve and check a caller reference against current kernel policy.

    The returned reference is safe to keep in the payload. Re-run this check
    at approval and immediately before dispatch so revocation and expiry take
    effect for in-flight proposals.
    """
    now = time.time() if now is None else now
    ref = action.get("mandate")
    if not isinstance(ref, Mapping) or set(ref) != {"id", "version"}:
        raise MandateError(
            "mandate_required", "a mandate id and version are required", 422
        )
    mandate_id, version = ref.get("id"), ref.get("version")
    if not all(isinstance(value, str) and value for value in (mandate_id, version)):
        raise MandateError("schema_invalid", "mandate id/version must be non-empty strings", 422)
    if resolve is None:
        raise MandateError(
            "mandate_policy_unavailable", "no trusted mandate policy is configured", 503
        )
    try:
        record = resolve(action.get("tenant_id"), mandate_id, version)
    except Exception as exc:
        raise MandateError(
            "mandate_policy_unavailable", "trusted mandate policy lookup failed", 503
        ) from exc
    if record is None:
        raise MandateError("mandate_invalid", "mandate is unknown")
    if isinstance(record, StaleMandateVersion):
        raise MandateError(
            "mandate_version_stale",
            "mandate version is superseded; propose again with the current version",
            409,
        )
    if not isinstance(record, Mapping) or set(record) != _RECORD_FIELDS:
        raise MandateError("mandate_invalid", "trusted mandate record is malformed")

    tenant = action.get("tenant_id")
    if record.get("tenant_id") != tenant:
        # Do not let a mis-scoped resolver distinguish another tenant's ID.
        raise MandateError("mandate_invalid", "mandate is unknown")
    if record.get("subject") != action.get("requester"):
        raise MandateError("mandate_scope_denied", "mandate does not authorize this principal")
    if action.get("action_type") not in _string_set(record, "action_types"):
        raise MandateError("mandate_scope_denied", "mandate does not authorize this action")
    if action.get("capability_id") not in _string_set(record, "capability_ids"):
        raise MandateError("mandate_scope_denied", "mandate does not authorize this capability")
    if action.get("company") not in _string_set(record, "companies"):
        raise MandateError("mandate_scope_denied", "mandate does not authorize this company")
    if action.get("supplier") not in _string_set(record, "suppliers"):
        raise MandateError("mandate_scope_denied", "mandate does not authorize this supplier")

    not_before = _timestamp(record.get("not_before"), "not_before")
    expires_at = _timestamp(record.get("expires_at"), "expires_at")
    revoked_at = record.get("revoked_at")
    if revoked_at is not None and _timestamp(revoked_at, "revoked_at") <= now:
        raise MandateError("mandate_revoked", "mandate has been revoked")
    if now < not_before:
        raise MandateError("mandate_invalid", "mandate is not active yet")
    if now >= expires_at:
        raise MandateError("mandate_expired", "mandate has expired")
    bound_brief = record.get("brief_revision")
    if bound_brief is not None and bound_brief != action.get("brief_revision"):
        raise MandateError("brief_revision_stale", "brief revision is outside mandate scope", 409)
    return {"id": mandate_id, "version": version}
