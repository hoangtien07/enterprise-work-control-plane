"""R5-05 artifact release gate — the mechanism slice.

A governed artifact may carry a `release` disposition: `none` (no
gate declared — general/non-finance outputs carry NO ceremony), or a
declared policy (required named checks + policy_version) that must be
satisfied before `release` may succeed.

Invariants:

- Binding is by CONTENT HASH — `(tenant_id, artifact_sha)` keys the
  row; an edit produces a different sha and therefore a fresh `none`
  state. Approval/checks can never be re-attributed to altered bytes.
- A release binds artifact_sha + policy_version + approver principal +
  the check evidence that satisfied the gate; `edit invalidates
  disposition` falls out of content addressing, not bookkeeping.
- Missing or failed required checks block release deterministically
  (409 `release_checks_unsatisfied`); releasing an artifact with no
  declared policy is `release_policy_absent` (fail-closed — a caller
  cannot mint an approved label without an operator-declared gate).
- The kernel decides nothing about WHICH checks are required — the
  policy declaration is operator/tenant input (finance profile), not
  a kernel decision.

No retention duration, no reliance semantics beyond the recorded
disposition, no domain claims — mechanism only.
"""

from __future__ import annotations

import re
from typing import Any, Mapping

_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")
_MAX_CHECKS = 50

RELEASE_NONE = "none"  # no gate declared for this artifact
RELEASE_PENDING = "pending"  # gate declared, not yet released
RELEASE_RELEASED = "released"  # gate satisfied + release recorded


class ReleaseGateError(Exception):
    """Stable fail-closed error for the API envelope."""

    def __init__(self, code: str, message: str, status: int = 422) -> None:
        super().__init__(message)
        self.code = code
        self.status = status


def validate_sha(value: Any) -> str:
    if not isinstance(value, str) or not _SHA256_RE.match(value):
        raise ReleaseGateError(
            "schema_invalid",
            "artifact sha must be a lowercase sha256 hex string",
        )
    return value


def _check_name(value: Any, field: str) -> str:
    if not isinstance(value, str) or not _NAME_RE.match(value):
        raise ReleaseGateError(
            "schema_invalid",
            f"{field} must match {_NAME_RE.pattern!r}",
        )
    return value


def validate_release_policy(raw: Any) -> dict[str, Any]:
    """Declare the gate for one artifact — required check names +
    policy_version. Re-declaring on a PENDING row replaces the policy
    AND clears prior check results; on a released row it is rejected
    (release_sealed) — a new policy binds a new artifact revision."""
    if not isinstance(raw, Mapping):
        raise ReleaseGateError(
            "schema_invalid", "release policy must be an object"
        )
    extra = set(raw) - {"required_checks", "policy_version"}
    if extra:
        raise ReleaseGateError(
            "schema_invalid",
            f"release policy carries undeclared fields: {sorted(extra)}",
        )
    checks = raw.get("required_checks")
    if (
        not isinstance(checks, list)
        or not checks
        or len(checks) > _MAX_CHECKS
        or not all(isinstance(c, str) for c in checks)
        or len(set(checks)) != len(checks)
    ):
        raise ReleaseGateError(
            "schema_invalid",
            "required_checks must be a non-empty deduplicated string "
            "array of at most 50 entries",
        )
    names = [_check_name(c, "required_checks[]") for c in checks]
    pv = raw.get("policy_version")
    if not isinstance(pv, str) or not pv.strip() or len(pv.strip()) > 128:
        raise ReleaseGateError(
            "schema_invalid",
            "policy_version must be a non-empty string of at most "
            "128 characters",
        )
    return {"required_checks": names, "policy_version": pv.strip()}


def validate_check_record(raw: Any) -> dict[str, Any]:
    """One check result appended to the gate evidence — `{name,
    passed, verifier}`. `verifier` identifies the check producer
    (never trusted for authority — the RELEASE principal is the
    authenticator's actor)."""
    if not isinstance(raw, Mapping):
        raise ReleaseGateError(
            "schema_invalid", "check record must be an object"
        )
    extra = set(raw) - {"name", "passed", "verifier"}
    if extra:
        raise ReleaseGateError(
            "schema_invalid",
            f"check record carries undeclared fields: {sorted(extra)}",
        )
    name = _check_name(raw.get("name"), "name")
    passed = raw.get("passed")
    if not isinstance(passed, bool):
        raise ReleaseGateError(
            "schema_invalid", "passed must be a bool"
        )
    verifier = raw.get("verifier")
    if (
        not isinstance(verifier, str)
        or not verifier.strip()
        or len(verifier.strip()) > 256
    ):
        raise ReleaseGateError(
            "schema_invalid",
            "verifier must be a non-empty string of at most 256 "
            "characters",
        )
    return {
        "name": name,
        "passed": passed,
        "verifier": verifier.strip(),
    }


def unsatisfied(policy: Mapping[str, Any], checks: list[dict]) -> list[str]:
    """Required names lacking a passing check — the release gate's
    deny list. Latest record per name wins."""
    latest: dict[str, bool] = {}
    for c in checks:
        latest[c["name"]] = bool(c["passed"])
    return [
        name
        for name in policy["required_checks"]
        if not latest.get(name, False)
    ]


def release_view(row: Mapping[str, Any] | None) -> dict[str, Any]:
    """The wire view — `none` when the artifact never got a gate. The
    release binding is read ONLY from the immutable released_* columns
    so a later policy re-declare can never repoint it."""
    if row is None:
        return {"status": RELEASE_NONE}
    view: dict[str, Any] = {
        "status": row["status"],
        "policy_version": row["policy_version"],
        "required_checks": row["required_checks"],
        "checks": row["checks"],
        "updated_at": row["updated_at"],
    }
    if row["status"] == RELEASE_RELEASED:
        view["release"] = {
            "policy_version": row["released_policy_version"],
            "checks": row["released_checks"],
            "released_by": row["released_by"],
            "released_at": row["released_at"],
        }
    return view
