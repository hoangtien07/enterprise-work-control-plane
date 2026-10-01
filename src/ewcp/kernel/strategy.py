"""ExecutionStrategy — the only seam that exists on day 1.

Four strategies, escalating capability and risk:

    DETERMINISTIC     — fixed steps, no model. Default for M-0.
    LLM_STEP          — single bounded model call inside a deterministic frame.
    WORKFLOW          — multi-step orchestration with model on the edges.
    FOUNDATION_AGENT  — delegate to an external agent runtime via FoundationPort.

Dispatch is a thin registry. FOUNDATION_AGENT is deliberately left
unregistered: FoundationPort is *pulled* into existence by the first real
adapter (M9 — abstraction pulled from implementations, not pushed down).
"""

from __future__ import annotations

from enum import Enum
from typing import Callable, Protocol

from .errors import UnregisteredStrategy
from .models import TaskRequest, TaskStatus


class ExecutionStrategy(Enum):
    DETERMINISTIC = "deterministic"
    LLM_STEP = "llm_step"
    WORKFLOW = "workflow"
    FOUNDATION_AGENT = "foundation_agent"


class Executor(Protocol):
    """Minimal executor contract — deliberately small until real adapters
    pull it wider."""

    def execute(self, task: TaskRequest, complete: Callable[[], None]) -> TaskStatus:
        """Run the task. Call `complete()` to signal candidate completion;
        the kernel decides whether that closes the run (verification)."""
        ...


class ExecutorRegistry:
    def __init__(self) -> None:
        self._executors: dict[ExecutionStrategy, Executor] = {}

    def register(self, strategy: ExecutionStrategy, executor: Executor) -> None:
        self._executors[strategy] = executor

    def dispatch(self, strategy: ExecutionStrategy) -> Executor:
        try:
            return self._executors[strategy]
        except KeyError:
            raise UnregisteredStrategy(
                f"no executor registered for {strategy.value} — "
                "adapters are pulled in by gate evidence, not assumed"
            ) from None
