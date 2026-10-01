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
    """An end-state assertion: name + measured result + evidence binding.

    `validator_ref` names the check implementation (e.g. "recon:v1") and
    `evidence_hash` pins the artifact/state it measured — both are sealed
    into the manifest so a check can't be re-labeled after the fact.
    """

    name: str
    result: CheckResult
    detail: str = ""
    validator_ref: str | None = None
    evidence_hash: str | None = None


@dataclass(frozen=True)
class VerificationManifest:
    """Tier 3: sealed canonical record that verification ran and passed."""

    workrun_id: str
    checks: tuple[StateCheck, ...]
    manifest_hash: str

    @classmethod
    def seal(cls, workrun_id: str, checks: list[StateCheck]) -> "VerificationManifest":
        """Build the manifest; raise VerificationFailed if empty or any check
        failed — a verified claim requires measured evidence, and a failing
        outcome must not produce a sealed manifest."""
        if not checks:
            raise VerificationFailed("cannot seal a manifest with zero checks")
        failed = [c.name for c in checks if c.result is CheckResult.FAIL]
        if failed:
            raise VerificationFailed(f"state checks failed: {failed}")
        canonical = json.dumps(
            {"workrun_id": workrun_id,
             "checks": [[c.name, c.result.value, c.detail,
                         c.validator_ref, c.evidence_hash] for c in checks]},
            sort_keys=True, separators=(",", ":"),
        )
        return cls(
            workrun_id=workrun_id,
            checks=tuple(checks),
            manifest_hash=hashlib.sha256(canonical.encode()).hexdigest(),
        )
