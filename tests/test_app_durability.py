"""M-EA4 — app-level durability: the EA-C demo flow end to end.

A port that dies mid-turn inside a request (BaseException, like kill
-9) leaves the run row the engine persisted at dispatch: status
RUNNING. Rebooting the app on the same store runs the lifespan
reconciler -> the general run pauses INTERRUPTED with a pending
resume question (never a fake CANDIDATE, never a pack-style FAILED).
Answering resume_run resumes through the existing decide path and the
run completes to VERIFIED.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from ewcp.kernel.models import TaskMode, TaskRequest, WorkRun
from ewcp.kernel.persistence import SqliteStore

from tests.test_app_general import (
    FakePort,
    _client,
    _decide,
    _do_work,
    _outbox,
    _pendings,
    _post_task,
    _propose,
)


class _Died(BaseException):
    """Simulated process death mid-turn — escapes `except Exception`
    exactly like kill -9: nothing after it is ever written."""


class CrashPort(FakePort):
    def __init__(self, script=None, die_on=()):
        super().__init__(script)
        self.die_on = set(die_on)

    def turn(self, **kw):
        call = len(self.calls)
        result = super().turn(**kw)
        if call in self.die_on:
            raise _Died()
        return result


def _state_and_done(ws: Path):
    """The dying execute turn's partial work — files persist, the
    drained-envelope verdict never happens."""
    ewcp = ws / "workspace" / "ewcp"
    ewcp.mkdir(parents=True, exist_ok=True)
    (ewcp / "state.json").write_text(
        '{"goal": {"statement": "xử lý file"},'
        ' "facts": [{"k": "n", "v": "2", "src": "wc"}]}'
    )
    _do_work(ws)


class TestBootReconcileGeneral:
    def test_interrupted_run_resumes_via_decision_to_verified(
        self, tmp_path
    ):
        port = CrashPort(
            script=[_propose, _state_and_done, _do_work], die_on={1}
        )
        client, _ = _client(tmp_path, port=port)
        body = _post_task(client).json()
        wid = body["workrun_id"]
        did = _pendings(body)[0]["decision_id"]
        # approve -> contract bound + execute attempt dispatched ->
        # the process dies inside the turn (persist-early left
        # RUNNING). Through the ASGI task-group stack the death comes
        # back as a BaseExceptionGroup — still the same dead process.
        with pytest.raises(BaseException):
            _decide(client, wid, "approve_contract", decision_id=did)

        # --- reboot on the same store: lifespan reconcile fires ---
        _, app2 = _client(tmp_path, port=port)
        with TestClient(app2) as c2:
            view = c2.get(f"/workruns/{wid}").json()
            assert view["status"] == "interrupted", view
            assert "restart" in view["error"]
            qs = [
                q
                for q in view["pending_questions"]
                if q["kind"] == "resume_interrupted"
            ]
            assert len(qs) == 1, view
            opt_ids = [o["id"] for o in qs[0]["options_v2"]]
            assert "resume_run" in opt_ids

            # the resume answer drives a fresh attempt through the
            # existing decide -> _sync_resume_general path
            r = _decide(
                c2, wid, "resume_run", decision_id=qs[0]["decision_id"]
            )
            assert r.status_code == 200, r.text
            assert r.json()["status"] == "candidate_complete"

            # standard candidate approval seals the run — the crash
            # never blocked the run's horizon
            r = _decide(c2, wid, "approve")
            assert r.status_code == 200, r.text
            assert r.json()["status"] == "verified", r.json()
            assert r.json()["manifest_hash"]

            # lineage is honest: 3 attempts, the middle one CRASHED
            attempts = r.json()["attempts"]
            assert [a["seq"] for a in attempts] == [1, 2, 3]
            assert attempts[1]["status"] == "crashed"

    def test_resume_run_prompt_carries_checkpoint_and_note(
        self, tmp_path
    ):
        """Dead-wire fix: resume_interrupted → resume_run must give the
        fresh attempt's first prompt the resume context — the note and
        the checkpoint it re-reads — not a bare turn."""
        port = CrashPort(
            script=[_propose, _state_and_done, _do_work], die_on={1}
        )
        client, _ = _client(tmp_path, port=port)
        body = _post_task(client).json()
        wid = body["workrun_id"]
        did = _pendings(body)[0]["decision_id"]
        with pytest.raises(BaseException):
            _decide(client, wid, "approve_contract", decision_id=did)

        _, app2 = _client(tmp_path, port=port)
        with TestClient(app2) as c2:
            view = c2.get(f"/workruns/{wid}").json()
            q = next(
                q
                for q in view["pending_questions"]
                if q["kind"] == "resume_interrupted"
            )
            r = _decide(
                c2, wid, "resume_run", decision_id=q["decision_id"]
            )
            assert r.status_code == 200, r.text
            msg = port.calls[-1]["message"]
            # the operator-facing note behind the resume decision
            assert "process restart" in msg
            # and the checkpoint the attempt resumes from (attempt 3's
            # snapshot of the pre-crash state.json)
            assert "checkpoints/3.json" in msg

    def test_pack_run_still_fails_on_boot_no_resume_question(
        self, tmp_path
    ):
        """Same boot, other lane: a deterministic pack persisted
        RUNNING reconciles FAILED (on_crash='fail') and gets no
        resume question — only general runs pause INTERRUPTED."""
        store_dir = tmp_path / "store"
        store_dir.mkdir(parents=True)
        pre = SqliteStore(store_dir / "runs.db")
        pack = WorkRun(
            task=TaskRequest(
                intent="x",
                mode=TaskMode.GOVERNED_OUTCOME,
                outcome_type="invoice_recon",
                tenant_id="demo",
            )
        )
        pack.start_attempt()
        pre.save_run(pack)  # persisted mid-attempt — a crash relic
        pack_wid = pack.workrun_id
        pre.close()

        port = FakePort()  # no general traffic this boot
        _, app = _client(tmp_path, port=port)
        with TestClient(app) as c:
            view = c.get(f"/workruns/{pack_wid}").json()
            assert view["status"] == "failed"
            assert "restart" in view["error"]
            assert not [
                q
                for q in view["pending_questions"]
                if q["kind"] == "resume_interrupted"
            ]
