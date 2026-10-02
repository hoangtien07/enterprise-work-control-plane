"""M-1 intake API — governed WorkRuns over HTTP.

Endpoints:
  POST   /outcomes/invoice_recon/run   upload invoices zip + books csv -> run
  GET    /workruns                   list runs (tenant-scoped)
  GET    /workruns/{id}              run status + deliverables + ingest errors
  GET    /workruns/{id}/deliverables/{did}  download a produced artifact
  POST   /workruns/{id}/decisions    human approval -> close -> manifest
  GET    /workruns/{id}/manifest     sealed manifest once VERIFIED
  DELETE /workruns/{id}              retention delete (run + artifacts)

P0 demo hardening (demo-council-2026-10):
- Tenant auth: when `tenant_keys` (api_key -> tenant_id) is configured,
  every endpoint derives the tenant from `X-Api-Key` — a claimed
  tenant_id can never cross tenants (IDOR closed). With no keys the app
  runs dev-mode: callers claim `tenant_id` as before.
- Upload caps: per-file byte caps + zip entry count + total uncompressed
  size (zip-bomb). Violations -> 413.
- Rate limit: slowapi per api-key (fallback client IP).
- Async execution: engine.run is dispatched on a worker thread so the
  event loop is never blocked by ingest/recon CPU work. (Full
  202-persist-before-dispatch is kernel-council cluster 3 — deferred.)
- ingest_errors/skipped are persisted per run (run_summary.json) and
  surfaced on run views — failures are visible, not silent.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import shutil
import time
import zipfile
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware
from slowapi.util import get_remote_address
from starlette.concurrency import run_in_threadpool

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
# headroom for multipart boundaries/headers when pre-checking Content-Length
_MULTIPART_OVERHEAD = 1024 * 1024


class DecisionIn(BaseModel):
    decided_by: str
    answer: str  # approve | reject | request_changes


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


def _tenant_keys_from_env() -> dict[str, str]:
    """`EWCP_TENANT_KEYS` as JSON {"api_key": "tenant_id"} or a
    comma-separated "key:tenant" list."""
    raw = os.environ.get("EWCP_TENANT_KEYS", "").strip()
    if not raw:
        return {}
    if raw.startswith("{"):
        return dict(json.loads(raw))
    return {
        k.strip(): t.strip()
        for k, t in (pair.split(":", 1) for pair in raw.split(","))
    }


def create_app(
    store_dir: Path | str = "var/ewcp",
    work_dir: Path | str = "var/work",
    *,
    tenant_keys: dict[str, str] | None = None,
    rate_limit: str = "240/minute",
    run_rate_limit: str = "30/minute",
    max_zip_bytes: int = 50 * 1024 * 1024,
    max_books_bytes: int = 10 * 1024 * 1024,
    max_zip_entries: int = 1000,
    max_unpacked_bytes: int = 200 * 1024 * 1024,
    retention_days: int | None = None,
    require_auth: bool | None = None,
) -> FastAPI:
    store_dir = Path(store_dir)
    work_dir = Path(work_dir)
    store_dir.mkdir(parents=True, exist_ok=True)
    store = SqliteStore(store_dir / "runs.db")
    if tenant_keys is None:
        tenant_keys = _tenant_keys_from_env()
    if require_auth is None:
        require_auth = os.environ.get("EWCP_REQUIRE_AUTH", "").lower() in {
            "1", "true", "yes",
        }
    if require_auth and not tenant_keys:
        # a keyed deploy with a forgotten env would silently run fully
        # open — refuse to boot instead
        raise RuntimeError(
            "require_auth is set but no tenant keys are configured"
        )
    if retention_days is None:
        retention_days = int(os.environ.get("EWCP_RETENTION_DAYS", "30"))

    outcomes = OutcomeRegistry()
    outcomes.register(SPEC)
    engine = WorkRunEngine(
        ExecutorRegistry(), outcomes=outcomes, store=store
    )

    app = FastAPI(title="EWCP intake", version="0.2")
    # pipelines hold ingest/recon context needed to build close() checks;
    # when absent (restart) decide() rebuilds it from the persisted inputs.
    app.state.pipelines = {}

    # key_func param must be named `request` — slowapi inspects the
    # signature to decide whether to pass it. Only *valid* keys get a
    # per-key bucket — bogus/rotating keys share the client-IP bucket,
    # so they can't mint fresh quotas to brute-force or bypass limits.
    limiter = Limiter(
        key_func=lambda request: (
            request.headers.get("x-api-key")
            if request.headers.get("x-api-key") in tenant_keys
            else get_remote_address(request)
        ),
        default_limits=[rate_limit],
    )
    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
    app.add_middleware(SlowAPIMiddleware)

    @app.get("/", include_in_schema=False)
    def index():
        return FileResponse(
            Path(__file__).parent / "static" / "index.html"
        )

    def _auth_tenant(request: Request) -> str | None:
        """Authenticated tenant from X-Api-Key; None in dev mode (no keys
        configured) where callers claim tenant_id themselves."""
        if not tenant_keys:
            return None
        tenant = tenant_keys.get(request.headers.get("x-api-key", ""))
        if tenant is None:
            raise HTTPException(401, "missing or invalid X-Api-Key")
        return tenant

    def _load_scoped(workrun_id: str, request: Request):
        """Load a run, hiding cross-tenant existence behind 404."""
        try:
            run = store.load_run(workrun_id)
        except Exception:
            raise HTTPException(404, f"unknown workrun {workrun_id}")
        tenant = _auth_tenant(request)
        if tenant is not None and run.task.tenant_id != tenant:
            raise HTTPException(404, f"unknown workrun {workrun_id}")
        return run

    def _summary_path(task_id: str) -> Path:
        return work_dir / task_id / "run_summary.json"

    def _write_summary(task_id: str, pipeline: InvoiceReconPipeline) -> None:
        """Persist ingest outcome so errors/skipped survive restarts and
        are visible on the run view."""
        p = _summary_path(task_id)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(
            json.dumps(
                {
                    "ingest_errors": pipeline.ingest_errors,
                    "skipped": pipeline.skipped,
                    "n_invoices": len(pipeline.invoices),
                    "n_book_rows": len(pipeline.books),
                },
                ensure_ascii=False,
            )
        )

    def _run_view(run) -> dict:
        view = {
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
            "ingest_errors": [],
            "skipped": [],
        }
        decided = next(
            (
                d
                for d in store.list_decisions(run.workrun_id)
                if d.status is DecisionStatus.DECIDED
            ),
            None,
        )
        if decided is not None:
            view["decision"] = {
                "answer": decided.answer,
                "decided_by": decided.decided_by,
            }
        p = _summary_path(run.task.task_id)
        if p.is_file():
            try:
                summary = json.loads(p.read_text())
                view["ingest_errors"] = summary.get("ingest_errors", [])
                view["skipped"] = summary.get("skipped", [])
                view["counts"] = {
                    "invoices": summary.get("n_invoices", 0),
                    "book_rows": summary.get("n_book_rows", 0),
                }
            except (OSError, json.JSONDecodeError):
                pass
        if run.status is TaskStatus.FAILED and run.receipt is not None:
            throws = [
                e for e in run.receipt.events if e.get("type") == "throw"
            ]
            if throws:
                view["error"] = throws[-1].get("error")
        return view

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
    @limiter.limit(run_rate_limit)
    async def run_invoice_recon(
        request: Request,
        tenant_id: str | None = Form(None),
        mst_doanh_nghiep: str = Form(...),
        ky: str = Form(...),
        invoices_zip: UploadFile = File(...),
        books: UploadFile = File(...),
    ):
        tenant = _auth_tenant(request) or tenant_id
        if not tenant:
            raise HTTPException(
                422, "tenant_id required when no api keys are configured"
            )
        if retention_days >= 0:
            # demo/public instances have no operator to empty the volume —
            # sweep runs past retention so uploads can never fill the disk.
            # artifacts first, rows second: a removal failure keeps the run
            # deletable on the next sweep instead of orphaning its files
            cutoff = time.time() - retention_days * 86400
            for wid, tid in store.stale_runs(cutoff):
                try:
                    shutil.rmtree(work_dir / tid)
                except FileNotFoundError:
                    pass
                except OSError:
                    continue
                store.delete_run(wid)
        # cheap pre-check before multipart parsing spools the body
        cl = request.headers.get("content-length")
        try:
            if cl is not None and int(cl) > (
                max_zip_bytes + max_books_bytes + _MULTIPART_OVERHEAD
            ):
                raise HTTPException(
                    413, "request body exceeds upload caps"
                )
        except ValueError:
            pass

        # validate everything before touching disk — a rejected upload
        # must leave no orphaned input files behind
        zbytes = await invoices_zip.read(max_zip_bytes + 1)
        if len(zbytes) > max_zip_bytes:
            raise HTTPException(
                413, f"invoices_zip exceeds {max_zip_bytes} bytes"
            )
        bbytes = await books.read(max_books_bytes + 1)
        if len(bbytes) > max_books_bytes:
            raise HTTPException(413, f"books exceeds {max_books_bytes} bytes")
        try:
            z = zipfile.ZipFile(io.BytesIO(zbytes))
        except zipfile.BadZipFile as exc:
            raise HTTPException(400, f"invoices_zip: not a zip ({exc})")
        with z:
            infos = [
                i for i in z.infolist() if not i.filename.endswith("/")
            ]
            if len(infos) > max_zip_entries:
                raise HTTPException(
                    413,
                    f"invoices_zip has {len(infos)} entries "
                    f"> cap {max_zip_entries}",
                )
            if sum(i.file_size for i in infos) > max_unpacked_bytes:
                raise HTTPException(
                    413, "invoices_zip uncompressed size exceeds cap"
                )
            doc_entries = [
                n for n in z.namelist()
                if not n.endswith("/")
                and Path(n).suffix.lower() in _DOC_SUFFIXES
            ]
            if not doc_entries:
                raise HTTPException(
                    400, "invoices_zip: no .xml/.pdf/.txt invoices inside"
                )
            # read payloads into memory before any writes — caps already
            # bound the total so the transient footprint is bounded
            payloads = [(n, z.read(n)) for n in doc_entries]

        task = TaskRequest(
            intent=f"Đối soát hóa đơn kỳ {ky}",
            mode=TaskMode.GOVERNED_OUTCOME,
            outcome_type="invoice_recon",
            tenant_id=tenant,
            context={"mst_doanh_nghiep": mst_doanh_nghiep, "ky": ky},
        )
        run_input = work_dir / task.task_id / "input"
        inv_dir = run_input / "invoices"
        inv_dir.mkdir(parents=True)
        # index-prefixed basenames — two archive entries sharing a
        # basename must not overwrite each other
        for i, (name, data) in enumerate(payloads):
            (inv_dir / f"{i:04d}-{Path(name).name}").write_bytes(data)
        books_path = run_input / "books.csv"
        books_path.write_bytes(bbytes)

        pipeline = InvoiceReconPipeline(
            inv_dir, books_path, work_dir / task.task_id / "out"
        )
        executor = DeterministicExecutor(
            steps=pipeline.steps(),
            gateway=CapabilityGateway(),
            grant=_grant(task, pipeline),
        )
        # per-request registry + engine — mutating a shared registry here
        # lets a concurrent upload replace this request's executor before
        # its engine.run dispatches (cross-wired runs/artifacts)
        req_registry = ExecutorRegistry()
        req_registry.register(ExecutionStrategy.DETERMINISTIC, executor)
        req_engine = WorkRunEngine(
            req_registry, outcomes=outcomes, store=store
        )
        try:
            # worker thread — ingest/recon CPU must not stall the loop
            run = await run_in_threadpool(
                req_engine.run, task, ExecutionStrategy.DETERMINISTIC
            )
        except Exception as exc:
            raise HTTPException(
                422, f"pipeline failed: {type(exc).__name__}: {exc}"
            )
        finally:
            _write_summary(task.task_id, pipeline)
        app.state.pipelines[run.workrun_id] = pipeline
        return _run_view(run)

    @app.get("/workruns")
    def list_runs(request: Request, tenant_id: str | None = None):
        tenant = _auth_tenant(request) or tenant_id
        if not tenant:
            raise HTTPException(
                422, "tenant_id required when no api keys are configured"
            )
        return [_run_view(r) for r in store.list_runs(tenant)]

    @app.get("/workruns/{workrun_id}")
    def get_run(workrun_id: str, request: Request):
        return _run_view(_load_scoped(workrun_id, request))

    @app.get("/workruns/{workrun_id}/deliverables/{deliverable_id}")
    def get_deliverable(
        workrun_id: str, deliverable_id: str, request: Request
    ):
        run = _load_scoped(workrun_id, request)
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
    def decide(workrun_id: str, body: DecisionIn, request: Request):
        run = _load_scoped(workrun_id, request)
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
    def manifest(workrun_id: str, request: Request):
        run = _load_scoped(workrun_id, request)
        try:
            return _manifest_view(store.load_manifest(run.workrun_id))
        except Exception:
            raise HTTPException(404, f"no manifest for workrun {workrun_id}")

    @app.delete("/workruns/{workrun_id}", status_code=204)
    def delete_run(workrun_id: str, request: Request):
        """Retention: drop the run's rows + persisted artifacts. Sealed
        manifests go with the run — deletion is a tenant action, not an
        audit escape hatch (tenant credentials are required to reach it)."""
        run = _load_scoped(workrun_id, request)
        # files first, rows second — if removal fails the run still
        # exists so the delete can be retried (no silent orphans)
        shutil.rmtree(work_dir / run.task.task_id)
        store.delete_run(workrun_id)
        app.state.pipelines.pop(workrun_id, None)
        return Response(status_code=204)

    return app


def main() -> None:  # pragma: no cover
    import uvicorn

    uvicorn.run(create_app(), host="0.0.0.0", port=8080)


__all__ = ["create_app", "main"]
