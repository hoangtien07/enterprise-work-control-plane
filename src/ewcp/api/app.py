"""M-1 intake API — governed WorkRuns over HTTP.

Endpoints:
  POST /outcomes/invoice_recon/run   upload invoices zip + books csv -> run
  GET  /workruns                   list runs (tenant-scoped)
  GET  /workruns/{id}              run status + deliverables
  GET  /workruns/{id}/deliverables/{did}  download a produced artifact
  POST /workruns/{id}/decisions    human approval -> close -> manifest
  GET  /workruns/{id}/manifest     sealed manifest once VERIFIED

Everything stays inside the customer boundary (Q5): store + work dir on
local disk, no external calls.
"""
from __future__ import annotations

import hashlib
import io
import json
import zipfile
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel

from ewcp.kernel.evidence import (
    CheckResult,
    StateCheck,
    VerificationManifest,
)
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

_DOC_SUFFIXES = {".xml", ".pdf", ".txt"}


class DecisionIn(BaseModel):
    decided_by: str
    answer: str  # approve | reject | request_changes


def _run_view(run) -> dict:
    return {
        "workrun_id": run.workrun_id,
        "tenant_id": run.task.tenant_id,
        "outcome_type": run.task.outcome_type,
        "status": run.status.value,
        "deliverables": [
            {
                "deliverable_id": d.deliverable_id,
                "kind": d.kind,
                "sha256": d.sha256,
                "uri": d.uri,
            }
            for d in run.deliverables
        ],
    }


def _manifest_view(m: VerificationManifest) -> dict:
    return {
        "workrun_id": m.workrun_id,
        "manifest_hash": m.manifest_hash,
        "checks": [
            {
                "name": c.name,
                "result": c.result.value,
                "detail": c.detail,
                "validator_ref": c.validator_ref,
                "evidence_hash": c.evidence_hash,
            }
            for c in m.checks
        ],
    }


def _approval_check(decision: HumanDecision) -> StateCheck:
    """Bind the approver identity into the sealed manifest — a sealed
    result must name who approved it."""
    evidence = hashlib.sha256(
        json.dumps(
            {
                "decision_id": decision.decision_id,
                "workrun_id": decision.workrun_id,
                "decided_by": decision.decided_by,
                "answer": decision.answer,
                "decided_at": decision.decided_at,
            },
            sort_keys=True,
        ).encode()
    ).hexdigest()
    return StateCheck(
        name="human_approval",
        result=CheckResult.PASS,
        detail=json.dumps(
            {"decided_by": decision.decided_by, "answer": decision.answer},
            ensure_ascii=False,
        ),
        validator_ref="api:decision:v1",
        evidence_hash=evidence,
    )


