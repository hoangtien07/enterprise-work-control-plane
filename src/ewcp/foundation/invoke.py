"""Governed capability invoke — spec 005 D11 un-deferred (M-EA2).

One `invoke_capability` envelope = one governed sub-run, spawned
IN-PROCESS through the same path POST /tasks takes: a TaskRequest
GOVERNED_OUTCOME bound to the resolved OutcomeSpec, driven by the
caller-supplied `run_governed` dispatch (the app wires the same
pipeline → engine → decisions chain as a posted task — minus HTTP).

The parent run records every invocation in
`task.context["general"]["invocations"]` — kernel-owned state the agent
can never write (only outbox envelopes cross that boundary), so
`pack_checks_pass` measures real spawned runs, not self-report.

Dedup: `dedup_key = sha256(capability + canonical payload)` — a retry
of the same key (or a poll from a later attempt) returns the existing
run instead of forking; only FAILED/CANCELLED (or a stale RECEIVED
stub — claim written, dispatch never ran) frees the slot. On top of
that, the roadmap's dispatch-level key `sha256(parent_workrun_id,
capability, attempt_seq, payload)` is claimed in the idempotency store
so a same-turn duplicate envelope resolves to the first claim — never
two sub-runs.

Trust rule: a pack seal never promotes a parent artifact. Deliverable
refs staged under `workspace/invoke/<sub-wid>/` are raw bytes the
parent contract still verifies itself; `pack_checks_pass` reads the
sub-run's sealed end-state from the store. Missing `(invoke,
capability)` scope → the executor denies before this module runs.
"""

from __future__ import annotations

import hashlib
import io
import json
import shutil
import time
import unicodedata
import zipfile
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING, Callable

from ewcp.kernel.errors import KernelError
from ewcp.kernel.models import (
    DecisionStatus,
    HumanDecision,
    TaskMode,
    TaskRequest,
    TaskStatus,
    WorkRun,
)
from ewcp.kernel.outcome import (
    InputReq,
    OutcomeRegistry,
    OutcomeSpec,
)

if TYPE_CHECKING:  # pragma: no cover — typing only
    from ewcp.kernel.persistence import SqliteStore
    from ewcp.workspace.primitive import Workspace


# zip members with no entry_accept on the InputReq are treated as docs —
# same default as the intake path.
_DOC_SUFFIXES = {".xml", ".pdf", ".txt"}

# payload.context keys the kernel owns — model-supplied values are
# stripped, never honored (same contract as contract intake stripping
# model-supplied workrun_id).
_KERNEL_CTX_KEYS = frozenset(
    {
        "thread_id",
        "parent_workrun_id",
        "router_via",
        "general",
        "input_flags",
        "intent",
        "tenant_id",
    }
)

_CTX_BOOL_TRUE = {"1", "true", "yes", "y", "on"}
_CTX_BOOL_FALSE = {"0", "false", "no", "n", "off"}

# record statuses that free the dedup slot for a respawn: terminal-dead
# (FAILED/CANCELLED) plus RECEIVED — a RECEIVED stub is a crash remnant
# (claim persisted, dispatch never ran), never a live run.
_RESPAWN_STATUSES = frozenset(
    {TaskStatus.FAILED, TaskStatus.CANCELLED, TaskStatus.RECEIVED}
)


