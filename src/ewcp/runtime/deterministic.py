"""DETERMINISTIC executor — the M-0 default strategy.

Runs a fixed sequence of steps with no model involved. Steps produce
their own evidence; every side-effecting step must hold a capability
grant (prevention > proof).
"""

from __future__ import annotations

from typing import Callable, Protocol

from ewcp.kernel.gateway import CapabilityGateway, CapabilityGrant
from ewcp.kernel.models import TaskRequest, TaskStatus

StepFn = Callable[[TaskRequest], None]


class Step(Protocol):
    """A deterministic step: name, required capability (if any), and work."""

    name: str
    requires: tuple[str, str] | None  # (verb, resource) checked at gateway

    def run(self, task: TaskRequest) -> None: ...


class DeterministicExecutor:
    def __init__(self, steps: list[Step], gateway: CapabilityGateway,
                 grant: CapabilityGrant | None = None) -> None:
        self._steps = steps
        self._gateway = gateway
        self._grant = grant

    def execute(self, task: TaskRequest, complete: Callable[[], None]) -> TaskStatus:
        for step in self._steps:
            if step.requires is not None:
                verb, resource = step.requires
                self._gateway.check(self._grant, verb, resource)  # fail-closed
            step.run(task)
        complete()
        return TaskStatus.CANDIDATE_COMPLETE
