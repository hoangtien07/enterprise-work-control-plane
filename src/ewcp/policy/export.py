"""DataExportPolicy — telemetry egress seam (Q5 debt, M-1 design).

Founder constraint: business data stays at the enterprise — it never
egresses. Correction/telemetry data (HumanDecision, check results,
timings) MAY egress to the founder for product improvement — but only
with explicit per-tenant consent and only after anonymization.

This seam is deliberately narrow: an allowlist of telemetry fields, a
fail-closed consent map, and a scrub that proves nothing else leaves.
Egress transport is out of scope here — callers do the actual send.
"""
from __future__ import annotations

from dataclasses import dataclass, field

# What telemetry may leave — allowlist, never business fields.
_TELEMETRY_FIELDS = {
    "workrun_id", "tenant_id", "outcome_type", "status", "mode",
    "checks", "manifest_hash", "decision", "decided_by",
    "created_at", "decided_at", "attempt_count", "validator_ref",
    "error_class",
}


@dataclass
class DataExportPolicy:
    """Per-tenant consent for telemetry egress. Fail-closed: no consent
    recorded means nothing leaves."""

    consent: dict[str, bool] = field(default_factory=dict)

    def egress_allowed(self, tenant_id: str) -> bool:
        return bool(self.consent.get(tenant_id, False))

    def prepare_export(self, tenant_id: str, record: dict) -> dict:
        """Return an egress-safe telemetry record or raise PermissionError.

        Allowlist-scrub: only known-telemetry keys survive — invoice
        content, parties, amounts, file paths, and anything else is
        stripped, by construction not by regex.
        """
        if not self.egress_allowed(tenant_id):
            raise PermissionError(
                f"tenant {tenant_id!r} has not consented to telemetry export"
            )
        return {k: v for k, v in record.items() if k in _TELEMETRY_FIELDS}
