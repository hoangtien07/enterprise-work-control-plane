"""AC6: end-to-end WorkRun — engine (no bypass) + HumanDecision approver.

Pipeline: ingest -> recon -> export -> human approval -> close with
contract checks -> VERIFIED + sealed manifest persisted in store.
"""
import hashlib
import json
import time
from pathlib import Path

import pytest

from ewcp.kernel.errors import CapabilityDenied
from ewcp.kernel.evidence import CheckResult
from ewcp.kernel.gateway import CapabilityGateway, GrantIssuer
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
from ewcp.outcomes.invoice_recon.pipeline import InvoiceReconPipeline, _res
from ewcp.outcomes.invoice_recon.spec import SPEC, build_checks
from ewcp.runtime.deterministic import DeterministicExecutor

FIX = Path(__file__).parent.parent / "fixtures" / "recon"


def _engine(tmp_path) -> WorkRunEngine:
    outcomes = OutcomeRegistry()
    outcomes.register(SPEC)
    store = SqliteStore(tmp_path / "runs.db")
    registry = ExecutorRegistry()
    return WorkRunEngine(registry, outcomes=outcomes, store=store), registry


def _grant_for(task: TaskRequest, pipeline: InvoiceReconPipeline):
    return GrantIssuer().issue(
        workrun_id=task.task_id,
        scopes={
            ("read", _res(pipeline.invoices_dir)),
            ("read", _res(pipeline.books_file)),
            ("write", _res(pipeline.out_dir)),
        },
        ttl_s=300,
    )


def test_end_to_end_verified(tmp_path):
    engine, registry = _engine(tmp_path)
    task = TaskRequest(
        intent="Đối soát hóa đơn kỳ 2025-09",
        mode=TaskMode.GOVERNED_OUTCOME,
        outcome_type="invoice_recon",
        tenant_id="dvkt-mau",
        context={"mst_doanh_nghiep": "0300000001", "ky": "2025-09"},
    )
    pipeline = InvoiceReconPipeline(
        invoices_dir=FIX / "invoices",
        books_file=FIX / "books" / "misa_export.csv",
        work_dir=tmp_path / "out",
    )
    executor = DeterministicExecutor(
        steps=pipeline.steps(),
        gateway=CapabilityGateway(),
        grant=_grant_for(task, pipeline),
    )
    registry.register(ExecutionStrategy.DETERMINISTIC, executor)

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

    checks = build_checks(
        pipeline.invoices, pipeline.books, pipeline.result,
        deliverables=run.deliverables,
    )
    manifest = engine.close(run, checks)
    assert run.status is TaskStatus.VERIFIED
    assert len(manifest.manifest_hash) == 64
    assert set(SPEC.required_checks) <= {c.name for c in manifest.checks}
    assert all(c.result is CheckResult.PASS for c in manifest.checks)

    # persisted + recoverable
    recovered = engine.recover(run.workrun_id)
    assert recovered.status is TaskStatus.VERIFIED
    assert recovered.bundle is not None


def test_steps_denied_without_grant(tmp_path):
    """SEC: every capability-bearing step goes through the gateway —
    no grant, no run."""
    task = TaskRequest(intent="x")
    pipeline = InvoiceReconPipeline(
        invoices_dir=FIX / "invoices",
        books_file=FIX / "books" / "misa_export.csv",
        work_dir=tmp_path / "out",
    )
    executor = DeterministicExecutor(
        steps=pipeline.steps(), gateway=CapabilityGateway(), grant=None
    )
    with pytest.raises(CapabilityDenied):
        executor.execute(task, lambda: None)


def test_grant_bound_to_other_workrun_denied(tmp_path):
    task = TaskRequest(intent="x")
    pipeline = InvoiceReconPipeline(
        invoices_dir=FIX / "invoices",
        books_file=FIX / "books" / "misa_export.csv",
        work_dir=tmp_path / "out",
    )
    other = GrantIssuer().issue(
        workrun_id="task-notthisone",
        scopes={
            ("read", _res(pipeline.invoices_dir)),
            ("read", _res(pipeline.books_file)),
            ("write", _res(pipeline.out_dir)),
        },
        ttl_s=300,
    )
    executor = DeterministicExecutor(
        steps=pipeline.steps(),
        gateway=CapabilityGateway(),
        grant=other,
    )
    with pytest.raises(CapabilityDenied):
        executor.execute(task, lambda: None)


def test_export_traceable_rows(tmp_path):
    """AC3: every reconciliation row traces to source file + input hash."""
    pipeline = InvoiceReconPipeline(
        invoices_dir=FIX / "invoices",
        books_file=FIX / "books" / "misa_export.csv",
        work_dir=tmp_path / "out2",
    )
    pipeline.run()
    rows = json.loads((pipeline.out_dir / "reconciliation.json").read_text())
    assert rows, "reconciliation.json must have rows"
    for r in rows:
        assert r["sources"], "row without source reference"
        for src in r["sources"]:
            assert src in pipeline.input_hashes, f"{src} missing input hash"


def test_run_outputs_isolated_per_run_id(tmp_path):
    """Two runs sharing one work_dir must not clobber each other."""
    for rid in ("run-a", "run-b"):
        pipeline = InvoiceReconPipeline(
            invoices_dir=FIX / "invoices",
            books_file=FIX / "books" / "misa_export.csv",
            work_dir=tmp_path / "shared",
            run_id=rid,
        )
        pipeline.run()
    assert (tmp_path / "shared" / "run-a" / "reconciliation.json").exists()
    assert (tmp_path / "shared" / "run-b" / "reconciliation.json").exists()


