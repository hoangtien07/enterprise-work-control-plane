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
  outcome label, not a TaskStatus (plan §6, §10);
- a returned row only earns `created`/`replayed` when it OBSERVABLY
  carries the required anchors — `ewcp_idempotency_key`,
  `ewcp_payload_hash` (== the bound proposal hash), `docstatus` 0, a
  PO name. Missing anchors are never defaulted to the expected values:
  absent/incoherent fields → `defect` (FAILED), a verified different
  hash → `mismatch` (FAILED), `unknown` stays reserved for transport
  indeterminacy.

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

    def source_state(self, source_refs: Mapping[str, Any]) -> dict | None:
        """OPTIONAL (R5-04): the bridge's read of the bound source's
        current revision — `{"revision": <opaque str>, "missing"?: [...]}`
        or None when the source is gone. The `missing` member lists
        bound docs that are GONE; the kernel treats any truthy `missing`
        as an unconditional conflict (never fold absence into the
        revision string — an in-band marker would be forgeable). Only
        called when the proposal declared `source_refs.source_revision`;
        a client that cannot answer must omit the method — the dispatch
        then denies the declared precondition instead of silently
        skipping it. Raises WriteBridgeError when the read is
        indeterminate."""
        ...


# Reconcile outcome states — the `write.state` vocabulary stamped into
# the run's proposed_action subtree and echoed on the run view.
WRITE_CREATED = "created"  # the write landed under our key
WRITE_REPLAYED = "replayed"  # a row with our key+hash already existed
WRITE_MISMATCH = "mismatch"  # our key carries a DIFFERENT payload hash
WRITE_REJECTED = "rejected"  # deterministic ERP-side reject
WRITE_DEFECT = (
    "defect"  # the read-back row violates the contract — missing
    # anchors / non-draft / incoherent binding. A landed-or-claimed
    # write whose own evidence is invalid: deterministic negative
    # verdict (FAILED), never a success label and never a claimed
    # ERP-side reject.
)
WRITE_UNKNOWN = "unknown"  # commit status indeterminate — operator surface
WRITE_PRECONDITION_CONFLICT = (
    "precondition_conflict"  # declared source revision drifted or the
    # bridge cannot verify it — deterministic deny, zero effect
)


