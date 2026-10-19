"""Persistence — SQLite entities + filesystem CAS (NEXT.md item 9).

Two stores, one boundary:
- `SqliteStore`: recoverable entities — WorkRun (+ task + attempts),
  VerificationManifest, spend ledger entries, HumanDecision. Every row is
  keyed by workrun/decision id AND tenant_id — tenant is the partition
  key for all reads (Q4).
- `FileCAS`: content-addressed artifact blobs under
  `root/<tenant>/<ab>/<sha256>` — deliverables are referenced by hash,
  never by path (model output can't name files — invariant 6).

Both fail closed on malformed ids (traversal, non-hex) via
CapabilityDenied/KernelError.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import sqlite3
import threading
import time
import uuid
from decimal import Decimal
from pathlib import Path
from typing import Any, Mapping

from . import audit
from .errors import (
    BudgetAdmissionStateError,
    BudgetCapMismatch,
    BudgetExceeded,
    CapabilityDenied,
    KernelError,
    TenantBudgetExceeded,
)
from .evidence import (
    CheckResult,
    EvidenceBundle,
    ExecutionReceipt,
    StateCheck,
    VerificationManifest,
)
from .models import (
    Attempt,
    AttemptStatus,
    DecisionStatus,
    Deliverable,
    HumanDecision,
    SpendEntry,
    TaskMode,
    TaskRequest,
    TaskStatus,
    WorkRun,
)
from .schedule import Schedule

_SCHEMA = """
CREATE TABLE IF NOT EXISTS workruns (
    workrun_id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL,
    task_json TEXT NOT NULL,
    status TEXT NOT NULL,
    receipt_json TEXT,
    deliverables_json TEXT,
    updated_at REAL NOT NULL,
    created_at REAL
);
CREATE TABLE IF NOT EXISTS bundles (
    workrun_id TEXT PRIMARY KEY,
    bundle_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS attempts (
    workrun_id TEXT NOT NULL,
    seq INTEGER NOT NULL,
    attempt_id TEXT NOT NULL,
    status TEXT NOT NULL,
    deliverables_json TEXT,
    receipt_json TEXT,
    findings_json TEXT,
    PRIMARY KEY (workrun_id, seq)
);
CREATE TABLE IF NOT EXISTS manifests (
    workrun_id TEXT PRIMARY KEY,
    checks_json TEXT NOT NULL,
    manifest_hash TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_manifests_hash
    ON manifests(manifest_hash);
CREATE TABLE IF NOT EXISTS ledger (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    workrun_id TEXT NOT NULL,
    model TEXT NOT NULL,
    tokens INTEGER NOT NULL,
    usd TEXT NOT NULL,
    at REAL NOT NULL,
    virtual_key TEXT NOT NULL DEFAULT '',
    -- WP-01 retention-stable CpAO: tenant/outcome denormalized so the
    -- row stays tenant-scoped after its workrun is deleted
    tenant_id TEXT,
    outcome_type TEXT
);
CREATE TABLE IF NOT EXISTS decisions (
    decision_id TEXT PRIMARY KEY,
    workrun_id TEXT NOT NULL,
    prompt TEXT NOT NULL,
    options_json TEXT NOT NULL,
    status TEXT NOT NULL,
    decided_by TEXT,
    answer TEXT,
    created_at REAL NOT NULL,
    decided_at REAL,
    kind TEXT NOT NULL DEFAULT 'approval',
    decider_label TEXT,
    payload_hash TEXT
);
CREATE TABLE IF NOT EXISTS idempotency_keys (
    tenant_id TEXT NOT NULL,
    idem_key TEXT NOT NULL,
    workrun_id TEXT NOT NULL,
    created_at REAL NOT NULL,
    PRIMARY KEY (tenant_id, idem_key)
);
CREATE TABLE IF NOT EXISTS metric_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tenant_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    ts REAL NOT NULL,
    intent_hash TEXT,
    route_via TEXT,
    outcome TEXT,
    workrun_id TEXT,
    resolution TEXT,
    detail_json TEXT
);
CREATE INDEX IF NOT EXISTS idx_metric_events_tenant_kind_ts
    ON metric_events(tenant_id, kind, ts);
CREATE TABLE IF NOT EXISTS demand_intents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tenant_id TEXT NOT NULL,
    ts REAL NOT NULL,
    intent_hash TEXT NOT NULL,
    prefix_hash TEXT NOT NULL,
    intent_len INTEGER NOT NULL,
    route_via TEXT
);
CREATE INDEX IF NOT EXISTS idx_demand_intents_tenant_ts
    ON demand_intents(tenant_id, ts);
CREATE TABLE IF NOT EXISTS acceptance_contracts (
    workrun_id TEXT NOT NULL,
    version INTEGER NOT NULL,
    payload_json TEXT NOT NULL,
    contract_hash TEXT NOT NULL,
    proposed_by TEXT NOT NULL,
    approved_by TEXT,
    created_at REAL NOT NULL,
    PRIMARY KEY (workrun_id, version)
);
CREATE TABLE IF NOT EXISTS schedules (
    schedule_id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL,
    outcome_type TEXT NOT NULL,
    cron TEXT NOT NULL,
    timezone TEXT NOT NULL DEFAULT 'UTC',
    context_json TEXT NOT NULL DEFAULT '{}',
    input_bindings_json TEXT NOT NULL DEFAULT '{}',
    enabled INTEGER NOT NULL DEFAULT 1,
    next_run_at REAL,
    last_run_at REAL,
    last_workrun_id TEXT,
    idem_key TEXT,
    created_at REAL NOT NULL
);
-- Idempotency-Key names the schedule durably: same (tenant, key) is the
-- same resource — a replay returns the first schedule, not a new row
-- (no TTL: the key IS the resource identity, not a dedupe window).
CREATE UNIQUE INDEX IF NOT EXISTS idx_schedules_tenant_idem
    ON schedules(tenant_id, idem_key) WHERE idem_key IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_schedules_due
    ON schedules(enabled, next_run_at);
