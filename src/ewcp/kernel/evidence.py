"""Evidence tiers — verify end-state, never trust self-report.

Tiers escalate: what an attempt *says* happened (receipt) < what it left
behind (bundle) < what an independent check measured (manifest). Only the
manifest closes a governed WorkRun.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from enum import Enum

from .errors import VerificationFailed


@dataclass
class ExecutionReceipt:
    """Tier 1: the attempt's own account — logs, IO records. Not trusted."""

    attempt_id: str
    events: list[dict] = field(default_factory=list)


@dataclass
class EvidenceBundle:
    """Tier 2: receipt + artifacts left behind, auditable."""

    receipt: ExecutionReceipt
    deliverable_ids: list[str] = field(default_factory=list)
    traces: list[str] = field(default_factory=list)


class CheckResult(Enum):
    PASS = "pass"
    FAIL = "fail"


@dataclass(frozen=True)
class StateCheck:
    """An end-state assertion: name + measured result (not self-reported)."""

    name: str
    result: CheckResult
    detail: str = ""


@dataclass(frozen=True)
class VerificationManifest:
    """Tier 3: sealed canonical record that verification ran and passed."""

    workrun_id: str
    checks: tuple[StateCheck, ...]
    manifest_hash: str

    @classmethod
    def seal(cls, workrun_id: str, checks: list[StateCheck]) -> "VerificationManifest":
        """Build the manifest; raise VerificationFailed if any check failed —
        a failing outcome must not produce a sealed manifest."""
        failed = [c.name for c in checks if c.result is CheckResult.FAIL]
        if failed:
            raise VerificationFailed(f"state checks failed: {failed}")
        canonical = json.dumps(
            {"workrun_id": workrun_id,
             "checks": [[c.name, c.result.value, c.detail] for c in checks]},
            sort_keys=True, separators=(",", ":"),
        )
        return cls(
            workrun_id=workrun_id,
            checks=tuple(checks),
            manifest_hash=hashlib.sha256(canonical.encode()).hexdigest(),
        )