@dataclass(frozen=True)
class WriteOutcome:
    """The reconcile verdict + the evidence trail the manifest/run view
    carries: every bridge call is an event, so 'two timeouts and a
    missing row' reads exactly that — never a bare 'failed'. `observed`
    is the stored-row read-back as the system of record returned it —
    the manifest's write-evidence join reports THESE values, never the
    proposal's expected values as a stand-in."""

    state: str
    po_name: str | None = None
    error: str | None = None
    observed: Mapping[str, Any] | None = None
    events: tuple[dict, ...] = field(default=())

    def evidence(self) -> dict:
        return {
            "state": self.state,
            "po_name": self.po_name,
            "error": self.error,
            "observed": dict(self.observed) if self.observed else None,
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


def _row_name(row: Mapping[str, Any]) -> str | None:
    return row.get("po_name") or row.get("name")


def _validate_readback(
    row: Mapping[str, Any], payload_hash: str, key: str
) -> WriteOutcome | None:
    """Required-field + binding validation on a stored-row read-back.

    A success verdict (created|replayed) is earned ONLY by a row that
    OBSERVABLY carries the full anchor: a nameable PO, our idempotency
    key, our payload hash, draft docstatus. Absent fields are never
    defaulted to the expected values — the read-back is the evidence,
    so what it does not say it does not prove:

    - missing anchor → `defect` (the system's answer violates the
      write contract; deterministic negative, never created/replayed)
    - hash present but different → `mismatch` (verified conflict —
      our key binds another payload)
    - key present but different → `defect` (the row is incoherent
      with the read it answered)
    - docstatus present but nonzero → `defect` `non_draft_write`
      (plan §4.4.3 — draft-only contract)
    """
    missing = [
        f
        for f in ("ewcp_payload_hash", "docstatus", "ewcp_idempotency_key")
        if row.get(f) is None
    ]
    if _row_name(row) is None:
        missing.append("po_name")
    if missing:
        return WriteOutcome(
            WRITE_DEFECT,
            po_name=_row_name(row),
            error="readback_missing_fields:" + ",".join(sorted(missing)),
            observed=row,
            events=(),
        )
    if row["ewcp_payload_hash"] != payload_hash:
        return WriteOutcome(
            WRITE_MISMATCH,
            po_name=_row_name(row),
            error="idempotency_payload_mismatch",
            observed=row,
            events=(),
        )
    if row["ewcp_idempotency_key"] != key:
        return WriteOutcome(
            WRITE_DEFECT,
            po_name=_row_name(row),
            error="idempotency_key_mismatch",
            observed=row,
            events=(),
        )
    if row["docstatus"] != 0:
        # plan §4.4.3 — a nonzero docstatus is a defect alarm
        return WriteOutcome(
            WRITE_DEFECT,
            po_name=_row_name(row),
            error="non_draft_write",
            observed=row,
            events=(),
        )
    return None


def _from_create_response(
    resp: Mapping[str, Any],
    payload_hash: str,
    key: str,
    events: list[dict],
) -> WriteOutcome:
    """A committed response — the read-back must carry the required
    anchors bound to OUR proposal; absent fields never default to the
    expected values, a drifted hash or nonzero docstatus is a defect,
    not a success."""
    verdict = _validate_readback(resp, payload_hash, key)
    if verdict is not None:
        return WriteOutcome(
            verdict.state,
            po_name=verdict.po_name,
            error=verdict.error,
            observed=verdict.observed,
            events=tuple(events),
        )
    return WriteOutcome(
        WRITE_REPLAYED if resp.get("replayed") else WRITE_CREATED,
        po_name=_row_name(resp),
        observed=resp,
        events=tuple(events),
    )


def _from_lookup_row(
    row: Mapping[str, Any] | None,
    payload_hash: str,
    key: str,
    events: list[dict],
) -> WriteOutcome | None:
    """Reconcile-by-key result: row found → replayed only when the
    stored row observably binds our key + hash as a draft; None →
    provably absent (caller may retry safely). Missing/mismatched
    anchors are defects/mismatch — never a silent 'replayed'."""
    if row is None:
        return None
    verdict = _validate_readback(row, payload_hash, key)
    if verdict is not None:
        return WriteOutcome(
            verdict.state,
            po_name=verdict.po_name,
            error=verdict.error,
            observed=verdict.observed,
            events=tuple(events),
        )
    return WriteOutcome(
        WRITE_REPLAYED,
        po_name=_row_name(row),
        observed=row,
        events=tuple(events),
    )


def _observe_stamp(
    client: WriteClient,
    out: WriteOutcome,
    key: str,
    payload_hash: str,
    events: list[dict],
    now,
) -> WriteOutcome:
    """W3 — enrich `write.observed` with the `ewcp_workrun_id` stamp.

    The contract bridges the create read-back to a subset of the stored
    row, and the deployed G1' bridge's `_response` does not echo
    `ewcp_workrun_id` (it lands on the row but never on the create
    answer). When a landed verdict lacks the stamp, re-read the row
    through the reconcile oracle so the observed evidence carries the
    correlation the seal joins. A lookup that errors or misses keeps
    the original verdict untouched — the un-stamped observed is left
    honest and the seal's evidence_join fails on the missing anchor,
    never filled from the proposal's expected value."""
    if out.state not in (WRITE_CREATED, WRITE_REPLAYED):
        return out
    if (
        out.observed is not None
        and out.observed.get("ewcp_workrun_id") is not None
    ):
        return out
    events.append({"at": now(), "kind": "lookup", "detail": key})
    try:
        row = client.lookup(key)
    except WriteBridgeError as exc:
        events[-1]["outcome"] = "error"
        events[-1]["error"] = type(exc).__name__
        return WriteOutcome(
            out.state,
            po_name=out.po_name,
            error=out.error,
            observed=out.observed,
            events=tuple(events),
        )
    if row is None:
        events[-1]["outcome"] = "empty"
        return WriteOutcome(
            out.state,
            po_name=out.po_name,
            error=out.error,
            observed=out.observed,
            events=tuple(events),
        )
    events[-1]["outcome"] = "hit"
    verdict = _validate_readback(row, payload_hash, key)
    if verdict is not None:
        return WriteOutcome(
            verdict.state,
            po_name=verdict.po_name,
            error=verdict.error,
            observed=verdict.observed,
            events=tuple(events),
        )
    return WriteOutcome(
        out.state, po_name=out.po_name, observed=row, events=tuple(events)
    )


def _check_source_precondition(
    client: WriteClient,
    pa: Mapping[str, Any],
    events: list[dict],
    now,
) -> WriteOutcome | None:
    """R5-04 source precondition: `source_refs.source_revision` is the
    source-native revision the approval was scoped against (opaque —
    e.g. an ERP doc `modified` stamp or content hash; hashed into the
    proposal payload like every other source_ref field). When declared,
    the bridge MUST report the current revision before any create
    attempt — a drift is a deterministic conflict, an indeterminate
    read is `unknown`, and a bridge without `source_state` fails closed
    rather than silently skipping the check. Returns None when the
    precondition passes or was never declared.

    Honest limit: the revision read and the subsequent create are NOT
    atomic — a source drifting between the two slips through (TOCTOU).
    The precondition bounds the stale-approval window to the dispatch
    gap; it is a narrow-at-execute control, not a lock on the source.

    A returned `{"missing": [...]}` member means one or more bound docs
    are GONE — that is an unconditional conflict, never comparable
    against any declared revision (a "missing" string marker inside the
    revision string itself would be forgeable in-band)."""
    refs = pa.get("source_refs")
    expected = (
        (refs or {}).get("source_revision")
        if isinstance(refs, Mapping)
        else None
    )
    if expected is None:
        return None
    events.append(
        {
            "at": now(),
            "kind": "precondition",
            "detail": f"{(refs or {}).get('source_namespace', '')}:"
            f"{expected}",
        }
    )
    check = getattr(client, "source_state", None)
    if not callable(check):
        events[-1]["outcome"] = "unsupported"
        return WriteOutcome(
            WRITE_PRECONDITION_CONFLICT,
            error="precondition_unsupported",
            events=tuple(events),
        )
    try:
        state = check(refs)
    except WriteBridgeError as exc:
        events[-1]["outcome"] = "error"
        events[-1]["error"] = type(exc).__name__
        return WriteOutcome(
            WRITE_UNKNOWN,
            error="precondition_unreachable",
            events=tuple(events),
        )
    except Exception as exc:
        # a checker that violates its own contract is indeterminate —
        # fail safe as `unknown` with evidence, never propagate
        events[-1]["outcome"] = "error"
        events[-1]["error"] = type(exc).__name__
        return WriteOutcome(
            WRITE_UNKNOWN,
            error="precondition_unreachable",
            events=tuple(events),
        )
    missing = (
        state.get("missing") if isinstance(state, Mapping) else None
    )
    if missing:
        events[-1]["outcome"] = "conflict"
        return WriteOutcome(
            WRITE_PRECONDITION_CONFLICT,
            error="source_missing",
            observed=state if isinstance(state, Mapping) else None,
            events=tuple(events),
        )
    current = state.get("revision") if isinstance(state, Mapping) else None
    if current != expected:
        events[-1]["outcome"] = "conflict"
        return WriteOutcome(
            WRITE_PRECONDITION_CONFLICT,
            error="source_revision_conflict",
            observed=state if isinstance(state, Mapping) else None,
            events=tuple(events),
        )
    events[-1]["outcome"] = "match"
    return None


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
    events: list[dict] = []
    denied = _check_source_precondition(client, pa, events, now)
    if denied is not None:
        return denied
    events.append(_create_event(now, "attempt 1"))
    try:
        return _observe_stamp(
            client,
            _from_create_response(
                client.create(
                    payload, request_id=events[-1]["request_id"]
                ),
                payload_hash,
                key,
                events,
            ),
            key,
            payload_hash,
            events,
            now,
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
    found = _from_lookup_row(row, payload_hash, key, events)
    if found is not None:
        events[-1]["outcome"] = "hit"
        return found
    events[-1]["outcome"] = "empty"

    # provably absent — safe retry under the same key; re-check the
    # source precondition first — the source may have drifted during
    # the reconcile window
    denied = _check_source_precondition(client, pa, events, now)
    if denied is not None:
        return denied
    events.append(_create_event(now, "attempt 2"))
    try:
        return _observe_stamp(
            client,
            _from_create_response(
                client.create(
                    payload, request_id=events[-1]["request_id"]
                ),
                payload_hash,
                key,
                events,
            ),
            key,
            payload_hash,
            events,
            now,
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
    found = _from_lookup_row(row, payload_hash, key, events)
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
    the pack's seal wave decides acceptance), rejected/mismatch/defect →
    FAILED (a deterministic negative verdict IS the end-state — defect
    is the read-back-violates-contract case: missing anchors, non-draft,
    incoherent binding), unknown → AWAITING_INPUT (commit status
    indeterminate — an operator reconcile is the missing input, never a
    silent success)."""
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
    elif outcome.state in (
        WRITE_REJECTED,
        WRITE_MISMATCH,
        WRITE_DEFECT,
        WRITE_PRECONDITION_CONFLICT,
    ):
        pa["status"] = "failed"
        run._transition(TaskStatus.FAILED)
    elif outcome.state == WRITE_UNKNOWN:
        pa["status"] = "unknown"
        run.mark_awaiting_input()
    return run
