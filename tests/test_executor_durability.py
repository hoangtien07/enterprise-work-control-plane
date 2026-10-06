"""M-EA4 — durability & run horizon for the general lane (spec 005 §4).

A mid-turn process death is simulated by CrashPort raising `_Died` (a
BaseException, like kill -9) AFTER the scripted step ran: the agent's
workspace writes persist on disk, but nothing the kernel would write
after the turn is ever written — no drained envelopes, no status
transition, no post-turn save_run. What survives is the row the engine
persisted when it dispatched the attempt (status RUNNING). A "restart"
is a fresh SqliteStore + WorkRunEngine over the same paths;
`reconcile_interrupted()` is the app's boot hook.

Pine semantics pinned: a deterministic pack keeps FAILED-on-crash while
a general run (spec.on_crash="interrupt") pauses INTERRUPTED and resumes
to VERIFIED — the phase EA-C demo flow.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

import pytest

from ewcp.foundation.port import FoundationConfig, TurnResult
from ewcp.foundation.spec import build_general_spec
from ewcp.kernel.contract import AcceptanceContract
from ewcp.kernel.errors import KernelError
from ewcp.kernel.evidence import CheckResult, StateCheck
from ewcp.kernel.models import (
    AttemptStatus,
    HumanDecision,
    TaskStatus,
    WorkRun,
    TaskRequest,
    TaskMode,
)
from ewcp.kernel.outcome import CheckContext
from ewcp.kernel.outcome import OutcomeRegistry, OutcomeSpec
from ewcp.kernel.run import WorkRunEngine
from ewcp.kernel.strategy import (
    ExecutionStrategy,
    ExecutorRegistry,
)
from ewcp.workspace.primitive import Workspace

from tests.test_executor_general import (
    FakePort,
    _declare_done,
    _mk,
    _propose,
    _task,
)


class _Died(BaseException):
    """Simulated kill -9 mid-turn. BaseException so it escapes
    `except Exception` exactly like a process death: nothing after the
    dying line runs — no envelope drain, no verdict, no save."""


class CrashPort(FakePort):
    """FakePort whose `die_on` call indexes raise _Died AFTER the
    scripted step — the agent's writes survive, the kernel's don't."""

    def __init__(self, script=None, die_on=()):
        super().__init__(script)
        self.die_on = set(die_on)
        self.aborted: list[str] = []

    def turn(self, **kw):
        call = len(self.calls)
        result = super().turn(**kw)
        if call in self.die_on:
            raise _Died()
        return result

    def abort(self, *, thread_id):
        self.aborted.append(thread_id)


class TimeoutPort(FakePort):
    """Every turn ends in the adapter-side timeout result — the kernel
    must abort the thread (spec: port.abort best-effort) and may keep
    resuming the run until the attempt horizon closes it."""

    def __init__(self, script=None):
        super().__init__(script)
        self.aborted: list[str] = []

    def turn(self, **kw):
        super().turn(**kw)
        return TurnResult(final_text="", usage={}, stop_reason="timeout")

    def abort(self, *, thread_id):
        self.aborted.append(thread_id)


def _approve_contract(store, wid, by="hd-test"):
    c = store.load_contract(wid)
    store.save_contract(
        AcceptanceContract(
            workrun_id=c.workrun_id,
            version=c.version,
            criteria=c.criteria,
            proposed_by=c.proposed_by,
            approved_by=by,
            contract_hash=c.contract_hash,
        )
    )
    return c


def _write_state(ws: Path, *, facts, blockers=(), step="step1"):
    ewcp = ws / "workspace" / "ewcp"
    ewcp.mkdir(parents=True, exist_ok=True)
    (ewcp / "state.json").write_text(
        json.dumps(
            {
                "goal": {"statement": "tổng hợp bán hàng"},
                "plan": [{"step": step, "status": "done"}],
                "facts": facts,
                "blockers": list(blockers),
            }
        )
    )


def _checkpoint_dir(ws_base: Path, wid: str) -> Path:
    return (
        ws_base
        / "users"
        / "ewcp-demo"
        / "threads"
        / f"ewcp-{wid}"
        / "user-data"
        / "workspace"
        / "ewcp"
        / "checkpoints"
    )


