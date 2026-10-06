"""Capability Gateway (L3) — prevention > proof.

Every action an execution wants to take passes through the gateway.
No grant -> deny. Expired/mismatched grant -> deny. The gateway fails
*closed*: an error in checking means denied, not allowed.

Grants are scoped capabilities: (verb, resource_pattern) pairs, minted
only by GrantIssuer and bound to a workrun_id (founder Q9). Writes go
through keyed serialization — a conflict key per protected resource —
not a global mutex.

Resource grammar: slash-separated segments, no `..`, `.`, empty
segments, backslashes, or wildcards — wildcards belong to grant
patterns, never to a requested resource (M-J canonicalization).
"""

from __future__ import annotations

import contextlib
import fnmatch
import threading
import time
from dataclasses import dataclass
from typing import Iterator

from .errors import CapabilityDenied

_VALID_SEGMENT_CHARS = set("*?\\")


def _canonical_resource(resource: str) -> str:
    """Normalize and validate a requested resource path. Reject anything
    that could escape the scope grammar — traversal fails closed."""
    if not isinstance(resource, str) or not resource:
        raise CapabilityDenied("resource must be a non-empty string")
    if any(c in _VALID_SEGMENT_CHARS for c in resource):
        raise CapabilityDenied(f"illegal characters in resource {resource!r}")
    parts = resource.split("/")
    if any(p in ("", ".", "..") for p in parts):
        raise CapabilityDenied(f"illegal resource path {resource!r}")
    return "/".join(parts)


@dataclass(frozen=True)
class CapabilityGrant:
    """Scoped authority lease issued to a WorkRun attempt.

    The identity is (workrun_id, attempt_id, tenant_id) — never
    task_id: a TaskRequest is the user's ask, the WorkRun/attempt is
    the kernel-side execution identity the lease actually authorizes.
    """

    scopes: frozenset[tuple[str, str]]  # {(verb, resource_pattern)}
    expires_at: float  # unix seconds; expired grants deny
    workrun_id: str = ""
    attempt_id: str = ""
    tenant_id: str = ""

    def allows(self, verb: str, resource: str) -> bool:
        if time.time() >= self.expires_at:
            return False
        try:
            resource = _canonical_resource(resource)
        except CapabilityDenied:
            return False
        return any(
            v == verb and fnmatch.fnmatchcase(resource, pat)
            for v, pat in self.scopes
        )


class GrantIssuer:
    """The only sanctioned mint for CapabilityGrant (kernel-side, Q9).

    Every grant is bound to a workrun_id and has finite expiry.
    Wildcard resource scopes are restricted to read-only verbs.
    """

    READ_ONLY_VERBS = frozenset({"read", "list", "get"})

    def issue(
        self,
        workrun_id: str,
        scopes: set[tuple[str, str]],
        ttl_s: float,
        *,
        attempt_id: str = "",
        tenant_id: str = "",
    ) -> CapabilityGrant:
        if not workrun_id:
            raise ValueError("grants must bind a workrun_id")
        if ttl_s <= 0:
            raise ValueError("grant ttl must be positive — no infinite grants")
        for verb, pattern in scopes:
            if pattern == "*" and verb not in self.READ_ONLY_VERBS:
                raise ValueError(
                    f"wildcard resource '*' is only valid on read-only verbs, "
                    f"not {verb!r}"
                )
        return CapabilityGrant(
            scopes=frozenset(scopes),
            expires_at=time.time() + ttl_s,
            workrun_id=workrun_id,
            attempt_id=attempt_id,
            tenant_id=tenant_id,
        )


class CapabilityGateway:
    """Single choke point for all side-effecting actions."""

    def __init__(self, locks: KeyedWriteLocks | None = None) -> None:
        self._locks = locks or KeyedWriteLocks()

    def check(
        self,
        grant: CapabilityGrant | None,
        verb: str,
        resource: str,
        workrun_id: str | None = None,
        *,
        attempt_id: str | None = None,
        tenant_id: str | None = None,
    ) -> str:
        """Raise CapabilityDenied unless grant covers (verb, resource) for
        this identity. Fail-closed: missing grant, bad resource, bound-grant
        mismatch on ANY bound field (workrun/attempt/tenant), or any check
        error -> deny. Returns the canonical resource on success."""
        try:
            canon = _canonical_resource(resource)
            if grant is None:
                raise CapabilityDenied(f"no grant for {verb} on {resource!r}")
            for bound, actual, what in (
                (grant.workrun_id, workrun_id, "workrun"),
                (grant.attempt_id, attempt_id, "attempt"),
                (grant.tenant_id, tenant_id, "tenant"),
            ):
                if bound:
                    if actual is None:
                        raise CapabilityDenied(
                            f"grant bound to a {what} used without "
                            f"{what} context"
                        )
                    if bound != actual:
                        raise CapabilityDenied(
                            f"grant bound to {what} {bound}, not {actual}"
                        )
            if not grant.allows(verb, canon):
                raise CapabilityDenied(f"no capability: {verb} on {resource!r}")
            return canon
        except CapabilityDenied:
            raise
        except Exception as exc:  # any check error -> closed
            raise CapabilityDenied(f"gateway check failed: {exc}") from exc

    @contextlib.contextmanager
    def write_guard(
        self,
        grant: CapabilityGrant | None,
        resource: str,
        workrun_id: str | None = None,
        *,
        attempt_id: str | None = None,
        tenant_id: str | None = None,
    ) -> Iterator[None]:
        """Serialize a write on the resource's conflict key while enforcing
        the capability check inside the lock (M-I wiring: keyed writes,
        not a global mutex)."""
        canon = _canonical_resource(resource)
        with self._locks.lock_for(canon):
            self.check(
                grant,
                "write",
                canon,
                workrun_id=workrun_id,
                attempt_id=attempt_id,
                tenant_id=tenant_id,
            )
            yield


class KeyedWriteLocks:
    """Serialize writes per conflict-key; unrelated keys run in parallel.

    NOT a global mutex — two tenants' invoices are different keys.
    """

    def __init__(self) -> None:
        self._locks: dict[str, threading.Lock] = {}
        self._guard = threading.Lock()

    def lock_for(self, conflict_key: str) -> threading.Lock:
        with self._guard:
            return self._locks.setdefault(conflict_key, threading.Lock())

    @staticmethod
    def conflict_key(resource: str) -> str:
        """Partition writes by the protected resource identity."""
        return resource
