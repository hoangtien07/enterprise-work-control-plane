"""Kernel ontology per REBUILD_THESIS_V1.

TaskRequest is the universal root. An Outcome is a *TaskMode*, not an
entity — an exploratory task (chat, research) is a first-class task too.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from enum import Enum


class TaskMode(Enum):
    """How much governance the task runs under — agentic-ness is a dial."""

    EXPLORATORY = "exploratory"  # research/Q&A — no governed outcome
    GOVERNED_WORKFLOW = "governed_workflow"  # run a defined workflow
    GOVERNED_OUTCOME = "governed_outcome"  # must produce a verified outcome


class TaskStatus(Enum):
    RECEIVED = "received"
    RUNNING = "running"
    AWAITING_APPROVAL = "awaiting_approval"
    CANDIDATE_COMPLETE = "candidate_complete"  # attempt says done — not verified
    VERIFIED = "verified"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass(frozen=True)
class TaskRequest:
    """Root entity: a user's request for work, whatever the mode."""

    intent: str
    mode: TaskMode = TaskMode.EXPLORATORY
    outcome_type: str | None = None  # registry key; only for GOVERNED_* modes
    context: dict = field(default_factory=dict)
    task_id: str = field(default_factory=lambda: f"task-{uuid.uuid4().hex[:12]}")

    def __post_init__(self) -> None:
        if self.mode is TaskMode.GOVERNED_OUTCOME and not self.outcome_type:
            raise ValueError("GOVERNED_OUTCOME requires outcome_type from registry")


@dataclass
class Attempt:
    """One execution try inside a WorkRun. Retries are new attempts."""

    attempt_id: str
    seq: int
    status: TaskStatus = TaskStatus.RUNNING


@dataclass
class WorkRun:
    """Canonical execution container for a TaskRequest across attempts."""

    task: TaskRequest
    workrun_id: str = field(default_factory=lambda: f"wr-{uuid.uuid4().hex[:12]}")
    status: TaskStatus = TaskStatus.RECEIVED
    attempts: list[Attempt] = field(default_factory=list)

    def start_attempt(self) -> Attempt:
        attempt = Attempt(
            attempt_id=f"att-{uuid.uuid4().hex[:12]}",
            seq=len(self.attempts) + 1,
        )
        self.attempts.append(attempt)
        self.status = TaskStatus.RUNNING
        return attempt


@dataclass(frozen=True)
class Deliverable:
    """Content-addressed artifact produced by an attempt."""

    deliverable_id: str
    sha256: str
    kind: str  # e.g. "document", "record_change", "report"
    uri: str | None = None
