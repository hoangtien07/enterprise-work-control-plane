"""WorkRun engine — minimal kernel lifecycle.

An attempt finishing only ever yields *candidate completion*. The run
closes VERIFIED solely via a sealed VerificationManifest (end-state
checks). This is termination-as-design: harness-decided, not model-decided.

Executor returns are sanitized (C1): an executor can never produce
VERIFIED — its best claim is a completion signal. FAILED/CANCELLED are
terminal and sticky: they override a candidate signal (M-B), and an
executor that raises leaves the run FAILED (M-C).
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
from .models import TaskMode, TaskRequest, TaskStatus, WorkRun
from .outcome import OutcomeRegistry
from .persistence import SqliteStore
from .strategy import ExecutionStrategy, ExecutorRegistry


class WorkRunEngine:
    def __init__(
        self,
        registry: ExecutorRegistry,
        outcomes: OutcomeRegistry | None = None,
        store: SqliteStore | None = None,
        seal_key: bytes | None = None,
    ) -> None:
        self._registry = registry
        self._outcomes = outcomes
        self._store = store
        self._seal_key = seal_key
        self._runs: list[WorkRun] = []

    def runs(self) -> list[WorkRun]:
        """Runs this engine has executed — auditable, terminal failures kept."""
        return list(self._runs)

    def run(
        self,
        task: TaskRequest,
        strategy: ExecutionStrategy,
        workrun_id: str | None = None,
    ) -> WorkRun:
        """Execute one attempt via the strategy's executor.

        The engine authors the attempt's ExecutionReceipt — kernel-observed
        events (dispatch, signal, terminal, throw), never executor
        self-report. Executors may declare Deliverables via the completion
        signal; close() assembles the EvidenceBundle.

        `workrun_id` lets the caller pre-allocate the id (e.g. an
        idempotency claim must name the run before dispatch); when absent
        the run mints its own as before."""
        if task.mode is TaskMode.GOVERNED_OUTCOME:
            self._require_outcome(task.outcome_type)  # boundary check (M-A)
        run = (
            WorkRun(task=task)
            if workrun_id is None
            else WorkRun(task=task, workrun_id=workrun_id)
        )
        attempt = run.start_attempt()
        executor = self._registry.dispatch(strategy)  # UnregisteredStrategy if absent
        receipt = ExecutionReceipt(attempt_id=attempt.attempt_id)
        run.receipt = receipt
        receipt.events.append(
            {"type": "dispatch", "strategy": strategy.value, "seq": attempt.seq}
        )

        def candidate_complete(deliverables: tuple = ()) -> None:
            # An executor may *signal* completion; it cannot *close* the run.
            attempt.status = TaskStatus.CANDIDATE_COMPLETE
            if run.status is TaskStatus.RUNNING:
                run._transition(TaskStatus.CANDIDATE_COMPLETE)
            run.deliverables.extend(deliverables)
            receipt.events.append(
                {"type": "candidate_signal", "deliverables": len(run.deliverables)}
            )

        try:
            status = executor.execute(task, candidate_complete)
        except Exception as exc:
            receipt.events.append(
                {"type": "throw", "error": type(exc).__name__}
            )
            attempt.status = TaskStatus.FAILED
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
        receipt.events.append({"type": "terminal", "status": run.status.value})
        self._runs.append(run)
        self._persist(run)
        return run

    def resume(
        self, run: WorkRun, strategy: ExecutionStrategy
    ) -> WorkRun:
        """New attempt on an existing (non-terminal) run — e.g. after
        AWAITING_INPUT supplied the missing files. Same dispatch/
        receipt semantics as run(), but no fresh WorkRun: the thread
        keeps one run id across ask-back cycles."""
        attempt = run.start_attempt()  # raises on terminal status
        run.deliverables.clear()  # deliverables = the current attempt's
        executor = self._registry.dispatch(strategy)
        receipt = ExecutionReceipt(attempt_id=attempt.attempt_id)
        run.receipt = receipt
        receipt.events.append(
            {"type": "dispatch", "strategy": strategy.value, "seq": attempt.seq}
        )

        def candidate_complete(deliverables: tuple = ()) -> None:
            attempt.status = TaskStatus.CANDIDATE_COMPLETE
            if run.status is TaskStatus.RUNNING:
                run._transition(TaskStatus.CANDIDATE_COMPLETE)
            run.deliverables.extend(deliverables)
            receipt.events.append(
                {"type": "candidate_signal", "deliverables": len(run.deliverables)}
            )

        try:
            status = executor.execute(run.task, candidate_complete)
        except Exception as exc:
            receipt.events.append(
                {"type": "throw", "error": type(exc).__name__}
            )
            attempt.status = TaskStatus.FAILED
            run._transition(TaskStatus.FAILED)
            receipt.events.append(
                {"type": "terminal", "status": run.status.value}
            )
            self._runs.append(run)
            self._persist(run)
            raise

        if status is TaskStatus.VERIFIED:
            status = TaskStatus.CANDIDATE_COMPLETE
        if status in (TaskStatus.FAILED, TaskStatus.CANCELLED):
            run._transition(status)
        elif run.status is not TaskStatus.CANDIDATE_COMPLETE:
            run._transition(status)
        receipt.events.append({"type": "terminal", "status": run.status.value})
        self._runs.append(run)
        self._persist(run)
        return run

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
            spec = self._require_outcome(run.task.outcome_type)
            missing = set(spec.required_checks) - {c.name for c in checks}
            if missing:
                raise VerificationFailed(
                    f"manifest missing contract checks: {sorted(missing)}"
                )
        manifest = VerificationManifest.create(
            run.workrun_id,
            checks,
            deliverables=tuple(run.deliverables),
            seal_key=self._seal_key,
        )
        run._transition(TaskStatus.VERIFIED)
        run.bundle = EvidenceBundle(
            receipt=run.receipt
            if run.receipt is not None
            else ExecutionReceipt(attempt_id=run.attempts[-1].attempt_id),
            deliverable_ids=[d.deliverable_id for d in run.deliverables],
            traces=[manifest.manifest_hash],
        )
        self._persist(run, manifest=manifest)
        return manifest

    def reconcile_interrupted(self) -> list[WorkRun]:
        """Boot-time crash recovery: a run persisted as RUNNING means
        the process died mid-attempt — the attempt's executor died with
        it, so nothing will ever re-drive it. Close it FAILED honestly
        (same receipt shape as an executor throw) so the run shows a
        real terminal state and can be deleted/retried through the
        normal endpoints. Paused statuses (AWAITING_INPUT,
        CANDIDATE_COMPLETE…) are resumable — left alone by design."""
        if self._store is None:
            return []
        out = []
        for workrun_id in self._store.interrupted_runs():
            run = self._store.load_run(workrun_id)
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
                if attempt.status is TaskStatus.RUNNING:
                    attempt.status = TaskStatus.FAILED
            run._transition(TaskStatus.FAILED)
            receipt.events.append(
                {"type": "terminal", "status": run.status.value}
            )
            self._persist(run)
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
        self._store.save_run(run)
        if manifest is not None:
            self._store.save_manifest(manifest)
        if run.bundle is not None:
            self._store.save_bundle(run.bundle, run.workrun_id)

    def _require_outcome(self, outcome_type: str | None):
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