class TestKillResilience:
    def test_kill_mid_execute_turn_recovers_to_verified(self, tmp_path):
        """The phase EA-C demo, at kernel level: attempt 1 plans and
        proposes; the human approves; attempt 2 writes state + outputs
        + a declare_done envelope, then the process dies before the
        kernel can drain it. Restart -> INTERRUPTED (honest pause, not
        FAILED and not a fake CANDIDATE) -> resume -> VERIFIED."""

        def _turn1(ws: Path):
            _propose(ws)

        def _turn2_dying(ws: Path):
            # agent work that must survive: state v2 + a real output,
            # then declare_done — never drained (the kernel died first)
            _write_state(
                ws,
                facts=[
                    {
                        "k": "rows_total",
                        "v": "1500",
                        "src": "wc -l uploads/in.csv",
                    }
                ],
            )
            (ws / "outputs").mkdir(parents=True, exist_ok=True)
            (ws / "outputs" / "out.txt").write_text("kết quả\n")
            _declare_done(ws)

        def _turn3(ws: Path):
            (ws / "outputs").mkdir(parents=True, exist_ok=True)
            (ws / "outputs" / "out.txt").write_text("kết quả\n")
            _declare_done(ws)

        port = CrashPort(
            script=[_turn1, _turn2_dying, _turn3], die_on={1}
        )
        store, engine, ws_base, work_dir = _mk(tmp_path, port)
        task = _task(tmp_path)

        # attempt 1: plan -> propose -> AWAITING_INPUT
        run = engine.run(task, ExecutionStrategy.FOUNDATION_AGENT)
        assert run.status is TaskStatus.AWAITING_INPUT
        _approve_contract(store, run.workrun_id)

        # attempt 2: dies mid-turn — propagates like process death
        with pytest.raises(_Died):
            engine.resume(run, ExecutionStrategy.FOUNDATION_AGENT)

        wid = run.workrun_id

        # --- restart: fresh store/engine on the same db ---
        store2, engine2, _, _ = _mk(tmp_path, port)
        (orphan,) = engine2.reconcile_interrupted()
        assert orphan.workrun_id == wid
        assert orphan.status is TaskStatus.INTERRUPTED
        att2 = orphan.attempts[-1]
        assert att2.status is AttemptStatus.CRASHED
        assert att2.seq == 2
        # persisted honestly — not a silent FAILED, not a fake CANDIDATE
        assert store2.load_run(wid).status is TaskStatus.INTERRUPTED

        # --- resume via the existing path: engine.resume, new attempt ---
        resumed = store2.load_run(wid)
        run3 = engine2.resume(resumed, ExecutionStrategy.FOUNDATION_AGENT)
        assert run3.status is TaskStatus.CANDIDATE_COMPLETE
        assert [a.seq for a in run3.attempts] == [1, 2, 3]
        assert run3.attempts[1].status is AttemptStatus.CRASHED

        # checkpoint coverage: state.json written before the crash was
        # snapshotted for attempt 3, and the resumed turn's prompt
        # carried it (the agent resumes WITH context, not blank)
        ckpts = _checkpoint_dir(ws_base, wid)
        assert (ckpts / "3.json").exists()
        ck3 = json.loads((ckpts / "3.json").read_text())
        assert ck3["facts"][0]["k"] == "rows_total"
        assert "rows_total" in port.calls[2]["message"]

        # spend to the crash point is not lost; the dead turn honestly
        # left no ledger row (its usage was never returned)
        ledger = store2.load_ledger(wid)
        assert len(ledger) == 2  # turn1 (plan) + turn3 (resumed)
        assert sum(e.tokens for e in ledger) == 300

        # close -> VERIFIED via the general spec's contract checks +
        # the approval check the app appends (binds who approved)
        spec = build_general_spec(store2, wid)
        approval = HumanDecision(
            workrun_id=wid,
            kind="approval",
            prompt="duyệt kết quả",
            options=("approve", "reject"),
        ).decide(by="founder", answer="approve")
        store2.save_decision(approval)
        ws = Workspace.for_run(ws_base, "demo", wid, task.task_id)
        checks = spec.build_checks(
            None,
            None,
            tuple(run3.current_attempt.deliverables),
            CheckContext(
                workspace=ws,
                out_dir=work_dir / task.task_id / "out" / wid,
                run=run3,
                store=store2,
            ),
        )
        checks.append(
            StateCheck(
                name="human_approval",
                result=CheckResult.PASS,
                detail=f"approved by {approval.decision_id}",
            )
        )
        manifest = engine2.close(run3, checks)
        assert run3.status is TaskStatus.VERIFIED
        assert manifest.manifest_hash

        # durable gen context survived the crash: attempt counter +
        # phase are read back from the store, not memory
        persisted = store2.load_run(wid)
        gen = persisted.task.context["general"]
        assert gen["attempt"] == 3
        assert gen["phase"] == "execute"

    def test_crash_between_attempts_also_interrupts(self, tmp_path):
        """Persist-early makes the RUNNING row exist for the whole
        attempt — a death between dispatch and turn completion is the
        same orphan the boot reconciler must catch."""
        port = CrashPort(script=[_propose], die_on={0})
        store, engine, *_ = _mk(tmp_path, port)
        wid = "wr-crash-1"
        with pytest.raises(_Died):
            engine.run(
                _task(tmp_path),
                ExecutionStrategy.FOUNDATION_AGENT,
                workrun_id=wid,
            )

        # the row exists at all ONLY because dispatch persisted it —
        # without that, the dead run is invisible to the reconciler
        store2, engine2, *_ = _mk(tmp_path, port)
        (orphan,) = engine2.reconcile_interrupted()
        assert orphan.workrun_id == wid
        assert orphan.status is TaskStatus.INTERRUPTED

    def test_pack_keeps_failed_on_crash(self, tmp_path):
        """Deterministic packs pin spec.on_crash='fail': a RUNNING pack
        at boot reconciles to FAILED honestly — only the general lane
        pauses INTERRUPTED."""
        outcomes = OutcomeRegistry()
        outcomes.register(OutcomeSpec(outcome_type="pack_x"))
        store, _, _, _ = _mk(tmp_path, FakePort())
        engine = WorkRunEngine(
            ExecutorRegistry(), outcomes=outcomes, store=store
        )
        run = WorkRun(
            task=TaskRequest(
                intent="x",
                mode=TaskMode.GOVERNED_OUTCOME,
                outcome_type="pack_x",
                tenant_id="t",
            )
        )
        run.start_attempt()
        store.save_run(run)
        (r,) = engine.reconcile_interrupted()
        assert r.status is TaskStatus.FAILED
        # terminal — resume refuses: no zombie attempts
        with pytest.raises(KernelError):
            engine.resume(r, ExecutionStrategy.FOUNDATION_AGENT)


