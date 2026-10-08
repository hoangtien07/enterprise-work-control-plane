"""FoundationAgentExecutor — the general lane's attempt orchestration
(spec 005 §2.5).

One attempt = one `port.turn()` over a thread-scoped workspace:

  plan phase   — the agent must propose an acceptance contract; the
                 kernel auto-drafts a kernel-fallback contract when the
                 turn produces none (fail-closed: no execution without
                 an approved contract).
  execute phase — the agent works to the approved contract; it signals
                 through ewcp/outbox envelopes only.

Statuses the executor returns: RUNNING (turn ended, more work expected
— the caller's driver loop resumes), AWAITING_INPUT (a contract or a
human question is pending), CANDIDATE_COMPLETE (declare_done harvested).
Raising KernelError maps to run FAILED via the engine.

The engine mints this attempt's grant from `required_scopes` (the fixed
§10.4 set, bound to workrun/attempt/tenant) — the executor checks
exec-on-workspace before the turn and never holds its own authority.
"""

from __future__ import annotations

import time
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from typing import Callable

from ewcp.kernel.contract import (
    AcceptanceContract,
    AcceptanceCriterion,
    render_criteria_vn,
)
from ewcp.kernel.errors import KernelError
from ewcp.kernel.gateway import CapabilityGateway
from ewcp.kernel.models import (
    DecisionOption,
    DecisionStatus,
    HumanDecision,
    SpendEntry,
    TaskRequest,
    TaskStatus,
)
from ewcp.kernel.strategy import ExecutionContext

from ewcp.sandbox.jail import probe_jail
from ewcp.sandbox.netns import probe_unshare_netns

from .port import FoundationConfig, FoundationPort
from .prompts import (
    execute_prompt,
    plan_prompt,
    resume_block,
    state_projection,
)

if False:  # pragma: no cover — typing only
    from ewcp.capability.registry import CapabilityRegistry
    from ewcp.kernel.persistence import SqliteStore


# §10.4 — the fixed scope set the kernel mints per attempt.
GENERAL_SCOPES = frozenset(
    {
        ("exec", "workspace"),
        ("write", "workspace"),
        ("read", "*"),
        ("invoke", "capability"),
    }
)

_CONTRACT_APPROVAL_OPTIONS = (
    DecisionOption(
        id="approve_contract",
        label="Duyệt tiêu chí & chạy tiếp",
        action="approve_contract",
    ),
    DecisionOption(
        id="revise_contract",
        label="Yêu cầu sửa tiêu chí",
        action="await_input",
        follow_up_prompt="Mô tả tiêu chí muốn sửa/thêm/bớt:",
    ),
)


def _latest_checkpoint(ws) -> "str | None":
    """Workspace-relative path of the newest attempt checkpoint — the
    snapshot a re-driven attempt re-reads. None when none exists."""
    best: "tuple[int, str] | None" = None
    for p in ws.checkpoints_dir.glob("*.json"):
        try:
            seq = int(p.stem)
        except ValueError:
            continue
        if best is None or seq > best[0]:
            best = (seq, p.name)
    return f"ewcp/checkpoints/{best[1]}" if best else None


def _sandbox_flags(cfg: FoundationConfig) -> dict:
    """Run-view honesty flags (spec §4): which containment actually
    engaged — the probes are process-cached, so this matches what the
    provider decided at sandbox creation. deny_all keeps the v1 flag
    values (``netns``/``soft``); allowlist and the fs jail report their
    own states."""
    hard = probe_unshare_netns()
    net = "netns" if hard else "soft"
    if cfg.net_mode != "deny_all":
        net = f"{cfg.net_mode}-{net}"
    fs = (
        "jail"
        if hard and cfg.fs_jail and probe_jail()
        else "none"
    )
    return {"sandbox_net": net, "sandbox_fs": fs}


