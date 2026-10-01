"""WorkRun engine — minimal kernel lifecycle.

An attempt finishing only ever yields *candidate completion*. The run
closes VERIFIED solely via a sealed VerificationManifest (end-state
checks). This is termination-as-design: harness-decided, not model-decided.
"""

from __future__ import annotations

from typing import Callable

from .evidence import StateCheck, VerificationManifest
from .errors import CandidateCompletionOnly, UnregisteredStrategy
from .models import Attempt, TaskRequest, TaskStatus, WorkRun
from .strategy import ExecutionStrategy, ExecutorRegistry


class WorkRunEngine:
    def __init__(self, registry: ExecutorRegistry) -> None:
        self._registry = registry

    def run(self, task: TaskRequest, strategy: ExecutionStrategy) -> WorkRun:
        """Execute one attempt via the strategy's executor."""
        run = WorkRun(task=task)
        attempt = run.start_attempt()
        executor = self._registry.dispatch(strategy)  # UnregisteredStrategy if absent

        def candidate_complete() -> None:
            # An executor may *signal* completion; it cannot *close* the run.
            attempt.status = TaskStatus.CANDIDATE_COMPLETE
            run.status = TaskStatus.CANDIDATE_COMPLETE

        status = executor.execute(task, candidate_complete)
        if run.status is not TaskStatus.CANDIDATE_COMPLETE:
            run.status = status
        return run

    def close(self, run: WorkRun, checks: list[StateCheck]) -> VerificationManifest:
        """Close a governed run. Requires candidate completion first, then
        sealing a manifest — self-report alone can never close a run."""
        if run.status is not TaskStatus.CANDIDATE_COMPLETE:
            raise CandidateCompletionOnly(
                f"cannot verify run in status {run.status.value}"
            )
        manifest = VerificationManifest.seal(run.workrun_id, checks)
        run.status = TaskStatus.VERIFIED
        return manifest


__all__ = [
    "WorkRunEngine",
    "ExecutorRegistry",
    "ExecutionStrategy",
    "UnregisteredStrategy",
]
