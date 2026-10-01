"""Invariant 1: TaskRequest is the universal root; Outcome is a TaskMode."""

import pytest

from ewcp.kernel.models import TaskMode, TaskRequest


def test_exploratory_task_needs_no_outcome():
    task = TaskRequest(intent="summarize this contract")
    assert task.mode is TaskMode.EXPLORATORY
    assert task.outcome_type is None


def test_governed_outcome_requires_outcome_type():
    with pytest.raises(ValueError, match="outcome_type"):
        TaskRequest(intent="reconcile invoices", mode=TaskMode.GOVERNED_OUTCOME)


def test_governed_outcome_with_registry_key_ok():
    task = TaskRequest(
        intent="reconcile invoices",
        mode=TaskMode.GOVERNED_OUTCOME,
        outcome_type="invoice-reconciliation",
    )
    assert task.outcome_type == "invoice-reconciliation"


def test_governed_workflow_runs_without_outcome_type():
    task = TaskRequest(intent="run monthly close", mode=TaskMode.GOVERNED_WORKFLOW)
    assert task.mode is TaskMode.GOVERNED_WORKFLOW


def test_task_ids_are_unique():
    assert TaskRequest(intent="a").task_id != TaskRequest(intent="a").task_id
