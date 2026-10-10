"""Workspace retention — status-gated sweep + thread dirs (M-EA5 item 4).

Prompt rule: chỉ xóa run VERIFIED/FAILED/INTERRUPTED (+CANCELLED —
terminal thật, ghi deviation trong PR), không động run đang sống.
``stale_runs`` cũ lọc theo updated_at thuần → run đang chờ human
(awaiting_input, candidate_complete) cũng bị xóa file dưới chân — bug.
``sweepable_runs`` thêm status gate; sweep xóa cả work_dir/{task_id}
lẫn thread dir ``{ws_base}/users/ewcp-{tenant}/threads/ewcp-{wid}``
và orphan thread dirs không còn run row, qua TTL ``EWCP_RETENTION_DAYS``.
"""

from __future__ import annotations

import os
import sqlite3
import time
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from ewcp.api.app import create_app
from ewcp.foundation.port import FoundationConfig
from ewcp.kernel.evidence import CheckResult, StateCheck
from ewcp.kernel.models import (
    HumanDecision,
    TaskMode,
    TaskRequest,
    TaskStatus,
)
from ewcp.kernel.persistence import SqliteStore
from ewcp.kernel.run import WorkRunEngine
from ewcp.kernel.strategy import ExecutionStrategy, ExecutorRegistry

KEYS = {"k-a": "demo", "k-b": "acme"}

LIVE = [
    "received",
    "running",
    "awaiting_approval",
    "awaiting_input",
    "candidate_complete",
]
DEAD = ["verified", "failed", "cancelled", "interrupted"]


class _Completing:
    def execute(self, ctx, task, complete):
        complete()
        return TaskStatus.CANDIDATE_COMPLETE


def _mk_run(store: SqliteStore, tenant="demo") -> tuple[str, str]:
    """Persist one real run row (any status) -> (workrun_id, task_id)."""
    engine = WorkRunEngine(ExecutorRegistry(), store=store)
    engine._registry.register(ExecutionStrategy.DETERMINISTIC, _Completing())
    run = engine.run(
        TaskRequest(
            intent="x", mode=TaskMode.GOVERNED_WORKFLOW, tenant_id=tenant
        ),
        ExecutionStrategy.DETERMINISTIC,
    )
    engine.close(run, [StateCheck("ok", CheckResult.PASS)])
    return run.workrun_id, run.task.task_id


def _age_row(db_path: Path, wid: str, status: str, age_days: float):
    conn = sqlite3.connect(db_path)
    conn.execute(
        "UPDATE workruns SET status=?, updated_at=? WHERE workrun_id=?",
        (status, time.time() - age_days * 86400, wid),
    )
    conn.commit()
    conn.close()


class TestSweepableRuns:
    def test_dead_statuses_returned(self, tmp_path):
        store = SqliteStore(tmp_path / "r.db")
        for st in DEAD:
            wid, _ = _mk_run(store)
            _age_row(tmp_path / "r.db", wid, st, 99)
        rows = store.sweepable_runs(time.time())
        assert len(rows) == len(DEAD)
        assert all(len(r) == 3 for r in rows)  # wid, task_id, tenant_id

    def test_live_statuses_never_returned(self, tmp_path):
        """DoD: run đang sống (kể cả candidate_complete chờ human) không
        bao giờ lọt vào sweep — updated_at cũ không đổi được verdict."""
        store = SqliteStore(tmp_path / "r.db")
        for st in LIVE:
            wid, _ = _mk_run(store)
            _age_row(tmp_path / "r.db", wid, st, 99)
        assert store.sweepable_runs(time.time()) == []

    def test_fresh_dead_run_kept(self, tmp_path):
        store = SqliteStore(tmp_path / "r.db")
        wid, _ = _mk_run(store)
        _age_row(tmp_path / "r.db", wid, "verified", 1)  # trong TTL
        assert store.sweepable_runs(time.time() - 30 * 86400) == []

    def test_returns_tenant_id_for_thread_path(self, tmp_path):
        store = SqliteStore(tmp_path / "r.db")
        wid, tid = _mk_run(store, tenant="acme")
        _age_row(tmp_path / "r.db", wid, "verified", 99)
        [(w, t, tenant)] = store.sweepable_runs(time.time())
        assert (w, t, tenant) == (wid, tid, "acme")


class _AppFixture:
    """App + seeded dead/live runs + work/thread dirs to assert on."""

    def __init__(self, tmp_path, **app_kwargs):
        self.store_dir = tmp_path / "store"
        self.work_dir = tmp_path / "work"
        self.ws_base = tmp_path / "ws"
        self.app = create_app(
            store_dir=self.store_dir,
            work_dir=self.work_dir,
            tenant_keys=KEYS,
            foundation_port=object(),  # just needs non-None + cfg below
            foundation_cfg=FoundationConfig(
                workspace_base=str(self.ws_base)
            ),
            **app_kwargs,
        )
        self.db = self.store_dir / "runs.db"

    def seed(self, status="verified", tenant="demo", age_days=99,
             with_dirs=True):
        store = SqliteStore(self.db)
        try:
            wid, tid = _mk_run(store, tenant=tenant)
        finally:
            store.close()
        _age_row(self.db, wid, status, age_days)
        task_dir = self.work_dir / tid
        thread_dir = (
            self.ws_base
            / "users"
            / f"ewcp-{tenant}"
            / "threads"
            / f"ewcp-{wid}"
        )
        if with_dirs:
            (task_dir / "in").mkdir(parents=True)
            (task_dir / "in" / "blob.bin").write_bytes(b"x")
            thread_dir.mkdir(parents=True)
            (thread_dir / "user-data" / "marker").mkdir(parents=True)
        return wid, tid, task_dir, thread_dir

    def trigger_sweep(self):
        c = TestClient(self.app)
        r = c.post(
            "/tasks",
            data={"intent": "đối soát hóa đơn"},
            headers={"X-Api-Key": "k-a"},
        )
        assert r.status_code == 200, r.text


