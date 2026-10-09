"""WorkRun engine — minimal kernel lifecycle.

An attempt finishing only ever yields *candidate completion*. The run
closes VERIFIED solely via a sealed VerificationManifest (end-state
checks). This is termination-as-design: harness-decided, not model-decided.

Executor returns are sanitized (C1): an executor can never produce
VERIFIED — its best claim is a completion signal. FAILED/CANCELLED are
terminal and sticky: they override a candidate signal (M-B), and an
executor that raises leaves the run FAILED (M-C).

Attempt lineage: deliverables/receipt live on the Attempt — a resume()
spawns a fresh attempt and never erases a prior one, so N correction
attempts recount v1..vN. The kernel mints each attempt's capability
grant (Q9), bound to (workrun_id, attempt_id, tenant_id) — never
task_id and never caller-supplied.
"""

from __future__ import annotations

from .evidence import (
    EvidenceBundle,
    ExecutionReceipt,
    StateCheck,
    VerificationManifest,
)
from .errors import (
    CandidateCompletionOnly,
    KernelError,
    UnregisteredOutcome,
    VerificationFailed,
)
from .gateway import GrantIssuer
from .models import (
    Attempt,
    AttemptStatus,
    TaskMode,
    TaskRequest,
    TaskStatus,
    WorkRun,
)
from .outcome import GENERAL_OUTCOME_TYPE, OutcomeRegistry
from .persistence import SqliteStore
from .strategy import (
    ExecutionContext,
    ExecutionStrategy,
    ExecutorRegistry,
)


