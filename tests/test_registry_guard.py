"""Registry guard + general dispatch (spec 005 §2.2 + AC7).

"general" is reserved — the kernel builds its spec; nothing may
register an outcome under that name (or any "__"-prefixed name —
internal namespace). An unregistered FOUNDATION_AGENT executor fails
loudly with UnregisteredStrategy, never a silent fallback.
"""

from __future__ import annotations

import pytest

from ewcp.kernel.errors import KernelError, UnregisteredStrategy
from ewcp.kernel.models import TaskMode, TaskRequest
from ewcp.kernel.outcome import GENERAL_OUTCOME_TYPE, OutcomeRegistry, OutcomeSpec
from ewcp.kernel.persistence import SqliteStore
from ewcp.kernel.run import WorkRunEngine
from ewcp.kernel.strategy import ExecutionStrategy, ExecutorRegistry


class TestReservedNames:
    def test_general_outcome_type_constant(self):
        assert GENERAL_OUTCOME_TYPE == "general"

    def test_register_general_rejected(self):
        reg = OutcomeRegistry()
        with pytest.raises(KernelError):
            reg.register(OutcomeSpec(outcome_type="general"))

    def test_register_dunder_prefix_rejected(self):
        reg = OutcomeRegistry()
        with pytest.raises(KernelError):
            reg.register(OutcomeSpec(outcome_type="__internal"))

    def test_register_normal_ok(self):
        reg = OutcomeRegistry()
        reg.register(OutcomeSpec(outcome_type="pack_x"))
        assert "pack_x" in reg

    def test_registry_get_general_builds_spec(self, tmp_path):
        # general is not "registered" — the engine resolves it through
        # the store-bound factory instead
        store = SqliteStore(tmp_path / "s.db")
        engine = WorkRunEngine(ExecutorRegistry(), outcomes=None, store=store)
        spec = engine._require_outcome("general", "wr-1")
        assert spec.outcome_type == "general"


class TestDispatch:
    def test_unregistered_executor_raises(self, tmp_path):
        # FOUNDATION_AGENT has no executor in the registry — dispatch
        # must raise UnregisteredStrategy (AC7)
        store = SqliteStore(tmp_path / "s.db")
        engine = WorkRunEngine(ExecutorRegistry(), outcomes=None, store=store)
        task = TaskRequest(
            intent="scan folder",
            mode=TaskMode.GOVERNED_OUTCOME,
            outcome_type="general",
            tenant_id="demo",
        )
        with pytest.raises(UnregisteredStrategy):
            engine.run(task, ExecutionStrategy.FOUNDATION_AGENT)

    def test_run_persists_nothing_on_dispatch_failure(self, tmp_path):
        # boundary check passes (spec resolves) — the raise is the
        # unregistered executor BEFORE any persist
        store = SqliteStore(tmp_path / "s.db")
        engine = WorkRunEngine(ExecutorRegistry(), outcomes=None, store=store)
        task = TaskRequest(
            intent="do stuff",
            mode=TaskMode.GOVERNED_OUTCOME,
            outcome_type="general",
            tenant_id="demo",
        )
        with pytest.raises(UnregisteredStrategy):
            engine.run(task, ExecutionStrategy.FOUNDATION_AGENT)
        assert engine.runs() == []
