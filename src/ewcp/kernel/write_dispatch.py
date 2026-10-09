"""Governed-write dispatch — the thin bridge boundary (plan §5.2/§6).

A write pack calls `execute_governed_write(client, pa)`; the kernel owns
the exactly-once/UNKNOWN reconcile semantics so no pack can get them
wrong:

- the create call carries the approved ProposedAction's
  `idempotency_key` + `payload_hash` — ERP-side the unique index on
  `ewcp_idempotency_key` is the serialization point;
- a transport timeout is AMBIGUOUS — the write may have committed before
  the connection died. Reconcile is read-back by idempotency key, never
  a blind retry: a second create fires ONLY after lookup proves the
  write never landed;
- when read-back itself is unreachable the outcome is `unknown` — the
  honest label (commit status indeterminate at time T), surfaced in the
  run view under `proposed_action.write`. `UNKNOWN` is a reconcile
  outcome label, not a TaskStatus (plan §6, §10).

The `WriteClient` protocol is the seam the ERP-app lane implements over
HTTP (`create_draft_po` whitelisted method + `lookup` via resource GET);
kernel tests drive it with in-process stubs.
"""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Mapping, Protocol


class WriteBridgeError(Exception):
    """Bridge call failed. `code` is the mapped wire error when one is
    known (permission_denied/not_found/schema_invalid/…)."""


class BridgeTimeout(WriteBridgeError):
    """Transport timeout — the request's fate is indeterminate: the
    write may have committed before the connection died, or never
    arrived. Always reconciles by read-back, never assumed either way."""


class WriteRejected(WriteBridgeError):
    """Deterministic ERP-side reject (4xx + mapped error code) — no
    reconcile needed, the write provably did not land."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


class WriteClient(Protocol):
    """The boundary the ERP-app lane implements. Kernel-side wave-1 only
    needs the two calls the contract defines; anything else is the other
    worker's surface."""

    def create(self, payload: dict, *, request_id: str) -> dict:
        """One `create_draft_po` call. `request_id` is a kernel-minted
        hex correlation id the client MUST send as `X-Frappe-Request-Id`
        (plan §6 — ERP-monitor-joinable, recorded in kernel evidence).
        Returns the READ-BACK of the stored row — `{po_name|name,
        docstatus, ewcp_idempotency_key, ewcp_payload_hash, replayed?}`
        — never the request echo. Raises BridgeTimeout on transport
        timeout, WriteRejected on a mapped 4xx."""
        ...

    def lookup(self, key: str) -> dict | None:
        """Read-back by `ewcp_idempotency_key` — the reconcile oracle.
        None = no such row (provably unwritten). Raises WriteBridgeError
        when the lookup itself can't determine state."""
        ...


# Reconcile outcome states — the `write.state` vocabulary stamped into
# the run's proposed_action subtree and echoed on the run view.
WRITE_CREATED = "created"  # the write landed under our key
WRITE_REPLAYED = "replayed"  # a row with our key+hash already existed
WRITE_MISMATCH = "mismatch"  # our key carries a DIFFERENT payload hash
WRITE_REJECTED = "rejected"  # deterministic ERP-side reject
WRITE_UNKNOWN = "unknown"  # commit status indeterminate — operator surface


@dataclass(frozen=True)
class WriteOutcome:
    """The reconcile verdict + the evidence trail the manifest/run view
    carries: every bridge call is an event, so 'two timeouts and a
    missing row' reads exactly that — never a bare 'failed'."""

    state: str
    po_name: str | None = None
    error: str | None = None
    events: tuple[dict, ...] = field(default=())

    def evidence(self) -> dict:
        return {
            "state": self.state,
            "po_name": self.po_name,
            "error": self.error,
            "events": [dict(e) for e in self.events],
        }


def bridge_payload(pa: Mapping[str, Any]) -> dict:
    """What the bridge method receives — the canonical §2.1 payload plus
    `payload_hash` and the bound `decision` subtree
    (`{decision_id, approved_by, approved_at, payload_hash}`). The G1′
    bridge (`ewcp_bridge.write`) reads `decision.approved_by` /
    `decision.payload_hash` from the nested object — the stored
    ProposedAction's shape verbatim, not a flattened projection."""
    from .proposed_action import canonical_payload

    out = dict(canonical_payload(pa))
    out["payload_hash"] = pa.get("payload_hash")
    dec = pa.get("decision")
    if isinstance(dec, Mapping):
        out["decision"] = dict(dec)
    return out


def _row_matches(row: Mapping[str, Any], payload_hash: str) -> bool:
    return row.get("ewcp_payload_hash") == payload_hash


def _row_name(row: Mapping[str, Any]) -> str | None:
    return row.get("po_name") or row.get("name")


def _from_create_response(
    resp: Mapping[str, Any], payload_hash: str, events: list[dict]
) -> WriteOutcome:
    """A committed response — verify the read-back binds OUR hash and
    the row is a draft; a drifted hash or nonzero docstatus is a defect,
    not a success."""
    if resp.get("ewcp_payload_hash", payload_hash) != payload_hash:
        return WriteOutcome(
            WRITE_MISMATCH,
            po_name=_row_name(resp),
            error="idempotency_payload_mismatch",
            events=tuple(events),
        )
    if resp.get("docstatus", 0) != 0:
        # plan §4.4.3 — a nonzero docstatus is a defect alarm
        return WriteOutcome(
            WRITE_REJECTED,
            po_name=_row_name(resp),
            error="non_draft_write",
            events=tuple(events),
        )
    return WriteOutcome(
        WRITE_REPLAYED if resp.get("replayed") else WRITE_CREATED,
        po_name=_row_name(resp),
        events=tuple(events),
    )