-- A3 Task 5: remote budget admission for the product lane. The kernel is
-- the hard-cap authority — the product's MODEL_PHYSICAL middleware admits
-- (precheck + reserve) BEFORE a paid provider call, settles the metered
-- charge after, and releases on call failure. The cap is pinned at the
-- account's first admission and never mutated (a second cap value is a
-- 409 cap_mismatch, not a silent re-cap).
CREATE TABLE IF NOT EXISTS budget_accounts (
    tenant_id TEXT NOT NULL,
    execution_run_id TEXT NOT NULL,
    cap_usd TEXT NOT NULL,
    created_at REAL NOT NULL,
    PRIMARY KEY (tenant_id, execution_run_id)
);
-- One row per admitted physical call: pending -> settled (ledger charge
-- written) | released (call failed before metering) | expired (TTL
-- lapsed unclosed — a retried call's orphaned hold ends terminally, not
-- zombie-pending; a late settle on it still lands real spend).
-- `expires_at` bounds the leak window when a caller dies between admit
-- and settle/release — the pending -> expired transition is applied
-- lazily on the next admission touch (expired pendings already stopped
-- counting toward reserved at expires_at), never by a sweeper.
-- `admission_key` is the client's Idempotency-Key: a retried POST
-- replays the same live reservation row instead of double-reserving;
-- replaying a key whose row is released/expired REVIVES that row
-- through the normal precheck, so one logical call carries a single
-- reservation across its attempts.
CREATE TABLE IF NOT EXISTS budget_admissions (
    admission_id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL,
    execution_run_id TEXT NOT NULL,
    reserve_usd TEXT NOT NULL,
    status TEXT NOT NULL,
    created_at REAL NOT NULL,
    expires_at REAL NOT NULL,
    settled_usd TEXT,
    settled_tokens INTEGER,
    admission_key TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_budget_admissions_key
    ON budget_admissions(tenant_id, admission_key)
    WHERE admission_key IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_budget_admissions_run
    ON budget_admissions(tenant_id, execution_run_id, status);
-- R2-07 durable source-state events: append-only per-tenant log; `seq`
-- is the replay cursor consumers resume from; the (tenant, event_id)
-- uniqueness makes ingest idempotent (replay returns the stored row,
-- a payload drift conflicts).
CREATE TABLE IF NOT EXISTS source_events (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    tenant_id TEXT NOT NULL,
    event_id TEXT NOT NULL,
    namespace TEXT NOT NULL,
    native_id TEXT NOT NULL,
    disposition TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    fingerprint TEXT NOT NULL,
    recorded_at REAL NOT NULL,
    UNIQUE(tenant_id, event_id)
);
CREATE INDEX IF NOT EXISTS idx_source_events_tenant_seq
    ON source_events(tenant_id, seq);
CREATE INDEX IF NOT EXISTS idx_source_events_source
    ON source_events(tenant_id, namespace, native_id, seq);
-- R5-05 artifact release gate: one row per (tenant, artifact sha).
-- Edit-invalidation is free — altered bytes are a different sha and
-- therefore a different row; nothing needs tombstoning on content
-- change. `checks_json` is append-evidence for the gate; the release
-- itself binds policy_version + approver principal + check results.
-- `released_*` columns are the IMMUTABLE release binding — policy
-- columns are the CURRENT gate (mutable); the wire view never mixes
-- the two. Retention of release rows is out of scope (owner gate).
CREATE TABLE IF NOT EXISTS artifact_releases (
    tenant_id TEXT NOT NULL,
    artifact_sha TEXT NOT NULL,
    status TEXT NOT NULL,
    policy_version TEXT,
    required_checks_json TEXT,
    checks_json TEXT,
    released_by TEXT,
    released_at REAL,
    released_policy_version TEXT,
    released_checks_json TEXT,
    updated_at REAL NOT NULL,
    PRIMARY KEY (tenant_id, artifact_sha)
);
-- R5-06 audit lineage: append-only hash-chained transition log per
-- tenant. `seq` is the chain position (gaps = missing segments);
-- `prev_hash`/`event_hash` make row edits and re-linking detectable;
-- `subject_digest` pins the evidence row the event attests so later
-- tampering of the evidence stores cross-fails. Events carry refs,
-- digests, versions and principals only — never prompts, intent text,
-- source payloads or secrets. Retention never touches this table;
-- `run_purged` events are how a retention act attests itself.
CREATE TABLE IF NOT EXISTS audit_events (
    tenant_id TEXT NOT NULL,
    seq INTEGER NOT NULL,
    event_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    subject_type TEXT NOT NULL,
    subject_id TEXT NOT NULL,
    parent_id TEXT,
    payload_json TEXT NOT NULL,
    subject_digest TEXT,
    prev_hash TEXT NOT NULL,
    event_hash TEXT NOT NULL,
    recorded_at REAL NOT NULL,
    PRIMARY KEY (tenant_id, seq),
    UNIQUE (tenant_id, event_id)
);
CREATE INDEX IF NOT EXISTS idx_audit_events_parent
    ON audit_events(tenant_id, parent_id);
CREATE INDEX IF NOT EXISTS idx_audit_events_subject
    ON audit_events(tenant_id, subject_type, subject_id);
"""

_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_TENANT_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")

_log = logging.getLogger(__name__)


def _task_to_json(task: TaskRequest) -> str:
    return json.dumps(
        {
            "intent": task.intent,
            "mode": task.mode.value,
            "outcome_type": task.outcome_type,
            "tenant_id": task.tenant_id,
            "context": task.context,
            "task_id": task.task_id,
        },
        sort_keys=True,
    )


def _task_from_json(raw: str) -> TaskRequest:
    d = json.loads(raw)
    return TaskRequest(
        intent=d["intent"],
        mode=TaskMode(d["mode"]),
        outcome_type=d["outcome_type"],
        tenant_id=d["tenant_id"],
        context=d["context"],
        task_id=d["task_id"],
    )


def _checks_to_json(checks: tuple[StateCheck, ...]) -> str:
    return json.dumps(
        [
            [c.name, c.result.value, c.detail, c.validator_ref, c.evidence_hash]
            for c in checks
        ]
    )


def _checks_from_json(raw: str) -> tuple[StateCheck, ...]:
    return tuple(
        StateCheck(
            name=row[0],
            result=CheckResult(row[1]),
            detail=row[2],
            validator_ref=row[3],
            evidence_hash=row[4],
        )
        for row in json.loads(raw)
    )


def _safe_json(raw: str) -> Any:
    """Parse a stored JSON column; an unparseable value degrades to a
    sentinel dict that can never recompute to a recorded hash —
    corruption surfaces as a verification failure, not an exception."""
    try:
        return json.loads(raw)
    except (ValueError, TypeError):
        return {"_corrupt": True}


def _receipt_to_json(receipt: ExecutionReceipt | None) -> str | None:
    if receipt is None:
        return None
    return json.dumps(
        {"attempt_id": receipt.attempt_id, "events": receipt.events}
    )


def _receipt_from_json(raw: str | None) -> ExecutionReceipt | None:
    if raw is None:
        return None
    d = json.loads(raw)
    return ExecutionReceipt(attempt_id=d["attempt_id"], events=d["events"])


def _deliverables_to_json(deliverables: list[Deliverable]) -> str:
    return json.dumps(
        [
            [d.deliverable_id, d.sha256, d.kind, d.uri]
            for d in deliverables
        ]
    )


def _deliverables_from_json(raw: str | None) -> list[Deliverable]:
    if not raw:
        return []
    return [
        Deliverable(deliverable_id=r[0], sha256=r[1], kind=r[2], uri=r[3])
        for r in json.loads(raw)
    ]


def _bundle_to_json(bundle: EvidenceBundle) -> str:
    return json.dumps(
        {
            "receipt": json.loads(_receipt_to_json(bundle.receipt)),
            "deliverable_ids": bundle.deliverable_ids,
            "traces": bundle.traces,
        },
        sort_keys=True,
    )


def _bundle_from_json(raw: str) -> EvidenceBundle:
    d = json.loads(raw)
    return EvidenceBundle(
        receipt=_receipt_from_json(json.dumps(d["receipt"])),
        deliverable_ids=d["deliverable_ids"],
        traces=d["traces"],
    )


class SqliteStore:
    """Recoverable entity store. One connection, one writer thread per
    instance — serialization lives in the gateway's keyed locks, not here."""

    def __init__(self, path: str | Path) -> None:
        self._conn = sqlite3.connect(str(path), check_same_thread=False)
        self._conn.executescript(_SCHEMA)
        # migration: decisions.kind added for ask-back decision types
        cols = {
            r[1] for r in self._conn.execute(
                "PRAGMA table_info(decisions)"
            )
        }
        if "kind" not in cols:
            self._conn.execute(
                "ALTER TABLE decisions"
                " ADD COLUMN kind TEXT NOT NULL DEFAULT 'approval'"
            )
        manifest_cols = {
            r[1] for r in self._conn.execute(
                "PRAGMA table_info(manifests)"
            )
        }
        if "seal" not in manifest_cols:
            self._conn.execute(
                "ALTER TABLE manifests ADD COLUMN seal TEXT"
            )
        if "deliverables_json" not in manifest_cols:
            self._conn.execute(
                "ALTER TABLE manifests ADD COLUMN deliverables_json TEXT"
            )
        # migration: manifests.key_id — which seal key produced the HMAC
        # (rotation bookkeeping; advisory only, NULL for older seals)
        if "key_id" not in manifest_cols:
            self._conn.execute(
                "ALTER TABLE manifests ADD COLUMN key_id TEXT"
            )
        # migration: workruns.created_at — first-persist time, the bucket
        # key for metrics windows (updated_at tracks activity instead).
        # Existing rows backfill from updated_at.
        workrun_cols = {
            r[1] for r in self._conn.execute(
                "PRAGMA table_info(workruns)"
            )
        }
        if "created_at" not in workrun_cols:
            self._conn.execute(
                "ALTER TABLE workruns ADD COLUMN created_at REAL"
            )
            self._conn.execute(
                "UPDATE workruns SET created_at=updated_at"
                " WHERE created_at IS NULL"
            )
        # migration: decisions.decider_label — the request body's
        # self-declared approver name, kept as display text next to the
        # authenticated principal in decided_by
        if "decider_label" not in cols:
            self._conn.execute(
                "ALTER TABLE decisions ADD COLUMN decider_label TEXT"
            )
        # migration: decisions.payload_hash — the A5b write-approval
        # binding (the ProposedAction hash the approval covers); NULL on
        # every non-write decision
        if "payload_hash" not in cols:
            self._conn.execute(
                "ALTER TABLE decisions ADD COLUMN payload_hash TEXT"
            )
        # migration: per-attempt lineage — deliverables/receipt/findings
        # moved from the workrun row onto each attempt (a resume must
        # keep v1/v2/v3 recountable)
        attempt_cols = {
            r[1]
            for r in self._conn.execute("PRAGMA table_info(attempts)")
        }
        for col in ("deliverables_json", "receipt_json", "findings_json"):
            if col not in attempt_cols:
                self._conn.execute(
                    f"ALTER TABLE attempts ADD COLUMN {col} TEXT"
                )
        # migration: ledger.virtual_key — M-EA3 keyed spend; rows that
        # predate per-WorkRun virtual keys carry the empty default
        ledger_cols = {
            r[1] for r in self._conn.execute("PRAGMA table_info(ledger)")
        }
        if "virtual_key" not in ledger_cols:
            self._conn.execute(
                "ALTER TABLE ledger"
                " ADD COLUMN virtual_key TEXT NOT NULL DEFAULT ''"
            )
        # migration: ledger.{tenant_id,outcome_type} — WP-01 retention-
        # stable cost accounting. Ledger rows are financial telemetry
        # (model/tokens/usd/at/virtual_key — no PII) and outlive
        # delete_run; tenancy must live ON the row or spend_since's
        # workruns join silently drops deleted runs' cost while the
        # acceptance denominator survives (CpAO drifts down = looks
        # better = dishonest direction). Backfilled from the live
        # workrun; rows whose workrun was already deleted by the old
        # delete_run are gone — unrecoverable, documented there.
        ledger_needs_backfill = False
        for col in ("tenant_id", "outcome_type"):
            if col not in ledger_cols:
                ledger_needs_backfill = True
                self._conn.execute(
                    f"ALTER TABLE ledger ADD COLUMN {col} TEXT"
                )
        if ledger_needs_backfill:
            self._conn.execute(
                "UPDATE ledger SET"
                " tenant_id=(SELECT w.tenant_id FROM workruns w"
                "            WHERE w.workrun_id=ledger.workrun_id),"
                " outcome_type=(SELECT"
                "   json_extract(w.task_json,'$.outcome_type')"
                "   FROM workruns w"
                "   WHERE w.workrun_id=ledger.workrun_id)"
                " WHERE tenant_id IS NULL"
            )
            self._conn.commit()
        # rows whose workrun_id is not a workrun at all: admission-
        # settle ledger entries keyed by a product execution_run_id
        # (tenant lives on the admission row) and intent-routing spends
        # `intent:<tenant>:<ns>` — both were silently excluded from
        # spend_since. SELECT-gated like the other migrations so it
        # also repairs rows written by #113-era code (where the ALTER
        # already ran and ledger_needs_backfill is False).
        ledger_has_unscoped = self._conn.execute(
            "SELECT 1 FROM ledger WHERE tenant_id IS NULL"
            " AND (workrun_id LIKE 'intent:%' OR EXISTS (SELECT 1"
            "   FROM budget_admissions a"
            "   WHERE a.execution_run_id=ledger.workrun_id)) LIMIT 1"
        ).fetchone()
        if ledger_has_unscoped:
            # only repair an admission-keyed row when its
            # execution_run_id maps to exactly ONE tenant — a shared
            # id would attribute the charge across the tenant
            # boundary (SEC follow-up on #115)
            self._conn.execute(
                "UPDATE ledger SET tenant_id=(SELECT a.tenant_id"
                "   FROM budget_admissions a"
                "   WHERE a.execution_run_id=ledger.workrun_id LIMIT 1)"
                " WHERE tenant_id IS NULL"
                " AND (SELECT COUNT(DISTINCT a.tenant_id)"
                "   FROM budget_admissions a"
                "   WHERE a.execution_run_id=ledger.workrun_id) = 1"
            )
            # intent ids are parsed in Python, not SQL: the tenant is
            # everything between 'intent:' and the trailing ':<ns>' so
            # a tenant name containing ':' keeps its full name
            intent_rows = self._conn.execute(
                "SELECT workrun_id FROM ledger"
                " WHERE tenant_id IS NULL AND workrun_id LIKE 'intent:%'"
            ).fetchall()
            for (wid,) in intent_rows:
                parts = wid.split(":")
                if len(parts) >= 3 and parts[-1].isdigit() and parts[1]:
                    self._conn.execute(
                        "UPDATE ledger SET tenant_id=?"
                        " WHERE workrun_id=?",
                        (":".join(parts[1:-1]), wid),
                    )
            self._conn.commit()
        # migration: A2′ semantic fix — outcome events written at seal
        # time used to carry resolution='accepted', but the seal is the
        # VERIFIED transition; acceptance is a separate user/policy
        # event. Legacy seal-emitted rows (always stamped with
        # ledger-derived "calls" in detail) are verified semantics —
        # genuine acceptance rows carry {"actor","via"} instead and
        # must NOT be renamed on later boots.
        # SELECT-gated: a second store on the same db (tests, sidecar
        # readers) must not take the write lock when nothing migrates.
        has_legacy = self._conn.execute(
            "SELECT 1 FROM metric_events"
            " WHERE kind='outcome' AND resolution='accepted'"
            " AND detail_json LIKE '%\"calls\"%' LIMIT 1"
        ).fetchone()
        if has_legacy:
            self._conn.execute(
                "UPDATE metric_events SET resolution='verified'"
                " WHERE kind='outcome' AND resolution='accepted'"
                " AND detail_json LIKE '%\"calls\"%'"
            )
            # sqlite3 defers a write txn until commit — without this the
            # lock is held until close() and the rename rolls back.
            self._conn.commit()
        # A2′ idempotency hardening: the dedupe SELECTs in
        # save_run_accepted/save_outcome_accepted run under an
        # instance-local lock only — two connections racing the same
        # workrun can both pass the SELECT and both INSERT. Enforce
        # (tenant, workrun, resolution) uniqueness for outcome
        # verified/accepted events in the schema instead. Legacy DBs
        # may already hold duplicates from before the dedupe existed:
        # collapse them to the earliest row first, else CREATE UNIQUE
        # INDEX fails. SELECT-gated like the rename above so a clean
        # store takes no write lock.
        has_dupes = self._conn.execute(
            "SELECT 1 FROM metric_events"
            " WHERE kind='outcome' AND resolution IN ('verified','accepted')"
            " GROUP BY tenant_id, workrun_id, resolution"
            " HAVING COUNT(*) > 1 LIMIT 1"
        ).fetchone()
        if has_dupes:
            self._conn.execute(
                "DELETE FROM metric_events"
                " WHERE kind='outcome'"
                " AND resolution IN ('verified','accepted')"
                " AND id NOT IN ("
                "   SELECT MIN(id) FROM metric_events"
                "   WHERE kind='outcome'"
                "     AND resolution IN ('verified','accepted')"
                "   GROUP BY tenant_id, workrun_id, resolution)"
            )
            self._conn.commit()
        self._conn.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_metric_events_outcome"
            " ON metric_events(tenant_id, workrun_id, resolution)"
            " WHERE kind='outcome'"
            "   AND resolution IN ('verified','accepted')"
        )
        self._lock = threading.Lock()

    def close(self) -> None:
        self._conn.close()

    # --- WorkRun + Attempt ---

    def save_run(self, run: WorkRun) -> None:
        with self._lock, self._conn:
            self._save_run_rows(run)

    def save_run_accepted(
        self,
        run: WorkRun,
        detail: dict | None = None,
        manifest: VerificationManifest | None = None,
    ) -> None:
        """Seal commit: the run's VERIFIED row, its verified-outcome
        metric event, and (when given) the manifest land in ONE
        transaction — a crash can never split a sealed run from the
        manifest/metric that proves it. Idempotent on workrun_id: a
        replayed seal write (resume, double-persist) never
        double-counts. Spend fields are summed from the ledger inside
        the same tx — the ledger is the $ truth (invariant 7), never
        caller-supplied numbers.

        The event is resolution='verified' (seal semantics, ts =
        verified_at); acceptance is recorded separately by
        save_outcome_accepted. `detail.cost_coverage` stamps which
        spend classes the usd covers — today the ledger holds only LLM
        gateway calls."""
        with self._lock, self._conn:
            self._save_run_rows(run)
            if manifest is not None:
                self._save_manifest_row(manifest)
            exists = self._conn.execute(
                "SELECT 1 FROM metric_events"
                " WHERE tenant_id=? AND kind='outcome'"
                " AND resolution='verified' AND workrun_id=?",
                (run.task.tenant_id, run.workrun_id),
            ).fetchone()
            if exists is not None:
                return
            self._append_audit(
                run.task.tenant_id,
                "run_verified",
                "workrun",
                run.workrun_id,
                run.workrun_id,
                {
                    "status": run.status.value,
                    "mode": run.task.mode.value,
                    "outcome_type": run.task.outcome_type,
                    "task_digest": audit.workrun_digest(
                        _task_to_json(run.task)
                    ),
                },
                subject_digest=audit.workrun_digest(
                    _task_to_json(run.task)
                ),
            )
            ledger_rows = self._conn.execute(
                "SELECT usd, tokens FROM ledger WHERE workrun_id=?",
                (run.workrun_id,),
            ).fetchall()
            try:
                self._insert_metric_event(
                    run.task.tenant_id,
                    "outcome",
                    outcome=run.task.outcome_type,
                    workrun_id=run.workrun_id,
                    resolution="verified",
                    detail={
                        "usd": float(
                            sum(Decimal(u) for u, _ in ledger_rows)
                        ),
                        "tokens": sum(t for _, t in ledger_rows),
                        "calls": len(ledger_rows),
                        "cost_coverage": ["llm_gateway"],
                        **(detail or {}),
                    },
                )
            except sqlite3.IntegrityError:
                # uq_metric_events_outcome: a second connection already
                # committed this workrun's verified event — the SELECT
                # above ran on our stale snapshot. Already counted; the
                # run/manifest rows staged in this tx still commit.
                pass

    def save_outcome_accepted(
        self,
        run: WorkRun,
        *,
        actor: str,
        via: str,
    ) -> dict:
        """Acceptance event — a VERIFIED run's outcome accepted by a
        user or an automated policy. Emits resolution='accepted' (ts =
        accepted_at), the true North-Star denominator. KernelError
        unless the run is VERIFIED. Idempotent per workrun_id: a replay
        returns the first acceptance ({'replay': True}), never a
        second event — enforced by uq_metric_events_outcome, so the
        guarantee holds across connections, not just this instance's
        lock."""
        if run.status is not TaskStatus.VERIFIED:
            raise KernelError(
                f"workrun {run.workrun_id} is {run.status.value} — "
                "only VERIFIED runs can be accepted"
            )
        with self._lock, self._conn:
            row = self._conn.execute(
                "SELECT ts FROM metric_events"
                " WHERE tenant_id=? AND kind='outcome'"
                " AND resolution='accepted' AND workrun_id=?",
                (run.task.tenant_id, run.workrun_id),
            ).fetchone()
            if row is not None:
                return {"accepted_at": row[0], "replay": True}
            ts = time.time()
            detail = {"actor": actor, "via": via}
            try:
                self._insert_metric_event(
                    run.task.tenant_id,
                    "outcome",
                    outcome=run.task.outcome_type,
                    workrun_id=run.workrun_id,
                    resolution="accepted",
                    detail=detail,
                    ts=ts,
                )
            except sqlite3.IntegrityError:
                # uq_metric_events_outcome: a second connection won the
                # insert race — its row is committed (the constraint
                # only fires against committed state), but our snapshot
                # predates it. Drop the snapshot and read the winner's
                # accepted_at back for the same replay contract.
                self._conn.rollback()
                row = self._conn.execute(
                    "SELECT ts FROM metric_events"
                    " WHERE tenant_id=? AND kind='outcome'"
                    " AND resolution='accepted' AND workrun_id=?",
                    (run.task.tenant_id, run.workrun_id),
                ).fetchone()
                return {"accepted_at": row[0], "replay": True}
            self._append_audit(
                run.task.tenant_id,
                "outcome_accepted",
                "workrun",
                run.workrun_id,
                run.workrun_id,
                {"actor": actor, "via": via},
            )
            return {"accepted_at": ts, "replay": False}

    def _save_run_rows(self, run: WorkRun) -> None:
        """save_run without the lock/tx wrapper — for callers already
        inside `with self._lock, self._conn` composing one transaction."""
        # UPSERT (not REPLACE) so a re-save keeps the row's first-persist
        # time in created_at — REPLACE would delete+insert and lose it.
        now = time.time()
        task_json = _task_to_json(run.task)
        self._conn.execute(
            "INSERT INTO workruns"
            " (workrun_id, tenant_id, task_json, status, receipt_json,"
            "  deliverables_json, updated_at, created_at)"
            " VALUES (?,?,?,?,?,?,?,?)"
            " ON CONFLICT(workrun_id) DO UPDATE SET"
            " tenant_id=excluded.tenant_id,"
            " task_json=excluded.task_json,"
            " status=excluded.status,"
            " receipt_json=excluded.receipt_json,"
            " deliverables_json=excluded.deliverables_json,"
            " updated_at=excluded.updated_at",
            (
                run.workrun_id,
                run.task.tenant_id,
                task_json,
                run.status.value,
                _receipt_to_json(run.receipt),
                _deliverables_to_json(run.deliverables),
                now,
                now,
            ),
        )
        self._conn.execute(
            "DELETE FROM attempts WHERE workrun_id=?", (run.workrun_id,)
        )
        self._conn.executemany(
            "INSERT INTO attempts (workrun_id, seq, attempt_id, status,"
            " deliverables_json, receipt_json, findings_json)"
            " VALUES (?,?,?,?,?,?,?)",
            [
                (
                    run.workrun_id,
                    a.seq,
                    a.attempt_id,
                    a.status.value,
                    _deliverables_to_json(a.deliverables),
                    _receipt_to_json(a.receipt),
                    _checks_to_json(tuple(a.findings)),
                )
                for a in run.attempts
            ],
        )
        # R5-06: every persisted run state is a chained audit fact
        self._append_audit(
            run.task.tenant_id,
            "run_saved",
            "workrun",
            run.workrun_id,
            run.workrun_id,
            {
                "status": run.status.value,
                "mode": run.task.mode.value,
                "outcome_type": run.task.outcome_type,
                "task_digest": audit.workrun_digest(task_json),
            },
            subject_digest=audit.workrun_digest(task_json),
        )

    def load_run(self, workrun_id: str) -> WorkRun:
        # both SELECTs inside the write lock: the async general intake
        # makes a background save_run concurrent with request-thread
        # reads, and an unlocked cursor can be truncated mid-iteration
        # by the writer's commit -> phantom missing rows
        with self._lock:
            row = self._conn.execute(
                "SELECT task_json, status, receipt_json, deliverables_json,"
                " created_at FROM workruns WHERE workrun_id=?",
                (workrun_id,),
            ).fetchone()
            attempt_rows = list(
                self._conn.execute(
                    "SELECT attempt_id, seq, status, deliverables_json,"
                    " receipt_json, findings_json FROM attempts"
                    " WHERE workrun_id=? ORDER BY seq",
                    (workrun_id,),
                )
            )
        if row is None:
            raise KernelError(f"unknown workrun {workrun_id!r}")
        run = WorkRun(
            task=_task_from_json(row[0]),
            workrun_id=workrun_id,
            _status=TaskStatus(row[1]),
            # real first-persist time — the run's birth survives reload,
            # so run-level deadlines anchored to it survive restarts
            created_at=row[4],
        )
        run.attempts.extend(
            Attempt(
                attempt_id=a_id,
                seq=seq,
                status=AttemptStatus(st),
                deliverables=_deliverables_from_json(dj),
                receipt=_receipt_from_json(rj),
                findings=list(_checks_from_json(fj or "[]")),
            )
            for a_id, seq, st, dj, rj, fj in attempt_rows
        )
        # legacy rows (pre-per-attempt-lineage) kept deliverables/receipt
        # on the workrun row — fold them onto the last attempt (the
        # candidate under review) only when that attempt's own column
        # is NULL; a fresh attempt legitimately empty keeps its own []
        legacy_dels = _deliverables_from_json(row[3])
        legacy_rcpt = _receipt_from_json(row[2])
        last = run.current_attempt
        if last is None:
            run._staged_deliverables = legacy_dels
            run._staged_receipt = legacy_rcpt
        else:
            last_row = attempt_rows[-1]
            if last_row[3] is None:
                last.deliverables = legacy_dels
            if last_row[4] is None:
                last.receipt = legacy_rcpt
        return run

    def _load_each(self, workrun_ids: list[str]) -> list[WorkRun]:
        """Load a batch of enumerated ids, skipping rows that vanished
        between enumeration and load (retention sweep, concurrent
        delete) — one gone row must not poison the whole listing."""
        runs: list[WorkRun] = []
        for wid in workrun_ids:
            try:
                runs.append(self.load_run(wid))
            except KernelError:
                _log.warning("run %s vanished mid-listing; skipped", wid)
        return runs

    def list_runs(self, tenant_id: str) -> list[WorkRun]:
        """Tenant-partitioned listing — cross-tenant reads don't exist."""
        with self._lock:
            ids = [
                wr
                for (wr,) in self._conn.execute(
                    "SELECT workrun_id FROM workruns WHERE tenant_id=?"
                    " ORDER BY updated_at",
                    (tenant_id,),
                )
            ]
        return self._load_each(ids)

    def list_runs_by_thread(
        self, tenant_id: str, thread_id: str
    ) -> list[WorkRun]:
        """Runs sharing a task thread (task.context.thread_id) — the
        request-agent UI groups a conversation of runs by it."""
        with self._lock:
            ids = [
                wr
                for (wr,) in self._conn.execute(
                    "SELECT workrun_id FROM workruns WHERE tenant_id=?"
                    " AND json_extract(task_json,'$.context.thread_id')=?"
                    " ORDER BY updated_at",
                    (tenant_id, thread_id),
                )
            ]
        return self._load_each(ids)

    def list_run_statuses(
        self,
        tenant_id: str,
        workrun_ids: list[str] | None = None,
        actor: str | None = None,
        known_outcome_types: set[str] | frozenset[str] = frozenset(),
    ) -> list[dict[str, Any]]:
        """A6-07 `workrun_status` list projection — ONE batched read.

        Per row: `workrun_id`, `status` (raw TaskStatus value — wire
        consumers project, the kernel never relabels),
        `pending_decision` (a status='pending' decisions row exists —
        any kind), `last_event_at` (freshness bound: max of the workrun
        row's last write and any decision created_at/decided_at on the
        run), and `result_class` (`personal_erp`, `non_erp`, or
        `restricted`). The class is based only on persisted outcome_type
        plus the active registry vocabulary. Malformed task JSON is
        omitted because its actor binding cannot be established. Personal
        ERP rows are limited to the matching owner/requester actor.
        `workrun_ids` scopes the projection to a caller's bound id set —
        still one query, never a per-row fetch.
        """
        sql = (
            "SELECT w.workrun_id, w.status, w.updated_at, w.task_json,"
            " EXISTS(SELECT 1 FROM decisions p"
            "        WHERE p.workrun_id = w.workrun_id"
            "          AND p.status = 'pending'),"
            " (SELECT MAX(t) FROM ("
            "   SELECT d.created_at AS t FROM decisions d"
            "    WHERE d.workrun_id = w.workrun_id"
            "   UNION ALL"
            "   SELECT d2.decided_at FROM decisions d2"
            "    WHERE d2.workrun_id = w.workrun_id"
            "      AND d2.decided_at IS NOT NULL))"
            " FROM workruns w WHERE w.tenant_id = ?"
        )
        params: list[Any] = [tenant_id]
        if workrun_ids is not None:
            if not workrun_ids:
                return []
            marks = ",".join("?" for _ in workrun_ids)
            sql += f" AND w.workrun_id IN ({marks})"
            params.extend(workrun_ids)
        sql += " ORDER BY w.updated_at"
        with self._lock:
            rows = self._conn.execute(sql, params).fetchall()
        result = []
        personal_types = {"erp_reads", "erp_write_po"}
        for wid, status, updated_at, task_json, pending, last_decision in rows:
            try:
                task = json.loads(task_json)
            except (TypeError, json.JSONDecodeError):
                # Without valid persisted context the actor boundary cannot
                # be established, so this status row is not disclosed.
                continue
            if not isinstance(task, dict):
                continue
            outcome_type = task.get("outcome_type")
            context = task.get("context")
            if not isinstance(context, dict):
                context = {}

            if isinstance(outcome_type, str) and outcome_type in personal_types:
                if actor is None:
                    continue
                if outcome_type == "erp_reads":
                    owner_matches = context.get("delegated_erp_owner") == actor
                else:
                    proposed_action = context.get("proposed_action")
                    requester = (
                        proposed_action.get("requester")
                        if isinstance(proposed_action, dict)
                        else None
                    )
                    owner_matches = requester == f"{actor}@tenant:{tenant_id}"
                if not owner_matches:
                    continue
                result_class = "personal_erp"
            elif (
                isinstance(outcome_type, str)
                and outcome_type in known_outcome_types
            ):
                result_class = "non_erp"
            else:
                # Missing and legacy/unknown types remain status-only.
                # Consumers must restrict all result-bearing routes.
                result_class = "restricted"

            result.append(
                {
                    "workrun_id": wid,
                    "status": status,
                    "pending_decision": bool(pending),
                    "last_event_at": max(updated_at, last_decision or 0.0),
                    "result_class": result_class,
                }
            )
        return result

    # --- Idempotency keys (POST /tasks dedupe) ---

    def lookup_idempotency_key(
        self, tenant_id: str, key: str, ttl_s: float
    ) -> str | None:
        """Fresh (tenant, key) mapping -> workrun_id; None when absent or
        expired (expired rows are deleted lazily here)."""
        with self._lock, self._conn:
            row = self._conn.execute(
                "SELECT workrun_id, created_at FROM idempotency_keys"
                " WHERE tenant_id=? AND idem_key=?",
                (tenant_id, key),
            ).fetchone()
            if row is None:
                return None
            if row[1] < time.time() - ttl_s:
                self._conn.execute(
                    "DELETE FROM idempotency_keys"
                    " WHERE tenant_id=? AND idem_key=?",
                    (tenant_id, key),
                )
                return None
            return row[0]

    def claim_idempotency_key(
        self, tenant_id: str, key: str, run: WorkRun, ttl_s: float
    ) -> str:
        """Insert-first-wins claim on (tenant, key). On success the fresh
        run row (status RECEIVED) is persisted in the SAME transaction,
        so a racing loser always finds a loadable run behind the key.
        Returns the workrun_id the key resolves to: `run.workrun_id`
        when we won, otherwise the winner's id."""
        now = time.time()
        with self._lock, self._conn:
            # an expired row must not block the claim
            self._conn.execute(
                "DELETE FROM idempotency_keys"
                " WHERE tenant_id=? AND idem_key=? AND created_at<?",
                (tenant_id, key, now - ttl_s),
            )
            try:
                self._conn.execute(
                    "INSERT INTO idempotency_keys"
                    " (tenant_id, idem_key, workrun_id, created_at)"
                    " VALUES (?,?,?,?)",
                    (tenant_id, key, run.workrun_id, now),
                )
            except sqlite3.IntegrityError:
                # UNIQUE conflict = another request won between our
                # lookup and this insert. Its claim committed a run row
                # atomically, so the mapped run normally loads; a row
                # pointing at a deleted run is stale — take it over.
                row = self._conn.execute(
                    "SELECT workrun_id FROM idempotency_keys"
                    " WHERE tenant_id=? AND idem_key=?",
                    (tenant_id, key),
                ).fetchone()
                if row is not None and self._conn.execute(
                    "SELECT 1 FROM workruns WHERE workrun_id=?",
                    (row[0],),
                ).fetchone():
                    return row[0]
                self._conn.execute(
                    "DELETE FROM idempotency_keys"
                    " WHERE tenant_id=? AND idem_key=?",
                    (tenant_id, key),
                )
                self._conn.execute(
                    "INSERT INTO idempotency_keys"
                    " (tenant_id, idem_key, workrun_id, created_at)"
                    " VALUES (?,?,?,?)",
                    (tenant_id, key, run.workrun_id, now),
                )
            self._save_run_rows(run)
            return run.workrun_id

    def sweep_idempotency_keys(self, cutoff_epoch: float) -> None:
        """Drop expired key rows alongside the run retention sweep."""
        with self._lock, self._conn:
            self._conn.execute(
                "DELETE FROM idempotency_keys WHERE created_at<?",
                (cutoff_epoch,),
            )

    # --- EvidenceBundle ---

    def save_bundle(self, bundle: EvidenceBundle, workrun_id: str) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT OR REPLACE INTO bundles (workrun_id, bundle_json)"
                " VALUES (?,?)",
                (workrun_id, _bundle_to_json(bundle)),
            )

    def load_bundle(self, workrun_id: str) -> EvidenceBundle:
        with self._lock:
            row = self._conn.execute(
                "SELECT bundle_json FROM bundles WHERE workrun_id=?",
                (workrun_id,),
            ).fetchone()
        if row is None:
            raise KernelError(f"no bundle for workrun {workrun_id!r}")
        return _bundle_from_json(row[0])

    # --- VerificationManifest ---

    def save_manifest(self, manifest: VerificationManifest) -> None:
        with self._lock, self._conn:
            self._save_manifest_row(manifest)

    def _save_manifest_row(self, manifest: VerificationManifest) -> None:
        """save_manifest without the lock/tx wrapper — for callers
        already inside `with self._lock, self._conn` composing one
        transaction (see `save_run_accepted`'s seal commit)."""
        self._conn.execute(
            "INSERT OR REPLACE INTO manifests"
            " (workrun_id, checks_json, manifest_hash, seal,"
            "  deliverables_json, key_id)"
            " VALUES (?,?,?,?,?,?)",
            (
                manifest.workrun_id,
                _checks_to_json(manifest.checks),
                manifest.manifest_hash,
                manifest.seal,
                json.dumps(list(manifest.deliverables)),
                manifest.key_id,
            ),
        )
        # R5-06: the seal is the readback receipt — attest it. Tenant
        # resolves through the run row; a manifest without a run row
        # (store-level orphan) is unreachable via the API and skipped.
        trow = self._conn.execute(
            "SELECT tenant_id FROM workruns WHERE workrun_id=?",
            (manifest.workrun_id,),
        ).fetchone()
        if trow is not None:
            self._append_audit(
                trow[0],
                "manifest_sealed",
                "manifest",
                manifest.workrun_id,
                manifest.workrun_id,
                {
                    "workrun_id": manifest.workrun_id,
                    "manifest_hash": manifest.manifest_hash,
                    "key_id": manifest.key_id,
                    "seal_present": manifest.seal is not None,
                },
                subject_digest=self._audit_subject_digest_for(
                    "manifest", manifest.workrun_id, trow[0]
                ),
            )

    def load_manifest(self, workrun_id: str) -> VerificationManifest:
        with self._lock:
            row = self._conn.execute(
                "SELECT checks_json, manifest_hash, seal, deliverables_json,"
                " key_id FROM manifests WHERE workrun_id=?",
                (workrun_id,),
            ).fetchone()
        if row is None:
            raise KernelError(f"no manifest for workrun {workrun_id!r}")
        return VerificationManifest(
            workrun_id=workrun_id,
            checks=_checks_from_json(row[0]),
            manifest_hash=row[1],
            seal=row[2],
            key_id=row[4],
            deliverables=tuple(json.loads(row[3] or "[]")),
        )

    def load_manifest_by_hash(
        self, manifest_hash: str
    ) -> VerificationManifest:
        """Public permalink lookup — the hash is the capability, so this
        read is intentionally NOT tenant-partitioned (anyone holding the
        hash can already verify the sealed bytes it commits to)."""
        with self._lock:
            row = self._conn.execute(
                "SELECT workrun_id, checks_json, manifest_hash, seal,"
                " deliverables_json, key_id FROM manifests"
                " WHERE manifest_hash=?",
                (manifest_hash,),
            ).fetchone()
        if row is None:
            raise KernelError(f"unknown manifest hash {manifest_hash!r}")
        return VerificationManifest(
            workrun_id=row[0],
            checks=_checks_from_json(row[1]),
            manifest_hash=row[2],
            seal=row[3],
            key_id=row[5],
            deliverables=tuple(json.loads(row[4] or "[]")),
        )

    def tenant_of_workrun(self, workrun_id: str) -> str | None:
        """The owning tenant of a workrun, or None when the run row is
        gone. Used to scope `GET /verify/{hash}?full=1` to the manifest's
        owner — a manifest survives its run (audit carve-out), so a
        purged run leaves ownership unverifiable and callers deny."""
        with self._lock:
            row = self._conn.execute(
                "SELECT tenant_id FROM workruns WHERE workrun_id=?",
                (workrun_id,),
            ).fetchone()
        return row[0] if row else None

    # --- Spend ledger ---

    def _ledger_scope(self, workrun_id: str) -> tuple[Any, Any]:
        """(tenant_id, outcome_type) for a ledger row — denormalized at
        insert so the spend survives delete_run (WP-01). (None, None)
        when the workrun row doesn't exist — e.g. an admission settle
        keyed by a product execution_run_id rather than a kernel
        workrun_id; the tenant column is then the caller's job (see
        settle_admission)."""
        row = self._conn.execute(
            "SELECT tenant_id,"
            " json_extract(task_json,'$.outcome_type')"
            " FROM workruns WHERE workrun_id=?",
            (workrun_id,),
        ).fetchone()
        if row:
            return (row[0], row[1])
        if workrun_id.startswith("intent:"):
            # intent-routing model charges carry their tenant in the
            # synthetic id `intent:<tenant>:<ns>` minted at the intake
            # BudgetGuard (app.py) — no workrun row ever exists for
            # them, but the spend still belongs to the tenant's CpAO.
            # Tenant = between 'intent:' and the trailing ':<ns>' so a
            # tenant name containing ':' is not split across the
            # tenant boundary (SEC follow-up on #115)
            parts = workrun_id.split(":")
            if len(parts) >= 3 and parts[-1].isdigit() and parts[1]:
                return (":".join(parts[1:-1]), None)
        return (None, None)

    def save_spend(self, entry: SpendEntry) -> None:
        with self._lock, self._conn:
            tenant_id, outcome_type = self._ledger_scope(
                entry.workrun_id
            )
            self._conn.execute(
                "INSERT INTO ledger"
                " (workrun_id, model, tokens, usd, at, virtual_key,"
                "  tenant_id, outcome_type)"
                " VALUES (?,?,?,?,?,?,?,?)",
                (
                    entry.workrun_id,
                    entry.model,
                    entry.tokens,
                    str(entry.usd),
                    entry.at,
                    entry.virtual_key,
                    tenant_id,
                    outcome_type,
                ),
            )

    def load_ledger(self, workrun_id: str) -> list[SpendEntry]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT workrun_id, model, tokens, usd, at, virtual_key"
                " FROM ledger WHERE workrun_id=? ORDER BY id",
                (workrun_id,),
            ).fetchall()
        return [
            SpendEntry(
                workrun_id=wr,
                model=model,
                tokens=tokens,
                usd=Decimal(usd),
                at=at,
                virtual_key=virtual_key,
            )
            for wr, model, tokens, usd, at, virtual_key in rows
        ]

    # --- Budget admission (A3 Task 5 — remote product-lane authority) ---
    #
    # These methods run their whole check+mutate inside `self._lock` +
    # `self._conn` (one transaction): the precheck and the reservation
    # insert are atomic — two concurrent admissions cannot both pass the
    # cap. NOTE: `self._lock` is NOT reentrant — never call the public
    # load_* helpers from inside these blocks; inline the SQL instead.

    def _expire_pending(self, now: float) -> None:
        """Lazy pending -> expired transition — callers must already be
        inside `self._lock` + `self._conn`. A reservation whose caller
        never settled/released (crashed client, lost RPC — e.g. a
        retried model call's orphaned hold) stops being 'pending' at
        `expires_at`: the row already stopped counting toward the cap at
        that instant; the status flip makes the audit honest. `expired`
        is settleable like `pending` — money actually spent must still
        be recorded — but never revive-eligible on its own; the revive
        path is admission_key replay in `admit_spend`."""
        expiring = self._conn.execute(
            "SELECT admission_id, tenant_id, execution_run_id"
            " FROM budget_admissions"
            " WHERE status='pending' AND expires_at<=?",
            (now,),
        ).fetchall()
        if not expiring:
            return
        self._conn.execute(
            "UPDATE budget_admissions SET status='expired'"
            " WHERE status='pending' AND expires_at<=?",
            (now,),
        )
        for admission_id, tenant_id, execution_run_id in expiring:
            self._append_audit(
                tenant_id,
                "admission_expired",
                "budget_admission",
                admission_id,
                execution_run_id,
                {"status": "expired"},
                subject_digest=self._audit_subject_digest_for(
                    "budget_admission", admission_id, tenant_id
                ),
            )

    def _budget_reserved_usd(
        self, tenant_id: str, execution_run_id: str, now: float
    ) -> Decimal:
        """Sum of pending, unexpired reservations for the run — the
        in-flight hold on the cap. Past `expires_at` a row stops counting
        here and transitions to 'expired' on the next admission touch —
        money already spent by the call it covered must still settle
        into the ledger (expired stays settleable)."""
        rows = self._conn.execute(
            "SELECT reserve_usd FROM budget_admissions"
            " WHERE tenant_id=? AND execution_run_id=?"
            " AND status='pending' AND expires_at>?",
            (tenant_id, execution_run_id, now),
        ).fetchall()
        return sum((Decimal(r[0]) for r in rows), Decimal("0"))

    def _budget_spent_usd(self, execution_run_id: str) -> Decimal:
        """Ledger spend attributed to this execution run — the $ truth
        (ledger is keyed by `workrun_id`; a product execution_run_id
        reuses that column)."""
        rows = self._conn.execute(
            "SELECT usd FROM ledger WHERE workrun_id=?",
            (execution_run_id,),
        ).fetchall()
        return sum((Decimal(r[0]) for r in rows), Decimal("0"))

    def _budget_account_view(
        self, tenant_id: str, execution_run_id: str, now: float
    ) -> dict | None:
        """Lock-free core of `budget_account_view` — callers inside
        `with self._lock` use this; the public wrapper owns the lock."""
        row = self._conn.execute(
            "SELECT cap_usd, created_at FROM budget_accounts"
            " WHERE tenant_id=? AND execution_run_id=?",
            (tenant_id, execution_run_id),
        ).fetchone()
        if row is None:
            return None
        return {
            "tenant_id": tenant_id,
            "execution_run_id": execution_run_id,
            "cap_usd": Decimal(row[0]),
            "spent_usd": self._budget_spent_usd(execution_run_id),
            "reserved_usd": self._budget_reserved_usd(
                tenant_id, execution_run_id, now
            ),
            "created_at": row[1],
        }

    def budget_account_view(
        self, tenant_id: str, execution_run_id: str
    ) -> dict | None:
        """Audit view: pinned cap + ledger spend + open reservations.
        None when the run has no budget account yet."""
        with self._lock, self._conn:
            now = time.time()
            self._expire_pending(now)
            return self._budget_account_view(
                tenant_id, execution_run_id, now
            )

    def _tenant_spend_usd(
        self, tenant_id: str, since_ts: float, now: float
    ) -> Decimal:
        """Tenant spend inside the window [since_ts, now]: settled
        ledger $ (denormalized tenant_id carries every lane — WP-01,
        #115's intent:/admission-scoped rows included) PLUS pending
        unexpired reservations — in-flight holds that may still settle
        and must count toward the cap or a tenant could overspend by
        multiplying concurrent runs. Lock-free core of `tenant_spend`;
        callers inside `with self._lock` use this directly."""
        spent = sum(
            (
                Decimal(r[0])
                for r in self._conn.execute(
                    "SELECT usd FROM ledger"
                    " WHERE tenant_id=? AND at>=?",
                    (tenant_id, since_ts),
                ).fetchall()
            ),
            Decimal("0"),
        )
        reserved = sum(
            (
                Decimal(r[0])
                for r in self._conn.execute(
                    "SELECT reserve_usd FROM budget_admissions"
                    " WHERE tenant_id=? AND status='pending'"
                    " AND expires_at>? AND created_at>=?",
                    (tenant_id, now, since_ts),
                ).fetchall()
            ),
            Decimal("0"),
        )
        return spent + reserved

    def tenant_spend(
        self, tenant_id: str, since_ts: float
    ) -> Decimal:
        """Window spend for one tenant — the numerator tenant caps
        compare against (rolling windows, not calendar). See
        `_tenant_spend_usd` for the exact accounting."""
        with self._lock, self._conn:
            now = time.time()
            self._expire_pending(now)
            return self._tenant_spend_usd(tenant_id, since_ts, now)

    def admit_spend(
        self,
        *,
        tenant_id: str,
        execution_run_id: str,
        cap_usd: Decimal,
        reserve_usd: Decimal,
        admission_key: str | None,
        ttl_s: float,
        run_cap_usd: Decimal | None = None,
        tenant_window_caps: tuple = (),
    ) -> dict:
        """Atomic precheck + reserve — deny BEFORE the call (invariant 7).

        On first admission for (tenant, run) the account is created with
        the declared `cap_usd`; later admissions declaring a different
        cap get BudgetCapMismatch (the recorded cap is authoritative).
        `admission_key` dedupes retries: a replayed key returns the
        original live reservation (`replayed=True`), never a second
        hold. Replaying a key whose row already closed (released —
        the attempt failed — or expired — the hold lapsed unclosed)
        REVIVES that same row through the normal precheck: a retried
        call re-presents its call identity and carries one reservation
        across attempts instead of minting a second row or running
        unreserved and failing its settle at 409.
        Raises BudgetExceeded when spent + open reservations + this
        reserve would breach the cap — the caller must not invoke the
        provider.

        `run_cap_usd` is a server-side floor on the run-level cap: the
        effective ceiling is `min(pinned cap_usd, run_cap_usd)` — the
        pinned account value never loosens, env only tightens.
        `tenant_window_caps` = (name, window_seconds, cap_usd) entries
        (rolling windows): when tenant spend in a window + this reserve
        would breach the cap, TenantBudgetExceeded names the window.
        Every configured ceiling is evaluated and the TIGHTEST breach
        (lowest remaining headroom) names the denial — the lowest
        applicable cap wins, per P1 cost control."""
        if cap_usd <= 0:
            raise KernelError("cap_usd must be positive")
        if reserve_usd < 0:
            raise KernelError("reserve_usd cannot be negative")
        with self._lock, self._conn:
            now = time.time()
            self._expire_pending(now)
            revive_id: str | None = None
            if admission_key:
                replay = self._conn.execute(
                    "SELECT admission_id, reserve_usd, expires_at, status"
                    " FROM budget_admissions"
                    " WHERE tenant_id=? AND admission_key=?",
                    (tenant_id, admission_key),
                ).fetchone()
                if replay is not None and replay[3] in (
                    "pending",
                    "settled",
                ):
                    view = self._budget_account_view(
                        tenant_id, execution_run_id, now
                    )
                    return {
                        "replayed": True,
                        "admission_id": replay[0],
                        "reserve_usd": Decimal(replay[1]),
                        "expires_at": replay[2],
                        "cap_usd": view["cap_usd"] if view else cap_usd,
                        "spent_usd": view["spent_usd"] if view else Decimal("0"),
                        "reserved_usd": (
                            view["reserved_usd"] if view else Decimal("0")
                        ),
                    }
                if replay is not None:
                    # released/expired: this key's logical call is being
                    # retried — fall through and revive THAT row under the
                    # same precheck instead of returning a dead
                    # reservation or minting a second hold.
                    revive_id = replay[0]
            self._conn.execute(
                "INSERT OR IGNORE INTO budget_accounts"
                " (tenant_id, execution_run_id, cap_usd, created_at)"
                " VALUES (?,?,?,?)",
                (tenant_id, execution_run_id, str(cap_usd), now),
            )
            row = self._conn.execute(
                "SELECT cap_usd FROM budget_accounts"
                " WHERE tenant_id=? AND execution_run_id=?",
                (tenant_id, execution_run_id),
            ).fetchone()
            recorded_cap = Decimal(row[0])
            if recorded_cap != cap_usd:
                raise BudgetCapMismatch(
                    f"{execution_run_id}: declared cap {cap_usd} != "
                    f"recorded cap {recorded_cap} — the account's pinned "
                    "cap is authoritative"
                )
            spent = self._budget_spent_usd(execution_run_id)
            reserved = self._budget_reserved_usd(
                tenant_id, execution_run_id, now
            )
            cap_eff = (
                min(recorded_cap, run_cap_usd)
                if run_cap_usd is not None
                else recorded_cap
            )
            # Every configured ceiling is evaluated and the TIGHTEST
            # breach (lowest remaining headroom) names the denial — the
            # lowest applicable cap wins (P1: run-level, then tenant
            # day/month windows over the shared ledger).
            run_headroom = cap_eff - spent - reserved
            if reserve_usd > run_headroom:
                breach: tuple | None = (
                    "run",
                    run_headroom,
                    spent,
                    cap_eff,
                )
            else:
                breach = None
            for name, secs, wcap in tenant_window_caps:
                w_spend = self._tenant_spend_usd(
                    tenant_id, now - secs, now
                )
                if w_spend + reserve_usd > wcap:
                    headroom = wcap - w_spend
                    if breach is None or headroom < breach[1]:
                        breach = ("tenant", headroom, w_spend, wcap, name)
            if breach is not None:
                if breach[0] == "run":
                    raise BudgetExceeded(
                        f"{execution_run_id}: spent ${spent} + reserved "
                        f"${reserved} + reserve ${reserve_usd} would "
                        f"breach cap ${cap_eff} — denied before the call"
                    )
                raise TenantBudgetExceeded(
                    tenant_id=tenant_id,
                    window=breach[4],
                    spend_usd=breach[2],
                    cap_usd=breach[3],
                )
            admission_id = f"adm-{uuid.uuid4().hex[:16]}"
            expires_at = now + ttl_s
            if revive_id is not None:
                # Re-hold the call's own reservation row: one row per
                # logical call across its attempts (unique index keeps
                # the key 1:1 — revive re-pends the row in place rather
                # than inserting a twin).
                admission_id = revive_id
                self._conn.execute(
                    "UPDATE budget_admissions SET status='pending',"
                    " reserve_usd=?, created_at=?, expires_at=?,"
                    " settled_usd=NULL, settled_tokens=NULL"
                    " WHERE admission_id=?",
                    (str(reserve_usd), now, expires_at, revive_id),
                )
            else:
                self._conn.execute(
                    "INSERT INTO budget_admissions"
                    " (admission_id, tenant_id, execution_run_id,"
                    " reserve_usd, status, created_at, expires_at,"
                    " admission_key)"
                    " VALUES (?,?,?,?, 'pending', ?,?,?)",
                    (
                        admission_id,
                        tenant_id,
                        execution_run_id,
                        str(reserve_usd),
                        now,
                        expires_at,
                        admission_key,
                    ),
                )
            self._append_audit(
                tenant_id,
                "budget_admitted",
                "budget_admission",
                admission_id,
                execution_run_id,
                {
                    "execution_run_id": execution_run_id,
                    "status": "pending",
                    "cap_usd": str(cap_usd),
                    "reserve_usd": str(reserve_usd),
                },
                subject_digest=self._audit_subject_digest_for(
                    "budget_admission", admission_id, tenant_id
                ),
            )
            return {
                "replayed": False,
                "admission_id": admission_id,
                "reserve_usd": reserve_usd,
                "expires_at": expires_at,
                "cap_usd": recorded_cap,
                "spent_usd": spent,
                "reserved_usd": reserved + reserve_usd,
            }

    def settle_admission(
        self,
        *,
        admission_id: str,
        usd: Decimal,
        tokens: int,
        model: str,
    ) -> dict:
        """Record the metered charge and close the reservation.

        Idempotent: replay on a settled admission returns the recorded
        charge without double-writing the ledger. Settling an expired
        reservation still charges — money already spent must be
        accounted. The ledger records the ACTUAL usd even past the cap
        (provider-side truth; `overshoot` flags the breach). A released
        admission cannot settle."""
        if usd < 0:
            raise KernelError("settle usd cannot be negative")
        if tokens < 0:
            raise KernelError("settle tokens cannot be negative")
        with self._lock, self._conn:
            self._expire_pending(time.time())
            row = self._conn.execute(
                "SELECT tenant_id, execution_run_id, status,"
                " settled_usd, settled_tokens"
                " FROM budget_admissions WHERE admission_id=?",
                (admission_id,),
            ).fetchone()
            if row is None:
                raise BudgetAdmissionStateError(
                    f"unknown admission {admission_id!r}"
                )
            tenant_id, execution_run_id, status = row[0], row[1], row[2]
            if status == "settled":
                spent = self._budget_spent_usd(execution_run_id)
                return {
                    "replayed": True,
                    "admission_id": admission_id,
                    "charged_usd": Decimal(row[3]),
                    "tokens": row[4],
                    "spent_usd": spent,
                    "overshoot": self._account_overshoot(
                        tenant_id, execution_run_id, spent
                    ),
                }
            if status == "released":
                raise BudgetAdmissionStateError(
                    f"{admission_id}: released reservations cannot settle"
                )
            # pending|expired -> settle: an expired hold's late charge is
            # still real spend — always account it.
            entry = SpendEntry(
                workrun_id=execution_run_id,
                model=model,
                tokens=int(tokens),
                usd=usd,
                virtual_key=f"adm:{admission_id}",
            )
            _, adm_outcome = self._ledger_scope(execution_run_id)
            self._conn.execute(
                "INSERT INTO ledger"
                " (workrun_id, model, tokens, usd, at, virtual_key,"
                "  tenant_id, outcome_type)"
                " VALUES (?,?,?,?,?,?,?,?)",
                (
                    entry.workrun_id,
                    entry.model,
                    entry.tokens,
                    str(entry.usd),
                    entry.at,
                    entry.virtual_key,
                    tenant_id,
                    adm_outcome,
                ),
            )
            self._conn.execute(
                "UPDATE budget_admissions SET status='settled',"
                " settled_usd=?, settled_tokens=? WHERE admission_id=?",
                (str(usd), int(tokens), admission_id),
            )
            self._append_audit(
                tenant_id,
                "admission_settled",
                "budget_admission",
                admission_id,
                execution_run_id,
                {"execution_run_id": execution_run_id, "status": "settled"},
                subject_digest=self._audit_subject_digest_for(
                    "budget_admission", admission_id, tenant_id
                ),
            )
            spent = self._budget_spent_usd(execution_run_id)
            return {
                "replayed": False,
                "admission_id": admission_id,
                "charged_usd": usd,
                "tokens": int(tokens),
                "spent_usd": spent,
                "overshoot": self._account_overshoot(
                    tenant_id, execution_run_id, spent
                ),
            }

    def _account_overshoot(
        self, tenant_id: str, execution_run_id: str, spent: Decimal
    ) -> bool:
        row = self._conn.execute(
            "SELECT cap_usd FROM budget_accounts"
            " WHERE tenant_id=? AND execution_run_id=?",
            (tenant_id, execution_run_id),
        ).fetchone()
        return row is not None and spent > Decimal(row[0])

    def admission_tenant(self, admission_id: str) -> str | None:
        """Tenant that owns an admission — for tenant-scoped endpoint
        authorization (cross-tenant existence hides behind 404)."""
        with self._lock:
            row = self._conn.execute(
                "SELECT tenant_id FROM budget_admissions"
                " WHERE admission_id=?",
                (admission_id,),
            ).fetchone()
        return row[0] if row is not None else None

    def release_admission(self, *, admission_id: str) -> dict:
        """Close a pending reservation with no charge (the call failed
        before metering). Idempotent on released rows; an expired row is
        already closed uncharged so a late release is a no-op success; a
        settled reservation cannot be released."""
        with self._lock, self._conn:
            self._expire_pending(time.time())
            row = self._conn.execute(
                "SELECT status FROM budget_admissions WHERE admission_id=?",
                (admission_id,),
            ).fetchone()
            if row is None:
                raise BudgetAdmissionStateError(
                    f"unknown admission {admission_id!r}"
                )
            if row[0] == "expired":
                return {"admission_id": admission_id, "released": True}
            if row[0] == "settled":
                raise BudgetAdmissionStateError(
                    f"{admission_id}: settled reservations cannot release"
                )
            self._conn.execute(
                "UPDATE budget_admissions SET status='released'"
                " WHERE admission_id=?",
                (admission_id,),
            )
            row = self._conn.execute(
                "SELECT tenant_id, execution_run_id"
                " FROM budget_admissions WHERE admission_id=?",
                (admission_id,),
            ).fetchone()
            self._append_audit(
                row[0],
                "admission_released",
                "budget_admission",
                admission_id,
                row[1],
                {"status": "released"},
                subject_digest=self._audit_subject_digest_for(
                    "budget_admission", admission_id, row[0]
                ),
            )
            return {"admission_id": admission_id, "released": True}

    # --- HumanDecision ---

    def save_decision(self, d: HumanDecision) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT OR REPLACE INTO decisions"
                " (decision_id, workrun_id, prompt, options_json, status,"
                "  decided_by, answer, created_at, decided_at, kind,"
                "  decider_label, payload_hash)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    d.decision_id,
                    d.workrun_id,
                    d.prompt,
                    json.dumps(
                        [
                            {
                                "id": o.id,
                                "label": o.label,
                                "action": o.action,
                                "follow_up_prompt": o.follow_up_prompt,
                                "context_patch": o.context_patch,
                            }
                            for o in d.options
                        ],
                        ensure_ascii=False,
                    ),
                    d.status.value,
                    d.decided_by,
                    d.answer,
                    d.created_at,
                    d.decided_at,
                    d.kind,
                    d.decider_label,
                    d.payload_hash,
                ),
            )
            # tenant derives from the run row (decisions carry no tenant
            # column); an orphaned store-level write is unauditable and
            # unreachable via the API — skip rather than fabricate
            trow = self._conn.execute(
                "SELECT tenant_id FROM workruns WHERE workrun_id=?",
                (d.workrun_id,),
            ).fetchone()
            if trow is not None:
                self._append_audit(
                    trow[0],
                    "decision_recorded",
                    "decision",
                    d.decision_id,
                    d.workrun_id,
                    {
                        "workrun_id": d.workrun_id,
                        "kind": d.kind,
                        "status": d.status.value,
                        "decided_by": d.decided_by,
                        "payload_hash": d.payload_hash,
                    },
                    subject_digest=self._audit_subject_digest_for(
                        "decision", d.decision_id, trow[0]
                    ),
                )

    def _row_to_decision(self, row: tuple[Any, ...]) -> HumanDecision:
        return HumanDecision(
            decision_id=row[0],
            workrun_id=row[1],
            prompt=row[2],
            options=tuple(json.loads(row[3] or "[]") or ()),
            status=DecisionStatus(row[4]),
            decided_by=row[5],
            answer=row[6],
            created_at=row[7],
            decided_at=row[8],
            kind=row[9] or "approval",
            decider_label=row[10] if len(row) > 10 else None,
            payload_hash=row[11] if len(row) > 11 else None,
        )

    def load_decision(self, decision_id: str) -> HumanDecision:
        with self._lock:
            row = self._conn.execute(
                "SELECT decision_id, workrun_id, prompt, options_json, status,"
                " decided_by, answer, created_at, decided_at, kind,"
                " decider_label, payload_hash FROM decisions WHERE decision_id=?",
                (decision_id,),
            ).fetchone()
        if row is None:
            raise KernelError(f"unknown decision {decision_id!r}")
        return self._row_to_decision(row)

    def list_decisions(self, workrun_id: str) -> list[HumanDecision]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT decision_id, workrun_id, prompt, options_json, status,"
                " decided_by, answer, created_at, decided_at, kind,"
                " decider_label, payload_hash FROM decisions"
                " WHERE workrun_id=? ORDER BY created_at",
                (workrun_id,),
            ).fetchall()
        return [self._row_to_decision(row) for row in rows]

    def list_pending_decisions(self, workrun_id: str) -> list[HumanDecision]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT decision_id, workrun_id, prompt, options_json, status,"
                " decided_by, answer, created_at, decided_at, kind,"
                " decider_label, payload_hash FROM decisions"
                " WHERE workrun_id=? AND status=? ORDER BY created_at",
                (workrun_id, DecisionStatus.PENDING.value),
            ).fetchall()
        return [self._row_to_decision(row) for row in rows]

    # --- Acceptance contracts (spec 005) ---
    #
    # Per-run, versioned: the model proposes, a human approves (the
    # decision_id lands in approved_by — outside the contract_hash).
    # Rows are append-mostly; save_contract upserts a version so an
    # approval can be recorded in place.

    def save_contract(self, contract) -> None:
        """Upsert one contract version (approval is a column update,
        not a new version)."""
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT OR REPLACE INTO acceptance_contracts"
                " (workrun_id, version, payload_json, contract_hash,"
                "  proposed_by, approved_by, created_at)"
                " VALUES (?,?,?,?,?,?,?)",
                (
                    contract.workrun_id,
                    contract.version,
                    json.dumps(contract.to_dict(), sort_keys=True),
                    contract.contract_hash,
                    contract.proposed_by,
                    contract.approved_by,
                    time.time(),
                ),
            )

    def load_contract(
        self, workrun_id: str, version: int | None = None
    ):
        """Latest version (or a pinned one). None when absent."""
        from .contract import AcceptanceContract

        if version is None:
            with self._lock:
                row = self._conn.execute(
                    "SELECT payload_json FROM acceptance_contracts"
                    " WHERE workrun_id=? ORDER BY version DESC LIMIT 1",
                    (workrun_id,),
                ).fetchone()
        else:
            with self._lock:
                row = self._conn.execute(
                    "SELECT payload_json FROM acceptance_contracts"
                    " WHERE workrun_id=? AND version=?",
                    (workrun_id, version),
                ).fetchone()
        if row is None:
            return None
        return AcceptanceContract.from_dict(json.loads(row[0]))

    def load_approved_contract(self, workrun_id: str):
        """The latest APPROVED contract version — the one the run must
        satisfy at seal time."""
        from .contract import AcceptanceContract

        with self._lock:
            row = self._conn.execute(
                "SELECT payload_json FROM acceptance_contracts"
                " WHERE workrun_id=? AND approved_by IS NOT NULL"
                " ORDER BY version DESC LIMIT 1",
                (workrun_id,),
            ).fetchone()
        if row is None:
            return None
        return AcceptanceContract.from_dict(json.loads(row[0]))

    # --- Metric events (P1.5 telemetry) ---
    #
    # Append-only counters feeding governed_resolution_rate
    # (involvement_rate x in_lane_success, breadth-council ROUND2).
    # kind:  "intake"  — one row per POST /tasks reaching the router
    #                   (outcome NULL = fell through to clarify)
    #        "clarify" — a clarify turn resolved: "converted" (the
    #                   follow-up routed) or "reclarified" (it fell
    #                   through again); a clarify unanswered past its
    #                   TTL is dead — computed at read, never written.
    #        "run"     — run resolution: "sealed_approved" | "rejected"
    #                   | "resubmit" | "failed" ("abandoned" is an
    #                   age-derived state, also read-computed).
    #        "outcome" — North-Star bookkeeping (spec §11/§16):
    #                   resolution "verified" = run sealed VERIFIED,
    #                   written by save_run_accepted in the seal's own
    #                   transaction (idempotent per workrun_id). ts is
    #                   verified_at; detail carries ledger-derived
    #                   {usd, tokens, calls, lane, cost_coverage}.
    #                   resolution "accepted" = a user or automated
    #                   policy accepted the VERIFIED outcome, written
    #                   by save_outcome_accepted (idempotent). ts is
    #                   accepted_at; detail carries {actor, via} —
    #                   the metric denominator is acceptance, not seal.
    # Rows carry hashes/ids only — intent text never lands here (PII).

    def _insert_metric_event(
        self,
        tenant_id: str,
        kind: str,
        *,
        intent_hash: str | None = None,
        route_via: str | None = None,
        outcome: str | None = None,
        workrun_id: str | None = None,
        resolution: str | None = None,
        detail: dict | None = None,
        ts: float | None = None,
    ) -> None:
        """Insert a metric_events row — no lock/tx wrapper, for callers
        already inside `with self._lock, self._conn` composing one
        transaction (see `save_clarify_intake`)."""
        self._conn.execute(
            "INSERT INTO metric_events"
            " (tenant_id, kind, ts, intent_hash, route_via, outcome,"
            "  workrun_id, resolution, detail_json)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            (
                tenant_id,
                kind,
                time.time() if ts is None else ts,
                intent_hash,
                route_via,
                outcome,
                workrun_id,
                resolution,
                json.dumps(detail, sort_keys=True)
                if detail is not None
                else None,
            ),
        )

    def save_metric_event(
        self,
        tenant_id: str,
        kind: str,
        *,
        intent_hash: str | None = None,
        route_via: str | None = None,
        outcome: str | None = None,
        workrun_id: str | None = None,
        resolution: str | None = None,
        detail: dict | None = None,
        ts: float | None = None,
    ) -> None:
        """Append one telemetry row. `detail` must be small structured
        data (ids/flags) — never free text."""
        with self._lock, self._conn:
            self._insert_metric_event(
                tenant_id,
                kind,
                intent_hash=intent_hash,
                route_via=route_via,
                outcome=outcome,
                workrun_id=workrun_id,
                resolution=resolution,
                detail=detail,
                ts=ts,
            )

    def list_metric_events(
        self,
        tenant_id: str,
        *,
        kind: str | None = None,
        since_ts: float | None = None,
    ) -> list[dict]:
        """Tenant-partitioned event stream, oldest first."""
        sql = (
            "SELECT id, kind, ts, intent_hash, route_via, outcome,"
            " workrun_id, resolution, detail_json"
            " FROM metric_events WHERE tenant_id=?"
        )
        params: list[Any] = [tenant_id]
        if kind is not None:
            sql += " AND kind=?"
            params.append(kind)
        if since_ts is not None:
            sql += " AND ts>=?"
            params.append(since_ts)
        sql += " ORDER BY id"
        with self._lock:
            rows = self._conn.execute(sql, params).fetchall()
        cols = (
            "id", "kind", "ts", "intent_hash", "route_via", "outcome",
            "workrun_id", "resolution", "detail_json",
        )
        return [dict(zip(cols, r)) for r in rows]

    def unaccepted_policy_verified(self) -> list[tuple[str, str]]:
        """(tenant_id, workrun_id) pairs whose verified event recorded
        `auto_accept_pending: true` at seal time but no accepted event
        exists — the crash window between the atomic seal commit and
        the policy emit (issue #111). Used by boot reconciliation to
        replay the RECORDED policy intent; never infers acceptance the
        seal didn't record."""
        with self._lock:
            return self._conn.execute(
                "SELECT v.tenant_id, v.workrun_id FROM metric_events v"
                " WHERE v.kind='outcome' AND v.resolution='verified'"
                " AND json_extract(v.detail_json,'$.auto_accept_pending')=1"
                " AND NOT EXISTS ("
                "   SELECT 1 FROM metric_events a"
                "   WHERE a.kind='outcome' AND a.resolution='accepted'"
                "     AND a.tenant_id=v.tenant_id"
                "     AND a.workrun_id=v.workrun_id"
                " ) ORDER BY v.id",
            ).fetchall()

    def open_clarify_intake(
        self, tenant_id: str, min_ts: float
    ) -> tuple[int, str | None] | None:
        """The tenant's newest UNRESOLVED clarify intake still inside
        its answer window (ts >= min_ts), as (event_id, intent_hash).

        "Unresolved" = no 'clarify' event references it via
        detail.intake_id. At most one is open at a time: every intake
        resolves the previous open clarify before it can open another.
        """
        with self._lock:
            return self._conn.execute(
                "SELECT e.id, e.intent_hash FROM metric_events e"
                " WHERE e.tenant_id=? AND e.kind='intake'"
                " AND e.outcome IS NULL AND e.ts>=?"
                " AND NOT EXISTS ("
                "   SELECT 1 FROM metric_events r"
                "   WHERE r.tenant_id=e.tenant_id AND r.kind='clarify'"
                "   AND json_extract(r.detail_json,'$.intake_id')=e.id"
                " )"
                " ORDER BY e.id DESC LIMIT 1",
                (tenant_id, min_ts),
            ).fetchone()

    def clarify_resolutions(self, tenant_id: str) -> dict[int, str]:
        """{intake_event_id: resolution} — which clarify intakes are
        resolved and how ('converted' | 'reclarified')."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT json_extract(detail_json,'$.intake_id'),"
                " resolution FROM metric_events"
                " WHERE tenant_id=? AND kind='clarify'",
                (tenant_id,),
            ).fetchall()
        return {i: r for i, r in rows if i is not None}

    # --- Demand intents (lane-assist "giá trị phụ rẻ nhất") ---------
    #
    # One row per intake that fell through to clarify — demand the
    # registry could not serve, logged whether or not the user ever
    # runs an assist lane (breadth-council 03-gap-catalog: unmapped
    # intents are pack-roadmap input, on-prem per tenant).
    # PII: raw intent text NEVER lands here — sha256[:16] hashes only
    # (exact + normalized-prefix) plus the text length, per AGENTS.md
    # "Log không in PII". intent_hash joins back to the intake event;
    # prefix_hash clusters demands that share an opening phrase.

    def _insert_demand_intent(
        self,
        tenant_id: str,
        intent_hash: str,
        prefix_hash: str,
        intent_len: int,
        *,
        route_via: str | None = None,
        ts: float | None = None,
    ) -> None:
        """Insert a demand_intents row — no lock/tx wrapper, for
        callers composing one transaction (`save_clarify_intake`).
        Callers pass hashes + length only — raw intent never lands
        here (PII)."""
        self._conn.execute(
            "INSERT INTO demand_intents"
            " (tenant_id, ts, intent_hash, prefix_hash, intent_len,"
            "  route_via)"
            " VALUES (?,?,?,?,?,?)",
            (
                tenant_id,
                time.time() if ts is None else ts,
                intent_hash,
                prefix_hash,
                intent_len,
                route_via,
            ),
        )

    def save_clarify_intake(
        self,
        tenant_id: str,
        intent_hash: str,
        prefix_hash: str,
        intent_len: int,
        *,
        route_via: str | None = None,
    ) -> None:
        """One transaction for the clarify-path pair: the unmapped
        intake metric event + its demand row. Separate commits would
        let a crash between them leave a clarify intake the demand
        ledger never counted (or vice versa)."""
        with self._lock, self._conn:
            self._insert_metric_event(
                tenant_id,
                "intake",
                intent_hash=intent_hash,
                route_via=route_via,
                outcome=None,
            )
            self._insert_demand_intent(
                tenant_id,
                intent_hash,
                prefix_hash,
                intent_len,
                route_via=route_via,
            )

    def list_demand_intents(
        self,
        tenant_id: str,
        *,
        since_ts: float | None = None,
    ) -> list[dict]:
        """Tenant-partitioned unmapped-demand stream, oldest first."""
        sql = (
            "SELECT id, ts, intent_hash, prefix_hash, intent_len,"
            " route_via FROM demand_intents WHERE tenant_id=?"
        )
        params: list[Any] = [tenant_id]
        if since_ts is not None:
            sql += " AND ts>=?"
            params.append(since_ts)
        sql += " ORDER BY id"
        with self._lock:
            rows = self._conn.execute(sql, params).fetchall()
        cols = (
            "id", "ts", "intent_hash", "prefix_hash", "intent_len",
            "route_via",
        )
        return [dict(zip(cols, r)) for r in rows]

    def runs_created_since(
        self, tenant_id: str, since_ts: float
    ) -> list[tuple[str, str, float, float]]:
        """(workrun_id, status, created_at, updated_at) for tenant runs
        created inside the metrics window — created_at is the bucket
        key so a stale run still counts in the window it entered."""
        with self._lock:
            return self._conn.execute(
                "SELECT workrun_id, status, created_at, updated_at"
                " FROM workruns WHERE tenant_id=? AND created_at>=?"
                " ORDER BY created_at",
                (tenant_id, since_ts),
            ).fetchall()

    def spend_since(
        self, tenant_id: str, since_ts: float
    ) -> list[dict]:
        """Ledger rows for the tenant with entry time inside the
        window — the $ numerator for /metrics/cost-per-accepted-outcome.
        Scopes on the denormalized l.tenant_id (WP-01): ledger rows are
        financial telemetry and survive delete_run, so a workruns join
        would silently drop deleted runs' spend while the acceptance
        denominator lives on. `usd` stays a Decimal string — callers
        sum in Decimal; money never goes through REAL."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT workrun_id, outcome_type, usd, tokens, at"
                " FROM ledger WHERE tenant_id=? AND at>=? ORDER BY at",
                (tenant_id, since_ts),
            ).fetchall()
        return [
            {
                "workrun_id": wid,
                "outcome_type": outcome_type,
                "usd": usd,
                "tokens": tokens,
                "at": at,
            }
            for wid, outcome_type, usd, tokens, at in rows
        ]

    def delete_run(self, workrun_id: str) -> None:
        """Remove a run's content rows (retention/delete).

        Tenant scoping is the caller's job — this deletes by id only.
        Two row classes deliberately survive:

        - metric_events AND ledger (WP-01): financial/outcome
          telemetry — hashes, ids, model names, $ and tokens only, no
          run content or PII — whose retention must outlive the run's
          content/artifacts. Deleting ledger here made CpAO silently
          lose the numerator while the acceptance denominator survived.
        - manifests AND decisions (A7a-8): the audit spine. A sealed
          VerificationManifest is what ``GET /verify/{manifest_hash}``
          resolves on — deleting it at the sweep TTL kills the seal
          permalink while the governed outcome it proves (e.g. an ERP
          draft PO) lives on elsewhere (plan R6). The decision row is
          the approver record the seal's ``human_approval`` check
          evidence_hash commits to; together they answer "who approved
          what" after the run's content is gone. Unlike ledger these
          rows are NOT content-free: ``decisions.prompt`` and
          ``options_json`` can embed business terms (a write-approval
          prompt carries supplier/company/item totals; spec options
          can carry ``follow_up_prompt``/``context_patch``), and
          manifests carry approver principals + artifact names — the
          tenant's audit record, kept verbatim past content TTL so a
          retention cut cannot erase proof-of-approval. Orphaned
          rows are unreachable through the API (every decision/manifest
          read scopes through a live run row) and are never re-queried.

        Time-window policy: run content + artifacts expire at the
        sweep TTL; the four surviving tables have no TTL. No redaction
        or anonymization job exists today — founder Q5 scopes this
        carve-out to the synthetic Alpha only (no claim of
        privacy-compliant indefinite retention); see
        docs/ops/RETENTION_POLICY.md for the limitations."""
        with self._lock, self._conn:
            tenant_row = self._conn.execute(
                "SELECT tenant_id FROM workruns WHERE workrun_id=?",
                (workrun_id,),
            ).fetchone()
            purged = []
            for table in (
                "workruns", "attempts", "bundles",
                "idempotency_keys", "acceptance_contracts",
            ):
                cur = self._conn.execute(
                    f"DELETE FROM {table} WHERE workrun_id=?",
                    (workrun_id,),
                )
                if cur.rowcount:
                    purged.append(table)
            # R5-06: the retention act attests itself — the purge event
            # survives the rows it removed, so a missing run row is
            # provably a policy act, not silent data loss
            if tenant_row is not None:
                self._append_audit(
                    tenant_row[0],
                    "run_purged",
                    "workrun",
                    workrun_id,
                    workrun_id,
                    {"purged_tables": purged},
                )

    def stale_runs(self, cutoff_epoch: float) -> list[tuple[str, str]]:
        """Runs last updated before `cutoff_epoch` as (workrun_id,
        task_id) pairs — for retention sweeps that remove artifacts
        first and rows second."""
        with self._lock:
            return self._conn.execute(
                "SELECT workrun_id, json_extract(task_json,'$.task_id')"
                " FROM workruns WHERE updated_at < ?",
                (cutoff_epoch,),
            ).fetchall()

    # statuses a sweep may delete: the terminal set plus INTERRUPTED —
    # dead-but-resumable rows past TTL are ops-retired, not live
    # (M-EA5). Live rows (received/running/awaiting_*/candidate_complete)
    # are NEVER sweepable however stale their updated_at looks.
    _SWEEPABLE_STATUSES = ("verified", "failed", "cancelled", "interrupted")

    def sweepable_runs(
        self, cutoff_epoch: float
    ) -> list[tuple[str, str, str]]:
        """Stale AND dead runs as (workrun_id, task_id, tenant_id) —
        tenant_id is needed to locate the run's thread workspace dir."""
        with self._lock:
            return self._conn.execute(
                "SELECT workrun_id,"
                " json_extract(task_json,'$.task_id'), tenant_id"
                " FROM workruns WHERE updated_at < ?"
                f" AND status IN"
                f" ({','.join('?' for _ in self._SWEEPABLE_STATUSES)})",
                (cutoff_epoch, *self._SWEEPABLE_STATUSES),
            ).fetchall()

    # --- Source events (R2-07 durable invalidation contract) ---
    #
    # Append-only per-tenant log. `seq` is the authoritative replay
    # cursor: ingest order is the kernel's ordering guarantee (producers
    # needing causal order publish serially). Rows are audit-spine —
    # delete_run/sweeps never touch this table.

    _SOURCE_EVENT_COLS = (
        "seq, tenant_id, event_id, namespace, native_id, disposition,"
        " payload_json, fingerprint, recorded_at"
    )

    @staticmethod
    def _source_event_from_row(row: tuple[Any, ...]) -> dict[str, Any]:
        return {
            "seq": row[0],
            "tenant_id": row[1],
            "event_id": row[2],
            "namespace": row[3],
            "native_id": row[4],
            "disposition": row[5],
            "payload": json.loads(row[6]),
            "recorded_at": row[8],
        }

    def record_source_event(
        self,
        event: Mapping[str, Any],
        fingerprint: str,
        recorded_at: float,
    ) -> tuple[str, dict[str, Any]]:
        """Idempotent ingest keyed on (tenant_id, event_id).

        Returns ("recorded"|"replayed"|"conflict", row). A replayed
        ingest returns the stored row unchanged; a fingerprint drift on
        a claimed event_id returns "conflict" with the stored row and
        writes nothing.
        """
        with self._lock, self._conn:
            try:
                cur = self._conn.execute(
                    "INSERT INTO source_events"
                    " (tenant_id, event_id, namespace, native_id,"
                    " disposition, payload_json, fingerprint, recorded_at)"
                    " VALUES (?,?,?,?,?,?,?,?)",
                    (
                        event["tenant_id"],
                        event["event_id"],
                        event["source"]["namespace"],
                        event["source"]["native_id"],
                        event["disposition"],
                        json.dumps(event, ensure_ascii=False),
                        fingerprint,
                        recorded_at,
                    ),
                )
                seq = cur.lastrowid
            except sqlite3.IntegrityError:
                row = self._conn.execute(
                    f"SELECT {self._SOURCE_EVENT_COLS} FROM source_events"
                    " WHERE tenant_id=? AND event_id=?",
                    (event["tenant_id"], event["event_id"]),
                ).fetchone()
                stored = self._source_event_from_row(row)
                outcome = "replayed" if row[7] == fingerprint else "conflict"
                return outcome, stored
            stored = self._source_event_from_row(
                self._conn.execute(
                    f"SELECT {self._SOURCE_EVENT_COLS} FROM source_events"
                    " WHERE seq=?",
                    (seq,),
                ).fetchone()
            )
            self._append_audit(
                event["tenant_id"],
                "source_event_ingested",
                "source_event",
                event["event_id"],
                None,
                {
                    "namespace": event["source"]["namespace"],
                    "native_id": event["source"]["native_id"],
                    "disposition": event["disposition"],
                    "fingerprint": fingerprint,
                },
                subject_digest=audit.source_event_digest(fingerprint),
            )
            return "recorded", stored

    def list_source_events(
        self, tenant_id: str, since_seq: int, limit: int
    ) -> list[dict[str, Any]]:
        """Replay feed: tenant events with seq > since_seq, seq-ordered."""
        with self._lock:
            return [
                self._source_event_from_row(r)
                for r in self._conn.execute(
                    f"SELECT {self._SOURCE_EVENT_COLS} FROM source_events"
                    " WHERE tenant_id=? AND seq>?"
                    " ORDER BY seq LIMIT ?",
                    (tenant_id, since_seq, limit),
                )
            ]

    # Tombstone semantics: a source's standing disposition is its newest
    # DECISIVE event — deny_reuse / purge_content_retain_audit deny use,
    # allow_reuse lifts. `hold` records a policy note but is inert: it
    # never lifts a standing denial (denial ends only on an explicit
    # allow_reuse, per the P retention contract).
    _DECISIVE_DISPOSITIONS = (
        "deny_reuse",
        "purge_content_retain_audit",
        "allow_reuse",
    )

    def latest_source_states(
        self, tenant_id: str
    ) -> list[dict[str, Any]]:
        """Newest DECISIVE event per (namespace, native_id) — the
        tombstone view a deny-use check consumes. `hold` events are
        logged in the feed but do not alter the standing state."""
        decisive = self._DECISIVE_DISPOSITIONS
        with self._lock:
            return [
                self._source_event_from_row(r)
                for r in self._conn.execute(
                    f"SELECT {self._SOURCE_EVENT_COLS}"
                    " FROM source_events e"
                    " WHERE e.tenant_id=?"
                    f" AND e.disposition IN"
                    f" ({','.join('?' for _ in decisive)})"
                    " AND NOT EXISTS ("
                    "  SELECT 1 FROM source_events n"
                    "  WHERE n.tenant_id=e.tenant_id"
                    "  AND n.namespace=e.namespace"
                    "  AND n.native_id=e.native_id"
                    "  AND n.seq>e.seq"
                    f"  AND n.disposition IN"
                    f" ({','.join('?' for _ in decisive)}))",
                    (tenant_id, *decisive, *decisive),
                )
            ]

    def tenant_has_tombstones(self, tenant_id: str) -> bool:
        """True when any source's latest decisive disposition denies."""
        from .source_events import DENY_USE_DISPOSITIONS

        marks = tuple(sorted(DENY_USE_DISPOSITIONS))
        decisive = self._DECISIVE_DISPOSITIONS
        with self._lock:
            return (
                self._conn.execute(
                    "SELECT 1 FROM source_events e"
                    " WHERE e.tenant_id=?"
                    f" AND e.disposition IN"
                    f" ({','.join('?' for _ in marks)})"
                    " AND NOT EXISTS ("
                    "  SELECT 1 FROM source_events n"
                    "  WHERE n.tenant_id=e.tenant_id"
                    "  AND n.namespace=e.namespace"
                    "  AND n.native_id=e.native_id"
                    "  AND n.seq>e.seq"
                    f"  AND n.disposition IN"
                    f" ({','.join('?' for _ in decisive)}))"
                    " LIMIT 1",
                    (tenant_id, *marks, *decisive),
                ).fetchone()
                is not None
            )

    def source_tombstone_hit(
        self, tenant_id: str, namespace: str, native_id: str
    ) -> dict[str, Any] | None:
        """The newest DECISIVE event for (tenant, namespace, native_id),
        or None — the deny-use lookup; a later `hold` does not hide a
        standing denial."""
        decisive = self._DECISIVE_DISPOSITIONS
        with self._lock:
            row = self._conn.execute(
                f"SELECT {self._SOURCE_EVENT_COLS} FROM source_events"
                " WHERE tenant_id=? AND namespace=? AND native_id=?"
                f" AND disposition IN"
                f" ({','.join('?' for _ in decisive)})"
                " ORDER BY seq DESC LIMIT 1",
                (tenant_id, namespace, native_id, *decisive),
            ).fetchone()
            return (
                self._source_event_from_row(row) if row is not None else None
            )

    # --- Artifact release gate (R5-05) ---

    _MAX_RELEASE_CHECKS = 200

    _RELEASE_COLS = (
        "tenant_id, artifact_sha, status, policy_version,"
        " required_checks_json, checks_json, released_by,"
        " released_at, released_policy_version,"
        " released_checks_json, updated_at"
    )

    @staticmethod
    def _release_from_row(row: tuple[Any, ...]) -> dict[str, Any]:
        return {
            "tenant_id": row[0],
            "artifact_sha": row[1],
            "status": row[2],
            "policy_version": row[3],
            "required_checks": json.loads(row[4] or "[]"),
            "checks": json.loads(row[5] or "[]"),
            "released_by": row[6],
            "released_at": row[7],
            "released_policy_version": row[8],
            "released_checks": json.loads(row[9] or "[]"),
            "updated_at": row[10],
        }

    def get_artifact_release(
        self, tenant_id: str, artifact_sha: str
    ) -> dict[str, Any] | None:
        """The release row for (tenant, sha), or None — None means the
        artifact has no gate at all (`status: none` at the wire)."""
        with self._lock:
            row = self._conn.execute(
                f"SELECT {self._RELEASE_COLS} FROM artifact_releases"
                " WHERE tenant_id=? AND artifact_sha=?",
                (tenant_id, artifact_sha),
            ).fetchone()
            return self._release_from_row(row) if row else None

    def declare_release_policy(
        self,
        tenant_id: str,
        artifact_sha: str,
        required_checks: list[str],
        policy_version: str,
        updated_at: float,
    ) -> dict[str, Any] | str:
        """(Re)declare the gate on a PENDING row: replaces policy,
        clears prior check evidence. On a released row returns the
        literal ``"released"`` — a released binding is sealed; a new
        policy binds a new artifact revision (new sha), never this
        row."""
        with self._lock, self._conn:
            row = self._conn.execute(
                "SELECT status FROM artifact_releases"
                " WHERE tenant_id=? AND artifact_sha=?",
                (tenant_id, artifact_sha),
            ).fetchone()
            # A released row is SEALED — a new policy on the same sha
            # would create dead config the gate could never honor
            # (checks can't be recorded, release is already stamped).
            # Content-addressing doctrine: a new policy binds a new
            # artifact revision, not this sha.
            if row is not None and row[0] == "released":
                return "released"
            status = row[0] if row else "pending"
            self._conn.execute(
                "INSERT INTO artifact_releases"
                " (tenant_id, artifact_sha, status, policy_version,"
                "  required_checks_json, checks_json, released_by,"
                "  released_at, released_policy_version,"
                "  released_checks_json, updated_at)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?)"
                " ON CONFLICT (tenant_id, artifact_sha) DO UPDATE SET"
                "  policy_version=excluded.policy_version,"
                "  required_checks_json=excluded.required_checks_json,"
                "  checks_json='[]',"
                "  updated_at=excluded.updated_at",
                (
                    tenant_id,
                    artifact_sha,
                    status if row else "pending",
                    policy_version,
                    json.dumps(required_checks),
                    "[]",
                    None,
                    None,
                    None,
                    None,
                    updated_at,
                ),
            )
            # non-reentrant lock — fetch inline, do NOT call
            # get_artifact_release here
            out = self._conn.execute(
                f"SELECT {self._RELEASE_COLS} FROM artifact_releases"
                " WHERE tenant_id=? AND artifact_sha=?",
                (tenant_id, artifact_sha),
            ).fetchone()
            self._append_audit(
                tenant_id,
                "release_policy_declared",
                "artifact_release",
                artifact_sha,
                None,
                {
                    "policy_version": policy_version,
                    "required_checks": list(required_checks),
                },
                subject_digest=self._audit_subject_digest_for(
                    "artifact_release", artifact_sha, tenant_id
                ),
            )
            return self._release_from_row(out)

    def record_release_check(
        self,
        tenant_id: str,
        artifact_sha: str,
        record: dict[str, Any],
        updated_at: float,
    ) -> dict[str, Any] | str | None:
        """Append one check result to the gate evidence. Returns the
        row, `None` when the artifact has no declared policy (a check
        without a gate is meaningless), ``"released"`` when the row is
        already released (sealed binding — post-release writes are
        rejected), or ``"checks_full"`` at the evidence cap."""
        with self._lock, self._conn:
            row = self._conn.execute(
                "SELECT status, checks_json FROM artifact_releases"
                " WHERE tenant_id=? AND artifact_sha=?",
                (tenant_id, artifact_sha),
            ).fetchone()
            if row is None:
                return None
            if row[0] == "released":
                return "released"
            checks = json.loads(row[1] or "[]")
            if len(checks) >= self._MAX_RELEASE_CHECKS:
                return "checks_full"
            checks.append(dict(record))
            self._conn.execute(
                "UPDATE artifact_releases SET checks_json=?, updated_at=?"
                " WHERE tenant_id=? AND artifact_sha=?",
                (json.dumps(checks), updated_at, tenant_id, artifact_sha),
            )
            # non-reentrant lock — fetch inline
            out = self._conn.execute(
                f"SELECT {self._RELEASE_COLS} FROM artifact_releases"
                " WHERE tenant_id=? AND artifact_sha=?",
                (tenant_id, artifact_sha),
            ).fetchone()
            self._append_audit(
                tenant_id,
                "release_check_recorded",
                "artifact_release",
                artifact_sha,
                None,
                {
                    "name": record["name"],
                    "passed": bool(record["passed"]),
                    "verifier": record["verifier"],
                    "checks_count": len(checks),
                },
                subject_digest=self._audit_subject_digest_for(
                    "artifact_release", artifact_sha, tenant_id
                ),
            )
            return self._release_from_row(out)

    def try_release(
        self,
        tenant_id: str,
        artifact_sha: str,
        released_by: str,
        released_at: float,
    ) -> tuple[str, dict[str, Any] | list[str] | None]:
        """Atomic gate evaluate + stamp inside ONE lock scope — a late
        failing check or concurrent re-declare cannot slip between the
        read and the write (the get/unsatisfied/apply trio had a real
        TOCTOU). Returns (outcome, payload):

        - ``("absent", None)``   — no declared policy (fail-closed)
        - ``("already", row)``   — sealed binding replayed; the
          approver principal recorded is NEVER rewritten (idempotent
          replay, no authority laundering)
        - ``("missing", names)`` — required checks missing|failed
        - ``("released", row)``  — stamped: immutable snapshot of
          policy_version + checks captured into released_* columns so
          a later re-declare cannot repoint the binding
        """
        with self._lock, self._conn:
            row = self._conn.execute(
                f"SELECT {self._RELEASE_COLS} FROM artifact_releases"
                " WHERE tenant_id=? AND artifact_sha=?",
                (tenant_id, artifact_sha),
            ).fetchone()
            if row is None:
                return "absent", None
            cur = self._release_from_row(row)
            if cur["status"] == "released":
                return "already", cur
            latest: dict[str, bool] = {}
            for ck in cur["checks"]:
                latest[ck["name"]] = bool(ck["passed"])
            missing = [
                n
                for n in cur["required_checks"]
                if not latest.get(n, False)
            ]
            if missing:
                return "missing", missing
            self._conn.execute(
                "UPDATE artifact_releases SET status='released',"
                " released_by=?, released_at=?,"
                " released_policy_version=?, released_checks_json=?,"
                " updated_at=?"
                " WHERE tenant_id=? AND artifact_sha=?",
                (
                    released_by,
                    released_at,
                    cur["policy_version"],
                    row[5],  # snapshot the check evidence at release
                    released_at,
                    tenant_id,
                    artifact_sha,
                ),
            )
            out = self._conn.execute(
                f"SELECT {self._RELEASE_COLS} FROM artifact_releases"
                " WHERE tenant_id=? AND artifact_sha=?",
                (tenant_id, artifact_sha),
            ).fetchone()
            self._append_audit(
                tenant_id,
                "release_granted",
                "artifact_release",
                artifact_sha,
                None,
                {
                    "released_by": released_by,
                    "policy_version": cur["policy_version"],
                    "checks_count": len(cur["checks"]),
                },
                subject_digest=self._audit_subject_digest_for(
                    "artifact_release", artifact_sha, tenant_id
                ),
            )
            return "released", self._release_from_row(out)

    # --- Audit spine (R5-06) ---
    #
    # `_append_audit` is called INSIDE `with self._lock, self._conn`
    # blocks: the event lands in the same transaction as the fact it
    # attests — a crash commits both or neither, and the chain's seq
    # allocation stays serialized under the store lock. The digest of
    # the just-written evidence row is re-read inline (never a public
    # helper — the lock is not reentrant).

    _AUDIT_COLS = (
        "tenant_id, seq, event_id, kind, subject_type, subject_id,"
        " parent_id, payload_json, subject_digest, prev_hash,"
        " event_hash, recorded_at"
    )

    @staticmethod
    def _audit_event_view(row: tuple[Any, ...]) -> dict[str, Any]:
        return {
            "tenant_id": row[0],
            "seq": row[1],
            "event_id": row[2],
            "kind": row[3],
            "subject_type": row[4],
            "subject_id": row[5],
            "parent_id": row[6],
            # an unparseable stored payload yields a sentinel that can
            # never recompute to the recorded event_hash — corruption
            # surfaces as altered_event, not a 500
            "payload": _safe_json(row[7]),
            "subject_digest": row[8],
            "prev_hash": row[9],
            "event_hash": row[10],
            "recorded_at": row[11],
        }

    def _append_audit(
        self,
        tenant_id: str,
        kind: str,
        subject_type: str,
        subject_id: str,
        parent_id: str | None,
        payload: Mapping[str, Any],
        subject_digest: str | None = None,
    ) -> None:
        """Append one chained audit event. Caller MUST hold
        `self._lock` + `self._conn`. Payload is allowlist-validated —
        refs/digests/principals only."""
        audit.check_payload(kind, payload)
        row = self._conn.execute(
            "SELECT seq, event_hash FROM audit_events"
            " WHERE tenant_id=? ORDER BY seq DESC LIMIT 1",
            (tenant_id,),
        ).fetchone()
        seq = (row[0] + 1) if row else 1
        prev_hash = row[1] if row else audit.GENESIS
        event_hash = audit.compute_event_hash(
            tenant_id=tenant_id,
            seq=seq,
            kind=kind,
            subject_type=subject_type,
            subject_id=subject_id,
            parent_id=parent_id,
            payload=dict(payload),
            prev_hash=prev_hash,
        )
        self._conn.execute(
            "INSERT INTO audit_events"
            " (tenant_id, seq, event_id, kind, subject_type,"
            "  subject_id, parent_id, payload_json, subject_digest,"
            "  prev_hash, event_hash, recorded_at)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                tenant_id,
                seq,
                uuid.uuid4().hex,
                kind,
                subject_type,
                subject_id,
                parent_id,
                audit.canonical_json(dict(payload)),
                subject_digest,
                prev_hash,
                event_hash,
                time.time(),
            ),
        )

    def _audit_subject_row(
        self, subject_type: str, subject_id: str, tenant_id: str
    ) -> dict[str, Any] | None:
        """The live evidence row an audit event attests — raw column
        names, for digest recomputation. Caller holds the lock."""
        if subject_type == "workrun":
            row = self._conn.execute(
                "SELECT task_json FROM workruns WHERE workrun_id=?",
                (subject_id,),
            ).fetchone()
            return (
                {"task_json": row[0], "tenant_id": tenant_id}
                if row
                else None
            )
        if subject_type == "decision":
            row = self._conn.execute(
                "SELECT decision_id, workrun_id, prompt, options_json,"
                " status, decided_by, answer, created_at, decided_at,"
                " kind, decider_label, payload_hash"
                " FROM decisions WHERE decision_id=?",
                (subject_id,),
            ).fetchone()
            if row is None:
                return None
            return {
                k: row[i]
                for i, k in enumerate(
                    (
                        "decision_id", "workrun_id", "prompt",
                        "options_json", "status", "decided_by", "answer",
                        "created_at", "decided_at", "kind",
                        "decider_label", "payload_hash",
                    )
                )
            }
        if subject_type == "manifest":
            row = self._conn.execute(
                "SELECT workrun_id, checks_json, manifest_hash, seal,"
                " deliverables_json, key_id"
                " FROM manifests WHERE workrun_id=?",
                (subject_id,),
            ).fetchone()
            if row is None:
                return None
            return {
                k: row[i]
                for i, k in enumerate(
                    (
                        "workrun_id", "checks_json", "manifest_hash",
                        "seal", "deliverables_json", "key_id",
                    )
                )
            }
        if subject_type == "artifact_release":
            row = self._conn.execute(
                f"SELECT {self._RELEASE_COLS} FROM artifact_releases"
                " WHERE tenant_id=? AND artifact_sha=?",
                (tenant_id, subject_id),
            ).fetchone()
            if row is None:
                return None
            return {
                k: row[i]
                for i, k in enumerate(
                    (
                        "tenant_id", "artifact_sha", "status",
                        "policy_version", "required_checks_json",
                        "checks_json", "released_by", "released_at",
                        "released_policy_version",
                        "released_checks_json", "updated_at",
                    )
                )
            }
        if subject_type == "source_event":
            row = self._conn.execute(
                "SELECT fingerprint FROM source_events"
                " WHERE tenant_id=? AND event_id=?",
                (tenant_id, subject_id),
            ).fetchone()
            return {"fingerprint": row[0]} if row else None
        if subject_type == "budget_admission":
            row = self._conn.execute(
                "SELECT admission_id, tenant_id, execution_run_id,"
                " reserve_usd, status, created_at, expires_at,"
                " settled_usd, settled_tokens, admission_key"
                " FROM budget_admissions WHERE admission_id=?",
                (subject_id,),
            ).fetchone()
            if row is None:
                return None
            return {
                k: row[i]
                for i, k in enumerate(
                    (
                        "admission_id", "tenant_id", "execution_run_id",
                        "reserve_usd", "status", "created_at",
                        "expires_at", "settled_usd", "settled_tokens",
                        "admission_key",
                    )
                )
            }
        return None

    def _audit_subject_digest(
        self, subject_type: str, row: Mapping[str, Any]
    ) -> str | None:
        """Recompute the pinned digest for a live evidence row."""
        if subject_type == "workrun":
            return audit.workrun_digest(row["task_json"])
        if subject_type == "decision":
            return audit.decision_digest(row)
        if subject_type == "manifest":
            return audit.manifest_digest(row)
        if subject_type == "artifact_release":
            return audit.artifact_release_digest(row)
        if subject_type == "source_event":
            return audit.source_event_digest(row["fingerprint"])
        if subject_type == "budget_admission":
            return audit.admission_digest(row)
        return None

    def _audit_subject_digest_for(
        self, subject_type: str, subject_id: str, tenant_id: str
    ) -> str | None:
        """Digest of the just-written evidence row — re-read inline so
        the recorded digest always commits the stored bytes."""
        row = self._audit_subject_row(subject_type, subject_id, tenant_id)
        if row is None:
            return None
        return self._audit_subject_digest(subject_type, row)

    def audit_feed(
        self, tenant_id: str, since_seq: int = 0, limit: int = 200
    ) -> list[dict[str, Any]]:
        """Chain rows with seq > since_seq in order — the replayable
        audit feed (refs/digests only)."""
        with self._lock:
            rows = self._conn.execute(
                f"SELECT {self._AUDIT_COLS} FROM audit_events"
                " WHERE tenant_id=? AND seq>? ORDER BY seq LIMIT ?",
                (tenant_id, since_seq, limit),
            ).fetchall()
        return [self._audit_event_view(r) for r in rows]

    def audit_events_for_run(
        self, tenant_id: str, workrun_id: str
    ) -> list[dict[str, Any]]:
        """Every event on or under a workrun — the trace's audit
        segment."""
        with self._lock:
            rows = self._conn.execute(
                f"SELECT {self._AUDIT_COLS} FROM audit_events"
                " WHERE tenant_id=? AND (parent_id=? OR"
                " (subject_type='workrun' AND subject_id=?))"
                " ORDER BY seq",
                (tenant_id, workrun_id, workrun_id),
            ).fetchall()
        return [self._audit_event_view(r) for r in rows]

    def audit_head(self, tenant_id: str) -> dict[str, Any] | None:
        """The current chain tip — the value an operator anchors
        out-of-band for truncation detection."""
        with self._lock:
            row = self._conn.execute(
                "SELECT seq, event_hash FROM audit_events"
                " WHERE tenant_id=? ORDER BY seq DESC LIMIT 1",
                (tenant_id,),
            ).fetchone()
        return (
            {"seq": row[0], "event_hash": row[1]}
            if row is not None
            else None
        )

    def audit_verify(
        self, tenant_id: str, since_seq: int = 0, limit: int = 1000
    ) -> dict[str, Any]:
        """Integrity check over the chain window and its evidence
        subjects — see ewcp.kernel.audit for the threat model."""
        # one lock scope for the whole check: the chain window AND the
        # evidence rows it cross-verifies must be one snapshot — a
        # commit landing between two acquisitions would read a live row
        # newer than the window's newest attestation and report a
        # spurious altered_subject/unattested_removal
        with self._lock:
            rows = self._conn.execute(
                f"SELECT {self._AUDIT_COLS} FROM audit_events"
                " WHERE tenant_id=? AND seq>? ORDER BY seq LIMIT ?",
                (tenant_id, since_seq, limit + 1),
            ).fetchall()
            truncated = len(rows) > limit
            events = [
                self._audit_event_view(r) for r in rows[:limit]
            ]
            anchored = since_seq <= 0
            failures: list[dict[str, Any]] = []
            if not anchored and events:
                # a mid-chain window still anchors: the first row's
                # prev_hash must match the stored predecessor's hash
                pred = self._conn.execute(
                    "SELECT event_hash FROM audit_events"
                    " WHERE tenant_id=? AND seq=?",
                    (tenant_id, events[0]["seq"] - 1),
                ).fetchone()
                if pred is None:
                    failures.append(
                        {
                            "kind": "missing_segment",
                            "seq": events[0]["seq"] - 1,
                            "detail": "the window's predecessor row is "
                            "absent — the chain segment was cut",
                        }
                    )
                elif pred[0] != events[0]["prev_hash"]:
                    failures.append(
                        {
                            "kind": "broken_chain",
                            "seq": events[0]["seq"],
                            "detail": "window's first row does not link "
                            "to its stored predecessor",
                        }
                    )
            report = audit.verify_chain(
                events,
                subject_lookup=lambda stype, sid: self._audit_subject_row(
                    stype, sid, tenant_id
                ),
                subject_digest_of=self._audit_subject_digest,
                anchored=anchored,
            )
        report["failures"] = failures + report["failures"]
        report["ok"] = not report["failures"]
        report["truncated"] = truncated
        report["head"] = self.audit_head(tenant_id)
        return report

    def audit_trace(
        self, tenant_id: str, workrun_id: str
    ) -> dict[str, Any] | None:
        """Lineage trace parent→op→decision→effect→revision→readback.

        Assembled from the live evidence stores plus the run's audit
        events; segments whose content rows were purged read `purged`
        with the attesting event refs instead of fabricated content.
        Returns None when neither a run row nor any audit event names
        the workrun (not-found, never cross-tenant)."""
        with self._lock:
            # tenant-scoped — a cross-tenant workrun_id resolves to
            # not-found, never to another tenant's lineage
            run_row = self._conn.execute(
                "SELECT task_json, status, receipt_json,"
                " deliverables_json, created_at FROM workruns"
                " WHERE workrun_id=? AND tenant_id=?",
                (workrun_id, tenant_id),
            ).fetchone()
            attempt_rows = list(
                self._conn.execute(
                    "SELECT attempt_id, seq, status, deliverables_json,"
                    " receipt_json FROM attempts WHERE workrun_id=?"
                    " ORDER BY seq",
                    (workrun_id,),
                )
            )
            decision_rows = list(
                self._conn.execute(
                    "SELECT decision_id, kind, status, decided_by,"
                    " payload_hash, created_at, decided_at"
                    " FROM decisions WHERE workrun_id=?"
                    " ORDER BY created_at",
                    (workrun_id,),
                )
            )
            manifest_row = self._conn.execute(
                "SELECT manifest_hash, key_id, seal,"
                " deliverables_json FROM manifests WHERE workrun_id=?",
                (workrun_id,),
            ).fetchone()
            admission_rows = list(
                self._conn.execute(
                    "SELECT admission_id, status, reserve_usd,"
                    " settled_usd, created_at, expires_at"
                    " FROM budget_admissions"
                    " WHERE tenant_id=? AND execution_run_id=?",
                    (tenant_id, workrun_id),
                )
            )
            # workrun-scoped events only — an artifact/release subject
            # sharing the id must not fabricate a run trace
            ev_rows = self._conn.execute(
                f"SELECT {self._AUDIT_COLS} FROM audit_events"
                " WHERE tenant_id=? AND (parent_id=? OR"
                " (subject_type='workrun' AND subject_id=?))"
                " ORDER BY seq",
                (tenant_id, workrun_id, workrun_id),
            ).fetchall()
        if run_row is None and not ev_rows:
            return None
        events = [self._audit_event_view(r) for r in ev_rows]
        purged = run_row is None

        task_digest = None
        outcome_type = None
        pa_refs = None
        pa_dispatched = False
        if run_row is not None:
            task = json.loads(run_row[0])
            task_digest = audit.workrun_digest(run_row[0])
            outcome_type = task.get("outcome_type")
            pa = (task.get("context") or {}).get("proposed_action")
            if isinstance(pa, dict):
                # the governed write's dispatch result is bound into
                # the proposal context (`write`), not the run receipt
                pa_dispatched = pa.get("write") is not None
                refs = pa.get("source_refs") or {}
                if refs.get("source_doc_ids"):
                    pa_refs = {
                        "namespace": refs.get("source_namespace"),
                        "doc_ids": list(refs["source_doc_ids"]),
                    }
        else:
            # Retention removes the task row but keeps the audit spine.
            # Preserve only the outcome classification needed by API
            # access guards; do not reconstruct or expose task content.
            for event in reversed(events):
                payload = event.get("payload")
                if (
                    event.get("kind") == "run_saved"
                    and isinstance(payload, dict)
                ):
                    outcome_type = payload.get("outcome_type")
                    if outcome_type is not None:
                        break

        deliverables: list[dict[str, Any]] = []
        seen: set[tuple[str, str]] = set()

        def _deliv(d):
            """Deliverable refs are stored in two shapes: dicts
            ({deliverable_id, name, sha256}) — and positional tuples
            [deliverable_id, sha256, kind, uri] written by the recon
            pipeline. Normalize both to the dict view."""
            if isinstance(d, dict):
                return d
            if isinstance(d, (list, tuple)) and len(d) >= 2:
                return {
                    "deliverable_id": d[0],
                    "sha256": d[1],
                    "name": d[2] if len(d) > 2 else None,
                }
            return {"deliverable_id": None, "sha256": None, "name": None}

        for did, seq, astatus, djson, _rcpt in attempt_rows:
            for raw in json.loads(djson or "[]") or []:
                d = _deliv(raw)
                sha = d.get("sha256")
                key = (d.get("deliverable_id") or "", sha or "")
                if key in seen:
                    continue
                seen.add(key)
                deliverables.append(
                    {
                        "deliverable_id": d.get("deliverable_id"),
                        "name": d.get("name"),
                        "sha256": sha,
                        "attempt_seq": seq,
                        "attempt_status": astatus,
                    }
                )
        for raw in json.loads(run_row[3] or "[]") if run_row else []:
            d = _deliv(raw)
            sha = d.get("sha256")
            key = (d.get("deliverable_id") or "", sha or "")
            if key in seen:
                continue
            seen.add(key)
            deliverables.append(
                {
                    "deliverable_id": d.get("deliverable_id"),
                    "name": d.get("name"),
                    "sha256": sha,
                }
            )

        releases = []
        for d in deliverables:
            sha = d.get("sha256")
            if not sha:
                continue
            rel = self.get_artifact_release(tenant_id, sha)
            if rel is not None:
                releases.append(
                    {
                        "artifact_sha": sha,
                        "status": rel["status"],
                        "policy_version": rel["policy_version"],
                        "released_by": rel.get("released_by"),
                        "released_at": rel.get("released_at"),
                    }
                )

        revocations = []
        if pa_refs is not None and pa_refs["namespace"]:
            from .source_events import DENY_USE_DISPOSITIONS

            for nid in pa_refs["doc_ids"]:
                hit = self.source_tombstone_hit(
                    tenant_id, pa_refs["namespace"], nid
                )
                if hit is not None and hit["disposition"] in (
                    DENY_USE_DISPOSITIONS
                ):
                    revocations.append(
                        {
                            "namespace": pa_refs["namespace"],
                            "native_id": nid,
                            "disposition": hit["disposition"],
                            "event_id": hit["event_id"],
                        }
                    )

        receipt_present = (
            bool(run_row and run_row[2])
            or pa_dispatched
            or any(r[4] for r in attempt_rows)
        )
        segments = {
            "parent": {
                "workrun_id": workrun_id,
                "outcome_type": outcome_type,
                "status": None if purged else run_row[1],
                "task_digest": task_digest,
                "purged": purged,
            },
            "logical_op": [
                {
                    "attempt_id": aid,
                    "seq": seq,
                    "status": astatus,
                }
                for aid, seq, astatus, _d, _r in attempt_rows
            ]
            if attempt_rows
            else (
                [] if purged else [{"status": run_row[1]}]
            ),
            "decision": [
                {
                    "decision_id": did,
                    "kind": kind,
                    "status": dstatus,
                    "decided_by": by,
                    "payload_hash": ph,
                    "created_at": cat,
                    "decided_at": dat,
                }
                for did, kind, dstatus, by, ph, cat, dat in decision_rows
            ]
            + [
                {
                    "admission_id": aid,
                    "kind": "budget_admission",
                    "status": astatus,
                    "reserve_usd": res,
                    "settled_usd": susd,
                    "created_at": cat,
                    "expires_at": eat,
                }
                for aid, astatus, res, susd, cat, eat in admission_rows
            ],
            "effect": {
                "proposed_action": pa_refs is not None,
                "dispatch_receipt": receipt_present,
                "releases": releases,
            },
            "output_revision": deliverables,
            "readback": (
                {
                    "manifest_hash": manifest_row[0],
                    "key_id": manifest_row[1],
                    "seal_present": manifest_row[2] is not None,
                }
                if manifest_row
                else None
            ),
            "audit": {
                "events": [
                    {
                        "seq": e["seq"],
                        "kind": e["kind"],
                        "subject_type": e["subject_type"],
                        "subject_id": e["subject_id"],
                        "event_hash": e["event_hash"],
                    }
                    for e in events
                ],
            },
        }
        gaps = []
        if purged:
            gaps.append("content_rows_purged")
        if manifest_row is None:
            gaps.append("readback")
        if not decision_rows and not admission_rows:
            gaps.append("decision")
        return {
            "workrun_id": workrun_id,
            "tenant_id": tenant_id,
            "purged": purged,
            "segments": segments,
            "revocations": revocations,
            "gaps": gaps,
            "complete": not gaps,
        }
    #
    # A Schedule fires one governed TaskRequest when its cron is due —
    # the row records the bound context + last fire so a restart never
    # loses the cadence. `next_run_at` is the due cursor the scheduler
    # CAS-claims on.

    @staticmethod
    def _schedule_from_row(row: tuple[Any, ...]) -> Schedule:
        return Schedule(
            schedule_id=row[0],
            tenant_id=row[1],
            outcome_type=row[2],
            cron=row[3],
            timezone=row[4],
            context=json.loads(row[5] or "{}"),
            input_bindings=json.loads(row[6] or "{}"),
            enabled=bool(row[7]),
            next_run_at=row[8],
            last_run_at=row[9],
            last_workrun_id=row[10],
            created_at=row[11],
        )

    _SCHEDULE_COLS = (
        "schedule_id, tenant_id, outcome_type, cron, timezone,"
        " context_json, input_bindings_json, enabled, next_run_at,"
        " last_run_at, last_workrun_id, created_at"
    )

    def insert_schedule(self, s: Schedule) -> None:
        """Strict INSERT — an (tenant, idem_key) collision raises
        IntegrityError so the API layer can replay the stored winner
        instead of overwriting it."""
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO schedules"
                " (schedule_id, tenant_id, outcome_type, cron, timezone,"
                "  context_json, input_bindings_json, enabled,"
                "  next_run_at, last_run_at, last_workrun_id, idem_key,"
                "  created_at)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    s.schedule_id,
                    s.tenant_id,
                    s.outcome_type,
                    s.cron,
                    s.timezone,
                    json.dumps(s.context, ensure_ascii=False),
                    json.dumps(s.input_bindings, ensure_ascii=False),
                    int(s.enabled),
                    s.next_run_at,
                    s.last_run_at,
                    s.last_workrun_id,
                    s.idem_key,
                    s.created_at,
                ),
            )

    def load_schedule(self, schedule_id: str) -> Schedule:
        with self._lock:
            row = self._conn.execute(
                f"SELECT {self._SCHEDULE_COLS} FROM schedules"
                " WHERE schedule_id=?",
                (schedule_id,),
            ).fetchone()
        if row is None:
            raise KernelError(f"unknown schedule {schedule_id!r}")
        return self._schedule_from_row(row)

    def list_schedules(self, tenant_id: str) -> list[Schedule]:
        """Tenant-partitioned, oldest first."""
        with self._lock:
            return [
                self._schedule_from_row(r)
                for r in self._conn.execute(
                    f"SELECT {self._SCHEDULE_COLS} FROM schedules"
                    " WHERE tenant_id=? ORDER BY created_at",
                    (tenant_id,),
                )
            ]

    def schedule_by_idem(
        self, tenant_id: str, key: str
    ) -> Schedule | None:
        """The schedule a client's Idempotency-Key maps to, or None."""
        with self._lock:
            row = self._conn.execute(
                f"SELECT {self._SCHEDULE_COLS} FROM schedules"
                " WHERE tenant_id=? AND idem_key=?",
                (tenant_id, key),
            ).fetchone()
        return self._schedule_from_row(row) if row else None

    def delete_schedule(self, schedule_id: str) -> None:
        """Tenant scoping is the caller's job — this deletes by id."""
        with self._lock, self._conn:
            self._conn.execute(
                "DELETE FROM schedules WHERE schedule_id=?",
                (schedule_id,),
            )

    def due_schedules(self, now: float) -> list[Schedule]:
        """Enabled schedules whose fire time has arrived, oldest due
        first — a fair order when several tenants fell behind together."""
        with self._lock:
            return [
                self._schedule_from_row(r)
                for r in self._conn.execute(
                    f"SELECT {self._SCHEDULE_COLS} FROM schedules"
                    " WHERE enabled=1 AND next_run_at IS NOT NULL"
                    " AND next_run_at<=? ORDER BY next_run_at",
                    (now,),
                )
            ]

    def claim_schedule_fire(
        self,
        schedule_id: str,
        expected_next: float | None,
        new_next: float | None,
        fired_at: float,
    ) -> bool:
        """Compare-and-swap claim on a due schedule: only the tick that
        moves `next_run_at` away from `expected_next` owns the fire —
        racing ticks on the same row can never double-fire. Advances
        next_run_at to the first fire after `fired_at` (catch-up once).
        `IS ?` compares NULL correctly.
        """
        with self._lock, self._conn:
            cur = self._conn.execute(
                "UPDATE schedules SET next_run_at=?, last_run_at=?"
                " WHERE schedule_id=? AND enabled=1"
                " AND next_run_at IS ?",
                (new_next, fired_at, schedule_id, expected_next),
            )
            return cur.rowcount == 1

    def set_schedule_last_workrun(
        self, schedule_id: str, workrun_id: str
    ) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "UPDATE schedules SET last_workrun_id=?"
                " WHERE schedule_id=?",
                (workrun_id, schedule_id),
            )

    def interrupted_runs(self) -> list[str]:
        """Ids of runs persisted as `running` — the process died before
        a paused/terminal status could be written. Boot reconciliation
        fails them honestly; paused statuses are resumable and stay."""
        with self._lock:
            return [
                r[0]
                for r in self._conn.execute(
                    "SELECT workrun_id FROM workruns WHERE status=?",
                    (TaskStatus.RUNNING.value,),
                ).fetchall()
            ]

    def runs_with_status(self, status: str) -> list[str]:
        """Ids of runs persisted in `status` — the expiry sweep's cheap
        scan set (only parked runs can hold a live ProposedAction)."""
        with self._lock:
            return [
                r[0]
                for r in self._conn.execute(
                    "SELECT workrun_id FROM workruns WHERE status=?",
                    (status,),
                ).fetchall()
            ]


