"""FoundationAgentExecutor — the general lane's attempt loop
(spec 005 §2.5).

One attempt = one `port.turn()`. Plan phase proposes a contract (human
approves); execute phase works to it; `declare_done` harvests outputs
into deliverables. Limits fail closed: max_attempts / run_budget /
turn timeouts. A silent plan-phase attempt auto-drafts a contract —
the run never proceeds to execute without an approved contract.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

import pytest

from ewcp.capability.registry import CapabilityRegistry, register_builtin_tools
from ewcp.foundation.executor import FoundationAgentExecutor
from ewcp.foundation.port import FoundationConfig, TurnResult
from ewcp.kernel.contract import AcceptanceContract, AcceptanceCriterion
from ewcp.kernel.errors import KernelError
from ewcp.kernel.gateway import CapabilityGateway, GrantIssuer
from ewcp.foundation.spec import build_general_spec
from ewcp.kernel.errors import VerificationFailed
from ewcp.kernel.models import (
    DecisionStatus,
    SpendEntry,
    TaskMode,
    TaskRequest,
    TaskStatus,
)
from ewcp.kernel.outcome import CheckContext, OutcomeRegistry, OutcomeSpec
from ewcp.kernel.persistence import SqliteStore
from ewcp.kernel.run import WorkRunEngine
from ewcp.kernel.strategy import (
    ExecutionStrategy,
    ExecutorRegistry,
)


class FakePort:
    """In-process FoundationPort stub — `turn` writes pre-programmed
    files into the workspace it is handed."""

    def __init__(self, script=None):
        self.calls: list[dict] = []
        self.script = list(script or [])  # list of callables(ws, call)
        self.uploaded: list[Path] = []

    def turn(self, *, thread_id, user_id, message, workspace, model, timeout_s, virtual_key=None):
        self.calls.append(
            {
                "thread_id": thread_id,
                "user_id": user_id,
                "message": message,
                "workspace": Path(workspace),
                "model": model,
                "timeout_s": timeout_s,
                "virtual_key": virtual_key,
            }
        )
        call = len(self.calls) - 1
        if call < len(self.script) and self.script[call] is not None:
            self.script[call](Path(workspace))
        return TurnResult(
            final_text="ok",
            usage={"input_tokens": 100, "output_tokens": 50},
        )

    def upload_files(self, *, thread_id, user_id, files):
        self.uploaded.extend(files)

    def abort(self, *, thread_id):
        pass


class _ScriptedPort(FakePort):
    """FakePort that can return a scripted TurnResult per call index —
    results[i] is returned for turn call i (None = default 'ok')."""

    def __init__(self, script=None, results=None):
        super().__init__(script)
        self._results = list(results or [])

    def turn(self, **kw):
        call = len(self.calls)
        res = super().turn(**kw)
        if call < len(self._results) and self._results[call] is not None:
            return self._results[call]
        return res


def _outbox_write(ws: Path, name: str, payload_type: str, payload: dict):
    p = ws / "workspace" / "ewcp" / "outbox" / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"id": name[:-5], "type": payload_type, "payload": payload}))


def _propose(ws: Path, criteria=None, name="001-propose_contract.json"):
    _outbox_write(
        ws,
        name,
        "propose_contract",
        {
            "criteria": criteria
            or [
                {
                    "id": "c1",
                    "kind": "file_exists",
                    "params": {"path": "out.txt"},
                    "label": "file kết quả tồn tại",
                },
                {"id": "c2", "kind": "human_approval", "params": {}},
            ]
        },
    )


def _declare_done(ws: Path, deliverables=None):
    _outbox_write(
        ws,
        "009-declare_done.json",
        "declare_done",
        {"deliverables": deliverables or [{"path": "out.txt", "kind": "report"}]},
    )


def _mk(tmp_path, port, cfg=None, store=None, caps=None, broker=None):
    store = store or SqliteStore(tmp_path / "s.db")
    work_dir = tmp_path / "work"
    work_dir.mkdir(exist_ok=True)
    ws_base = tmp_path / "wsbase"
    executor = FoundationAgentExecutor(
        port=port,
        cfg=cfg or FoundationConfig(),
        store=store,
        gateway=CapabilityGateway(),
        workspace_base=ws_base,
        input_root=work_dir,
        capabilities=caps,
        model_broker=broker,
    )
    registry = ExecutorRegistry()
    registry.register(ExecutionStrategy.FOUNDATION_AGENT, executor)
    engine = WorkRunEngine(registry, store=store)
    return store, engine, ws_base, work_dir


def _task(tmp_path, task_id="task-1", context=None):
    return TaskRequest(
        task_id=task_id,
        tenant_id="demo",
        intent="tổng hợp bán hàng",
        mode=TaskMode.GOVERNED_OUTCOME,
        outcome_type="general",
        context=context or {},
    )


def _drive(engine, run, max_extra=10):
    """The app's driver loop: resume while the run is resumable
    (RUNNING or AWAITING_INPUT after an answer landed)."""
    from ewcp.kernel.strategy import ExecutionStrategy as S

    n = 0
    while (
        run.status in (TaskStatus.RUNNING, TaskStatus.AWAITING_INPUT)
        and n < max_extra
    ):
        run = engine.resume(run, S.FOUNDATION_AGENT)
        n += 1
    return run


class TestPlanPhase:
    def test_turn1_proposes_contract(self, tmp_path):
        port = FakePort(script=[_propose])
        store, engine, ws_base, work_dir = _mk(tmp_path, port)
        run = engine.run(_task(tmp_path), ExecutionStrategy.FOUNDATION_AGENT)
        assert run.status is TaskStatus.AWAITING_INPUT
        # contract draft persisted + a contract_approval decision pending
        c = store.load_contract(run.workrun_id)
        assert c is not None and c.proposed_by == "agent"
        pend = store.list_pending_decisions(run.workrun_id)
        assert len(pend) == 1 and pend[0].kind == "contract_approval"
        assert pend[0].options[0].id == "approve_contract"
        assert pend[0].options[0].action == "approve_contract"
        # thread/user naming per spec
        assert port.calls[0]["thread_id"] == f"ewcp-{run.workrun_id}"
        assert port.calls[0]["user_id"] == "ewcp-demo"

    def test_no_proposal_autodrafts(self, tmp_path):
        port = FakePort()  # silent turn
        store, engine, *_ = _mk(tmp_path, port)
        run = engine.run(_task(tmp_path), ExecutionStrategy.FOUNDATION_AGENT)
        assert run.status is TaskStatus.AWAITING_INPUT
        c = store.load_contract(run.workrun_id)
        assert c.proposed_by == "kernel-fallback"
        kinds = [x.kind for x in c.criteria]
        assert "human_approval" in kinds

    def test_workspace_layout_written(self, tmp_path):
        caps = CapabilityRegistry()
        register_builtin_tools(caps)
        port = FakePort()
        store, engine, ws_base, work_dir = _mk(tmp_path, port, caps=caps)
        run = engine.run(_task(tmp_path), ExecutionStrategy.FOUNDATION_AGENT)
        ws = ws_base / "users" / "ewcp-demo" / "threads" / f"ewcp-{run.workrun_id}" / "user-data"
        assert (ws / "workspace" / "ewcp" / "outbox" / "done").is_dir()
        assert (ws / "workspace" / "ewcp" / "catalog.json").exists()
        catalog = json.loads((ws / "workspace" / "ewcp" / "catalog.json").read_text())
        assert any(e["name"] == "bash" for e in catalog["capabilities"])

    def test_stage_inputs(self, tmp_path):
        port = FakePort()
        store, engine, ws_base, work_dir = _mk(tmp_path, port)
        input_dir = work_dir / "task-1" / "input"
        input_dir.mkdir(parents=True)
        (input_dir / "0000-in.csv").write_bytes(b"a,b\n1,2\n")
        run = engine.run(_task(tmp_path), ExecutionStrategy.FOUNDATION_AGENT)
        ws = ws_base / "users" / "ewcp-demo" / "threads" / f"ewcp-{run.workrun_id}" / "user-data"
        assert (ws / "uploads" / "0000-in.csv").exists()


class TestExecutePhase:
    def _approved_run(self, tmp_path, port):
        """Drive through proposal → approve → done."""
        store, engine, ws_base, work_dir = _mk(tmp_path, port)
        run = engine.run(_task(tmp_path), ExecutionStrategy.FOUNDATION_AGENT)
        assert run.status is TaskStatus.AWAITING_INPUT
        c = store.load_contract(run.workrun_id)
        approved = AcceptanceContract(
            workrun_id=c.workrun_id,
            version=c.version,
            criteria=c.criteria,
            proposed_by=c.proposed_by,
            approved_by="hd-1",
            contract_hash=c.contract_hash,
        )
        store.save_contract(approved)
        # kernel writes contract.json on approval (app does it; test emulates)
        from ewcp.workspace.primitive import Workspace

        ws = Workspace.for_run(ws_base, "demo", run.workrun_id, run.task.task_id)
        ws.write_contract(approved)
        return store, engine, run, ws_base, work_dir

    def test_execute_then_declare_done(self, tmp_path):
        def do_work(ws: Path):
            (ws / "outputs").mkdir(parents=True, exist_ok=True)
            (ws / "outputs" / "out.txt").write_text("report")
            _declare_done(ws)

        port = FakePort(script=[_propose, do_work])
        store, engine, run, ws_base, work_dir = self._approved_run(tmp_path, port)
        run = engine.resume(run, ExecutionStrategy.FOUNDATION_AGENT)
        assert run.status is TaskStatus.CANDIDATE_COMPLETE
        dels = run.current_attempt.deliverables
        kinds = {d.kind for d in dels}
        assert "report" in kinds and "contract" in kinds
        assert (work_dir / "task-1" / "out" / run.workrun_id / "out.txt").exists()

    def test_contract_json_written_on_approve(self, tmp_path):
        port = FakePort()
        store, engine, run, ws_base, work_dir = self._approved_run(tmp_path, port)
        # run was approved → workspace/ewcp/contract.json exists
        cpath = (
            ws_base / "users" / "ewcp-demo" / "threads"
            / f"ewcp-{run.workrun_id}" / "user-data" / "workspace"
            / "ewcp" / "contract.json"
        )
        assert cpath.exists()
        assert json.loads(cpath.read_text())["approved_by"] == "hd-1"

    def test_error_turn_with_text_reply_degrades_to_candidate(
        self, tmp_path
    ):
        """W1 §3.1 (t2 failed 2/2): the agent ended its turn in prose
        instead of writing a declare_done envelope — the turn error
        must not kill a run whose work landed in outputs/. The text is
        a soft completion signal; the seal gate still decides."""

        def do_work(ws: Path):
            (ws / "outputs").mkdir(parents=True, exist_ok=True)
            (ws / "outputs" / "tong_cong.md").write_text("tổng: 244700000")

        port = _ScriptedPort(
            script=[_propose, do_work],
            results=[
                None,
                TurnResult(
                    final_text="Đã thực hiện xong các bước.",
                    stop_reason="error:ToolException",
                ),
            ],
        )
        store, engine, run, ws_base, work_dir = self._approved_run(
            tmp_path, port
        )
        run = engine.resume(run, ExecutionStrategy.FOUNDATION_AGENT)
        assert run.status is TaskStatus.CANDIDATE_COMPLETE
        dels = run.current_attempt.deliverables
        by_name = {Path(d.uri).name: d for d in dels}
        assert "tong_cong.md" in by_name
        assert by_name["tong_cong.md"].kind == "auto"
        assert (
            work_dir / "task-1" / "out" / run.workrun_id / "tong_cong.md"
        ).exists()
        gen = run.task.context["general"]
        assert gen["completion_signal"] == "text_reply"
        assert gen["turn_error"] == "error:ToolException"

    def test_error_turn_without_text_still_fails(self, tmp_path):
        """A crash with no reply text is still a failure — lenience
        applies only to a turn that actually produced an answer."""
        port = _ScriptedPort(
            script=[_propose],
            results=[
                None,
                TurnResult(final_text="", stop_reason="error:RuntimeError"),
            ],
        )
        store, engine, run, ws_base, work_dir = self._approved_run(
            tmp_path, port
        )
        with pytest.raises(KernelError):
            engine.resume(run, ExecutionStrategy.FOUNDATION_AGENT)
        assert run.status is TaskStatus.FAILED

    def test_error_turn_with_text_and_blockers_asks_human(self, tmp_path):
        """An errored turn whose state.json says 'cần thêm input' asks
        the human — a declared blocker beats the text-reply degrade."""

        def block(ws: Path):
            ewcp = ws / "workspace" / "ewcp"
            ewcp.mkdir(parents=True, exist_ok=True)
            (ewcp / "state.json").write_text(
                json.dumps({"blockers": ["thiếu file đầu vào"]})
            )

        port = _ScriptedPort(
            script=[_propose, block],
            results=[
                None,
                TurnResult(
                    final_text="vẫn cần thêm file",
                    stop_reason="error:RuntimeError",
                ),
            ],
        )
        store, engine, run, ws_base, work_dir = self._approved_run(
            tmp_path, port
        )
        run = engine.resume(run, ExecutionStrategy.FOUNDATION_AGENT)
        assert run.status is TaskStatus.AWAITING_INPUT
        pend = store.list_pending_decisions(run.workrun_id)
        assert pend and pend[-1].kind == "missing_input"

    def test_text_reply_candidate_still_requires_checks(self, tmp_path):
        """Transport lenience never weakens the seal: a degraded
        candidate whose contract checks measure FAIL cannot close."""
        port = _ScriptedPort(
            script=[_propose],
            results=[
                None,
                TurnResult(
                    final_text="xong rồi", stop_reason="error:RuntimeError"
                ),
            ],
        )
        store, engine, run, ws_base, work_dir = self._approved_run(
            tmp_path, port
        )
        run = engine.resume(run, ExecutionStrategy.FOUNDATION_AGENT)
        assert run.status is TaskStatus.CANDIDATE_COMPLETE
        # the contract requires file_exists(out.txt) — never written
        from ewcp.workspace.primitive import Workspace

        ws = Workspace.for_run(
            ws_base, "demo", run.workrun_id, run.task.task_id
        )
        spec = build_general_spec(store, run.workrun_id)
        checks = spec.build_checks(
            None,
            None,
            tuple(run.current_attempt.deliverables),
            CheckContext(
                workspace=ws,
                out_dir=work_dir / run.task.task_id / "out" / run.workrun_id,
                run=run,
                store=store,
            ),
        )
        assert any(
            c.name == "c1" and c.result.name == "FAIL" for c in checks
        )
        with pytest.raises(VerificationFailed):
            engine.close(run, checks)

    def test_state_warnings_echo_into_next_prompt(self, tmp_path):
        """W1 §3.3: malformed state.json fields must not vanish — the
        drop warnings echo into the agent's next prompt so it can fix
        the shape (and still land in run state for the pane)."""

        def bad_state(ws: Path):
            ewcp = ws / "workspace" / "ewcp"
            ewcp.mkdir(parents=True, exist_ok=True)
            (ewcp / "state.json").write_text(
                json.dumps({"goal": "chuỗi-sai-dạng", "plan": "không-phải-list"})
            )

        port = FakePort(script=[bad_state])
        store, engine, run, ws_base, work_dir = self._approved_run(
            tmp_path, port
        )
        engine.resume(run, ExecutionStrategy.FOUNDATION_AGENT)
        msg = port.calls[1]["message"]
        assert "goal dropped" in msg
        assert "plan dropped" in msg
        assert run.task.context["general"]["state_warnings"]


class TestSignals:
    def test_ask_human_missing_input(self, tmp_path):
        def ask(ws: Path):
            _outbox_write(
                ws,
                "001-ask_human.json",
                "ask_human",
                {
                    "kind": "missing_input",
                    "prompt": "cần file totals.csv",
                    "input_req": {
                        "name": "totals",
                        "accept": ".csv",
                        "label_vn": "File totals.csv",
                    },
                },
            )

        port = FakePort(script=[ask])
        store, engine, *_ = _mk(tmp_path, port)
        run = engine.run(_task(tmp_path), ExecutionStrategy.FOUNDATION_AGENT)
        assert run.status is TaskStatus.AWAITING_INPUT
        pend = store.list_pending_decisions(run.workrun_id)
        assert pend[0].kind == "missing_input"
        assert "totals.csv" in pend[0].prompt

    def test_invoke_capability_unwired(self, tmp_path):
        """M-EA2: without a wired invoker (kernel standalone — no app
        dispatch), invoke reports invoke_unavailable fail-closed. The
        wired path lives in tests/test_executor_invoke.py."""

        def invoke(ws: Path):
            _outbox_write(
                ws,
                "001-invoke_capability.json",
                "invoke_capability",
                {"capability": "pack:x"},
            )

        port = FakePort(script=[invoke])
        store, engine, ws_base, _ = _mk(tmp_path, port)
        run = engine.run(_task(tmp_path), ExecutionStrategy.FOUNDATION_AGENT)
        ws = ws_base / "users" / "ewcp-demo" / "threads" / f"ewcp-{run.workrun_id}" / "user-data"
        inbox = list((ws / "workspace" / "ewcp" / "inbox").glob("*.json"))
        assert inbox
        assert json.loads(inbox[0].read_text())["error"] == "invoke_unavailable"

    def test_malformed_outbox_rejected(self, tmp_path):
        def bad(ws: Path):
            (ws / "workspace" / "ewcp" / "outbox" / "001-x.json").write_text("oops")

        port = FakePort(script=[bad])
        store, engine, ws_base, _ = _mk(tmp_path, port)
        run = engine.run(_task(tmp_path), ExecutionStrategy.FOUNDATION_AGENT)
        ws = ws_base / "users" / "ewcp-demo" / "threads" / f"ewcp-{run.workrun_id}" / "user-data"
        inbox = list((ws / "workspace" / "ewcp" / "inbox").glob("*.json"))
        assert inbox and "error" in json.loads(inbox[0].read_text())
        # rejections land in task.context["general"]["rejections"]
        assert run.task.context["general"]["rejections"]

    def test_turn_error_honours_ask_human_envelope(self, tmp_path):
        """A turn erroring after the agent wrote an ask_human envelope
        surfaces the question — it does not fail the run (observed:
        flash-lite calls the stripped clarification tool mid-turn)."""

        class ErrorPort(FakePort):
            def turn(self, **kw):
                super().turn(**kw)
                return TurnResult(
                    final_text="ask_clarification: tool not found",
                    stop_reason="error:ToolException",
                )

        def ask(ws: Path):
            _outbox_write(
                ws,
                "001-ask_human.json",
                "ask_human",
                {"kind": "missing_input", "prompt": "cần file totals.csv"},
            )

        port = ErrorPort(script=[ask])
        store, engine, *_ = _mk(tmp_path, port)
        run = engine.run(_task(tmp_path), ExecutionStrategy.FOUNDATION_AGENT)
        assert run.status is TaskStatus.AWAITING_INPUT
        assert store.list_pending_decisions(run.workrun_id)[0].kind == "missing_input"

    def test_turn_error_without_envelopes_fails(self, tmp_path):
        """An error turn with nothing actionable still fails the run."""

        class ErrorPort(FakePort):
            def turn(self, **kw):
                super().turn(**kw)
                return TurnResult(
                    final_text="boom", stop_reason="error:RuntimeError"
                )

        port = ErrorPort()  # silent turn that errors
        store, engine, *_ = _mk(tmp_path, port)
        with pytest.raises(KernelError):
            engine.run(_task(tmp_path), ExecutionStrategy.FOUNDATION_AGENT)

    def test_run_status_running_loops(self, tmp_path):
        def silent(_ws):
            pass

        # plan phase with a contract already approved → execute phase;
        # a turn with no signal → RUNNING → driver resumes
        port = FakePort(script=[_propose, silent, _declare_done_marker])
        store, engine, ws_base, work_dir = _mk(tmp_path, port)
        run = engine.run(_task(tmp_path), ExecutionStrategy.FOUNDATION_AGENT)
        c = store.load_contract(run.workrun_id)
        store.save_contract(
            AcceptanceContract(
                workrun_id=c.workrun_id,
                version=c.version,
                criteria=c.criteria,
                proposed_by=c.proposed_by,
                approved_by="hd-1",
                contract_hash=c.contract_hash,
            )
        )
        run = _drive(engine, run)
        assert len(port.calls) >= 2


def _declare_done_marker(ws: Path):
    (ws / "outputs").mkdir(parents=True, exist_ok=True)
    (ws / "outputs" / "out.txt").write_text("x")
    _declare_done(ws)


class TestLimits:
    def test_max_attempts(self, tmp_path):
        port = FakePort()  # silent every turn
        store, engine, *_ = _mk(
            tmp_path, port, cfg=FoundationConfig(max_attempts=2)
        )
        run = engine.run(_task(tmp_path), ExecutionStrategy.FOUNDATION_AGENT)
        # attempt 1 = plan (auto-drafts). Approve → attempts keep going
        # until seq exceeds cap → KernelError → FAILED
        c = store.load_contract(run.workrun_id)
        store.save_contract(
            AcceptanceContract(
                workrun_id=c.workrun_id,
                version=c.version,
                criteria=c.criteria,
                proposed_by=c.proposed_by,
                approved_by="hd-1",
                contract_hash=c.contract_hash,
            )
        )
        run = engine.resume(run, ExecutionStrategy.FOUNDATION_AGENT)
        with pytest.raises(KernelError):
            engine.resume(run, ExecutionStrategy.FOUNDATION_AGENT)
        assert run.status is TaskStatus.FAILED

    def test_run_budget(self, tmp_path):
        port = FakePort()
        # budget anchored at run birth (first persist): generous enough
        # for attempt 1's own dispatch write, busted by the sleep
        cfg = FoundationConfig(run_budget_s=0.05)
        store, engine, *_ = _mk(tmp_path, port, cfg=cfg)
        task = _task(tmp_path)
        run = engine.run(task, ExecutionStrategy.FOUNDATION_AGENT)
        c = store.load_contract(run.workrun_id)
        store.save_contract(
            AcceptanceContract(
                workrun_id=c.workrun_id,
                version=c.version,
                criteria=c.criteria,
                proposed_by=c.proposed_by,
                approved_by="hd-1",
                contract_hash=c.contract_hash,
            )
        )
        time.sleep(0.06)
        with pytest.raises(KernelError):
            engine.resume(run, ExecutionStrategy.FOUNDATION_AGENT)
        assert run.status is TaskStatus.FAILED

    def test_spend_recorded(self, tmp_path):
        port = FakePort()
        store, engine, *_ = _mk(
            tmp_path, port, cfg=FoundationConfig(token_usd_per_mtok=1.0)
        )
        run = engine.run(_task(tmp_path), ExecutionStrategy.FOUNDATION_AGENT)
        ledger = store.load_ledger(run.workrun_id)
        assert ledger and ledger[0].tokens == 150

    def test_grant_check_fail_closed(self, tmp_path):
        # executor declares scopes; engine mints grant. A scope absent
        # from the grant (simulate: gateway check by hand) must deny —
        # covered by engine wiring; here verify the scopes set itself
        store, engine, *_ = _mk(tmp_path, FakePort())
        executor = engine._registry.dispatch(ExecutionStrategy.FOUNDATION_AGENT)
        scopes = executor.required_scopes(_task(tmp_path))
        assert ("exec", "workspace") in scopes
        assert ("invoke", "capability") in scopes
        assert ("read", "*") in scopes


class TestModelGovernance:
    """M-EA3: the executor mints the run's LLM virtual key before every
    turn and hands it to the port; when a broker is wired the broker
    owns spend accounting (no double ledger entry from the turn-level
    token counter)."""

    def _broker(self, store):
        from decimal import Decimal

        from ewcp.runtime.model_broker import ModelBroker

        class _Client:
            def __init__(self):
                self.calls = []

            def complete(self, model, messages, **kwargs):
                self.calls.append(kwargs)
                return {"text": "ok", "usage": {"total_tokens": 1}}

        client = _Client()
        return ModelBroker(
            client=client,
            price_per_mtok_usd=Decimal("0.4"),
            cap_usd=Decimal("1"),
            max_output_tokens=16,
            store=store,
        ), client

    def test_virtual_key_minted_and_passed_to_turn(self, tmp_path):
        port = FakePort()
        store = SqliteStore(tmp_path / "s.db")
        broker, _ = self._broker(store)
        store, engine, ws_base, _ = _mk(
            tmp_path, port, store=store, broker=broker
        )
        run = engine.run(_task(tmp_path), ExecutionStrategy.FOUNDATION_AGENT)
        key = port.calls[0]["virtual_key"]
        assert isinstance(key, str) and key
        # the run's key is stable across turns / resumes
        c = store.load_contract(run.workrun_id)
        store.save_contract(
            AcceptanceContract(
                workrun_id=c.workrun_id,
                version=c.version,
                criteria=c.criteria,
                proposed_by=c.proposed_by,
                approved_by="hd-1",
                contract_hash=c.contract_hash,
            )
        )
        engine.resume(run, ExecutionStrategy.FOUNDATION_AGENT)
        assert port.calls[1]["virtual_key"] == key

    def test_no_broker_passes_none(self, tmp_path):
        port = FakePort()
        store, engine, *_ = _mk(tmp_path, port)
        engine.run(_task(tmp_path), ExecutionStrategy.FOUNDATION_AGENT)
        assert port.calls[0]["virtual_key"] is None

    def test_broker_wired_skips_turn_level_spend(self, tmp_path):
        """With a broker, ledger entries are keyed + priced by the
        gateway path only — a port that never calls it records nothing
        (and a real port's calls land once, under the virtual key)."""
        port = FakePort()
        store = SqliteStore(tmp_path / "s.db")
        broker, _ = self._broker(store)
        store, engine, *_ = _mk(tmp_path, port, store=store, broker=broker)
        run = engine.run(_task(tmp_path), ExecutionStrategy.FOUNDATION_AGENT)
        assert store.load_ledger(run.workrun_id) == []


class TestResume:
    def test_state_roundtrip_between_attempts(self, tmp_path):
        def write_state(ws: Path):
            (ws / "workspace" / "ewcp").mkdir(parents=True, exist_ok=True)
            (ws / "workspace" / "ewcp" / "state.json").write_text(
                json.dumps(
                    {
                        "goal": {"statement": "do it"},
                        "plan": [{"step": "s1", "status": "doing"}],
                    }
                )
            )

        port = FakePort(script=[write_state, _propose])
        store, engine, ws_base, _ = _mk(tmp_path, port)
        run = engine.run(_task(tmp_path), ExecutionStrategy.FOUNDATION_AGENT)
        # attempt 1 checkpoints BEFORE the turn — no state.json yet, so
        # the checkpoint is a no-op; attempt 2 snapshots the written state
        ws_dir = ws_base / "users" / "ewcp-demo" / "threads" / f"ewcp-{run.workrun_id}" / "user-data"
        assert not (ws_dir / "workspace" / "ewcp" / "checkpoints" / "1.json").exists()
        c = store.load_contract(run.workrun_id)
        store.save_contract(
            AcceptanceContract(
                workrun_id=c.workrun_id,
                version=c.version,
                criteria=c.criteria,
                proposed_by=c.proposed_by,
                approved_by="hd-1",
                contract_hash=c.contract_hash,
            )
        )
        run = engine.resume(run, ExecutionStrategy.FOUNDATION_AGENT)
        cp = ws_dir / "workspace" / "ewcp" / "checkpoints" / "2.json"
        assert cp.exists()
        assert json.loads(cp.read_text())["goal"]["statement"] == "do it"