def _canon(obj) -> str:
    """Canonical JSON — sorted keys, tight separators."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"))


def dedup_key(capability: str, payload: dict) -> str:
    """Payload-level dedup across attempts — what makes a later-turn
    re-invoke a *poll* of the same sub-run rather than a fork."""
    return hashlib.sha256(
        _canon({"capability": capability, "payload": payload}).encode()
    ).hexdigest()


def invoke_idem_key(
    parent_workrun_id: str, capability: str, attempt_seq: int, payload: dict
) -> str:
    """Dispatch-level idempotency key per the roadmap spec (M-EA2 adds
    the canonical payload — the user's task wording, roadmap text lists
    3 components; flagged in the PR)."""
    return hashlib.sha256(
        _canon(
            {
                "parent_workrun_id": parent_workrun_id,
                "capability": capability,
                "attempt_seq": attempt_seq,
                "payload": payload,
            }
        ).encode()
    ).hexdigest()


def _intent_hash(intent: str) -> str:
    """sha256[:16] of the normalized intent — same shape as the app's
    demand telemetry (PII-free)."""
    norm = unicodedata.normalize("NFC", intent.strip().lower())
    return hashlib.sha256(norm.encode()).hexdigest()[:16]


def _coerce_context(spec: OutcomeSpec, ctx: dict) -> dict:
    """The intake's context contract, kernel-side: declared fields
    coerce to their type, defaults fill, a missing required field or an
    uncoercible value raises. Mirrors app._validate_context (which wraps
    the same semantics in HTTPException) — undeclared keys pass through
    as pack-private free-form context."""
    out = dict(ctx)
    for f in spec.context_schema:
        raw = out.get(f.name)
        if raw is None or raw == "":
            if f.required:
                raise KernelError(f"missing context field: {f.name}")
            if f.default is not None:
                out[f.name] = f.default
            continue
        try:
            if f.type == "int":
                out[f.name] = int(raw)
            elif f.type == "float":
                out[f.name] = float(raw)
            elif f.type == "bool":
                s = str(raw).strip().lower()
                if s in _CTX_BOOL_TRUE:
                    out[f.name] = True
                elif s in _CTX_BOOL_FALSE:
                    out[f.name] = False
                else:
                    raise ValueError(raw)
            else:
                out[f.name] = str(raw)
        except (TypeError, ValueError):
            raise KernelError(
                f"context field {f.name} must be {f.type} (got {raw!r})"
            )
    return out


@dataclass
class CapabilityInvoker:
    """Owns the invoke_capability lifecycle for the foundation lane.

    `run_governed(task, workrun_id) -> WorkRun` is the app's governed
    dispatch — pipeline + WorkRunEngine + post-run decisions. When it is
    absent the invoker is inert: handle() reports `invoke_unavailable`
    (fail-closed, never a half-run).
    """

    store: "SqliteStore"
    outcomes: OutcomeRegistry
    work_dir: Path
    run_governed: Callable[[TaskRequest, str], WorkRun] | None = None
    idem_ttl_s: float = 24 * 3600
    # kernel-owned input staging per tenant — sub-run TaskRequests write
    # to work/<task_id>/input exactly like POST /tasks uploads.

    # -- public -----------------------------------------------------

    def handle(
        self,
        *,
        task: TaskRequest,
        workrun_id: str,
        attempt_seq: int,
        payload: dict,
        ws: "Workspace",
    ) -> dict:
        """Validate → dedup/spawn → stage → dispatch → inbox payload."""
        name = payload.get("capability") or payload.get("name")
        if not isinstance(name, str) or not name.strip():
            return {
                "error": "invoke_capability cần payload.capability "
                "(tên pack, vd 'pack:invoice_recon')"
            }
        cap = name.strip()
        outcome_type = cap[5:] if cap.startswith("pack:") else cap
        try:
            spec = self.outcomes.get(outcome_type)
        except KernelError:
            return {
                "error": f"capability {cap!r} không có trong catalog",
                "suggest": "xem ewcp/catalog.json (kind=pack)",
            }

        gen = task.context.setdefault("general", {})
        invocations = gen.setdefault("invocations", {})
        dkey = dedup_key(cap, payload)
        existing = invocations.get(dkey)
        if existing is not None:
            sub = self._load(existing.get("workrun_id"))
            if sub is not None and sub.status not in _RESPAWN_STATUSES:
                existing["status"] = sub.status.value
                return self._compose(cap, sub, ws, replayed=True)
            # dead run (or deleted row) — the slot frees for a respawn;
            # the old workrun_id is kept under `superseded` for audit

        if self.run_governed is None:
            return {"error": "invoke_unavailable"}

        inputs_pl = payload.get("inputs") or {}
        if not isinstance(inputs_pl, dict):
            return {"error": "payload.inputs phải là object {name: path|[paths]}"}
        valid_names = {r.name for r in spec.requires_inputs}
        unknown = sorted(set(inputs_pl) - valid_names)
        if unknown:
            return {
                "error": f"inputs không thuộc {cap}: {unknown} — "
                f"slot hợp lệ: {sorted(valid_names)}"
            }
        try:
            staged = self._stage_inputs(spec, inputs_pl, ws)
        except KernelError as exc:
            return {"error": f"inputs: {exc}"}

        ctx_in = payload.get("context") or {}
        if not isinstance(ctx_in, dict):
            return {"error": "payload.context phải là object"}
        ctx_in = {
            k: v for k, v in ctx_in.items() if k not in _KERNEL_CTX_KEYS
        }
        try:
            ctx_clean = _coerce_context(spec, ctx_in)
        except KernelError as exc:
            return {"error": f"context: {exc}"}

        intent = payload.get("intent")
        if not isinstance(intent, str) or not intent.strip():
            try:
                intent = spec.intent_template.format(**ctx_clean)
            except Exception:
                intent = spec.description or f"invoke {cap}"
        ctx = {
            **ctx_clean,
            "thread_id": "",  # filled with task_id below (intake parity)
            "intent": intent,
            "router_via": "invoke",
            "parent_workrun_id": workrun_id,
        }
        sub_task = TaskRequest(
            intent=intent,
            mode=TaskMode.GOVERNED_OUTCOME,
            outcome_type=outcome_type,
            tenant_id=task.tenant_id,
            context=ctx,
        )
        sub_task = _replace_ctx(
            sub_task, {"thread_id": sub_task.task_id}
        )
        superseded = []
        if existing is not None:
            superseded = [w for w in [existing.get("workrun_id")] if w]

        sub = WorkRun(task=sub_task)
        idem = invoke_idem_key(workrun_id, cap, attempt_seq, payload)
        prior = 0
        while True:
            claimed = self.store.claim_idempotency_key(
                task.tenant_id,
                f"invoke:{idem}" + (f":r{prior}" if prior else ""),
                sub,
                self.idem_ttl_s,
            )
            if claimed == sub.workrun_id:
                break  # we won the claim — fall through to staging+dispatch
            won = self._load(claimed)
            if won is not None and won.status not in (
                _RESPAWN_STATUSES | {TaskStatus.RUNNING}
            ):
                # same (parent, capability, seq, payload) already
                # dispatched — resolve to the first claim, never a dup
                invocations[dkey] = self._record(
                    cap, outcome_type, dkey, idem, won, attempt_seq,
                    superseded=superseded,
                )
                return self._compose(cap, won, ws, replayed=True)
            # a claim row whose run is dead/stubbed = a crash remnant
            # (claim persisted, dispatch never ran). Dispatch is
            # synchronous in-process, so a dead claim here can never be
            # a live sibling — close it honestly and respawn under a
            # suffixed key.
            if won is not None:
                try:
                    won._transition(TaskStatus.FAILED)
                    self.store.save_run(won)
                except KernelError:
                    pass
            superseded.append(claimed)
            prior += 1

        # we won the claim — stage inputs, then either pause on missing
        # required slots (the ask-back contract) or run the governed path
        for req, members in staged:
            self._write_slot(sub_task.task_id, req, members)
        run_input = Path(self.work_dir) / sub_task.task_id / "input"
        missing = [
            r
            for r in spec.requires_inputs
            if r.required and not self._slot_present(run_input, r)
        ]
        self.store.save_metric_event(
            task.tenant_id,
            "intake",
            intent_hash=_intent_hash(intent),
            route_via="invoke",
            outcome=outcome_type,
            workrun_id=sub.workrun_id,
        )
        if missing:
            sub.mark_awaiting_input()
            self.store.save_run(sub)
            self.store.save_decision(
                HumanDecision(
                    workrun_id=sub.workrun_id,
                    prompt=(
                        f"Invoke {cap}: thiếu đầu vào — "
                        + ", ".join(i.label_vn for i in missing)
                    ),
                    options=("provided",),
                    kind="missing_input",
                )
            )
        else:
            try:
                sub = self.run_governed(sub_task, sub.workrun_id)
            except Exception:
                # a dispatch throw: the engine persists FAILED when the
                # raise happened inside execute(); a raise BEFORE the
                # engine ran leaves a RECEIVED/RUNNING stub that would
                # read as pending forever — close it FAILED ourselves so
                # the record and the dedup slot carry the dead truth
                sub = self._load(sub.workrun_id) or sub
                if sub.status in (TaskStatus.RECEIVED, TaskStatus.RUNNING):
                    try:
                        sub._transition(TaskStatus.FAILED)
                        self.store.save_run(sub)
                    except KernelError:
                        pass
        invocations[dkey] = self._record(
            cap, outcome_type, dkey, idem, sub, attempt_seq,
            superseded=superseded,
        )
        return self._compose(cap, sub, ws)

    # -- records / response ------------------------------------------

    def _load(self, workrun_id) -> WorkRun | None:
        if not workrun_id:
            return None
        try:
            return self.store.load_run(workrun_id)
        except KernelError:
            return None

    @staticmethod
    def _record(cap, outcome_type, dkey, idem, sub, attempt_seq, superseded):
        return {
            "capability": cap,
            "outcome_type": outcome_type,
            "dedup_key": dkey,
            "idem_key": idem,
            "workrun_id": sub.workrun_id,
            "attempt_seq": attempt_seq,
            "status": sub.status.value,
            "spawned_at": time.time(),
            "superseded": list(superseded),
        }

    def _compose(self, cap, sub, ws, replayed=False) -> dict:
        """Inbox payload — {capability, status, run_view, manifest_hash?,
        deliverable_refs}. `status` is the agent-facing word: sealed /
        pending / failed / interrupted."""
        status = {
            TaskStatus.VERIFIED: "sealed",
            TaskStatus.FAILED: "failed",
            TaskStatus.CANCELLED: "failed",
            TaskStatus.INTERRUPTED: "interrupted",
        }.get(sub.status, "pending")

        pend = self.store.list_pending_decisions(sub.workrun_id)
        view = {
            "workrun_id": sub.workrun_id,
            "task_id": sub.task.task_id,
            "outcome_type": sub.task.outcome_type,
            "tenant_id": sub.task.tenant_id,
            "status": sub.status.value,
            "intent": sub.task.intent,
            "pending_questions": [
                {
                    "decision_id": d.decision_id,
                    "kind": d.kind,
                    "prompt": d.prompt,
                    "options_v2": [
                        {"id": o.id, "label": o.label}
                        for o in d.options
                    ],
                }
                for d in pend
            ],
        }
        decided = max(
            (
                d
                for d in self.store.list_decisions(sub.workrun_id)
                if d.status is DecisionStatus.DECIDED
            ),
            key=lambda d: (d.decided_at or 0, d.created_at),
            default=None,
        )
        if decided is not None:
            view["decision"] = {
                "answer": decided.answer,
                "decided_by": decided.decided_by,
            }
        if status == "failed" and sub.receipt is not None:
            throws = [
                e for e in sub.receipt.events if e.get("type") == "throw"
            ]
            if throws:
                view["error"] = throws[-1].get("error")

        refs = []
        deliverables = (
            sub.current_attempt.deliverables
            if sub.current_attempt is not None
            else sub.deliverables
        )
        stage_dir = ws.ws / "invoke" / sub.workrun_id
        for d in deliverables:
            if not d.uri:
                continue
            src = Path(d.uri)
            if not src.is_file():
                continue
            stage_dir.mkdir(parents=True, exist_ok=True)
            dst = stage_dir / src.name
            shutil.copyfile(src, dst)
            refs.append(
                {
                    "deliverable_id": d.deliverable_id,
                    "kind": d.kind,
                    "sha256": d.sha256,
                    "name": src.name,
                    "path": str(dst.relative_to(ws.ws)),
                    "uri": d.uri,
                }
            )

        resp = {
            "capability": cap,
            "status": status,
            "run_view": view,
            "deliverable_refs": refs,
        }
        if replayed:
            resp["replay"] = True
        if status == "sealed":
            try:
                manifest = self.store.load_manifest(sub.workrun_id)
                resp["manifest_hash"] = manifest.manifest_hash
            except KernelError:
                pass
        elif status == "pending":
            resp["note"] = (
                "sub-run chưa xong — chờ duyệt/nhập; escalate lên người "
                "dùng qua ask_human, hoặc invoke lại cùng payload để poll"
            )
        return resp

    # -- input staging (mirrors app._write_slot/_slot_present) --------

    def _stage_inputs(
        self, spec: OutcomeSpec, inputs_pl: dict, ws: "Workspace"
    ) -> list[tuple[InputReq, list[tuple[str, bytes]]]]:
        """Resolve agent-designated paths under the workspace root and
        collect slot members — all in memory: a bad path aborts before
        anything is written."""
        reqs = {r.name: r for r in spec.requires_inputs}
        staged = []
        for name, val in inputs_pl.items():
            req = reqs[name]
            paths = val if isinstance(val, (list, tuple)) else [val]
            if not paths or not all(
                isinstance(p, str) and p for p in paths
            ):
                raise KernelError(
                    f"input {name}: cần path string hoặc list path"
                )
            members: list[tuple[str, bytes]] = []
            for rel in paths:
                src = ws.resolve(rel, under=ws.root)
                if req.is_zip:
                    if src.is_file():
                        members += self._zip_members(src, req)
                    elif src.is_dir():
                        members += self._dir_members(
                            src, req.entry_suffixes or _DOC_SUFFIXES
                        )
                    else:
                        raise KernelError(
                            f"input {name}: path không tồn tại: {rel!r}"
                        )
                elif req.is_multi:
                    if src.is_dir():
                        members += self._dir_members(src, None)
                    elif src.is_file():
                        members.append((src.name, src.read_bytes()))
                    else:
                        raise KernelError(
                            f"input {name}: path không tồn tại: {rel!r}"
                        )
                else:
                    if not src.is_file():
                        raise KernelError(
                            f"input {name}: path không tồn tại: {rel!r}"
                        )
                    members.append((src.name, src.read_bytes()))
            if not req.is_multi and len(members) > 1:
                raise KernelError(
                    f"input {name} chỉ nhận một file "
                    f"({len(members)} file được chỉ định)"
                )
            staged.append((req, members))
        return staged

    @staticmethod
    def _zip_members(src: Path, req: InputReq) -> list[tuple[str, bytes]]:
        try:
            z = zipfile.ZipFile(io.BytesIO(src.read_bytes()))
        except zipfile.BadZipFile as exc:
            raise KernelError(f"input {req.name}: {src.name} không phải zip")
        suffixes = req.entry_suffixes or _DOC_SUFFIXES
        with z:
            names = [
                n
                for n in z.namelist()
                if not n.endswith("/")
                and Path(n).suffix.lower() in suffixes
            ]
            if not names:
                raise KernelError(
                    f"input {req.name}: zip không chứa file "
                    f"{'/'.join(sorted(suffixes))}"
                )
            return [(n, z.read(n)) for n in names]

    @staticmethod
    def _dir_members(
        src: Path, suffixes
    ) -> list[tuple[str, bytes]]:
        files = sorted(p for p in src.iterdir() if p.is_file())
        if suffixes is not None:
            files = [p for p in files if p.suffix.lower() in suffixes]
        if not files:
            raise KernelError(f"dir rỗng/không khớp filter: {src.name!r}")
        return [(p.name, p.read_bytes()) for p in files]

    def _write_slot(
        self, task_id: str, req: InputReq, members: list[tuple[str, bytes]]
    ) -> None:
        """Persist one input into the task's input dir — same on-disk
        contract as the upload path (multi → NNNN-basename dir, single →
        slot_name file)."""
        if not members:
            return
        run_input = Path(self.work_dir) / task_id / "input"
        if req.is_multi:
            slot_dir = run_input / req.slot_name
            if slot_dir.is_dir():
                shutil.rmtree(slot_dir)
            slot_dir.mkdir(parents=True, exist_ok=True)
            for i, (name, data) in enumerate(members):
                base = Path(name).name or f"file-{i}"
                (slot_dir / f"{i:04d}-{base}").write_bytes(data)
        else:
            run_input.mkdir(parents=True, exist_ok=True)
            (run_input / req.slot_name).write_bytes(members[0][1])

    @staticmethod
    def _slot_present(run_input: Path, req: InputReq) -> bool:
        p = run_input / req.slot_name
        if req.is_multi:
            return p.is_dir() and any(p.iterdir())
        return p.is_file() and p.stat().st_size > 0


def _replace_ctx(task: TaskRequest, patch: dict) -> TaskRequest:
    return replace(task, context={**task.context, **patch})


__all__ = ["CapabilityInvoker", "dedup_key", "invoke_idem_key"]
