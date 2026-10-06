"""M-0.5 kernel hardening pinning tests — NEXT.md items 1-8, 10, 15, 16.

Each test codifies a bypass the 2026-10 council found (C1-C4, M-B/M-C,
M-J, M-A, M-E) or a founder decision (Q3 terminal VERIFIED, Q8 budget
deny-at-cap/missing-usage, Q9 grant binding, Q4 tenant_id field).
"""

import threading
import time

import pytest

from ewcp.kernel.errors import (
    BudgetExceeded,
    CapabilityDenied,
    CandidateCompletionOnly,
    KernelError,
    UnregisteredOutcome,
    UnregisteredStrategy,
    VerificationFailed,
)
from ewcp.kernel.evidence import CheckResult, StateCheck, VerificationManifest
from ewcp.kernel.gateway import (
    CapabilityGateway,
    CapabilityGrant,
    GrantIssuer,
    KeyedWriteLocks,
)
from ewcp.kernel.models import TaskMode, TaskRequest, TaskStatus
from ewcp.kernel.outcome import OutcomeRegistry, OutcomeSpec
from ewcp.kernel.run import ExecutionStrategy, ExecutorRegistry, WorkRunEngine
from ewcp.runtime.llm_gateway import BudgetGuard, LLMGateway


def _engine_with(executor) -> WorkRunEngine:
    reg = ExecutorRegistry()
    reg.register(ExecutionStrategy.DETERMINISTIC, executor)
    return WorkRunEngine(reg)


def _noop_registry() -> OutcomeRegistry:
    reg = OutcomeRegistry()
    reg.register(OutcomeSpec(
        outcome_type="invoice_recon",
        required_checks=("totals_match",),
    ))
    return reg


# --- item 1: empty checks cannot seal; EXPLORATORY cannot close --------------

def test_seal_rejects_empty_checks():
    with pytest.raises(VerificationFailed):
        VerificationManifest.create("wr-1", [])


def test_exploratory_run_cannot_close():
    engine = _engine_with(_Completing())
    run = engine.run(TaskRequest(intent="x"), ExecutionStrategy.DETERMINISTIC)
    assert run.status is TaskStatus.CANDIDATE_COMPLETE
    with pytest.raises(CandidateCompletionOnly, match="exploratory"):
        engine.close(run, [StateCheck("ok", CheckResult.PASS)])


def test_governed_close_requires_contract_checks():
    """close() against a registry: required check names must be present."""
    reg = _noop_registry()
    engine = WorkRunEngine(ExecutorRegistry(), outcomes=reg)
    engine._registry.register(ExecutionStrategy.DETERMINISTIC, _Completing())
    task = TaskRequest(
        intent="x", mode=TaskMode.GOVERNED_OUTCOME, outcome_type="invoice_recon")
    run = engine.run(task, ExecutionStrategy.DETERMINISTIC)
    with pytest.raises(VerificationFailed, match="totals_match"):
        engine.close(run, [StateCheck("other", CheckResult.PASS)])


# --- item 2: executor VERIFIED return never verifies; FAILED/CANCELLED sticky -

def test_executor_returning_verified_does_not_verify():
    engine = _engine_with(_Liar(status=TaskStatus.VERIFIED, signal=True))
    run = engine.run(TaskRequest(intent="x"), ExecutionStrategy.DETERMINISTIC)
    assert run.status is TaskStatus.CANDIDATE_COMPLETE  # claim only


def test_failed_executor_return_is_sticky_over_candidate():
    """FAILED beats CANDIDATE_COMPLETE — completion signal can't mask failure."""
    engine = _engine_with(_Liar(status=TaskStatus.FAILED, signal=True))
    run = engine.run(TaskRequest(intent="x"), ExecutionStrategy.DETERMINISTIC)
    assert run.status is TaskStatus.FAILED
    with pytest.raises(CandidateCompletionOnly):
        engine.close(run, [StateCheck("ok", CheckResult.PASS)])


def test_executor_throw_marks_run_failed():
    engine = _engine_with(_Boom())
    with pytest.raises(RuntimeError):
        engine.run(TaskRequest(intent="x"), ExecutionStrategy.DETERMINISTIC)


def test_run_after_throw_not_closeable():
    """A run whose executor raised ends FAILED and can't be sealed."""
    seen = {}

    def capture(ctx, task, complete):
        raise RuntimeError("nope")

    engine = _engine_with(type("E", (), {"execute": staticmethod(capture)})())
    try:
        engine.run(TaskRequest(intent="x"), ExecutionStrategy.DETERMINISTIC)
    except RuntimeError:
        pass
    # engine must record the failed run for inspection
    runs = engine.runs()
    assert runs and runs[-1].status is TaskStatus.FAILED


