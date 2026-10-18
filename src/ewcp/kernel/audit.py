"""R5-06 audit lineage — the mechanism slice.

An append-only, per-tenant, hash-chained `audit_events` log records the
auditable TRANSITIONS of the governed surface: run persistence,
decisions, manifest seals, source-event ingest, release-gate
transitions, budget admissions, and retention purges. Each event
carries a `subject_digest` — a content hash of the evidence row it
attests — so the integrity check can cross-verify the chain against
the live evidence stores.

What the chain proves (threat model, honest scope):

- Row tamper: editing a decisions/manifests/artifact_releases/
  source_events/budget_admissions row after the fact is detected —
  the recorded digest no longer recomputes to the stored value
  (`altered_subject`).
- Log tamper: editing or re-linking an audit_events row breaks the
  recorded hash (`altered_event`) or the prev_hash link
  (`broken_chain`); deleting a middle row leaves a seq gap
  (`missing_segment`).
- Unattested removal: a purgeable subject (workrun) that disappears
  without a `run_purged` event fails (`unattested_removal`); a
  mandatory spine row that disappears fails (`missing_subject`).

What it does NOT prove: deletion of a TAIL suffix of the chain leaves
no gap — without an external anchor the log cannot distinguish
"chain ended here" from "chain was cut here". `head` is therefore
returned with every integrity report so an operator can anchor it
out-of-band (notarization is out of scope; no claim beyond this
model). An attacker able to rewrite the whole store can rebuild a
consistent chain — the mechanism detects partial/out-of-band edits,
not wholesale replacement.

Payload discipline: events carry refs, digests, versions, principals
and verdict names only — never prompts, intent text, source payloads,
options bodies, secrets or PII. The payload allowlist is enforced by
construction: each emitter passes an explicit field set through the
kind's schema below.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any, Callable, Mapping

GENESIS = "genesis"

# subject types whose evidence rows MUST outlive retention; a missing
# row is an integrity failure
MANDATORY_SUBJECTS = frozenset(
    {"decision", "manifest", "artifact_release", "source_event", "budget_admission"}
)
# subjects whose rows retention legitimately removes — absence must be
# attested by a run_purged event, never silent
PURGEABLE_SUBJECTS = frozenset({"workrun"})

# payload field allowlist per kind — the ONLY data an event may carry.
# Digests, ids, versions, principals, verdict names; nothing else.
PAYLOAD_FIELDS: dict[str, frozenset[str]] = {
    "run_saved": frozenset(
        {"status", "mode", "outcome_type", "task_digest"}
    ),
    "run_verified": frozenset(
        {"status", "mode", "outcome_type", "task_digest"}
    ),
    "outcome_accepted": frozenset({"actor", "via"}),
    "decision_recorded": frozenset(
        {"workrun_id", "kind", "status", "decided_by", "payload_hash"}
    ),
    "manifest_sealed": frozenset(
        {"workrun_id", "manifest_hash", "key_id", "seal_present"}
    ),
    "source_event_ingested": frozenset(
        {"namespace", "native_id", "disposition", "fingerprint"}
    ),
    "release_policy_declared": frozenset(
        {"policy_version", "required_checks"}
    ),
    "release_check_recorded": frozenset(
        {"name", "passed", "verifier", "checks_count"}
    ),
    "release_granted": frozenset(
        {"released_by", "policy_version", "checks_count"}
    ),
    "budget_admitted": frozenset(
        {"execution_run_id", "status", "cap_usd", "reserve_usd"}
    ),
    "admission_settled": frozenset({"execution_run_id", "status"}),
    "admission_released": frozenset({"status"}),
    "admission_expired": frozenset({"status"}),
    "run_purged": frozenset({"purged_tables"}),
}


def canonical_json(obj: Any) -> str:
    """Deterministic JSON — the only encoding digests may cover."""
    return json.dumps(
        obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )


def sha256_hex(data: str | bytes) -> str:
    if isinstance(data, str):
        data = data.encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def compute_event_hash(
    *,
    tenant_id: str,
    seq: int,
    kind: str,
    subject_type: str,
    subject_id: str,
    parent_id: str | None,
    payload: Mapping[str, Any],
    prev_hash: str,
) -> str:
    """The link value: sha256 over the canonical event envelope. Any
    post-hoc edit to a stored field recomputes differently."""
    return sha256_hex(
        canonical_json(
            {
                "tenant_id": tenant_id,
                "seq": seq,
                "kind": kind,
                "subject_type": subject_type,
                "subject_id": subject_id,
                "parent_id": parent_id,
                "payload": dict(payload),
                "prev_hash": prev_hash,
            }
        )
    )


def check_payload(kind: str, payload: Mapping[str, Any]) -> None:
    """Emit-side schema: unknown kind or a field outside the allowlist
    is a bug in the emitter — fail loudly at write time rather than
    minting a malformed audit record."""
    fields = PAYLOAD_FIELDS.get(kind)
    if fields is None:
        raise ValueError(f"unknown audit kind {kind!r}")
    extra = set(payload) - fields
    if extra:
        raise ValueError(
            f"audit payload for {kind!r} carries undeclared fields: "
            f"{sorted(extra)}"
        )


# --- subject digests (recomputable from live evidence rows) ---------


def workrun_digest(task_json: str) -> str:
    """Digest over the stored task_json column text — recomputable
    byte-for-byte from the row. Deliberate scope: status/receipt/
    deliverables columns legitimately change between saves and are NOT
    covered — run-row edits of those fields are outside tamper
    evidence (the sealed manifest is the attested readback); the
    workrun subject exists for removal attestation."""
    return sha256_hex(task_json)


def decision_digest(row: Mapping[str, Any]) -> str:
    return sha256_hex(
        canonical_json(
            {
                "decision_id": row["decision_id"],
                "workrun_id": row["workrun_id"],
                "prompt": row["prompt"],
                "options_json": row["options_json"],
                "status": row["status"],
                "decided_by": row["decided_by"],
                "answer": row["answer"],
                "created_at": row["created_at"],
                "decided_at": row["decided_at"],
                "kind": row["kind"],
                "decider_label": row["decider_label"],
                "payload_hash": row["payload_hash"],
            }
        )
    )


def manifest_digest(row: Mapping[str, Any]) -> str:
    return sha256_hex(
        canonical_json(
            {
                "workrun_id": row["workrun_id"],
                "checks_json": row["checks_json"],
                "manifest_hash": row["manifest_hash"],
                "seal": row["seal"],
                "deliverables_json": row["deliverables_json"],
                "key_id": row["key_id"],
            }
        )
    )


def artifact_release_digest(row: Mapping[str, Any]) -> str:
    return sha256_hex(
        canonical_json(
            {
                "tenant_id": row["tenant_id"],
                "artifact_sha": row["artifact_sha"],
                "status": row["status"],
                "policy_version": row["policy_version"],
                "required_checks_json": row["required_checks_json"],
                "checks_json": row["checks_json"],
                "released_by": row["released_by"],
                "released_at": row["released_at"],
                "released_policy_version": row["released_policy_version"],
                "released_checks_json": row["released_checks_json"],
                "updated_at": row["updated_at"],
            }
        )
    )


def source_event_digest(fingerprint: str) -> str:
    """The ingest-time fingerprint already commits the event content;
    reuse it as the subject digest."""
    return fingerprint


def admission_digest(row: Mapping[str, Any]) -> str:
    return sha256_hex(
        canonical_json(
            {
                "admission_id": row["admission_id"],
                "tenant_id": row["tenant_id"],
                "execution_run_id": row["execution_run_id"],
                "reserve_usd": row["reserve_usd"],
                "status": row["status"],
                "created_at": row["created_at"],
                "expires_at": row["expires_at"],
                "settled_usd": row["settled_usd"],
                "settled_tokens": row["settled_tokens"],
                "admission_key": row["admission_key"],
            }
        )
    )


# --- chain + subject verification -----------------------------------

SubjectLookup = Callable[[str, str], Mapping[str, Any] | None]
Digester = Callable[[str, Mapping[str, Any]], str]


def verify_chain(
    events: list[Mapping[str, Any]],
    *,
    subject_lookup: SubjectLookup,
    subject_digest_of: Digester,
    anchored: bool,
) -> dict[str, Any]:
    """Walk one tenant's chain segment.

    `events` must be the tenant's rows ordered by seq. When `anchored`
    is true the window starts at seq 1 and the first row's prev_hash
    must be GENESIS; when false (a mid-chain window) the caller already
    checked the link against the stored predecessor — the first row is
    then trusted as the window's anchor and only its own hash is
    recomputed.

    Subject cross-checks use the NEWEST digest-bearing event per
    subject: legitimate later writes (re-saves, status flips) emit
    fresh events, so the latest recorded digest must equal the live
    row's digest. A `run_purged` event terminates the subject —
    afterwards the workrun row must be absent.
    """
    failures: list[dict[str, Any]] = []
    checked = 0
    prev: Mapping[str, Any] | None = None
    latest: dict[tuple[str, str], tuple[str, int]] = {}
    terminal: dict[tuple[str, str], str] = {}
    for e in events:
        checked += 1
        seq = int(e["seq"])
        if prev is None:
            if anchored and (
                seq != 1 or e["prev_hash"] != GENESIS
            ):
                failures.append(
                    {
                        "kind": "missing_segment",
                        "seq": seq,
                        "detail": "chain does not start at the genesis "
                        "link — rows before the window or the genesis "
                        "row itself are missing",
                    }
                )
        else:
            if seq != int(prev["seq"]) + 1:
                failures.append(
                    {
                        "kind": "missing_segment",
                        "seq": seq,
                        "detail": f"seq gap after {prev['seq']}: "
                        "an audit row was removed",
                    }
                )
            if e["prev_hash"] != prev["event_hash"]:
                failures.append(
                    {
                        "kind": "broken_chain",
                        "seq": seq,
                        "detail": "prev_hash does not match the "
                        "preceding event's hash — the log was "
                        "re-linked",
                    }
                )
        payload = e["payload"]
        recomputed = compute_event_hash(
            tenant_id=e["tenant_id"],
            seq=seq,
            kind=e["kind"],
            subject_type=e["subject_type"],
            subject_id=e["subject_id"],
            parent_id=e["parent_id"],
            payload=payload,
            prev_hash=e["prev_hash"],
        )
        if recomputed != e["event_hash"]:
            failures.append(
                {
                    "kind": "altered_event",
                    "seq": seq,
                    "detail": "stored event fields recompute to a "
                    "different hash — the audit row was edited",
                }
            )
        key = (e["subject_type"], e["subject_id"])
        if e["kind"] == "run_purged":
            terminal[key] = "run_purged"
        elif e.get("subject_digest") is not None:
            latest[key] = (e["subject_digest"], seq)
            terminal.pop(key, None)
        prev = e

    subjects_checked = 0
    for (stype, sid), (digest, at_seq) in sorted(
        latest.items(), key=lambda kv: kv[1][1]
    ):
        subjects_checked += 1
        row = subject_lookup(stype, sid)
        term = terminal.get((stype, sid))
        if row is None:
            if term == "run_purged" and stype in PURGEABLE_SUBJECTS:
                continue  # attested removal — consistent
            if stype in PURGEABLE_SUBJECTS:
                failures.append(
                    {
                        "kind": "unattested_removal",
                        "seq": at_seq,
                        "subject": f"{stype}:{sid}",
                        "detail": "row absent without a retention-purge "
                        "event — a receipt was removed silently",
                    }
                )
            else:
                failures.append(
                    {
                        "kind": "missing_subject",
                        "seq": at_seq,
                        "subject": f"{stype}:{sid}",
                        "detail": "mandatory audit-spine row is absent",
                    }
                )
            continue
        if term == "run_purged":
            failures.append(
                {
                    "kind": "purged_subject_present",
                    "seq": at_seq,
                    "subject": f"{stype}:{sid}",
                    "detail": "row exists after its attested purge — "
                    "history was rewritten",
                }
            )
            continue
        live = subject_digest_of(stype, row)
        if live != digest:
            failures.append(
                {
                    "kind": "altered_subject",
                    "seq": at_seq,
                    "subject": f"{stype}:{sid}",
                    "detail": "evidence row no longer matches the "
                    "digest recorded at write time",
                }
            )

    return {
        "ok": not failures,
        "checked_events": checked,
        "checked_subjects": subjects_checked,
        "failures": failures,
        "head": (
            {
                "seq": int(events[-1]["seq"]),
                "event_hash": events[-1]["event_hash"],
            }
            if events
            else None
        ),
    }