def _from_lookup_row(
    row: Mapping[str, Any] | None, payload_hash: str, events: list[dict]
) -> WriteOutcome | None:
    """Reconcile-by-key result: row found → done-or-mismatch; None →
    provably absent (caller may retry safely)."""
    if row is None:
        return None
    if _row_matches(row, payload_hash):
        return WriteOutcome(
            WRITE_REPLAYED, po_name=_row_name(row), events=tuple(events)
        )
    return WriteOutcome(
        WRITE_MISMATCH,
        po_name=_row_name(row),
        error="idempotency_payload_mismatch",
        events=tuple(events),
    )


def execute_governed_write(
    client: WriteClient, pa: Mapping[str, Any], *, now=time.time
) -> WriteOutcome:
    """Drive one governed write through its exactly-once protocol.

    Retry rule (plan §6 — the 'no blind retry' invariant): a second
    `create` fires ONLY after `lookup` proves no row carries the
    idempotency key. When lookup cannot decide, the outcome is
    `unknown` with the attempt evidence — a blind retry is technically
    unique-index-safe but would hide the ambiguity and interleave with
    a concurrent reconciler.
    """
    payload = bridge_payload(pa)
    key = pa["idempotency_key"]
    payload_hash = pa["payload_hash"]
    events: list[dict] = [_create_event(now, "attempt 1")]
    try:
        return _from_create_response(
            client.create(
                payload, request_id=events[-1]["request_id"]
            ),
            payload_hash,
            events,
        )
    except WriteRejected as exc:
        events[-1]["outcome"] = "rejected"
        return WriteOutcome(
            WRITE_REJECTED, error=exc.code, events=tuple(events)
        )
    except BridgeTimeout:
        events[-1]["outcome"] = "timeout"

    # reconcile: what does the system of record say about our key?
    events.append({"at": now(), "kind": "lookup", "detail": key})
    try:
        row = client.lookup(key)
    except WriteBridgeError as exc:
        events[-1]["outcome"] = "error"
        events[-1]["error"] = type(exc).__name__
        return WriteOutcome(
            WRITE_UNKNOWN, error="reconcile_unreachable", events=tuple(events)
        )
    found = _from_lookup_row(row, payload_hash, events)
    if found is not None:
        events[-1]["outcome"] = "hit"
        return found
    events[-1]["outcome"] = "empty"

    # provably absent — safe retry under the same key
    events.append(_create_event(now, "attempt 2"))
    try:
        return _from_create_response(
            client.create(
                payload, request_id=events[-1]["request_id"]
            ),
            payload_hash,
            events,
        )
    except WriteRejected as exc:
        events[-1]["outcome"] = "rejected"
        return WriteOutcome(
            WRITE_REJECTED, error=exc.code, events=tuple(events)
        )
    except BridgeTimeout:
        events[-1]["outcome"] = "timeout"

    events.append({"at": now(), "kind": "lookup", "detail": key})
    try:
        row = client.lookup(key)
    except WriteBridgeError as exc:
        events[-1]["outcome"] = "error"
        events[-1]["error"] = type(exc).__name__
        return WriteOutcome(
            WRITE_UNKNOWN, error="reconcile_unreachable", events=tuple(events)
        )
    found = _from_lookup_row(row, payload_hash, events)
    if found is not None:
        events[-1]["outcome"] = "hit"
        return found
    events[-1]["outcome"] = "empty"
    # two attempts, system of record shows nothing — indeterminate only
    # if the second write could still land; the honest surface is
    # 'unknown' (evidence: attempts + times + key), never silent success
    return WriteOutcome(
        WRITE_UNKNOWN, error="write_unaccounted", events=tuple(events)
    )


def _create_event(now, detail: str) -> dict:
    """One create attempt — mints its `X-Frappe-Request-Id` value
    (hex 8-64, per §6: raw `wr-` ids are silently dropped by the ERP
    monitor's regex) and records it so the evidence join survives."""
    return {
        "at": now(),
        "kind": "create",
        "detail": detail,
        "request_id": uuid.uuid4().hex,
    }


def record_write_outcome(run, outcome: WriteOutcome):
    """Fold the reconcile verdict into the run + its `proposed_action`
    subtree. `write` carries the evidence events; the pa `status`
    advances; the RUN lands on the honest state each verdict earns —
    created/replayed → CANDIDATE_COMPLETE (the write self-reports done;
    the pack's seal wave decides acceptance), rejected/mismatch → FAILED
    (a deterministic negative verdict IS the end-state), unknown →
    AWAITING_INPUT (commit status indeterminate — an operator reconcile
    is the missing input, never a silent success)."""
    from .models import TaskStatus

    pa = run.task.context.get("proposed_action")
    if not isinstance(pa, dict):
        return run
    pa["write"] = outcome.evidence()
    if outcome.error:
        pa["last_error"] = outcome.error
    if outcome.state in (WRITE_CREATED, WRITE_REPLAYED):
        pa["status"] = "executed"
        run._transition(TaskStatus.CANDIDATE_COMPLETE)
    elif outcome.state in (WRITE_REJECTED, WRITE_MISMATCH):
        pa["status"] = "failed"
        run._transition(TaskStatus.FAILED)
    elif outcome.state == WRITE_UNKNOWN:
        pa["status"] = "unknown"
        run.mark_awaiting_input()
    return run
