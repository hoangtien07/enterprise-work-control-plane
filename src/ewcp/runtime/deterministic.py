"""DETERMINISTIC executor — the M-0 default strategy.

Runs a fixed sequence of steps with no model involved. Steps produce
their own evidence; every side-effecting step must hold a capability
grant (prevention > proof) minted by the kernel for THIS attempt —
the executor no longer accepts a caller-supplied grant.
"""

from __future__ import annotations

import inspect
from typing import Callable, Protocol

from ewcp.kernel.gateway import CapabilityGateway
from ewcp.kernel.models import TaskRequest, TaskStatus
from ewcp.kernel.strategy import ExecutionContext

StepFn = Callable[[TaskRequest], None]


class Step(Protocol):
    """A deterministic step: name, required capability (if any), and work."""

    name: str
    requires: tuple[str, str] | None  # (verb, resource) checked at gateway

    def run(self, task: TaskRequest) -> None: ...


class DeterministicExecutor:
    def __init__(self, steps: list[Step], gateway: CapabilityGateway) -> None:
        self._steps = steps
        self._gateway = gateway

    def required_scopes(self, task: TaskRequest) -> set[tuple[str, str]]:
        """The engine mints the attempt's grant from the steps' declared
        capability requirements — the pack's own step list IS the scope
        set."""
        return {s.requires for s in self._steps if s.requires is not None}

    def execute(
        self,
        ctx: ExecutionContext,
        task: TaskRequest,
        complete: Callable[[], None],
    ) -> TaskStatus:
        for step in self._steps:
            if step.requires is not None:
                verb, resource = step.requires
                # the grant is bound to (workrun, attempt, tenant) —
                # kernel-minted identity, never the task_id
                self._gateway.check(
                    ctx.grant,
                    verb,
                    resource,
                    workrun_id=ctx.workrun_id,
                    attempt_id=ctx.attempt_id,
                    tenant_id=ctx.tenant_id,
                )  # fail-closed
            step.run(task)
        # Steps declare artifacts they produced via an optional `deliverables`
        # attribute — collected here so the engine can bind them to the run.
        deliverables = tuple(
            d for s in self._steps for d in getattr(s, "deliverables", ())
        )
        if len(inspect.signature(complete).parameters) == 0:
            complete()  # bare signal stub (tests, simple callers)
        else:
            complete(deliverables=deliverables)
        return TaskStatus.CANDIDATE_COMPLETE
