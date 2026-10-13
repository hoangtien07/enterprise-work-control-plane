"""Governed invoke_capability — M-EA2 (spec 005 D11 un-deferred).

An `invoke_capability` envelope spawns a governed sub-run IN-PROCESS
through the same path POST /tasks takes: TaskRequest GOVERNED_OUTCOME →
WorkRunEngine → pack pipeline → ask-back decisions — never over HTTP.

Idempotency: key = sha256(parent_workrun_id, capability, attempt_seq,
canonical payload); a retry with the same key must not fork a duplicate
sub-run. Kernel-side dedup (records in task.context["general"]
["invocations"], keyed by sha256(capability + canonical payload)) makes
a re-invoke of the same payload return the existing run — that is what
lets a later turn *poll* a pending sub-run without forking work.

Trust rule (DoD): a pack seal never promotes a parent artifact — the
parent contract self-verifies staged bytes via its own criteria and
`pack_checks_pass` only measures the sub-run's sealed end-state in the
store. Invoke without the (invoke, capability) grant scope denies
fail-closed.
"""

from __future__ import annotations

import hashlib
import io
import json
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import pytest

from ewcp.foundation.executor import FoundationAgentExecutor, GENERAL_SCOPES
from ewcp.foundation.invoke import CapabilityInvoker, invoke_idem_key
from ewcp.foundation.port import FoundationConfig, TurnResult
from ewcp.kernel.contract import AcceptanceContract
from ewcp.kernel.errors import KernelError
from ewcp.kernel.evidence import CheckResult, StateCheck
from ewcp.kernel.gateway import CapabilityGateway
from ewcp.kernel.models import (
    DecisionOption,
    Deliverable,
    HumanDecision,
    TaskMode,
    TaskRequest,
    TaskStatus,
    WorkRun,
)
from ewcp.kernel.outcome import (
    CheckContext,
    ContextField,
    InputReq,
    OutcomeRegistry,
    OutcomeSpec,
)
from ewcp.kernel.persistence import SqliteStore
from ewcp.kernel.run import WorkRunEngine
from ewcp.kernel.strategy import ExecutionStrategy, ExecutorRegistry
from ewcp.runtime.deterministic import DeterministicExecutor


# -- mini governed pack (test-local) ------------------------------------------


def _res(p: Path) -> str:
    return p.as_posix().lstrip("/")


@dataclass
class _MiniStep:
    name: str
    fn: Callable[[], None]
    requires: tuple[str, str] | None = None
    deliverables: tuple[Deliverable, ...] = ()

    def run(self, task: TaskRequest) -> None:
        self.fn()


class _MiniPipeline:
    """Deterministic toy pack: count files under input/docs/ + extras/,
    write mini_result.json — a `bad-` doc name opens an ask-back."""

    def __init__(self, docs_dir, extras_dir, out_parent, run_id=None,
                 min_docs=1):
        self.docs_dir = Path(docs_dir)
        self.extras_dir = Path(extras_dir)
        self.out_dir = Path(out_parent) / (run_id or "mini")
        self.min_docs = min_docs
        self.docs: list[str] = []
        self.extras: list[str] = []
        self.ingest_errors: list[str] = []
        self.skipped: list[str] = []
        self.result: dict | None = None
        self.deliverables: tuple[Deliverable, ...] = ()

    def ingest_docs(self):
        self.docs = (
            sorted(p.name for p in self.docs_dir.iterdir() if p.is_file())
            if self.docs_dir.is_dir()
            else []
        )

    def ingest_extras(self):
        self.extras = (
            sorted(p.name for p in self.extras_dir.iterdir() if p.is_file())
            if self.extras_dir.is_dir()
            else []
        )

    def ingest(self):
        self.ingest_docs()
        self.ingest_extras()

    def canonicals(self):
        return {"docs": self.docs, "extras": self.extras}

    def analyze(self):
        self.result = {
            "doc_count": len(self.docs),
            "extra_count": len(self.extras),
            "min_docs": self.min_docs,
            "bad_docs": [d for d in self.docs if "bad-" in d],
        }

    def export(self):
        assert self.result is not None
        self.out_dir.mkdir(parents=True, exist_ok=True)
        p = self.out_dir / "mini_result.json"
        p.write_text(json.dumps(self.result))
        self.deliverables = (
            Deliverable(
                "mini-json",
                hashlib.sha256(p.read_bytes()).hexdigest(),
                "mini_result",
                str(p),
            ),
        )

    def steps(self):
        export_step = _MiniStep(
            "export", self.export, requires=("write", _res(self.out_dir))
        )
        base_export = self.export

        def run_and_declare():
            base_export()
            export_step.deliverables = self.deliverables

        export_step.fn = run_and_declare
        return [
            _MiniStep(
                "ingest-docs",
                self.ingest_docs,
                requires=("read", _res(self.docs_dir)),
            ),
            _MiniStep(
                "ingest-extras",
                self.ingest_extras,
                requires=("read", _res(self.extras_dir)),
            ),
            _MiniStep("analyze", self.analyze),
            export_step,
        ]


def _mini_factory(task, run_input: Path, out_parent: Path, run_id=None):
    return _MiniPipeline(
        run_input / "docs",
        run_input / "extras",
        out_parent,
        run_id=run_id,
        min_docs=int(task.context.get("min_docs") or 1),
    )