class FileCAS:
    """Filesystem content-addressed store, partitioned per tenant.

    Path shape: root/<tenant>/<sha256[:2]>/<sha256>. Ids are validated —
    a blob can never escape its tenant directory (no traversal).
    """

    def __init__(self, root: str | Path) -> None:
        self._root = Path(root)

    def _tenant_dir(self, tenant_id: str) -> Path:
        if not _TENANT_RE.match(tenant_id):
            raise CapabilityDenied(f"illegal tenant_id {tenant_id!r}")
        return self._root / tenant_id

    @staticmethod
    def _check_sha(sha256: str) -> None:
        if not _SHA256_RE.match(sha256 or ""):
            raise CapabilityDenied(f"illegal content hash {sha256!r}")

    def _path(self, tenant_id: str, sha256: str) -> Path:
        self._check_sha(sha256)
        return self._tenant_dir(tenant_id) / sha256[:2] / sha256

    def put(self, tenant_id: str, data: bytes) -> str:
        """Store blob under its sha256; returns the hash (dedup is free)."""
        sha = hashlib.sha256(data).hexdigest()
        path = self._path(tenant_id, sha)
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        return sha

    def get(self, tenant_id: str, sha256: str) -> bytes:
        path = self._path(tenant_id, sha256)
        if not path.exists():
            raise KernelError(f"blob {sha256[:12]}… not found for tenant")
        return path.read_bytes()

    def exists(self, tenant_id: str, sha256: str) -> bool:
        try:
            return self._path(tenant_id, sha256).exists()
        except CapabilityDenied:
            return False