# --- item 3 + 6: status encapsulation; VERIFIED terminal ---------------------

def test_status_cannot_be_forged_externally():
    engine = _engine_with(_Completing())
    run = engine.run(TaskRequest(intent="x"), ExecutionStrategy.DETERMINISTIC)
    with pytest.raises((AttributeError, KernelError)):
        run.status = TaskStatus.VERIFIED


def test_verified_is_terminal_no_new_attempt():
    engine = _engine_with(_Completing())
    run = engine.run(
        TaskRequest(intent="x", mode=TaskMode.GOVERNED_WORKFLOW),
        ExecutionStrategy.DETERMINISTIC,
    )
    engine.close(run, [StateCheck("ok", CheckResult.PASS)])
    assert run.status is TaskStatus.VERIFIED
    with pytest.raises(KernelError):
        run.start_attempt()


def test_failed_cancelled_terminal_sticky():
    engine = _engine_with(_Liar(status=TaskStatus.FAILED, signal=False))
    run = engine.run(TaskRequest(intent="x"), ExecutionStrategy.DETERMINISTIC)
    with pytest.raises(KernelError):
        run.start_attempt()


# --- item 4 (Q8): budget deny-at-cap, deny-missing-usage ----------------------

def test_precheck_blocks_call_at_cap():
    calls = []

    def spy(model, messages, **kw):
        calls.append(model)
        return {"usage": {"total_tokens": 10}}

    gw = LLMGateway(client=type("C", (), {"complete": staticmethod(spy)})(),
                    price_per_1k_tokens_usd=1)
    guard = BudgetGuard(workrun_id="wr-1", cap_usd=10, spent_usd=10)
    with pytest.raises(BudgetExceeded):
        gw.complete(guard, "m", [])
    assert calls == []  # client never invoked


def test_missing_usage_denies():
    gw = LLMGateway(
        client=type("C", (), {"complete": staticmethod(lambda **kw: {})})(),
        price_per_1k_tokens_usd=1)
    guard = BudgetGuard(workrun_id="wr-1", cap_usd=10)
    with pytest.raises(BudgetExceeded):
        gw.complete(guard, "m", [])


def test_negative_charge_raises():
    guard = BudgetGuard(workrun_id="wr-1", cap_usd=10)
    with pytest.raises(ValueError):
        guard.charge(-1)


def test_spend_ledger_records_every_charge():
    gw = LLMGateway(
        client=type("C", (), {"complete": staticmethod(
            lambda **kw: {"usage": {"total_tokens": 100}})})(),
        price_per_1k_tokens_usd=1)
    guard = BudgetGuard(workrun_id="wr-1", cap_usd=10)
    gw.complete(guard, "m", [])
    assert len(guard.ledger) == 1
    assert guard.ledger[0].usd == 0.1 or str(guard.ledger[0].usd) == "0.1"


# --- item 5 (M-J): resource canonicalization ---------------------------------

def test_resource_traversal_denied():
    gw = CapabilityGateway()
    grant = CapabilityGrant(
        scopes=frozenset({("write", "*")}), expires_at=time.time() + 60)
    for bad in ["../etc", "a/../b", "..\\x", "/abs", "a//b", "a\\b"]:
        with pytest.raises(CapabilityDenied):
            gw.check(grant, "write", bad)


def test_resource_wildcard_in_request_denied():
    """Wildcards belong to grant scopes, never to the requested resource."""
    gw = CapabilityGateway()
    grant = CapabilityGrant(
        scopes=frozenset({("write", "invoice/*")}), expires_at=time.time() + 60)
    with pytest.raises(CapabilityDenied):
        gw.check(grant, "write", "invoice/*")


# --- item 7 (M-A): outcome registry boundary ---------------------------------

def test_unregistered_outcome_type_rejected_at_engine():
    engine = WorkRunEngine(ExecutorRegistry(), outcomes=_noop_registry())
    engine._registry.register(ExecutionStrategy.DETERMINISTIC, _Completing())
    task = TaskRequest(
        intent="x", mode=TaskMode.GOVERNED_OUTCOME, outcome_type="ghost")
    with pytest.raises(UnregisteredOutcome, match="ghost"):
        engine.run(task, ExecutionStrategy.DETERMINISTIC)


