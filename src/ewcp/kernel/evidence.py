"""Evidence tiers — verify end-state, never trust self-report.

Tiers escalate: what an attempt *says* happened (receipt) < what it left
behind (bundle) < what an independent check measured (manifest). Only the
manifest closes a governed WorkRun.
"""

from __future__ import annotations

import hashlib
import hmac
import json
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path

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
    """Tier 3: sealed canonical record that verification ran and passed.

    `manifest_hash` is integrity (content did not change); `seal` is
    authenticity — an HMAC-SHA256 of the hash under the deploy's seal key,
    so a manifest built by anyone but this service cannot pass verify."""

    workrun_id: str
    checks: tuple[StateCheck, ...]
    manifest_hash: str
    seal: str | None = None
    # which seal key produced `seal` — rotation bookkeeping only
    # (M-EA5): advisory header metadata, deliberately NOT covered by
    # manifest_hash and NOT bound into the seal input, so manifests
    # sealed before key ids existed verify identically. See
    # docs/ops/SEAL_KEY_ROTATION.md.
    key_id: str | None = None
    # declared output digests (deliverable_id/kind/sha256) — the manifest
    # is the binding record for what the run produced, so these are part
    # of manifest_hash: substituting an artifact in an evidence export
    # breaks both the hash and the seal
    deliverables: tuple[dict, ...] = ()

    @classmethod
    def create(
        cls,
        workrun_id: str,
        checks: list[StateCheck],
        deliverables: tuple = (),
        seal_key: bytes | None = None,
        seal_key_id: str | None = None,
    ) -> "VerificationManifest":
        """Build the manifest; raise VerificationFailed if empty or any check
        failed — a verified claim requires measured evidence, and a failing
        outcome must not produce a sealed manifest."""
        if not checks:
            raise VerificationFailed("cannot seal a manifest with zero checks")
        failed = [c.name for c in checks if c.result is CheckResult.FAIL]
        if failed:
            raise VerificationFailed(f"state checks failed: {failed}")
        dels = [
            {
                "deliverable_id": getattr(d, "deliverable_id", None)
                or d["deliverable_id"],
                "kind": getattr(d, "kind", None) or d["kind"],
                "sha256": getattr(d, "sha256", None) or d["sha256"],
                # name pins the verify display: name-match + sha-mismatch
                # reads as tampered, not missing
                "name": Path(getattr(d, "uri", "") or "").name
                or getattr(d, "deliverable_id", None) or d["deliverable_id"],
            }
            for d in deliverables
        ]
        dels.sort(key=lambda d: d["deliverable_id"])
        canonical = json.dumps(
            {"workrun_id": workrun_id,
             "checks": [[c.name, c.result.value, c.detail,
                         c.validator_ref, c.evidence_hash] for c in checks],
             "deliverables": [
                 [d["deliverable_id"], d["kind"], d["sha256"]]
                 for d in dels
             ]},
            sort_keys=True, separators=(",", ":"),
        )
        m_hash = hashlib.sha256(canonical.encode()).hexdigest()
        return cls(
            workrun_id=workrun_id,
            checks=tuple(checks),
            manifest_hash=m_hash,
            seal=compute_seal(m_hash, seal_key),
            # an unsigned manifest cannot claim a signing key
            key_id=seal_key_id if seal_key is not None else None,
            deliverables=tuple(dels),
        )


def compute_seal(manifest_hash: str, seal_key: bytes | None) -> str | None:
    """HMAC-SHA256 over the manifest hash. None when no key configured
    (dev mode) — verify then treats authenticity as unprovable."""
    if seal_key is None:
        return None
    return hmac.new(seal_key, manifest_hash.encode(), hashlib.sha256).hexdigest()
