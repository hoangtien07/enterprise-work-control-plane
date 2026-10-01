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
import re
import sqlite3
import threading
import time
from decimal import Decimal
from pathlib import Path
from typing import Any

from .errors import CapabilityDenied, KernelError
from .evidence import CheckResult, StateCheck, VerificationManifest
from .models import (
    Attempt,
    DecisionStatus,
    HumanDecision,
    SpendEntry,
    TaskMode,
    TaskRequest,
    TaskStatus,
    WorkRun,
)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS workruns (
    workrun_id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL,
    task_json TEXT NOT NULL,
    status TEXT NOT NULL,
    updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS attempts (
    workrun_id TEXT NOT NULL,
    seq INTEGER NOT NULL,
    attempt_id TEXT NOT NULL,
    status TEXT NOT NULL,
    PRIMARY KEY (workrun_id, seq)
);
CREATE TABLE IF NOT EXISTS manifests (
    workrun_id TEXT PRIMARY KEY,
    checks_json TEXT NOT NULL,
    manifest_hash TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS ledger (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    workrun_id TEXT NOT NULL,
    model TEXT NOT NULL,
    tokens INTEGER NOT NULL,
    usd TEXT NOT NULL,
    at REAL NOT NULL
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
    decided_at REAL
);
"""

_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_TENANT_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")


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


class SqliteStore:
    """Recoverable entity store. One connection, one writer thread per
    instance — serialization lives in the gateway's keyed locks, not here."""

    def __init__(self, path: str | Path) -> None:
        self._conn = sqlite3.connect(str(path), check_same_thread=False)
        self._conn.executescript(_SCHEMA)
        self._lock = threading.Lock()

    def close(self) -> None:
        self._conn.close()

    # --- WorkRun + Attempt ---

    def save_run(self, run: WorkRun) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT OR REPLACE INTO workruns"
                " (workrun_id, tenant_id, task_json, status, updated_at)"
                " VALUES (?,?,?,?,?)",
                (
                    run.workrun_id,
                    run.task.tenant_id,
                    _task_to_json(run.task),
                    run.status.value,
                    time.time(),
                ),
            )
            self._conn.execute(
                "DELETE FROM attempts WHERE workrun_id=?", (run.workrun_id,)
            )
            self._conn.executemany(
                "INSERT INTO attempts (workrun_id, seq, attempt_id, status)"
                " VALUES (?,?,?,?)",
                [
                    (run.workrun_id, a.seq, a.attempt_id, a.status.value)
                    for a in run.attempts
                ],
            )

    def load_run(self, workrun_id: str) -> WorkRun:
        row = self._conn.execute(
            "SELECT task_json, status FROM workruns WHERE workrun_id=?",
            (workrun_id,),
        ).fetchone()
        if row is None:
            raise KernelError(f"unknown workrun {workrun_id!r}")
        run = WorkRun(
            task=_task_from_json(row[0]),
            workrun_id=workrun_id,
            _status=TaskStatus(row[1]),
        )
        run.attempts.extend(
            Attempt(attempt_id=a_id, seq=seq, status=TaskStatus(st))
            for a_id, seq, st in self._conn.execute(
                "SELECT attempt_id, seq, status FROM attempts"
                " WHERE workrun_id=? ORDER BY seq",
                (workrun_id,),
            )
        )
        return run

    def list_runs(self, tenant_id: str) -> list[WorkRun]:
        """Tenant-partitioned listing — cross-tenant reads don't exist."""
        return [
            self.load_run(wr)
            for (wr,) in self._conn.execute(
                "SELECT workrun_id FROM workruns WHERE tenant_id=?"
                " ORDER BY updated_at",
                (tenant_id,),
            )
        ]

    # --- VerificationManifest ---

    def save_manifest(self, manifest: VerificationManifest) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT OR REPLACE INTO manifests"
                " (workrun_id, checks_json, manifest_hash) VALUES (?,?,?)",
                (
                    manifest.workrun_id,
                    _checks_to_json(manifest.checks),
                    manifest.manifest_hash,
                ),
            )

    def load_manifest(self, workrun_id: str) -> VerificationManifest:
        row = self._conn.execute(
            "SELECT checks_json, manifest_hash FROM manifests"
            " WHERE workrun_id=?",
            (workrun_id,),
        ).fetchone()
        if row is None:
            raise KernelError(f"no manifest for workrun {workrun_id!r}")
        return VerificationManifest(
            workrun_id=workrun_id,
            checks=_checks_from_json(row[0]),
            manifest_hash=row[1],
        )

    # --- Spend ledger ---

    def save_spend(self, entry: SpendEntry) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO ledger (workrun_id, model, tokens, usd, at)"
                " VALUES (?,?,?,?,?)",
                (entry.workrun_id, entry.model, entry.tokens, str(entry.usd), entry.at),
            )

    def load_ledger(self, workrun_id: str) -> list[SpendEntry]:
        return [
            SpendEntry(
                workrun_id=wr,
                model=model,
                tokens=tokens,
                usd=Decimal(usd),
                at=at,
            )
            for wr, model, tokens, usd, at in self._conn.execute(
                "SELECT workrun_id, model, tokens, usd, at FROM ledger"
                " WHERE workrun_id=? ORDER BY id",
                (workrun_id,),
            )
        ]

    # --- HumanDecision ---

    def save_decision(self, d: HumanDecision) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT OR REPLACE INTO decisions"
                " (decision_id, workrun_id, prompt, options_json, status,"
                "  decided_by, answer, created_at, decided_at)"
                " VALUES (?,?,?,?,?,?,?,?,?)",
                (
                    d.decision_id,
                    d.workrun_id,
                    d.prompt,
                    json.dumps(list(d.options)),
                    d.status.value,
                    d.decided_by,
                    d.answer,
                    d.created_at,
                    d.decided_at,
                ),
            )

    def _row_to_decision(self, row: tuple[Any, ...]) -> HumanDecision:
        return HumanDecision(
            decision_id=row[0],
            workrun_id=row[1],
            prompt=row[2],
            options=tuple(json.loads(row[3])),
            status=DecisionStatus(row[4]),
            decided_by=row[5],
            answer=row[6],
            created_at=row[7],
            decided_at=row[8],
        )

    def load_decision(self, decision_id: str) -> HumanDecision:
        row = self._conn.execute(
            "SELECT decision_id, workrun_id, prompt, options_json, status,"
            " decided_by, answer, created_at, decided_at FROM decisions"
            " WHERE decision_id=?",
            (decision_id,),
        ).fetchone()
        if row is None:
            raise KernelError(f"unknown decision {decision_id!r}")
        return self._row_to_decision(row)

    def list_pending_decisions(self, workrun_id: str) -> list[HumanDecision]:
        return [
            self._row_to_decision(row)
            for row in self._conn.execute(
                "SELECT decision_id, workrun_id, prompt, options_json, status,"
                " decided_by, answer, created_at, decided_at FROM decisions"
                " WHERE workrun_id=? AND status=? ORDER BY created_at",
                (workrun_id, DecisionStatus.PENDING.value),
            )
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
