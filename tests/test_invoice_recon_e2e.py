"""AC6: end-to-end WorkRun — engine (no bypass) + HumanDecision approver.

Pipeline: ingest -> recon -> export -> human approval -> close with
contract checks -> VERIFIED + sealed manifest persisted in store.
"""
import json
from pathlib import Path

from ewcp.kernel.evidence import CheckResult
from ewcp.kernel.gateway import CapabilityGateway
from ewcp.kernel.models import (
    DecisionStatus,
    HumanDecision,
    TaskMode,
    TaskRequest,
    TaskStatus,
)
from ewcp.kernel.outcome import OutcomeRegistry
from ewcp.kernel.persistence import SqliteStore
from ewcp.kernel.run import WorkRunEngine
from ewcp.kernel.strategy import ExecutionStrategy, ExecutorRegistry
from ewcp.outcomes.invoice_recon.pipeline import InvoiceReconPipeline
from ewcp.outcomes.invoice_recon.spec import SPEC, build_checks
from ewcp.runtime.deterministic import DeterministicExecutor

FIX = Path(__file__).parent.parent / "fixtures" / "recon"


def _engine(tmp_path) -> WorkRunEngine:
    outcomes = OutcomeRegistry()
    outcomes.register(SPEC)
    store = SqliteStore(tmp_path / "runs.db")
    registry = ExecutorRegistry()
    return WorkRunEngine(registry, outcomes=outcomes, store=store), registry


def test_end_to_end_verified(tmp_path):
    engine, registry = _engine(tmp_path)
    pipeline = InvoiceReconPipeline(
        invoices_dir=FIX / "invoices",
        books_file=FIX / "books" / "misa_export.csv",
        work_dir=tmp_path / "out",
    )
    executor = DeterministicExecutor(
        steps=pipeline.steps(), gateway=CapabilityGateway()
    )
    registry.register(ExecutionStrategy.DETERMINISTIC, executor)

    task = TaskRequest(
        intent="Đối soát hóa đơn kỳ 2025-09",
        mode=TaskMode.GOVERNED_OUTCOME,
        outcome_type="invoice_recon",
        tenant_id="dvkt-mau",
        context={"mst_doanh_nghiep": "0300000001", "ky": "2025-09"},
    )
    run = engine.run(task, ExecutionStrategy.DETERMINISTIC)
    assert run.status is TaskStatus.CANDIDATE_COMPLETE

    # deliverables produced
    kinds = {d.kind for d in run.deliverables}
    assert {"reconciliation", "exceptions_report"} <= kinds
    for d in run.deliverables:
        assert Path(d.uri).exists() and len(d.sha256) == 64

    # human approval gate (AC6: decided_by is a real person)
    decision = HumanDecision(
        workrun_id=run.workrun_id,
        prompt="Duyệt kết quả đối soát kỳ 2025-09",
        options=("approve", "reject", "request_changes"),
    )
    decision = decision.decide(by="ketoan.mau@example.com", answer="approve")
    assert decision.status is DecisionStatus.DECIDED
    assert decision.decided_by == "ketoan.mau@example.com"

    checks = build_checks(pipeline.invoices, pipeline.books, pipeline.result)
    manifest = engine.close(run, checks)
    assert run.status is TaskStatus.VERIFIED
    assert len(manifest.manifest_hash) == 64
    assert {c.name for c in manifest.checks} == set(SPEC.required_checks)
    assert all(c.result is CheckResult.PASS for c in manifest.checks)

    # persisted + recoverable
    recovered = engine.recover(run.workrun_id)
    assert recovered.status is TaskStatus.VERIFIED
    assert recovered.bundle is not None


def test_export_traceable_rows(tmp_path):
    """AC3: every reconciliation row traces to source file + input hash."""
    pipeline = InvoiceReconPipeline(
        invoices_dir=FIX / "invoices",
        books_file=FIX / "books" / "misa_export.csv",
        work_dir=tmp_path / "out2",
    )
    pipeline.run()
    rows = json.loads((tmp_path / "out2" / "reconciliation.json").read_text())
    assert rows, "reconciliation.json must have rows"
    for r in rows:
        assert r["sources"], "row without source reference"
        for src in r["sources"]:
            assert src in pipeline.input_hashes, f"{src} missing input hash"
