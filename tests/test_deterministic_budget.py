"""Invariant 7: LLM budget cap per WorkRun; deterministic executor honors
capability grants step-by-step."""

import time
from decimal import Decimal

import pytest

from ewcp.kernel.errors import BudgetExceeded, CapabilityDenied
from ewcp.kernel.gateway import CapabilityGateway, CapabilityGrant
from ewcp.kernel.models import TaskRequest, TaskStatus
from ewcp.kernel.strategy import ExecutionContext
from ewcp.runtime.deterministic import DeterministicExecutor
from ewcp.runtime.llm_gateway import BudgetGuard, LLMGateway


def _ctx(grant=None):
    return ExecutionContext(
        workrun_id="wr-1", attempt_id="att-1", tenant_id="t", grant=grant
    )


class _Step:
    def __init__(self, requires=None, ran=None):
        self.requires = requires
        self.name = "step"
        self._ran = ran if ran is not None else []

    def run(self, task):
        self._ran.append(self.name)


def test_step_requiring_capability_denied_without_grant():
    step = _Step(requires=("write", "invoice/1"))
    ex = DeterministicExecutor([step], CapabilityGateway())
    with pytest.raises(CapabilityDenied):
        ex.execute(_ctx(), TaskRequest(intent="x"), lambda: None)


def test_grant_scoped_step_passes():
    ran = []
    step = _Step(requires=("write", "invoice/1"), ran=ran)
    grant = CapabilityGrant(
        scopes=frozenset({("write", "invoice/1")}), expires_at=time.time() + 60
    )
    ex = DeterministicExecutor([step], CapabilityGateway())
    status = ex.execute(_ctx(grant), TaskRequest(intent="x"), lambda: None)
    assert status is TaskStatus.CANDIDATE_COMPLETE and ran == ["step"]


class _FakeClient:
    def complete(self, model, messages, **kwargs):
        return {"text": "ok", "usage": {"total_tokens": 4000}}


def test_budget_guard_denies_over_cap():
    gw = LLMGateway(_FakeClient(), price_per_1k_tokens_usd=Decimal("0.01"))
    guard = BudgetGuard(workrun_id="wr-1", cap_usd=Decimal("0.05"))
    gw.complete(guard, "m", [])  # 4k tokens -> $0.04
    assert guard.spent_usd == Decimal("0.04")
    with pytest.raises(BudgetExceeded):
        gw.complete(guard, "m", [])  # +$0.04 -> $0.08 > cap