def create_app(
    store_dir: Path | str = "var/ewcp",
    work_dir: Path | str = "var/work",
) -> FastAPI:
    store_dir = Path(store_dir)
    work_dir = Path(work_dir)
    store_dir.mkdir(parents=True, exist_ok=True)
    store = SqliteStore(store_dir / "runs.db")

    outcomes = OutcomeRegistry()
    outcomes.register(SPEC)
    registry = ExecutorRegistry()
    engine = WorkRunEngine(registry, outcomes=outcomes, store=store)

    app = FastAPI(title="EWCP intake", version="0.1")
    # pipelines hold ingest/recon context needed to build close() checks;
    # when absent (restart) decide() rebuilds it from the persisted inputs.
    app.state.pipelines = {}

    def _rebuild_pipeline(run) -> InvoiceReconPipeline | None:
        """Reconstruct the ingest/recon context of a candidate run from
        its persisted input dir (restart-safe recovery)."""
        run_input = work_dir / run.task.task_id / "input"
        inv_dir, books_path = run_input / "invoices", run_input / "books.csv"
        if not inv_dir.is_dir() or not books_path.is_file():
            return None
        # out_dir must equal the dir the deliverable uris point at —
        # deliverable_integrity re-hashes those exact files
        out_parent = work_dir / run.task.task_id / "out"
        run_id = (
            Path(run.deliverables[0].uri).parent.name
            if run.deliverables else None
        )
        pipeline = InvoiceReconPipeline(
            inv_dir, books_path, out_parent, run_id=run_id
        )
        pipeline.ingest()
        pipeline.recon()
        return pipeline

    def _grant(task: TaskRequest, pipeline: InvoiceReconPipeline):
        return GrantIssuer().issue(
            workrun_id=task.task_id,
            scopes={
                ("read", _res(pipeline.invoices_dir)),
                ("read", _res(pipeline.books_file)),
                ("write", _res(pipeline.out_dir)),
            },
            ttl_s=3600,
        )

    @app.post("/outcomes/invoice_recon/run")
    async def run_invoice_recon(
        tenant_id: str = Form(...),
        mst_doanh_nghiep: str = Form(...),
        ky: str = Form(...),
        invoices_zip: UploadFile = File(...),
        books: UploadFile = File(...),
    ):
        task = TaskRequest(
            intent=f"Đối soát hóa đơn kỳ {ky}",
            mode=TaskMode.GOVERNED_OUTCOME,
            outcome_type="invoice_recon",
            tenant_id=tenant_id,
            context={"mst_doanh_nghiep": mst_doanh_nghiep, "ky": ky},
        )
        run_input = work_dir / task.task_id / "input"
        inv_dir = run_input / "invoices"
        inv_dir.mkdir(parents=True)

        zbytes = await invoices_zip.read()
        try:
            with zipfile.ZipFile(io.BytesIO(zbytes)) as z:
                # index-prefixed basenames — two archive entries sharing a
                # basename must not overwrite each other
                i = 0
                for name in z.namelist():
                    if name.endswith("/"):
                        continue
                    base = Path(name).name
                    if Path(base).suffix.lower() not in _DOC_SUFFIXES:
                        continue
                    (inv_dir / f"{i:04d}-{base}").write_bytes(z.read(name))
                    i += 1
        except zipfile.BadZipFile as exc:
            raise HTTPException(400, f"invoices_zip: not a zip ({exc})")
        if not any(inv_dir.iterdir()):
            raise HTTPException(
                400, "invoices_zip: no .xml/.pdf/.txt invoices inside"
            )

        books_path = run_input / "books.csv"
        books_path.write_bytes(await books.read())

        pipeline = InvoiceReconPipeline(
            inv_dir, books_path, work_dir / task.task_id / "out"
        )
        executor = DeterministicExecutor(
            steps=pipeline.steps(),
            gateway=CapabilityGateway(),
            grant=_grant(task, pipeline),
        )
        registry.register(ExecutionStrategy.DETERMINISTIC, executor)
        try:
            run = engine.run(task, ExecutionStrategy.DETERMINISTIC)
        except Exception as exc:
            raise HTTPException(
                422, f"pipeline failed: {type(exc).__name__}: {exc}"
            )
        app.state.pipelines[run.workrun_id] = pipeline
        return _run_view(run)

    @app.get("/workruns")
    def list_runs(tenant_id: str):
        return [_run_view(r) for r in store.list_runs(tenant_id)]

    @app.get("/workruns/{workrun_id}")
    def get_run(workrun_id: str):
        try:
            run = store.load_run(workrun_id)
        except Exception:
            raise HTTPException(404, f"unknown workrun {workrun_id}")
        return _run_view(run)

    @app.get("/workruns/{workrun_id}/deliverables/{deliverable_id}")
    def get_deliverable(workrun_id: str, deliverable_id: str):
        try:
            run = store.load_run(workrun_id)
        except Exception:
            raise HTTPException(404, f"unknown workrun {workrun_id}")
        d = next(
            (x for x in run.deliverables
             if x.deliverable_id == deliverable_id),
            None,
        )
        if d is None or not d.uri:
            raise HTTPException(404, f"unknown deliverable {deliverable_id}")
        p = Path(d.uri).resolve()
        try:
            p.relative_to(work_dir.resolve())
        except ValueError:
            raise HTTPException(403, "deliverable outside work boundary")
        if not p.is_file():
            raise HTTPException(404, "deliverable file missing")
        return FileResponse(p, filename=p.name)

    @app.post("/workruns/{workrun_id}/decisions")
    def decide(workrun_id: str, body: DecisionIn):
        try:
            run = store.load_run(workrun_id)
        except Exception:
            raise HTTPException(404, f"unknown workrun {workrun_id}")
        # decisions only exist on a candidate awaiting review — terminal
        # or in-flight runs cannot accumulate decisions
        if run.status is not TaskStatus.CANDIDATE_COMPLETE:
            raise HTTPException(
                409,
                f"run is {run.status.value} — only candidate runs "
                "accept decisions",
            )
        if any(
            d.status is DecisionStatus.DECIDED
            for d in store.list_decisions(workrun_id)
        ):
            # one decided decision per run — a rejected result cannot be
            # approved unchanged; correction means a new attempt (post-M-1)
            raise HTTPException(409, "run already has a decided decision")
        try:
            decision = HumanDecision(
                workrun_id=workrun_id,
                prompt="Duyệt kết quả outcome",
                options=("approve", "reject", "request_changes"),
            ).decide(by=body.decided_by, answer=body.answer)
        except ValueError as exc:
            raise HTTPException(422, str(exc))
        store.save_decision(decision)

        if body.answer != "approve":
            # rejected/needs changes: run stays candidate, decision recorded
            return {**_run_view(run), "decision": decision.status.value}
        pipeline = app.state.pipelines.get(
            workrun_id
        ) or _rebuild_pipeline(run)
        if pipeline is None:
            raise HTTPException(
                409, "pipeline inputs not persisted — cannot rebuild"
            )
        checks = build_checks(
            pipeline.invoices,
            pipeline.books,
            pipeline.result,
            deliverables=run.deliverables,
        )
        checks.append(_approval_check(decision))
        try:
            manifest = engine.close(run, checks)
        except Exception as exc:
            raise HTTPException(422, f"close failed: {exc}")
        out = _run_view(run)
        out["manifest_hash"] = manifest.manifest_hash
        return out

    @app.get("/workruns/{workrun_id}/manifest")
    def manifest(workrun_id: str):
        try:
            return _manifest_view(store.load_manifest(workrun_id))
        except Exception:
            raise HTTPException(404, f"no manifest for workrun {workrun_id}")

    return app


def main() -> None:  # pragma: no cover
    import uvicorn

    uvicorn.run(create_app(), host="127.0.0.1", port=8080)


__all__ = ["create_app", "main"]
