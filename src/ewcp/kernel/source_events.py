"""Durable tenant-scoped source-state events (R2-07).

Authoritative source grants emit state decisions (revocation, reuse
denial/allowance, retention disposition). The kernel records them in an
append-only durable log, assigns a monotonic ingest ``seq`` — the replay
cursor consumers resume from — and derives a tombstone index used to
deny new governed writes that still reference a denied source.

Boundary: the kernel records events; it does not choose retention
durations, legal holds, or audit exceptions — the emitting policy
carries ``policy_id``/``policy_version``/``reason_code`` provenance, and
``purge_content_retain_audit`` here means deny-use semantics only. The
destructive act itself is a separate policy-driven operation.
"""

from __future__ import annotations

import math
from typing import Any, Mapping

from .proposed_action import canonical_json

SOURCE_EVENT_VERSION = "1"

#: Dispositions a source-state event may carry. ``hold`` records a
#: decision without granting or denying reuse; ``allow_reuse`` lifts a
#: prior denial; ``deny_reuse`` and ``purge_content_retain_audit`` are
#: tombstone (deny-use) states for the source identity.
DISPOSITIONS = frozenset(
    {"hold", "allow_reuse", "deny_reuse", "purge_content_retain_audit"}
)
DENY_USE_DISPOSITIONS = frozenset({"deny_reuse", "purge_content_retain_audit"})

_MAX_EVENT_ID = 255
_MAX_NAME = 255
_MAX_NOTE = 1024


class SourceEventError(Exception):
    """Stable fail-closed error suitable for the API envelope."""

    def __init__(self, code: str, message: str, status: int = 422) -> None:
        super().__init__(message)
        self.code = code
        self.status = status


def _nonempty_str(value: Any, field: str, max_len: int = _MAX_NAME) -> str:
    if (
        not isinstance(value, str)
        or not value.strip()
        or len(value) > max_len
    ):
        raise SourceEventError(
            "schema_invalid",
            f"{field} must be a non-empty string of at most {max_len} chars",
        )
    # Identity components are stored in their canonical stripped form —
    # the tombstone lookup is an exact match, so padding whitespace must
    # not produce a distinct (missed) identity.
    return value.strip()


def validate_source_event(raw: Any, tenant: str) -> dict[str, Any]:
    """Validate and normalize a source-state event for `tenant`.

    The normalized dict is what gets persisted and fingerprint-compared
    on replay: event identity is (tenant_id, event_id) and a replayed
    event must canonicalize byte-identically or it conflicts.
    """
    if not isinstance(raw, Mapping):
        raise SourceEventError("schema_invalid", "event must be a JSON object")
    version = raw.get("version")
    if version != SOURCE_EVENT_VERSION:
        raise SourceEventError(
            "unsupported_version",
            f"event version {version!r} unsupported "
            f"(this kernel speaks {SOURCE_EVENT_VERSION!r})",
            status=409,
        )
    event_id = _nonempty_str(raw.get("event_id"), "event_id", _MAX_EVENT_ID)
    declared_tenant = raw.get("tenant_id")
    if declared_tenant != tenant:
        raise SourceEventError(
            "tenant_mismatch",
            "event tenant_id does not match the authenticated key",
            status=403,
        )
    source = raw.get("source")
    if not isinstance(source, Mapping) or set(source) != {
        "namespace",
        "native_id",
    }:
        raise SourceEventError(
            "schema_invalid",
            "source must be an object of exactly {namespace, native_id}",
        )
    namespace = _nonempty_str(source.get("namespace"), "source.namespace")
    native_id = _nonempty_str(source.get("native_id"), "source.native_id")
    disposition = raw.get("disposition")
    if disposition not in DISPOSITIONS:
        raise SourceEventError(
            "schema_invalid",
            f"disposition must be one of {sorted(DISPOSITIONS)}",
        )
    policy = raw.get("policy")
    if not isinstance(policy, Mapping) or set(policy) != {
        "policy_id",
        "policy_version",
        "reason_code",
    }:
        raise SourceEventError(
            "schema_invalid",
            "policy must be an object of exactly "
            "{policy_id, policy_version, reason_code}",
        )
    norm_policy = {
        field: _nonempty_str(policy.get(field), f"policy.{field}")
        for field in ("policy_id", "policy_version", "reason_code")
    }
    emitted_at = raw.get("emitted_at")
    if isinstance(emitted_at, bool) or not isinstance(
        emitted_at, (int, float)
    ):
        raise SourceEventError(
            "schema_invalid", "emitted_at must be a finite number"
        )
    emitted_at = float(emitted_at)
    if not math.isfinite(emitted_at):
        raise SourceEventError(
            "schema_invalid", "emitted_at must be a finite number"
        )
    note = raw.get("note")
    if note is not None:
        note = _nonempty_str(note, "note", _MAX_NOTE)
    extra = set(raw) - {
        "version",
        "event_id",
        "tenant_id",
        "source",
        "disposition",
        "policy",
        "emitted_at",
        "note",
    }
    if extra:
        raise SourceEventError(
            "schema_invalid",
            f"event carries undeclared fields: {sorted(extra)}",
        )
    event: dict[str, Any] = {
        "version": version,
        "event_id": event_id,
        "tenant_id": declared_tenant,
        "source": {"namespace": namespace, "native_id": native_id},
        "disposition": disposition,
        "policy": norm_policy,
        "emitted_at": emitted_at,
    }
    if note is not None:
        event["note"] = note
    return event


def event_fingerprint(event: Mapping[str, Any]) -> str:
    """Canonical replay-comparison form — the normalized event only;
    ingest bookkeeping (seq, recorded_at) never enters it."""
    return canonical_json(dict(event))


def event_view(row: Mapping[str, Any]) -> dict[str, Any]:
    """Wire view of a stored event row (feed + ingest responses)."""
    payload = dict(row["payload"])
    return {
        "seq": row["seq"],
        "recorded_at": row["recorded_at"],
        **payload,
    }