class TestRunHorizon:
    def test_run_budget_anchors_at_run_birth_across_restart(
        self, tmp_path
    ):
        """run_budget_s is a deadline on the RUN, not the process:
        after a crash + restart the anchor must still be the run's
        birth (first persist), not the resume time — otherwise every
        restart silently resets the clock."""
        cfg = FoundationConfig(run_budget_s=0.05)
        port = CrashPort(script=[_propose], die_on={0})
        store, engine, *_ = _mk(tmp_path, port, cfg=cfg)
        task = _task(tmp_path)
        with pytest.raises(_Died):
            engine.run(task, ExecutionStrategy.FOUNDATION_AGENT)

        store2, engine2, *_ = _mk(tmp_path, port, cfg=cfg)
        (orphan,) = engine2.reconcile_interrupted()
        assert orphan.status is TaskStatus.INTERRUPTED

        time.sleep(0.06)  # past the deadline anchored at run birth
        run = store2.load_run(orphan.workrun_id)
        with pytest.raises(KernelError, match="budget"):
            engine2.resume(run, ExecutionStrategy.FOUNDATION_AGENT)
        assert run.status is TaskStatus.FAILED

    def test_run_budget_normal_path_still_enforced(self, tmp_path):
        """No crash: budget exceeded between attempts -> FAILED
        (guard already existed — pinned so the restart fix does not
        regress it)."""
        cfg = FoundationConfig(run_budget_s=0.05)
        port = FakePort()  # silent turns
        store, engine, *_ = _mk(tmp_path, port, cfg=cfg)
        run = engine.run(_task(tmp_path), ExecutionStrategy.FOUNDATION_AGENT)
        _approve_contract(store, run.workrun_id)
        time.sleep(0.06)
        with pytest.raises(KernelError, match="budget"):
            engine.resume(run, ExecutionStrategy.FOUNDATION_AGENT)
        assert run.status is TaskStatus.FAILED

    def test_turn_timeout_aborts_port_and_stays_bounded(
        self, tmp_path
    ):
        """stop_reason='timeout' -> port.abort(thread_id) is invoked
        (best-effort cleanup of the adapter's turn resources) and the
        attempt still counts toward max_attempts — a flapping port
        cannot hold a run open forever."""
        cfg = FoundationConfig(max_attempts=3)
        port = TimeoutPort()
        store, engine, *_ = _mk(tmp_path, port, cfg=cfg)
        run = engine.run(_task(tmp_path), ExecutionStrategy.FOUNDATION_AGENT)
        wid = run.workrun_id
        # silent plan turn -> auto-draft -> AWAITING_INPUT
        assert run.status is TaskStatus.AWAITING_INPUT
        assert port.aborted == [f"ewcp-{wid}"]

        _approve_contract(store, wid)
        # execute attempts time out silently -> RUNNING; driver resumes
        run = engine.resume(run, ExecutionStrategy.FOUNDATION_AGENT)
        assert run.status is TaskStatus.RUNNING
        run = engine.resume(run, ExecutionStrategy.FOUNDATION_AGENT)
        assert run.status is TaskStatus.RUNNING
        assert len(port.aborted) == 3
        # seq would exceed the cap -> honest FAILED, one more abort
        with pytest.raises(KernelError, match="max_attempts"):
            engine.resume(run, ExecutionStrategy.FOUNDATION_AGENT)
        assert run.status is TaskStatus.FAILED
        assert len(port.aborted) == 3  # the never-started turn didn't abort

    def test_timeout_abort_failure_is_nonfatal(self, tmp_path):
        """port.abort is best-effort (spec §4): a port whose abort
        raises must not flip a resumable timeout into FAILED."""

        class FlakyAbortPort(TimeoutPort):
            def abort(self, *, thread_id):
                super().abort(thread_id=thread_id)
                raise RuntimeError("abort blew up")

        port = FlakyAbortPort()
        store, engine, *_ = _mk(tmp_path, port)
        run = engine.run(_task(tmp_path), ExecutionStrategy.FOUNDATION_AGENT)
        assert run.status is TaskStatus.AWAITING_INPUT
        assert port.aborted == [f"ewcp-{run.workrun_id}"]