class FoundationAgentExecutor:
    def __init__(
        self,
        *,
        port: FoundationPort,
        cfg: FoundationConfig,
        store: "SqliteStore | None" = None,
        gateway: CapabilityGateway | None = None,
        workspace_base: Path,
        input_root: Path,
        capabilities: "CapabilityRegistry | None" = None,
        invoker=None,  # CapabilityInvoker — None = invoke unavailable
        model_broker=None,  # ModelBroker — None = ungoverned (dev only)
    ) -> None:
        self._port = port
        self._cfg = cfg
        self._store = store
        self._gateway = gateway or CapabilityGateway()
        self._ws_base = Path(workspace_base)
        self._input_root = Path(input_root)
        self._caps = capabilities
        self._invoker = invoker
        self._broker = model_broker

    def required_scopes(self, task: TaskRequest) -> set[tuple[str, str]]:
        return set(GENERAL_SCOPES)

    # -- engine entry point -----------------------------------------

    def execute(
        self,
        ctx: ExecutionContext,
        task: TaskRequest,
        complete: Callable[[tuple], None],
    ) -> TaskStatus:
        from ewcp.workspace.primitive import Workspace

        wid = ctx.workrun_id
        gen = task.context.setdefault("general", {})
        if "run_started_at" not in gen:
            # the budget clock anchors at run birth (first persist),
            # not this attempt — a restart must not reset the deadline
            gen["run_started_at"] = self._run_started_at(wid)
        if ctx.seq > self._cfg.max_attempts:
            raise KernelError(
                f"max_attempts {self._cfg.max_attempts} exceeded "
                f"(attempt {ctx.seq})"
            )
        elapsed = time.time() - gen["run_started_at"]
        if elapsed > self._cfg.run_budget_s:
            raise KernelError(
                f"run budget {self._cfg.run_budget_s}s exceeded "
                f"({elapsed:.1f}s elapsed)"
            )

        ws = Workspace.for_run(
            self._ws_base, ctx.tenant_id, wid, task.task_id
        )
        ws.ensure()
        ws.stage_inputs(self._input_root / task.task_id / "input")
        catalog_index = []
        if self._caps is not None:
            from ewcp.capability.materialize import materialize

            catalog_index = materialize(ws, self._caps, wid)
        ws.checkpoint(ctx.seq)
        sandbox_flags = _sandbox_flags(self._cfg)
        gen.setdefault("sandbox_net", sandbox_flags["sandbox_net"])
        gen["sandbox_fs"] = sandbox_flags["sandbox_fs"]
        gen["attempt"] = ctx.seq

        # gate the turn on the kernel-minted grant — fail-closed
        self._gateway.check(
            ctx.grant,
            "exec",
            "workspace",
            workrun_id=wid,
            attempt_id=ctx.attempt_id,
            tenant_id=ctx.tenant_id,
        )

        contract_approved = (
            self._store.load_approved_contract(wid)
            if self._store is not None
            else None
        )
        contract_latest = (
            self._store.load_contract(wid)
            if self._store is not None
            else None
        )
        phase = "plan" if contract_approved is None else "execute"
        gen["phase"] = phase
        state = ws.read_state()
        if state.warnings:
            gen.setdefault("state_warnings", []).extend(state.warnings)
            gen["state_warnings"] = gen["state_warnings"][-10:]

        revision_note = gen.pop("revision_note", None)
        # resume markers are consumed on read — the note/kind a
        # re-drive planted in context belongs to THIS attempt's
        # prompt only, never re-sent on later resumes
        resume_note = gen.pop("resume_note", None)
        resume_kind = gen.pop("resume_kind", None)
        prompt = (
            plan_prompt(
                task,
                catalog_index=catalog_index,
                contract_draft=contract_latest,
                revision_note=revision_note,
            )
            if phase == "plan"
            else execute_prompt(task, state=state, contract=contract_approved)
        )
        if resume_note is not None or resume_kind is not None:
            prompt += "\n\n" + resume_block(
                resume_kind or "continuation",
                note=resume_note,
                checkpoint=_latest_checkpoint(ws),
            )
        (ws.ewcp / "plan_prompt.md").write_text(prompt)

        # invariant 7: the run's LLM virtual key is minted kernel-side
        # and handed to the port — the adapter routes every paid model
        # call under it. No broker wired -> key is None and a governed
        # port denies before touching a provider (fail-closed).
        virtual_key = (
            self._broker.open_session(wid, tenant_id=ctx.tenant_id)
            if self._broker is not None
            else None
        )
        try:
            result = self._port.turn(
                thread_id=f"ewcp-{wid}",
                user_id=f"ewcp-{ctx.tenant_id}",
                message=prompt,
                workspace=ws.root,
                model=self._cfg.model,
                timeout_s=self._cfg.turn_timeout_s,
                virtual_key=virtual_key,
            )
        except Exception as exc:
            raise KernelError(
                f"foundation turn failed: {type(exc).__name__}: {exc}"
            ) from exc
        if result.stop_reason == "timeout":
            # kernel-side cut (spec §4): the adapter ended the turn by
            # timeout — release its thread resources best-effort. A
            # flapping abort must never flip a resumable attempt into
            # FAILED; the attempt still counts toward max_attempts.
            try:
                self._port.abort(thread_id=f"ewcp-{wid}")
            except Exception:
                pass
        if self._broker is None:
            # ungoverned fallback path keeps the old token accounting —
            # when the broker is wired, the gateway already ledgered
            # every call under the virtual key (no double count)
            self._record_spend(wid, result)

        envelopes, rejects = ws.drain_outbox()
        if rejects:
            gen.setdefault("rejections", []).extend(rejects)
            gen["rejections"] = gen["rejections"][-20:]

        asked = False
        declared_paths: list[str] = []
        for env in envelopes:
            if env.type == "propose_contract":
                asked |= self._handle_propose(env, ws, wid, gen)
            elif env.type == "ask_human":
                asked |= self._handle_ask_human(env, ws, wid)
            elif env.type == "invoke_capability":
                # M-EA2: spawn a governed sub-run in-process. Never an
                # `asked` — pending state rides in the inbox payload;
                # the agent escalates via ask_human when it needs the
                # human to act on the sub-run's own decisions.
                self._handle_invoke(env, ws, ctx, task)
            elif env.type == "declare_done":
                declared = env.payload.get("deliverables")
                if not isinstance(declared, list) or not declared:
                    ws.write_inbox(
                        env.id,
                        {
                            "error": "declare_done needs a non-empty "
                            "deliverables list"
                        },
                    )
                    continue
                try:
                    out_dir = (
                        self._input_root / task.task_id / "out" / wid
                    )
                    dels = ws.harvest_outputs(
                        declared, out_dir, seq=ctx.seq
                    )
                except KernelError as exc:
                    ws.write_inbox(
                        env.id, {"error": f"declare_done rejected: {exc}"}
                    )
                    gen.setdefault("rejections", []).append(
                        {"path": env.path.name, "reason": str(exc)}
                    )
                    continue
                complete(deliverables=tuple(dels))
                return TaskStatus.CANDIDATE_COMPLETE
        # a turn may error AFTER the agent wrote actionable envelopes
        # (e.g. a stripped clarification tool raises mid-turn) — a
        # validated ask still wins over the error; only an error with
        # nothing actionable fails.
        if result.stop_reason.startswith("error") and not asked:
            text_reply = (result.final_text or "").strip()
            if phase == "execute" and text_reply:
                # W1 §3.1: the agent ended its turn in prose instead of
                # writing a declare_done envelope — treat the text as a
                # soft completion signal (transport lenience). A declared
                # blocker still asks the human; otherwise harvest every
                # outputs/ file it produced and go CANDIDATE — the seal
                # gate (measured checks) still decides correctness.
                fresh = ws.read_state()  # state written THIS turn counts
                if fresh.blockers:
                    self._save(
                        HumanDecision(
                            workrun_id=wid,
                            kind="missing_input",
                            prompt="Cần bổ sung: "
                            + "; ".join(fresh.blockers[:3]),
                            options=("provided",),
                        )
                    )
                    return TaskStatus.AWAITING_INPUT
                declared = [
                    {
                        "path": str(p.relative_to(ws.outputs)),
                        "kind": "auto",
                    }
                    for p in sorted(ws.outputs.rglob("*"))
                    if p.is_file()
                ]
                try:
                    out_dir = (
                        self._input_root / task.task_id / "out" / wid
                    )
                    dels = ws.harvest_outputs(
                        declared, out_dir, seq=ctx.seq
                    )
                except KernelError:
                    dels = []
                gen["completion_signal"] = "text_reply"
                gen["turn_error"] = result.stop_reason
                gen["completion_note"] = text_reply[:400]
                complete(deliverables=tuple(dels))
                return TaskStatus.CANDIDATE_COMPLETE
            raise KernelError(
                f"turn error: {result.final_text or result.stop_reason}"
            )
        if asked:
            return TaskStatus.AWAITING_INPUT
        if phase == "plan":
            # no valid proposal this turn — auto-draft so a human still
            # sees something approvable (fail-closed: execution never
            # starts without an approved contract)
            draft = contract_latest or self._auto_draft(wid, declared_paths)
            self._post_contract_approval(wid, draft)
            return TaskStatus.AWAITING_INPUT
        if state.blockers:
            self._save(
                HumanDecision(
                    workrun_id=wid,
                    kind="missing_input",
                    prompt="Cần bổ sung: " + "; ".join(state.blockers[:3]),
                    options=("provided",),
                )
            )
            return TaskStatus.AWAITING_INPUT
        return TaskStatus.RUNNING  # continue — driver resumes

    # -- envelope handlers ------------------------------------------

    def _handle_propose(self, env, ws, wid, gen) -> bool:
        try:
            contract = AcceptanceContract.from_payload(
                wid,
                env.payload,
                version=self._next_version(wid),
                proposed_by="agent",
            )
        except KernelError as exc:
            ws.write_inbox(env.id, {"error": f"contract rejected: {exc}"})
            return False
        self._save_contract(contract)
        self._post_contract_approval(wid, contract)
        gen["contract_version"] = contract.version
        return True

    def _handle_ask_human(self, env, ws, wid) -> bool:
        kind = env.payload.get("kind")
        prompt = env.payload.get("prompt")
        if not isinstance(prompt, str) or not prompt:
            ws.write_inbox(
                env.id, {"error": "ask_human needs a prompt"}
            )
            return False
        if kind == "missing_input":
            self._save(
                HumanDecision(
                    workrun_id=wid,
                    kind="missing_input",
                    prompt=prompt,
                    options=("provided",),
                )
            )
            return True
        if kind == "option_choice":
            opts = env.payload.get("options")
            if not isinstance(opts, list) or not opts:
                ws.write_inbox(
                    env.id,
                    {"error": "option_choice needs a non-empty options list"},
                )
                return False
            options = tuple(
                DecisionOption(
                    id=str(o.get("id") or f"opt{i}"),
                    label=str(o.get("label") or o.get("id") or f"opt{i}"),
                )
                for i, o in enumerate(opts)
                if isinstance(o, dict)
            )
            if not options:
                ws.write_inbox(
                    env.id, {"error": "option_choice: no usable options"}
                )
                return False
            self._save(
                HumanDecision(
                    workrun_id=wid,
                    kind="option_choice",
                    prompt=prompt,
                    options=options,
                )
            )
            return True
        if kind == "anomaly_confirm":
            self._save(
                HumanDecision(
                    workrun_id=wid,
                    kind="anomaly_confirm",
                    prompt=prompt,
                    options=(
                        DecisionOption(id="confirm", label="Xác nhận"),
                        DecisionOption(id="reject", label="Bác bỏ"),
                    ),
                )
            )
            return True
        ws.write_inbox(env.id, {"error": f"unknown ask_human kind {kind!r}"})
        return False

    def _handle_invoke(self, env, ws, ctx, task) -> None:
        """invoke_capability → governed sub-run (spec 005 D11, M-EA2).

        The grant check is first and fail-closed: without the minted
        (invoke, capability) scope nothing is spawned and nothing is
        staged. The invoker owns payload validation, input staging from
        the parent workspace, the idempotent spawn, and the inbox
        payload ({capability, status, run_view, manifest_hash?,
        deliverable_refs}); this method only gates and relays.
        """
        try:
            self._gateway.check(
                ctx.grant,
                "invoke",
                "capability",
                workrun_id=ctx.workrun_id,
                attempt_id=ctx.attempt_id,
                tenant_id=ctx.tenant_id,
            )
        except KernelError as exc:
            ws.write_inbox(env.id, {"error": f"invoke denied: {exc}"})
            return
        if self._invoker is None:
            ws.write_inbox(env.id, {"error": "invoke_unavailable"})
            return
        try:
            resp = self._invoker.handle(
                task=task,
                workrun_id=ctx.workrun_id,
                attempt_seq=ctx.seq,
                payload=env.payload,
                ws=ws,
            )
        except Exception as exc:  # defence — handlers return dicts
            resp = {"error": f"invoke failed: {type(exc).__name__}: {exc}"}
        ws.write_inbox(env.id, resp)

    # -- decisions --------------------------------------------------

    def _save(self, decision: HumanDecision) -> None:
        if self._store is not None:
            self._store.save_decision(decision)

    def _save_contract(self, contract: AcceptanceContract) -> None:
        if self._store is not None:
            self._store.save_contract(contract)

    def _next_version(self, wid: str) -> int:
        latest = (
            self._store.load_contract(wid) if self._store is not None else None
        )
        return (latest.version + 1) if latest else 1

    def _supersede_pending_contract_approvals(self, wid: str) -> None:
        if self._store is None:
            return
        for d in self._store.list_pending_decisions(wid):
            if d.kind == "contract_approval":
                self._store.save_decision(
                    replace(
                        d,
                        status=DecisionStatus.DECIDED,
                        decided_by="system:rerun",
                        answer="superseded (contract mới)",
                        decided_at=time.time(),
                    )
                )

    def _post_contract_approval(
        self, wid: str, contract: AcceptanceContract
    ) -> None:
        # a fresh proposal supersedes any still-pending approval ask —
        # the human only ever sees the latest draft
        self._supersede_pending_contract_approvals(wid)
        criteria_txt = render_criteria_vn(contract)
        self._save(
            HumanDecision(
                workrun_id=wid,
                kind="contract_approval",
                prompt=(
                    f"Duyệt acceptance contract v{contract.version} "
                    f"({contract.proposed_by})?\n{criteria_txt}"
                ),
                options=_CONTRACT_APPROVAL_OPTIONS,
            )
        )

    def _auto_draft(self, wid: str, declared_paths: list[str]) -> AcceptanceContract:
        """kernel-fallback contract when the agent proposed nothing:
        file_exists for each declared output + human_approval."""
        criteria = [
            AcceptanceCriterion(
                id=f"auto{i + 1}",
                kind="file_exists",
                params={"path": p},
                label=f"file {p} tồn tại",
            )
            for i, p in enumerate(declared_paths)
            if isinstance(p, str) and p
        ]
        criteria.append(
            AcceptanceCriterion(
                id="auto-human",
                kind="human_approval",
                params={},
                label="người dùng duyệt kết quả",
            )
        )
        contract = AcceptanceContract.build(
            wid,
            self._next_version(wid),
            tuple(criteria),
            "kernel-fallback",
        )
        self._save_contract(contract)
        return contract

    def _run_started_at(self, wid: str) -> float:
        """Run birth from the store (first persist) — the durable
        anchor for run_budget_s across restarts; falls back to now
        when the run isn't persisted yet (kernel-less tests)."""
        if self._store is not None:
            try:
                return self._store.load_run(wid).created_at
            except KernelError:
                pass
        return time.time()

    def _record_spend(self, wid: str, result) -> None:
        """Token usage → spend ledger (invariant 7 — per-workrun
        accounting; $-cap enforcement is a known v1 gap)."""
        if self._store is None:
            return
        usage = result.usage or {}
        tokens = int(usage.get("input_tokens", 0)) + int(
            usage.get("output_tokens", 0)
        )
        if tokens <= 0:
            return
        usd = Decimal(str(tokens * self._cfg.token_usd_per_mtok / 1e6))
        self._store.save_spend(
            SpendEntry(
                workrun_id=wid,
                model=self._cfg.model or "foundation",
                tokens=tokens,
                usd=usd,
            )
        )