def _mini_ask_back(run, pipeline):
    bad = (pipeline.result or {}).get("bad_docs") or []
    if not bad:
        return []
    return [
        HumanDecision(
            workrun_id=run.workrun_id,
            prompt=f"{len(bad)} file 'bad-' — xử lý thế nào?",
            options=(
                DecisionOption("keep", "giữ nguyên"),
                DecisionOption(
                    "fix_rerun",
                    "sửa rồi chạy lại",
                    action="await_input",
                    follow_up_prompt="Upload zip docs đã sửa",
                ),
            ),
            kind="option_choice",
        )
    ]


def _mini_build_checks(canonicals, result, deliverables, ctx):
    res = result or {}
    ok = res.get("doc_count", 0) >= res.get("min_docs", 1)
    return [
        StateCheck(
            name="mini_count",
            result=CheckResult.PASS if ok else CheckResult.FAIL,
            detail=json.dumps(res),
            validator_ref="mini:v1",
        )
    ]


MINI_SPEC = OutcomeSpec(
    outcome_type="mini_check",
    required_checks=("mini_count",),
    description="Pack mini kiểm tra docs (invoke test)",
    requires_inputs=(
        InputReq("docs_zip", ".zip", "Zip chứa docs"),
        InputReq(
            "extras",
            ".txt",
            "File bổ sung (nhiều, tuỳ chọn)",
            required=False,
            multiple=True,
        ),
    ),
    context_schema=(
        ContextField("batch_no", "str", required=True, label_vn="Số batch"),
        ContextField("min_docs", "int", default=1),
    ),
    intent_template="Kiểm tra docs batch {batch_no}",
    pipeline_factory=_mini_factory,
    ask_back=_mini_ask_back,
    build_checks=_mini_build_checks,
    summarize=lambda p: {"n_docs": len(p.docs)},
    result_basename="mini_result.json",
)