class WorkRunEngine:
    def __init__(
        self,
        registry: ExecutorRegistry,
        outcomes: OutcomeRegistry | None = None,
        store: SqliteStore | None = None,
        seal_key: bytes | None = None,
        grant_issuer: GrantIssuer | None = None,
        grant_ttl_s: float = 3600,
        seal_key_id: str | None = None,
        auto_accept_verified: bool = False,
    ) -> None:
        self._registry = registry
        self._outcomes = outcomes
        self._store = store
        self._seal_key = seal_key
        self._seal_key_id = seal_key_id
        self._issuer = grant_issuer or GrantIssuer()
        self._grant_ttl_s = grant_ttl_s
        # A2′ acceptance policy: emit an 'accepted' outcome event right
        # after a successful seal (actor='policy:auto_accept_verified')
        # — keeps the North-Star denominator alive on surfaces that have
        # no human accept step. Off unless the operator opts in.
        self._auto_accept_verified = auto_accept_verified
        self._runs: list[WorkRun] = []

    def runs(self) -> list[WorkRun]:
        """Runs this engine has executed — auditable, terminal failures kept."""
        return list(self._runs)

    def _attempt_context(
        self, run: WorkRun, attempt: Attempt, executor
    ) -> ExecutionContext:
        """Mint the attempt's identity: grant bound to (workrun, attempt,
        tenant) from the executor's declared scopes — the executor never
        supplies its own authority (Q9)."""
        scope_fn = getattr(executor, "required_scopes", None)
        scopes = scope_fn(run.task) if callable(scope_fn) else None
        grant = (
            self._issuer.issue(
                run.workrun_id,
                attempt_id=attempt.attempt_id,
                tenant_id=run.task.tenant_id,
                scopes=scopes,
                ttl_s=self._grant_ttl_s,
            )
            if scopes
            else None
        )
        return ExecutionContext(
            workrun_id=run.workrun_id,
            attempt_id=attempt.attempt_id,
            tenant_id=run.task.tenant_id,
            seq=attempt.seq,
            grant=grant,
        )

    def _dispatch_attempt(
        self, run: WorkRun, attempt: Attempt, strategy: ExecutionStrategy
    ) -> WorkRun:
        """Drive one attempt to its verdict — shared by run()/resume().

        The engine authors the attempt's ExecutionReceipt — kernel-observed
        events (dispatch, grant issue, signal, terminal, throw), never
        executor self-report. Deliverables land on THIS attempt.
        """
        executor = self._registry.dispatch(strategy)  # UnregisteredStrategy
        ctx = self._attempt_context(run, attempt, executor)
        receipt = ExecutionReceipt(attempt_id=attempt.attempt_id)
        attempt.receipt = receipt
        receipt.events.append(
            {"type": "dispatch", "strategy": strategy.value, "seq": attempt.seq}
        )
        if ctx.grant is not None:
            receipt.events.append(
                {
                    "type": "grant_issued",
                    "workrun_id": ctx.workrun_id,
                    "attempt_id": ctx.attempt_id,
                    "tenant_id": ctx.tenant_id,
                    "scopes": len(ctx.grant.scopes),
                    "expires_at": ctx.grant.expires_at,
                }
            )

        def candidate_complete(deliverables: tuple = ()) -> None:
            # An executor may *signal* completion; it cannot *close* the run.
            attempt.status = AttemptStatus.CANDIDATE_COMPLETE
            if run.status is TaskStatus.RUNNING:
                run._transition(TaskStatus.CANDIDATE_COMPLETE)
            attempt.deliverables.extend(deliverables)
            receipt.events.append(
                {
                    "type": "candidate_signal",
                    "deliverables": len(attempt.deliverables),
                }
            )

        # M-EA4 kill-resilience: persist the RUNNING row BEFORE the turn
        # starts. A process death mid-attempt leaves exactly this row —
        # the boot reconciler finds it and closes INTERRUPTED/FAILED
        # honestly. Without it the dead run keeps its last paused or
        # terminal write and an orphaned attempt can never resume.
        self._persist(run)
        try:
            status = executor.execute(ctx, run.task, candidate_complete)
        except Exception as exc:
            receipt.events.append(
                {"type": "throw", "error": type(exc).__name__}
            )
            attempt.status = AttemptStatus.FAILED
            run._transition(TaskStatus.FAILED)
            receipt.events.append(
                {"type": "terminal", "status": run.status.value}
            )
            self._runs.append(run)
            self._persist(run)
            raise

        if status is TaskStatus.VERIFIED:
            # An executor's VERIFIED is only a self-report — never a seal.
            status = TaskStatus.CANDIDATE_COMPLETE
        if status in (TaskStatus.FAILED, TaskStatus.CANCELLED):
            run._transition(status)  # terminal beats candidate signal
        elif run.status is not TaskStatus.CANDIDATE_COMPLETE:
            run._transition(status)
        if attempt.status is AttemptStatus.RUNNING:
            # executor returned without signalling — the attempt outcome
            # mirrors the run verdict (never a verification word)
            attempt.status = (
                AttemptStatus.FAILED
                if run.status is TaskStatus.FAILED
                else AttemptStatus.CANDIDATE_COMPLETE
            )
        receipt.events.append({"type": "terminal", "status": run.status.value})
        self._runs.append(run)
        self._persist(run)
        return run

    def run(
        self,
        task: TaskRequest,
        strategy: ExecutionStrategy,
        workrun_id: str | None = None,
    ) -> WorkRun:
        """Execute one attempt via the strategy's executor.

        `workrun_id` lets the caller pre-allocate the id (e.g. an
        idempotency claim must name the run before dispatch); when absent
        the run mints its own as before."""
        if task.mode is TaskMode.GOVERNED_OUTCOME:
            # boundary check (M-A) — workrun_id may be a pre-allocated
            # caller id or None (the run mints its own below)
            self._require_outcome(task.outcome_type, workrun_id)
        run = (
            WorkRun(task=task)
            if workrun_id is None
            else WorkRun(task=task, workrun_id=workrun_id)
        )
        attempt = run.start_attempt()
        return self._dispatch_attempt(run, attempt, strategy)

    def resume(
        self, run: WorkRun, strategy: ExecutionStrategy
    ) -> WorkRun:
        """New attempt on an existing (non-terminal) run — e.g. after
        AWAITING_INPUT supplied the missing files or an INTERRUPTED run
        is re-driven. Same dispatch/receipt semantics as run(), and the
        prior attempts' deliverables/receipts stay on the lineage —
        a run that took 3 corrections can recount v1/v2/v3."""
        attempt = run.start_attempt()  # raises on terminal status
        return self._dispatch_attempt(run, attempt, strategy)

    def close(self, run: WorkRun, checks: list[StateCheck]) -> VerificationManifest:
        """Close a governed run. Requires a governed mode + candidate
        completion + every contract check from the outcome spec — then a
        sealed manifest. Self-report alone can never close a run."""
        if run.task.mode is TaskMode.EXPLORATORY:
            raise CandidateCompletionOnly(
                "exploratory runs cannot be verified — no governed outcome"
            )
        if run.status is not TaskStatus.CANDIDATE_COMPLETE:
            raise CandidateCompletionOnly(
                f"cannot verify run in status {run.status.value}"
            )
        if run.task.mode is TaskMode.GOVERNED_OUTCOME:
            spec = self._require_outcome(
                run.task.outcome_type, run.workrun_id
            )
            missing = set(spec.required_checks) - {c.name for c in checks}
            if missing:
                raise VerificationFailed(
                    f"manifest missing contract checks: {sorted(missing)}"
                )
        attempt = run.current_attempt
        manifest = VerificationManifest.create(
            run.workrun_id,
            checks,
            # the seal binds THIS attempt's declared outputs — a stale
            # deliverable from an earlier attempt never leaks in
            deliverables=tuple(attempt.deliverables if attempt else ()),
            seal_key=self._seal_key,
            seal_key_id=self._seal_key_id,
        )
        if attempt is not None:
            # the checks measured against this attempt's outputs become
            # its verification findings — the lineage keeps them
            attempt.findings = list(checks)
        run._transition(TaskStatus.VERIFIED)
        run.bundle = EvidenceBundle(
            receipt=run.receipt
            if run.receipt is not None
            else ExecutionReceipt(attempt_id=run.attempts[-1].attempt_id),
            deliverable_ids=[
                d.deliverable_id
                for d in (attempt.deliverables if attempt else ())
            ],
            traces=[manifest.manifest_hash],
        )
        self._persist(run, manifest=manifest)
        return manifest

    def _crash_policy(self, run: WorkRun) -> str:
        """spec.on_crash for the run's outcome — 'fail' (default: the run
        closes FAILED honestly) or 'interrupt' (the run pauses
        INTERRUPTED, resumable by a fresh attempt)."""
        if run.task.outcome_type:
            try:
                return self._require_outcome(
                    run.task.outcome_type, run.workrun_id
                ).on_crash
            except KernelError:
                pass
        return "fail"

    def reconcile_interrupted(self) -> list[WorkRun]:
        """Boot-time crash recovery: a run persisted as RUNNING means
        the process died mid-attempt — the attempt's executor died with
        it, so nothing will ever re-drive it. The orphaned attempt is
        marked CRASHED (its honest verdict — not 'the work failed');
        the run then closes FAILED (default) or pauses INTERRUPTED when
        the outcome spec declares on_crash="interrupt". Paused statuses
        (AWAITING_INPUT, CANDIDATE_COMPLETE…) are resumable — left
        alone by design."""
        if self._store is None:
            return []
        out = []
        for workrun_id in self._store.interrupted_runs():
            run = self._store.load_run(workrun_id)
            policy = self._crash_policy(run)
            receipt = run.receipt
            if receipt is None:
                receipt = ExecutionReceipt(
                    attempt_id=(
                        run.attempts[-1].attempt_id
                        if run.attempts
                        else "boot"
                    )
                )
                run.receipt = receipt
            receipt.events.append(
                {
                    "type": "throw",
                    "error": "interrupted by process restart",
                }
            )
            for attempt in run.attempts:
                if attempt.status is AttemptStatus.RUNNING:
                    attempt.status = AttemptStatus.CRASHED
            run._transition(
                TaskStatus.INTERRUPTED
                if policy == "interrupt"
                else TaskStatus.FAILED
            )
            receipt.events.append(
                {"type": "terminal", "status": run.status.value}
            )
            self._persist(run)
            out.append(run)
        return out

    def reconcile_unaccepted_policy(self) -> list[WorkRun]:
        """Boot-time crash recovery for the auto-accept emit window
        (issue #111): a run sealed with `auto_accept_pending` recorded
        in its verified event but no accepted event means the process
        died between the seal tx and the policy emit. Re-emits the
        RECORDED intent — actor stays `policy:auto_accept_verified`,
        via='policy-reconcile' marks it a replay, so no human
        acceptance is ever forged and the event is distinguishable in
        the audit trail. Idempotent across restarts via
        uq_metric_events_outcome: a second call is a no-op replay.

        The replay honors the intent recorded AT SEAL TIME, not the
        engine's current `auto_accept_verified` setting — if the
        operator disabled the policy since, a previously-sealed run is
        still completed under the policy it was sealed with."""
        if self._store is None:
            return []
        out = []
        for _tenant_id, workrun_id in self._store.unaccepted_policy_verified():
            try:
                run = self._store.load_run(workrun_id)
            except KernelError:
                # the verified event outlived its run — delete_run
                # keeps metric_events (telemetry) while removing the
                # workrun row; nothing left to accept, skip instead
                # of crashing boot
                continue
            if run.status is not TaskStatus.VERIFIED:
                continue
            self._store.save_outcome_accepted(
                run,
                actor="policy:auto_accept_verified",
                via="policy-reconcile",
            )
            out.append(run)
        return out

    def recover(self, workrun_id: str) -> WorkRun:
        """Reload a persisted run (restart-safe) — KernelError if unknown.
        Restores the EvidenceBundle too when one was persisted at close."""
        if self._store is None:
            raise KernelError("no store configured — nothing to recover from")
        run = self._store.load_run(workrun_id)
        try:
            run.bundle = self._store.load_bundle(workrun_id)
        except KernelError:
            pass  # run closed without a bundle (e.g. FAILED) — fine
        return run

    def _persist(
        self, run: WorkRun, manifest: VerificationManifest | None = None
    ) -> None:
        if self._store is None:
            return
        if manifest is not None:
            # seal commit: the VERIFIED row + its verified-outcome
            # metric event + the manifest in ONE tx — a crash can
            # never leave a verified run whose proof row is missing
            self._store.save_run_accepted(
                run,
                detail={
                    "lane": "general"
                    if run.task.outcome_type == GENERAL_OUTCOME_TYPE
                    else "pack",
                    # recorded INSIDE the seal tx: the crash window
                    # between this commit and the policy emit below is
                    # closed by boot-time reconcile_unaccepted_policy
                    # replaying this exact recorded intent (issue #111)
                    "auto_accept_pending": self._auto_accept_verified,
                },
                manifest=manifest,
            )
            if self._auto_accept_verified:
                self._store.save_outcome_accepted(
                    run,
                    actor="policy:auto_accept_verified",
                    via="policy",
                )
        else:
            self._store.save_run(run)
        if run.bundle is not None:
            self._store.save_bundle(run.bundle, run.workrun_id)

    def _require_outcome(
        self, outcome_type: str | None, workrun_id: str | None = None
    ):
        if outcome_type == GENERAL_OUTCOME_TYPE:
            # the general lane's spec is synthesized, never registered —
            # rebuilt per call so required_checks reflects the latest
            # approved contract (workrun_id None at the run() boundary
            # is fine: no contract can be approved before the run exists)
            from ewcp.foundation.spec import build_general_spec

            return build_general_spec(self._store, workrun_id)
        if self._outcomes is None:
            raise UnregisteredOutcome(
                "no OutcomeRegistry configured — governed outcomes cannot run"
            )
        return self._outcomes.get(outcome_type)  # UnregisteredOutcome if absent


__all__ = [
    "WorkRunEngine",
    "ExecutorRegistry",
    "ExecutionStrategy",
]