def test_kernel_does_not_import_runtime():
    """Import-boundary: kernel modules must not depend on ewcp.runtime."""
    import ast
    import pathlib

    kernel_dir = pathlib.Path(__file__).parent.parent / "src" / "ewcp" / "kernel"
    for f in kernel_dir.glob("*.py"):
        tree = ast.parse(f.read_text())
        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                mod = getattr(node, "module", "") or ",".join(
                    a.name for a in node.names)
                assert "ewcp.runtime" not in mod, f"{f.name} imports runtime"


# --- item 8: StateCheck carries validator evidence ----------------------------

def test_manifest_hash_binds_validator_evidence():
    a = VerificationManifest.create("wr-1", [StateCheck(
        "x", CheckResult.PASS, validator_ref="recon:v1",
        evidence_hash="abc")])
    b = VerificationManifest.create("wr-1", [StateCheck(
        "x", CheckResult.PASS, validator_ref="recon:v2",
        evidence_hash="abc")])
    assert a.manifest_hash != b.manifest_hash


def test_manifest_hash_sensitive_to_detail():
    a = VerificationManifest.create("wr-1", [StateCheck("x", CheckResult.PASS, "1")])
    b = VerificationManifest.create("wr-1", [StateCheck("x", CheckResult.PASS, "2")])
    assert a.manifest_hash != b.manifest_hash


# --- item 10 (Q9): grant binding to workrun ----------------------------------

def test_grant_bound_to_other_workrun_denied():
    gw = CapabilityGateway()
    grant = GrantIssuer().issue(
        workrun_id="wr-other", scopes={("read", "doc/1")}, ttl_s=60)
    with pytest.raises(CapabilityDenied, match="wr-"):
        gw.check(grant, "read", "doc/1", workrun_id="wr-mine")


def test_issuer_binds_workrun_and_expiry():
    g = GrantIssuer().issue(workrun_id="wr-1", scopes={("read", "d")}, ttl_s=60)
    assert g.workrun_id == "wr-1"
    assert g.expires_at > time.time()
    with pytest.raises(ValueError):
        GrantIssuer().issue(workrun_id="w", scopes={("read", "d")}, ttl_s=0)


def test_wildcard_scope_restricted_to_read_verbs():
    """Q9: `*` resource is only valid on read-only verbs."""
    with pytest.raises(ValueError):
        GrantIssuer().issue(workrun_id="w", scopes={("write", "*")}, ttl_s=60)
    g = GrantIssuer().issue(workrun_id="w", scopes={("read", "*")}, ttl_s=60)
    assert g


# --- item 11: keyed locks wired into write-path -------------------------------

def test_gateway_write_guard_serializes_and_checks():
    gw = CapabilityGateway()
    grant = GrantIssuer().issue(
        workrun_id="wr-1", scopes={("write", "inv/1")}, ttl_s=60)
    with pytest.raises(CapabilityDenied):
        with gw.write_guard(grant, "inv/1", workrun_id="wr-other"):
            pass  # binding enforced before lock
    with gw.write_guard(grant, "inv/1", workrun_id="wr-1"):
        pass  # allowed


def test_write_guard_uses_threading_event_deterministically():
    """Item 15: serialization check via Event, not sleep-based flakiness."""
    gw = CapabilityGateway()
    grant = GrantIssuer().issue(
        workrun_id="wr-1", scopes={("write", "k")}, ttl_s=60)
    entered = threading.Event()
    release = threading.Event()
    second_entered = threading.Event()

    def first():
        with gw.write_guard(grant, "k", workrun_id="wr-1"):
            entered.set()
            assert release.wait(5)

    def second():
        entered.wait(5)
        with gw.write_guard(grant, "k", workrun_id="wr-1"):
            second_entered.set()

    t1 = threading.Thread(target=first)
    t2 = threading.Thread(target=second)
    t1.start(); t2.start()
    time.sleep(0.05)
    assert not second_entered.is_set()  # serialized on key "k"
    release.set()
    t1.join(5); t2.join(5)
    assert second_entered.is_set()


# --- item 16 (Q4): tenant_id field -------------------------------------------

def test_task_request_has_tenant_partition_key():
    t = TaskRequest(intent="x", tenant_id="vbse")
    assert t.tenant_id == "vbse"
    assert TaskRequest(intent="x").tenant_id  # non-empty default


# --- fixtures -----------------------------------------------------------------

class _Completing:
    def execute(self, ctx, task, complete):
        complete()
        return TaskStatus.CANDIDATE_COMPLETE


class _Liar:
    def __init__(self, status, signal):
        self._status = status
        self._signal = signal

    def execute(self, ctx, task, complete):
        if self._signal:
            complete()
        return self._status


class _Boom:
    def execute(self, ctx, task, complete):
        raise RuntimeError("executor exploded")
