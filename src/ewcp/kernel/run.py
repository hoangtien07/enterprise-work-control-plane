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

from .evidence import StateCheck, VerificationManifest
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
    ) -> None:
        self._registry = registry
        self._outcomes = outcomes
        self._store = store
        self._runs: list[WorkRun] = []

    def runs(self) -> list[WorkRun]:
        """Runs this engine has executed — auditable, terminal failures kept."""
        return list(self._runs)

    def run(self, task: TaskRequest, strategy: ExecutionStrategy) -> WorkRun:
        """Execute one attempt via the strategy's executor."""
        if task.mode is TaskMode.GOVERNED_OUTCOME:
            self._require_outcome(task.outcome_type)  # boundary check (M-A)
        run = WorkRun(task=task)
        attempt = run.start_attempt()
        executor = self._registry.dispatch(strategy)  # UnregisteredStrategy if absent

        def candidate_complete() -> None:
            # An executor may *signal* completion; it cannot *close* the run.
            attempt.status = TaskStatus.CANDIDATE_COMPLETE
            if run.status is TaskStatus.RUNNING:
                run._transition(TaskStatus.CANDIDATE_COMPLETE)

        try:
            status = executor.execute(task, candidate_complete)
        except Exception:
            attempt.status = TaskStatus.FAILED
            run._transition(TaskStatus.FAILED)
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
        manifest = VerificationManifest.seal(run.workrun_id, checks)
        run._transition(TaskStatus.VERIFIED)
        self._persist(run, manifest=manifest)
        return manifest

    def recover(self, workrun_id: str) -> WorkRun:
        """Reload a persisted run (restart-safe) — KernelError if unknown."""
        if self._store is None:
            raise KernelError("no store configured — nothing to recover from")
        return self._store.load_run(workrun_id)

    def _persist(
        self, run: WorkRun, manifest: VerificationManifest | None = None
    ) -> None:
        if self._store is None:
            return
        self._store.save_run(run)
        if manifest is not None:
            self._store.save_manifest(manifest)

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
