"""Capability Gateway (L3) — prevention > proof.

Every action an execution wants to take passes through the gateway.
No grant -> deny. Expired/mismatched grant -> deny. The gateway fails
*closed*: an error in checking means denied, not allowed.

Grants are scoped capabilities: (verb, resource_pattern) pairs. Writes go
through keyed serialization — a conflict key per protected resource —
not a global mutex.
"""

from __future__ import annotations

import fnmatch
import threading
import time
from dataclasses import dataclass, field

from .errors import CapabilityDenied


@dataclass(frozen=True)
class CapabilityGrant:
    """Scoped authority lease issued to a WorkRun."""

    scopes: frozenset[tuple[str, str]]  # {(verb, resource_pattern)}
    expires_at: float  # unix seconds; expired grants deny
    workrun_id: str = ""

    def allows(self, verb: str, resource: str) -> bool:
        if time.time() >= self.expires_at:
            return False
        return any(
            v == verb and fnmatch.fnmatchcase(resource, pat)
            for v, pat in self.scopes
        )


class CapabilityGateway:
    """Single choke point for all side-effecting actions."""

    def check(self, grant: CapabilityGrant | None, verb: str, resource: str) -> None:
        """Raise CapabilityDenied unless grant covers (verb, resource).
        Fail-closed: missing grant or check error -> deny."""
        try:
            if grant is None or not grant.allows(verb, resource):
                raise CapabilityDenied(f"no capability: {verb} on {resource!r}")
        except CapabilityDenied:
            raise
        except Exception as exc:  # any check error -> closed
            raise CapabilityDenied(f"gateway check failed: {exc}") from exc


class KeyedWriteLocks:
    """Serialize writes per conflict-key; unrelated keys run in parallel.

    M-0 status: claimed, unwired — nothing in the kernel acquires these
    locks yet, and ``conflict_key`` is the identity function (no real
    partition semantics). Wired into the gateway write-path (or removed)
    at M-0.5 — see docs/NEXT.md item 11.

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