def test_deliverable_integrity_catches_corruption(tmp_path):
    """A corrupted exported artifact must fail the integrity check even
    though the in-memory result is intact."""
    pipeline = InvoiceReconPipeline(
        invoices_dir=FIX / "invoices",
        books_file=FIX / "books" / "misa_export.csv",
        work_dir=tmp_path / "out3",
    )
    pipeline.run()
    js = pipeline.out_dir / "reconciliation.json"
    js.write_text('[{"status": "MATCHED", "source": "tampered",'
                  ' "sources": [], "confidence": "exact", "detail": ""}]')
    checks = build_checks(
        pipeline.invoices, pipeline.books, pipeline.result,
        deliverables=pipeline.deliverables,
    )
    integ = next(c for c in checks if c.name == "deliverable_integrity")
    assert integ.result is CheckResult.FAIL


def test_pdf_txt_ingest(tmp_path):
    """PDF-only batches load through the text-layer parser (real fixtures)."""
    inv_dir = tmp_path / "inv"
    inv_dir.mkdir()
    src = FIX / "real_anonymized" / "63947.txt"
    (inv_dir / "63947.txt").write_text(src.read_text())
    pipeline = InvoiceReconPipeline(
        invoices_dir=inv_dir,
        books_file=FIX / "books" / "misa_export.csv",
        work_dir=tmp_path / "out4",
    )
    pipeline.ingest()
    assert len(pipeline.invoices) == 1
    assert pipeline.invoices[0].total > 0


def test_sealed_evidence_includes_excluded_inputs(tmp_path):
    """The seal must attest what it dropped: a submitted invoice that
    fails parsing is quarantined — the sealed deliverables must carry an
    ingest report naming it, not just the reconciled rows."""
    inv_dir = tmp_path / "inv_corrupt"
    inv_dir.mkdir()
    for p in sorted((FIX / "invoices").glob("*.xml")):
        (inv_dir / p.name).write_bytes(p.read_bytes())
    corrupt = FIX / "demo_corrupt" / "invoices" / "inv_corrupt_006.xml"
    (inv_dir / corrupt.name).write_bytes(corrupt.read_bytes())

    engine, registry = _engine(tmp_path)
    task = TaskRequest(
        intent="Đối soát hóa đơn",
        mode=TaskMode.GOVERNED_OUTCOME,
        outcome_type="invoice_recon",
        tenant_id="t",
    )
    pipeline = InvoiceReconPipeline(
        invoices_dir=inv_dir,
        books_file=FIX / "books" / "misa_export.csv",
        work_dir=tmp_path / "out5",
    )
    registry.register(
        ExecutionStrategy.DETERMINISTIC,
        DeterministicExecutor(
            steps=pipeline.steps(),
            gateway=CapabilityGateway(),
            grant=_grant_for(task, pipeline),
        ),
    )
    run = engine.run(task, ExecutionStrategy.DETERMINISTIC)
    assert pipeline.ingest_errors, "corrupt file should be quarantined"

    d = next(x for x in run.deliverables if x.kind == "ingest_report")
    report = json.loads(Path(d.uri).read_text())
    assert any(
        "inv_corrupt_006.xml" in e for e in report["ingest_errors"]
    )
    # the seal identifies WHICH bytes were dropped, not just the error
    # text — two corrupt files producing the same parse error still
    # yield distinct reports
    q = {f["name"]: f["sha256"] for f in report["quarantined_files"]}
    assert q["inv_corrupt_006.xml"] == hashlib.sha256(
        corrupt.read_bytes()
    ).hexdigest()


def test_excluded_rows_named_in_ingest_report(tmp_path):
    """Rows the user chose to drop ('bỏ qua dòng lệch' rerun) must stay
    inside the seal — excluded_sources entries with hashes."""
    engine, registry = _engine(tmp_path)
    task = TaskRequest(
        intent="Đối soát",
        mode=TaskMode.GOVERNED_OUTCOME,
        outcome_type="invoice_recon",
        tenant_id="t",
    )
    dropped = sorted(p.name for p in (FIX / "invoices").glob("*.xml"))[-1]
    pipeline = InvoiceReconPipeline(
        invoices_dir=FIX / "invoices",
        books_file=FIX / "books" / "misa_export.csv",
        work_dir=tmp_path / "out6",
        exclude_sources=frozenset({dropped}),
    )
    registry.register(
        ExecutionStrategy.DETERMINISTIC,
        DeterministicExecutor(
            steps=pipeline.steps(),
            gateway=CapabilityGateway(),
            grant=_grant_for(task, pipeline),
        ),
    )
    run = engine.run(task, ExecutionStrategy.DETERMINISTIC)
    assert all(i.source_file != dropped for i in pipeline.invoices)

    d = next(x for x in run.deliverables if x.kind == "ingest_report")
    report = json.loads(Path(d.uri).read_text())
    exc = {
        e["name"]: e for e in report["excluded_sources"] if e["kind"] == "invoice"
    }
    assert dropped in exc and len(exc[dropped]["sha256"]) == 64