def test_sweep_removes_dead_run_dirs_and_row(tmp_path):
    fx = _AppFixture(tmp_path, retention_days=30)
    wid, tid, task_dir, thread_dir = fx.seed()
    fx.trigger_sweep()
    assert not task_dir.exists()
    assert not thread_dir.exists()
    store = SqliteStore(fx.db)
    with pytest.raises(Exception):
        store.load_run(wid)


def test_sweep_keeps_manifest_and_decisions(tmp_path):
    """A7a-8: the audit spine (sealed manifest + decision rows) survives
    the TTL sweep — run content and dirs go, but /verify/{hash} keeps
    resolving the seal forever after."""
    fx = _AppFixture(tmp_path, retention_days=30)
    wid, tid, task_dir, thread_dir = fx.seed()
    store = SqliteStore(fx.db)
    try:
        mh = store.load_manifest(wid).manifest_hash
        store.save_decision(
            HumanDecision(
                workrun_id=wid,
                prompt="duyệt chi?",
                options=("approve", "reject"),
            ).decide(by="tenant:demo", answer="approve")
        )
    finally:
        store.close()
    fx.trigger_sweep()
    assert not task_dir.exists()
    assert not thread_dir.exists()
    store = SqliteStore(fx.db)
    try:
        with pytest.raises(Exception):
            store.load_run(wid)
        # audit spine intact: the seal resolves by hash and the
        # approver record it commits to is still queryable
        assert store.load_manifest_by_hash(mh).manifest_hash == mh
        [d] = store.list_decisions(wid)
        assert d.decided_by == "tenant:demo"
    finally:
        store.close()
    # the public permalink still resolves — seal_ok is null because the
    # fixture engine seals without a key; resolution is the contract
    c = TestClient(fx.app)
    r = c.get(f"/verify/{mh}")
    assert r.status_code == 200
    assert r.json()["workrun_id"] == wid


def test_sweep_never_touches_live_run(tmp_path):
    """DoD: run đang sống (candidate_complete chờ quyết định) giữ
    nguyên file dù updated_at đã quá TTL."""
    fx = _AppFixture(tmp_path, retention_days=30)
    wid, tid, task_dir, thread_dir = fx.seed(status="candidate_complete")
    fx.trigger_sweep()
    assert task_dir.exists()
    assert thread_dir.exists()
    store = SqliteStore(fx.db)
    assert store.load_run(wid).status is TaskStatus.CANDIDATE_COMPLETE


def test_orphan_thread_dir_past_ttl_removed(tmp_path):
    """Thread dir mà run row đã mất (sweep tay / DB xóa trước) vẫn bị
    gom khi dir đủ già — đây là job spec 005 §3.1 NOTE gọi ra."""
    fx = _AppFixture(tmp_path, retention_days=30)
    orphan = (
        fx.ws_base / "users" / "ewcp-demo" / "threads" / "ewcp-ghost"
    )
    orphan.mkdir(parents=True)
    old = time.time() - 99 * 86400
    os.utime(orphan, (old, old))
    fx.trigger_sweep()
    assert not orphan.exists()


def test_fresh_orphan_thread_dir_kept(tmp_path):
    fx = _AppFixture(tmp_path, retention_days=30)
    orphan = (
        fx.ws_base / "users" / "ewcp-demo" / "threads" / "ewcp-live"
    )
    orphan.mkdir(parents=True)
    fx.trigger_sweep()
    assert orphan.exists()


def test_delete_endpoint_also_removes_thread_dir(tmp_path):
    fx = _AppFixture(tmp_path)
    wid, tid, task_dir, thread_dir = fx.seed(status="verified", age_days=0)
    c = TestClient(fx.app)
    r = c.delete(f"/workruns/{wid}", headers={"X-Api-Key": "k-a"})
    assert r.status_code == 204, r.text
    assert not task_dir.exists()
    assert not thread_dir.exists()


def test_lifespan_sweeps_on_its_own_timer(tmp_path):
    """M-EA5: sweep gắn vào lifespan scheduler loop — không cần request
    nào trigger (EWCP_RETENTION_SWEEP_S)."""
    fx = _AppFixture(
        tmp_path,
        retention_days=30,
        scheduler_poll_s=-1,      # scheduler tắt — sweep vẫn chạy
        retention_sweep_s=0.05,
    )
    wid, tid, task_dir, thread_dir = fx.seed()
    deadline = time.time() + 5
    # with-block drives the lifespan (reconcile + sweep loop)
    with TestClient(fx.app):
        while time.time() < deadline and task_dir.exists():
            time.sleep(0.05)
    assert not task_dir.exists()
    assert not thread_dir.exists()