def _zip_bytes(*names: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for n in names:
            z.writestr(n, f"content of {n}")
    return buf.getvalue()


# -- harness -------------------------------------------------------------------


class FakePort:
    def __init__(self, script=None):
        self.calls: list[dict] = []
        self.script = list(script or [])

    def turn(self, *, thread_id, user_id, message, workspace, model, timeout_s, virtual_key=None):
        self.calls.append({"workspace": Path(workspace), "message": message, "virtual_key": virtual_key})
        i = len(self.calls) - 1
        if i < len(self.script) and self.script[i] is not None:
            self.script[i](Path(workspace))
        return TurnResult(
            final_text="ok", usage={"input_tokens": 10, "output_tokens": 5}
        )

    def upload_files(self, *, thread_id, user_id, files):
        pass

    def abort(self, *, thread_id):
        pass


def _outbox(ws: Path, name: str, etype: str, payload: dict):
    p = ws / "workspace" / "ewcp" / "outbox" / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(
        json.dumps({"id": name[:-5], "type": etype, "payload": payload})
    )


def _propose(ws: Path, criteria=None):
    _outbox(
        ws,
        "001-propose_contract.json",
        "propose_contract",
        {
            "criteria": criteria
            or [
                {
                    "id": "c1",
                    "kind": "file_exists",
                    "params": {"path": "out.txt"},
                },
                {"id": "c2", "kind": "human_approval", "params": {}},
            ]
        },
    )


def _invoke(ws: Path, payload, name="002-invoke_capability.json"):
    _outbox(ws, name, "invoke_capability", payload)


def _declare_done(ws: Path, deliverables=None):
    _outbox(
        ws,
        "009-declare_done.json",
        "declare_done",
        {
            "deliverables": deliverables
            or [{"path": "out.txt", "kind": "report"}]
        },
    )


class _Harness:
    """Executor + engine + a governed sub-run dispatch that mirrors the
    app's _invoke_run_governed (pipeline → engine → decisions) minus the
    HTTP layer."""

    def __init__(self, tmp_path, port, cfg=None, dispatch=None,
                 executor_cls=FoundationAgentExecutor):
        self.store = SqliteStore(tmp_path / "s.db")
        self.work_dir = tmp_path / "work"
        self.work_dir.mkdir()
        self.ws_base = tmp_path / "wsbase"
        self.outcomes = OutcomeRegistry()
        self.outcomes.register(MINI_SPEC)

        def _run_governed(task: TaskRequest, workrun_id: str) -> WorkRun:
            spec = self.outcomes.get(task.outcome_type)
            pipeline = spec.pipeline_factory(
                task,
                self.work_dir / task.task_id / "input",
                self.work_dir / task.task_id / "out",
            )
            executor = DeterministicExecutor(
                steps=pipeline.steps(), gateway=CapabilityGateway()
            )
            reg = ExecutorRegistry()
            reg.register(ExecutionStrategy.DETERMINISTIC, executor)
            eng = WorkRunEngine(reg, outcomes=self.outcomes, store=self.store)
            run = eng.run(
                task, ExecutionStrategy.DETERMINISTIC, workrun_id=workrun_id
            )
            if spec.ask_back is not None:
                for d in spec.ask_back(run, pipeline) or []:
                    self.store.save_decision(d)
            return run

        self._default_dispatch = _run_governed
        self.invoker = CapabilityInvoker(
            store=self.store,
            outcomes=self.outcomes,
            work_dir=self.work_dir,
            run_governed=dispatch or _run_governed,
        )
        executor = executor_cls(
            port=port,
            cfg=cfg or FoundationConfig(),
            store=self.store,
            gateway=CapabilityGateway(),
            workspace_base=self.ws_base,
            input_root=self.work_dir,
            invoker=self.invoker,
        )
        registry = ExecutorRegistry()
        registry.register(ExecutionStrategy.FOUNDATION_AGENT, executor)
        self.engine = WorkRunEngine(registry, store=self.store)

    def task(self, **kw):
        return TaskRequest(
            intent="tổng hợp bán hàng",
            mode=TaskMode.GOVERNED_OUTCOME,
            outcome_type="general",
            tenant_id="demo",
            context=kw.get("context") or {},
        )

    def ws(self, run) -> Path:
        return (
            self.ws_base
            / "users"
            / "ewcp-demo"
            / "threads"
            / f"ewcp-{run.workrun_id}"
            / "user-data"
        )

    def inbox(self, run, env_id="002-invoke_capability") -> dict:
        p = (
            self.ws(run)
            / "workspace"
            / "ewcp"
            / "inbox"
            / f"{env_id}.json"
        )
        assert p.exists(), f"missing inbox {p} — {list((p.parent).glob('*'))}"
        return json.loads(p.read_text())

    def sub_runs(self) -> list[WorkRun]:
        """Every persisted run that is NOT a general run."""
        return [
            store_run
            for store_run in self.store.list_runs("demo")
            if store_run.task.outcome_type != "general"
        ]

    def invocations(self, run) -> dict:
        return (
            (run.task.context.get("general") or {}).get("invocations")
            or {}
        )


def _approve_general(store, run):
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


def _write_zip_to_uploads(ws: Path, *names: str):
    up = ws / "uploads"
    up.mkdir(parents=True, exist_ok=True)
    (up / "docs.zip").write_bytes(_zip_bytes(*names))


def _invoke_payload(**over):
    p = {
        "capability": "pack:mini_check",
        "inputs": {"docs_zip": "uploads/docs.zip"},
        "context": {"batch_no": "B1"},
    }
    p.update(over)
    return p


def _seal_sub(h: _Harness, sub: WorkRun):
    """The approval path on a sub-run: spec checks + approve → close."""
    spec = h.outcomes.get(sub.task.outcome_type)
    pipeline = spec.pipeline_factory(
        sub.task,
        h.work_dir / sub.task.task_id / "input",
        h.work_dir / sub.task.task_id / "out",
        run_id=sub.current_attempt.deliverables[0].uri.split("/")[-2]
        if sub.current_attempt and sub.current_attempt.deliverables
        else None,
    )
    pipeline.ingest()
    pipeline.analyze()
    checks = spec.build_checks(
        pipeline.canonicals(), pipeline.result, (), CheckContext()
    )
    eng = WorkRunEngine(
        ExecutorRegistry(), outcomes=h.outcomes, store=h.store
    )
    return eng.close(sub, checks)


# -- tests ----------------------------------------------------------------------


class TestInvokeDispatch:
    def test_invoke_spawns_governed_subrun(self, tmp_path):
        def turn(ws: Path):
            _write_zip_to_uploads(ws, "a.txt", "b.txt")
            _propose(ws)
            _invoke(ws, _invoke_payload())

        port = FakePort(script=[turn])
        h = _Harness(tmp_path, port)
        run = h.engine.run(h.task(), ExecutionStrategy.FOUNDATION_AGENT)

        subs = h.sub_runs()
        assert len(subs) == 1
        sub = subs[0]
        assert sub.task.outcome_type == "mini_check"
        assert sub.task.mode is TaskMode.GOVERNED_OUTCOME
        assert sub.task.context["parent_workrun_id"] == run.workrun_id
        assert sub.task.context["batch_no"] == "B1"
        # staged inputs landed under the pack's slot layout
        slot = h.work_dir / sub.task.task_id / "input" / "docs"
        assert sorted(p.name for p in slot.iterdir()) == [
            "0000-a.txt",
            "0001-b.txt",
        ]
        # deterministic pipeline ran to candidate with deliverables
        assert sub.status is TaskStatus.CANDIDATE_COMPLETE
        assert sub.current_attempt.deliverables

        box = h.inbox(run)
        assert box["capability"] == "pack:mini_check"
        assert box["status"] == "pending"  # candidate awaits approval
        assert box["run_view"]["workrun_id"] == sub.workrun_id
        assert box["run_view"]["outcome_type"] == "mini_check"
        assert box["run_view"]["status"] == "candidate_complete"
        # deliverable bytes staged under the agent-visible workspace
        refs = box["deliverable_refs"]
        assert len(refs) == 1 and refs[0]["kind"] == "mini_result"
        staged = h.ws(run) / "workspace" / refs[0]["path"]
        assert staged.is_file()
        assert (
            hashlib.sha256(staged.read_bytes()).hexdigest()
            == refs[0]["sha256"]
        )
        # kernel-side record for pack_checks_pass
        inv = h.invocations(run)
        assert len(inv) == 1
        rec = next(iter(inv.values()))
        assert rec["outcome_type"] == "mini_check"
        assert rec["workrun_id"] == sub.workrun_id
        assert rec["status"] == "candidate_complete"

    def test_invoke_inbox_payload_sealed(self, tmp_path):
        """Sealed sub-run → inbox carries manifest_hash + sealed status."""

        def turn(ws: Path):
            _write_zip_to_uploads(ws, "a.txt")
            _propose(ws)
            _invoke(ws, _invoke_payload())

        port = FakePort(script=[turn])
        h = _Harness(tmp_path, port)
        run = h.engine.run(h.task(), ExecutionStrategy.FOUNDATION_AGENT)
        sub = h.sub_runs()[0]
        manifest = _seal_sub(h, sub)

        # a later poll (same payload, new attempt) returns the seal
        def poll(ws: Path):
            _invoke(ws, _invoke_payload(), name="003-invoke_capability.json")

        port.script.append(poll)
        _approve_general(h.store, run)
        run = h.engine.resume(run, ExecutionStrategy.FOUNDATION_AGENT)
        box = h.inbox(run, "003-invoke_capability")
        assert box["status"] == "sealed"
        assert box["manifest_hash"] == manifest.manifest_hash
        assert box["run_view"]["status"] == "verified"
        assert len(h.sub_runs()) == 1  # dedup — no second sub-run

    def test_invoke_pending_missing_input(self, tmp_path):
        """No inputs supplied → sub-run pauses AWAITING_INPUT with a
        missing_input decision; the inbox carries the pending state."""

        def turn(ws: Path):
            _propose(ws)
            _invoke(ws, _invoke_payload(inputs={}, context={"batch_no": "B1"}))

        port = FakePort(script=[turn])
        h = _Harness(tmp_path, port)
        run = h.engine.run(h.task(), ExecutionStrategy.FOUNDATION_AGENT)

        subs = h.sub_runs()
        assert len(subs) == 1
        assert subs[0].status is TaskStatus.AWAITING_INPUT
        box = h.inbox(run)
        assert box["status"] == "pending"
        assert box["run_view"]["status"] == "awaiting_input"
        pend = box["run_view"]["pending_questions"]
        assert pend and pend[0]["kind"] == "missing_input"
        assert "docs" in pend[0]["prompt"] or "Zip" in pend[0]["prompt"]

    def test_invoke_pending_askback(self, tmp_path):
        """Sub-run ask-back (bad- doc) surfaces as pending questions on
        the inbox payload — the agent escalates via ask_human."""

        def turn(ws: Path):
            _write_zip_to_uploads(ws, "a.txt", "bad-x.txt")
            _propose(ws)
            _invoke(ws, _invoke_payload())

        port = FakePort(script=[turn])
        h = _Harness(tmp_path, port)
        run = h.engine.run(h.task(), ExecutionStrategy.FOUNDATION_AGENT)
        box = h.inbox(run)
        assert box["status"] == "pending"
        pend = box["run_view"]["pending_questions"]
        assert pend and pend[0]["kind"] == "option_choice"
        assert {o["id"] for o in pend[0]["options_v2"]} == {
            "keep",
            "fix_rerun",
        }

    def test_invoke_same_payload_two_envelopes_one_subrun(self, tmp_path):
        def turn(ws: Path):
            _write_zip_to_uploads(ws, "a.txt")
            _propose(ws)
            _invoke(ws, _invoke_payload(), name="002-invoke_capability.json")
            _invoke(ws, _invoke_payload(), name="003-invoke_capability.json")

        port = FakePort(script=[turn])
        h = _Harness(tmp_path, port)
        run = h.engine.run(h.task(), ExecutionStrategy.FOUNDATION_AGENT)
        subs = h.sub_runs()
        assert len(subs) == 1
        a = h.inbox(run, "002-invoke_capability")
        b = h.inbox(run, "003-invoke_capability")
        assert a["run_view"]["workrun_id"] == b["run_view"]["workrun_id"]

    def test_invoke_retry_new_attempt_no_dup(self, tmp_path):
        """Re-invoke in a later attempt with an identical payload returns
        the SAME sub-run — polling, not forking."""

        def t1(ws: Path):
            _write_zip_to_uploads(ws, "a.txt")
            _propose(ws)
            _invoke(ws, _invoke_payload())

        def t2(ws: Path):
            _invoke(ws, _invoke_payload(), name="002-invoke_capability.json")

        port = FakePort(script=[t1, t2])
        h = _Harness(tmp_path, port)
        run = h.engine.run(h.task(), ExecutionStrategy.FOUNDATION_AGENT)
        assert len(h.sub_runs()) == 1
        _approve_general(h.store, run)
        run = h.engine.resume(run, ExecutionStrategy.FOUNDATION_AGENT)
        assert len(h.sub_runs()) == 1
        box = h.inbox(run)
        assert box["run_view"]["workrun_id"] == h.sub_runs()[0].workrun_id

    def test_invoke_different_payload_new_subrun(self, tmp_path):
        def t1(ws: Path):
            _write_zip_to_uploads(ws, "a.txt")
            _propose(ws)
            _invoke(ws, _invoke_payload())

        def t2(ws: Path):
            _invoke(
                ws,
                _invoke_payload(context={"batch_no": "B2"}),
                name="002-invoke_capability.json",
            )

        port = FakePort(script=[t1, t2])
        h = _Harness(tmp_path, port)
        run = h.engine.run(h.task(), ExecutionStrategy.FOUNDATION_AGENT)
        _approve_general(h.store, run)
        run = h.engine.resume(run, ExecutionStrategy.FOUNDATION_AGENT)
        subs = h.sub_runs()
        assert len(subs) == 2
        assert {s.task.context["batch_no"] for s in subs} == {"B1", "B2"}
        assert len(h.invocations(run)) == 2

    def test_invoke_failed_subrun_respawns(self, tmp_path):
        """A FAILED sub-run frees its dedup slot — retrying the same
        payload spawns a fresh run (the dead one stays on the audit
        record under `superseded`)."""
        calls = {"n": 0}

        def flaky_dispatch(task, workrun_id):
            calls["n"] += 1
            if calls["n"] == 1:
                raise RuntimeError("pipeline boom")
            return h._default_dispatch(task, workrun_id)

        def turn1(ws: Path):
            _write_zip_to_uploads(ws, "a.txt")
            _propose(ws)
            _invoke(ws, _invoke_payload())

        def turn2(ws: Path):
            _invoke(ws, _invoke_payload(), name="002-invoke_capability.json")

        port = FakePort(script=[turn1, turn2])
        h = _Harness(tmp_path, port, dispatch=flaky_dispatch)
        run = h.engine.run(h.task(), ExecutionStrategy.FOUNDATION_AGENT)
        box = h.inbox(run)
        assert box["status"] == "failed"
        _approve_general(h.store, run)
        run = h.engine.resume(run, ExecutionStrategy.FOUNDATION_AGENT)
        box = h.inbox(run)
        subs = h.sub_runs()
        assert len(subs) == 2
        rec = next(iter(h.invocations(run).values()))
        assert rec["superseded"] == [subs[0].workrun_id]
        assert box["status"] == "pending"

    def test_invoke_error_paths_fail_closed(self, tmp_path):
        """Unknown capability / bad input names / escapes — inbox error,
        and NO sub-run row is ever persisted."""
        cases = [
            ({"capability": "pack:nope"}, "không có trong catalog"),
            ({"capability": "general"}, "không có trong catalog"),
            ({}, "payload.capability"),
            (
                _invoke_payload(inputs={"bogus": "uploads/docs.zip"}),
                "inputs",
            ),
            (
                _invoke_payload(inputs={"docs_zip": "../escape.zip"}),
                "escapes",
            ),
            (
                _invoke_payload(inputs={"docs_zip": "uploads/ghost.zip"}),
                "không tồn tại",
            ),
            (
                _invoke_payload(context={}),  # batch_no required
                "batch_no",
            ),
        ]
        for i, (payload, needle) in enumerate(cases):
            def turn(ws: Path, payload=payload, i=i):
                if "docs_zip" in (payload.get("inputs") or {}):
                    _write_zip_to_uploads(ws, "a.txt")
                _propose(ws)
                _invoke(
                    ws, payload, name=f"{i:03d}-invoke_capability.json"
                )

            port = FakePort(script=[turn])
            case_dir = tmp_path / f"case{i}"
            case_dir.mkdir()
            h = _Harness(case_dir, port)
            run = h.engine.run(h.task(), ExecutionStrategy.FOUNDATION_AGENT)
            box = h.inbox(run, f"{i:03d}-invoke_capability")
            assert "error" in box, box
            assert needle.lower() in json.dumps(
                box, ensure_ascii=False
            ).lower(), (needle, box)
            assert h.sub_runs() == []

    def test_invoke_denied_without_grant(self, tmp_path):
        """No (invoke, capability) scope on the minted grant → deny
        fail-closed; no sub-run, no input staging."""

        class NoInvoke(FoundationAgentExecutor):
            def required_scopes(self, task):
                return set(GENERAL_SCOPES) - {("invoke", "capability")}

        def turn(ws: Path):
            _write_zip_to_uploads(ws, "a.txt")
            _propose(ws)
            _invoke(ws, _invoke_payload())

        port = FakePort(script=[turn])
        h = _Harness(tmp_path, port, executor_cls=NoInvoke)
        run = h.engine.run(h.task(), ExecutionStrategy.FOUNDATION_AGENT)
        box = h.inbox(run)
        assert "invoke denied" in box["error"]
        assert h.sub_runs() == []
        assert h.invocations(run) == {}

    def test_invoke_unavailable_without_dispatch(self, tmp_path):
        def turn(ws: Path):
            _write_zip_to_uploads(ws, "a.txt")
            _propose(ws)
            _invoke(ws, _invoke_payload())

        port = FakePort(script=[turn])
        h = _Harness(tmp_path, port, dispatch=None)
        h.invoker.run_governed = None  # kernel wired without a dispatcher
        run = h.engine.run(h.task(), ExecutionStrategy.FOUNDATION_AGENT)
        box = h.inbox(run)
        assert box["error"] == "invoke_unavailable"

    def test_invoke_multi_slot_staging(self, tmp_path):
        def turn(ws: Path):
            _write_zip_to_uploads(ws, "a.txt")
            ex = ws / "outputs"
            ex.mkdir(parents=True, exist_ok=True)
            (ex / "x.txt").write_text("x")
            (ex / "y.txt").write_text("y")
            _propose(ws)
            _invoke(
                ws,
                _invoke_payload(
                    inputs={
                        "docs_zip": "uploads/docs.zip",
                        "extras": ["outputs/x.txt", "outputs/y.txt"],
                    }
                ),
            )

        port = FakePort(script=[turn])
        h = _Harness(tmp_path, port)
        run = h.engine.run(h.task(), ExecutionStrategy.FOUNDATION_AGENT)
        sub = h.sub_runs()[0]
        extras = h.work_dir / sub.task.task_id / "input" / "extras"
        assert sorted(p.name for p in extras.iterdir()) == [
            "0000-x.txt",
            "0001-y.txt",
        ]
        box = h.inbox(run)
        assert box["status"] == "pending"

    def test_invoke_stale_claim_respawns_same_attempt(self, tmp_path):
        """Crash window: an idem-key claim row exists for a dead
        RECEIVED stub (claim persisted, dispatch never ran). The
        next invoke with the same (parent,seq,payload) must NOT bind
        to the stub — it closes it FAILED and spawns fresh."""
        port = FakePort()
        h = _Harness(tmp_path, port)
        payload = _invoke_payload()
        parent_wid = "parent-wid"
        stale = WorkRun(task=h.task())
        h.store.claim_idempotency_key(
            "demo",
            f"invoke:{invoke_idem_key(parent_wid, 'pack:mini_check', 0, payload)}",
            stale,
            3600,
        )
        from ewcp.workspace.primitive import Workspace

        ws = Workspace.for_run(
            h.ws_base, "demo", parent_wid, "task-1"
        )
        ws.ensure()
        _write_zip_to_uploads(ws.root, "a.txt")
        resp = h.invoker.handle(
            task=h.task(),
            workrun_id=parent_wid,
            attempt_seq=0,
            payload=payload,
            ws=ws,
        )
        assert resp["status"] == "pending"
        subs = h.sub_runs()
        assert len(subs) == 1  # only the fresh pack run — never the stub
        fresh = subs[0]
        assert fresh.workrun_id != stale.workrun_id
        assert h.store.load_run(stale.workrun_id).status is (
            TaskStatus.FAILED
        )
        assert resp["run_view"]["workrun_id"] == fresh.workrun_id

    def test_invoke_protected_context_keys_stripped(self, tmp_path):
        def turn(ws: Path):
            _write_zip_to_uploads(ws, "a.txt")
            _propose(ws)
            _invoke(
                ws,
                _invoke_payload(
                    context={
                        "batch_no": "B1",
                        "thread_id": "spoof",
                        "general": {"invocations": {"x": 1}},
                        "tenant_id": "other-tenant",
                    }
                ),
            )

        port = FakePort(script=[turn])
        h = _Harness(tmp_path, port)
        run = h.engine.run(h.task(), ExecutionStrategy.FOUNDATION_AGENT)
        sub = h.sub_runs()[0]
        # tenant binds the parent, context can never spoof it
        assert sub.task.tenant_id == "demo"
        assert sub.task.context["thread_id"] == sub.task.task_id
        assert "general" not in sub.task.context
        assert sub.task.context["parent_workrun_id"] == run.workrun_id

    def test_invoke_context_coercion(self, tmp_path):
        def turn(ws: Path):
            _write_zip_to_uploads(ws, "a.txt")
            _propose(ws)
            _invoke(
                ws,
                _invoke_payload(context={"batch_no": "B1", "min_docs": "3"}),
            )

        port = FakePort(script=[turn])
        h = _Harness(tmp_path, port)
        run = h.engine.run(h.task(), ExecutionStrategy.FOUNDATION_AGENT)
        sub = h.sub_runs()[0]
        assert sub.task.context["min_docs"] == 3  # int-coerced


class TestPackChecksPass:
    """Criterion un-reserved (M-EA2): the parent contract may require a
    sealed sub-run — measured against the store, never self-report."""

    def _invoked_parent(self, tmp_path, criteria):
        def t1(ws: Path):
            _write_zip_to_uploads(ws, "a.txt")
            _propose(ws, criteria=criteria)
            _invoke(ws, _invoke_payload())

        port = FakePort(script=[t1])
        h = _Harness(tmp_path, port)
        run = h.engine.run(h.task(), ExecutionStrategy.FOUNDATION_AGENT)
        return h, run

    def _eval(self, h: _Harness, run):
        from ewcp.checks.engine import CHECKS_ENGINE, ContractEvalContext
        from ewcp.workspace.primitive import Workspace

        # reload from the store — pack_checks_pass must measure the
        # persisted kernel records, not the in-memory object the agent
        # could have held (and the app's eval ctx always reloads)
        run = h.store.load_run(run.workrun_id)
        contract = h.store.load_approved_contract(run.workrun_id)
        ws = Workspace.for_run(
            h.ws_base, "demo", run.workrun_id, run.task.task_id
        )
        ctx = ContractEvalContext(
            workspace=ws,
            out_dir=h.work_dir / run.task.task_id / "out" / run.workrun_id,
            run=run,
            store=h.store,
        )
        return CHECKS_ENGINE.evaluate(contract, ctx)

    _CRIT = [
        {
            "id": "subseal",
            "kind": "pack_checks_pass",
            "params": {"capability": "mini_check"},
        }
    ]

    def test_passes_when_subrun_sealed(self, tmp_path):
        h, run = self._invoked_parent(tmp_path, self._CRIT)
        sub = h.sub_runs()[0]
        manifest = _seal_sub(h, sub)
        _approve_general(h.store, run)
        checks = self._eval(h, run)
        got = next(c for c in checks if c.name == "subseal")
        assert got.result is CheckResult.PASS, got.detail
        assert got.evidence_hash == manifest.manifest_hash

    def test_fails_when_subrun_not_sealed(self, tmp_path):
        """Mutation: candidate (unsealed) sub-run must FAIL, never pass."""
        h, run = self._invoked_parent(tmp_path, self._CRIT)
        _approve_general(h.store, run)
        checks = self._eval(h, run)
        got = next(c for c in checks if c.name == "subseal")
        assert got.result is CheckResult.FAIL
        assert "candidate_complete" in got.detail

    def test_fails_when_never_invoked(self, tmp_path):
        """Mutation: no invocation record → FAIL (pass-by-absence is a
        forge; the criterion must measure a real spawned run)."""
        def t1(ws: Path):
            _propose(ws, criteria=self._CRIT)

        port = FakePort(script=[t1])
        h = _Harness(tmp_path, port)
        run = h.engine.run(h.task(), ExecutionStrategy.FOUNDATION_AGENT)
        _approve_general(h.store, run)
        checks = self._eval(h, run)
        got = next(c for c in checks if c.name == "subseal")
        assert got.result is CheckResult.FAIL
        assert "chưa invoke" in got.detail or "no sub-run" in got.detail

    def test_fails_on_capability_mismatch(self, tmp_path):
        """Mutation: a sealed run of a DIFFERENT pack does not satisfy
        pack_checks_pass for this capability."""
        h, run = self._invoked_parent(
            tmp_path,
            [
                {
                    "id": "subseal",
                    "kind": "pack_checks_pass",
                    "params": {"capability": "other_pack"},
                }
            ],
        )
        sub = h.sub_runs()[0]
        _seal_sub(h, sub)
        _approve_general(h.store, run)
        checks = self._eval(h, run)
        got = next(c for c in checks if c.name == "subseal")
        assert got.result is CheckResult.FAIL

    def test_fails_when_subrun_failed(self, tmp_path):
        """Mutation: a failed sub-run must FAIL the criterion."""

        def bad_dispatch(task, workrun_id):
            raise RuntimeError("pipeline boom")

        def t1(ws: Path):
            _write_zip_to_uploads(ws, "a.txt")
            _propose(ws, criteria=self._CRIT)
            _invoke(ws, _invoke_payload())

        port = FakePort(script=[t1])
        h = _Harness(tmp_path, port, dispatch=bad_dispatch)
        run = h.engine.run(h.task(), ExecutionStrategy.FOUNDATION_AGENT)
        _approve_general(h.store, run)
        checks = self._eval(h, run)
        got = next(c for c in checks if c.name == "subseal")
        assert got.result is CheckResult.FAIL

    def test_fails_when_no_store_context(self, tmp_path):
        """Validator without run+store in the eval ctx → FAIL closed."""
        from ewcp.checks.engine import CHECKS_ENGINE, ContractEvalContext
        from ewcp.workspace.primitive import Workspace

        h, run = self._invoked_parent(tmp_path, self._CRIT)
        sub = h.sub_runs()[0]
        _seal_sub(h, sub)
        _approve_general(h.store, run)
        contract = h.store.load_approved_contract(run.workrun_id)
        ws = Workspace.for_run(
            h.ws_base, "demo", run.workrun_id, run.task.task_id
        )
        checks = CHECKS_ENGINE.evaluate(
            contract, ContractEvalContext(workspace=ws, out_dir=tmp_path)
        )
        got = next(c for c in checks if c.name == "subseal")
        assert got.result is CheckResult.FAIL

    def test_workrun_pin_param(self, tmp_path):
        """params.workrun_id pins the check to one named sub-run."""
        h, run = self._invoked_parent(
            tmp_path,
            [
                {
                    "id": "subseal",
                    "kind": "pack_checks_pass",
                    "params": {
                        "capability": "mini_check",
                        "workrun_id": "wr-bogus",
                    },
                }
            ],
        )
        sub = h.sub_runs()[0]
        _seal_sub(h, sub)
        _approve_general(h.store, run)
        checks = self._eval(h, run)
        got = next(c for c in checks if c.name == "subseal")
        # pinned to a different run → the real sealed one doesn't count
        assert got.result is CheckResult.FAIL


class TestContractIntake:
    def test_pack_checks_pass_params_validated(self):
        from ewcp.kernel.contract import AcceptanceContract

        ok = AcceptanceContract.from_payload(
            "w",
            {
                "criteria": [
                    {
                        "id": "c1",
                        "kind": "pack_checks_pass",
                        "params": {"capability": "mini_check"},
                    }
                ]
            },
            version=1,
            proposed_by="agent",
        )
        assert ok.criteria[0].params == {"capability": "mini_check"}

        for bad_params in (
            {},  # missing capability
            {"capability": 1},
            {"capability": ""},
        ):
            with pytest.raises(KernelError):
                AcceptanceContract.from_payload(
                    "w",
                    {
                        "criteria": [
                            {
                                "id": "c1",
                                "kind": "pack_checks_pass",
                                "params": bad_params,
                            }
                        ]
                    },
                    version=1,
                    proposed_by="agent",
                )

    def test_pack_checks_pass_extra_params_stripped(self):
        from ewcp.kernel.contract import AcceptanceContract

        c = AcceptanceContract.from_payload(
            "w",
            {
                "criteria": [
                    {
                        "id": "c1",
                        "kind": "pack_checks_pass",
                        "params": {"capability": "x", "junk": True},
                    }
                ]
            },
            version=1,
            proposed_by="agent",
        )
        assert "junk" not in c.criteria[0].params


class TestTrustBoundary:
    """Kill criteria check: a sealed sub-run must never promote the
    parent — the parent's manifest still derives only from its own
    contract checks against the parent's own workspace files."""

    def test_subrun_seal_leaves_parent_unsealed(self, tmp_path):
        def t1(ws: Path):
            _write_zip_to_uploads(ws, "a.txt")
            _propose(ws)
            _invoke(ws, _invoke_payload())

        port = FakePort(script=[t1])
        h = _Harness(tmp_path, port)
        run = h.engine.run(h.task(), ExecutionStrategy.FOUNDATION_AGENT)
        sub = h.sub_runs()[0]
        _seal_sub(h, sub)
        # parent untouched — no manifest, no status change
        assert run.status is TaskStatus.AWAITING_INPUT
        with pytest.raises(KernelError):
            h.store.load_manifest(run.workrun_id)
        # the sub-run's manifest binds ONLY the sub-run's deliverables
        m = h.store.load_manifest(sub.workrun_id)
        assert m.workrun_id == sub.workrun_id

    def test_staged_refs_are_just_bytes(self, tmp_path):
        """A staged sub-run deliverable that the parent declares becomes
        a normal parent deliverable — the manifest binds its sha256, the
        sub-run seal is not consulted for the file itself."""
        from ewcp.kernel.contract import AcceptanceContract as AC

        def t1(ws: Path):
            _write_zip_to_uploads(ws, "a.txt")
            _propose(
                ws,
                criteria=[
                    {
                        "id": "c1",
                        "kind": "file_exists",
                        "params": {"path": "out.txt"},
                    }
                ],
            )
            _invoke(ws, _invoke_payload())

        def t2(ws: Path):
            # parent 'adopts' the staged ref — its own file_exists check
            # measures the real copied bytes, independent of the seal
            box = h.inbox(run)
            ref = box["deliverable_refs"][0]["path"]
            src = ws / "workspace" / ref
            (ws / "outputs").mkdir(parents=True, exist_ok=True)
            (ws / "outputs" / "out.txt").write_bytes(src.read_bytes())
            _declare_done(ws, [{"path": "out.txt", "kind": "report"}])

        port = FakePort(script=[t1, t2])
        h = _Harness(tmp_path, port)
        run = h.engine.run(h.task(), ExecutionStrategy.FOUNDATION_AGENT)
        sub = h.sub_runs()[0]
        _approve_general(h.store, run)
        run = h.engine.resume(run, ExecutionStrategy.FOUNDATION_AGENT)
        assert run.status is TaskStatus.CANDIDATE_COMPLETE
        # parent seal WITHOUT the sub-run being sealed: the contract has
        # no pack_checks_pass — file_exists alone governs
        m = _seal_parent(h, run)
        names = {c.name for c in m.checks}
        assert "acceptance_contract_bound" in names
        # the sub-run remains candidate — parent sealed anyway (honest:
        # its own criteria measured its own files)
        assert h.store.load_run(sub.workrun_id).status is (
            TaskStatus.CANDIDATE_COMPLETE
        )


def _seal_parent(h: _Harness, run):
    """Close a general run like decide()→approve does: contract eval +
    approval check."""
    from ewcp.checks.engine import CHECKS_ENGINE, ContractEvalContext
    from ewcp.kernel.evidence import StateCheck
    from ewcp.kernel.models import DecisionStatus
    from ewcp.workspace.primitive import Workspace

    contract = h.store.load_approved_contract(run.workrun_id)
    ws = Workspace.for_run(
        h.ws_base, "demo", run.workrun_id, run.task.task_id
    )
    ws.ensure()
    checks = CHECKS_ENGINE.evaluate(
        contract,
        ContractEvalContext(
            workspace=ws,
            out_dir=h.work_dir / run.task.task_id / "out" / run.workrun_id,
            run=run,
            store=h.store,
        ),
    )
    checks.append(
        StateCheck(
            name="human_approval",
            result=CheckResult.PASS,
            detail="approved",
            validator_ref="decision:v1",
        )
    )
    eng = WorkRunEngine(ExecutorRegistry(), outcomes=h.outcomes, store=h.store)
    return eng.close(run, checks)
