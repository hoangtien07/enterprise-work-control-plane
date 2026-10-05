"""M-1 intake API — governed WorkRuns over HTTP.

Endpoints:
  POST   /outcomes/invoice_recon/run   upload invoices zip + books csv -> run
  GET    /workruns                   list runs (tenant-scoped)
  GET    /workruns/{id}              run status + deliverables + ingest errors
  GET    /workruns/{id}/deliverables/{did}  download a produced artifact
  POST   /workruns/{id}/decisions    human approval -> close -> manifest
  GET    /workruns/{id}/manifest     sealed manifest once VERIFIED
  GET    /workruns/{id}/evidence     evidence export (manifest + digests)
  GET    /workruns/{id}/evidence.zip evidence + deliverables as one zip
  GET    /verify/{manifest_hash}     public seal permalink (no auth)
  POST   /verify                     verify-by-them: evidence + files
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
- Reconcile-on-boot (lifespan): a run persisted as `running` means the
  last process died mid-attempt — it is closed FAILED at startup
  ('interrupted by process restart') so the UI never spins forever.
"""
from __future__ import annotations

import hashlib
import hmac
import io
import json
import os
import shutil
import time
import zipfile
from contextlib import asynccontextmanager
from dataclasses import replace
from decimal import Decimal
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware
from slowapi.util import get_remote_address
from starlette.concurrency import run_in_threadpool

from ewcp.kernel.evidence import (
    compute_seal,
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
    WorkRun,
)
from ewcp.kernel.outcome import OutcomeRegistry
from ewcp.kernel.persistence import SqliteStore
from ewcp.kernel.run import WorkRunEngine
from ewcp.kernel.strategy import ExecutionStrategy, ExecutorRegistry
from ewcp.outcomes.dossier_check.checks import CheckRowStatus
from ewcp.outcomes.dossier_check.pipeline import DossierCheckPipeline
from ewcp.outcomes.dossier_check.spec import (
    SPEC as DOSSIER_SPEC,
    build_checks as build_dossier_checks,
)
from ewcp.outcomes.invoice_recon.pipeline import InvoiceReconPipeline, _res
from ewcp.outcomes.invoice_recon.recon.match import ReconStatus
from ewcp.outcomes.invoice_recon.spec import SPEC, build_checks
from ewcp.runtime.deterministic import DeterministicExecutor
from ewcp.runtime.gemini_client import GeminiClient
from ewcp.runtime.llm_gateway import BudgetGuard, LLMGateway
from ewcp.runtime.router import route_intent

_DOC_SUFFIXES = {".xml", ".pdf", ".txt"}
# headroom for multipart boundaries/headers when pre-checking Content-Length
_MULTIPART_OVERHEAD = 1024 * 1024


class DecisionIn(BaseModel):
    decided_by: str
    answer: str  # approve | reject | request_changes, or an ask-back option
    decision_id: str | None = None  # answering a specific pending decision


def _manifest_view(m: VerificationManifest) -> dict:
    return {
        "workrun_id": m.workrun_id,
        "manifest_hash": m.manifest_hash,
        "seal": m.seal,
        "deliverables": [dict(d) for d in m.deliverables],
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
    idempotency_ttl_s: float = 24 * 3600,
    require_auth: bool | None = None,
    llm_api_key: str | None = None,
    llm_model: str = "gemini-3.5-flash",
    llm_budget_usd: float = 0.50,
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

    # HMAC key sealing manifests: without it /verify can only prove file
    # integrity, not that this service produced the manifest. Deploys
    # enforcing auth must also seal — otherwise verification is theater.
    seal_key_raw = os.environ.get("EWCP_SEAL_KEY", "").strip()
    if require_auth and not seal_key_raw:
        raise RuntimeError(
            "require_auth is set but EWCP_SEAL_KEY is missing"
        )
    seal_key = seal_key_raw.encode() if seal_key_raw else None

    outcomes = OutcomeRegistry()
    outcomes.register(SPEC)
    outcomes.register(DOSSIER_SPEC)
    engine = WorkRunEngine(
        ExecutorRegistry(), outcomes=outcomes, store=store,
        seal_key=seal_key,
    )

    # LLM intent router (spec 002): egress = intent text only, every call
    # metered through LLMGateway with a per-task budget cap (invariant 7).
    # No key → keyword fallback only; the gateway never sees file bytes.
    llm_key = llm_api_key or os.environ.get("EWCP_LLM_API_KEY")
    llm_gateway = None
    if llm_key:
        llm_gateway = LLMGateway(
            client=GeminiClient(api_key=llm_key),
            price_per_1k_tokens_usd=Decimal(
                os.environ.get("EWCP_LLM_PRICE_PER_1K", "0.0004")
            ),
            store=store,
        )
    llm_model = os.environ.get("EWCP_LLM_MODEL", llm_model)
    llm_budget = Decimal(
        os.environ.get("EWCP_LLM_BUDGET_USD", str(llm_budget_usd))
    )

    @asynccontextmanager
    async def _lifespan(_app: FastAPI):
        # reconcile-on-boot: rows still `running` belong to attempts the
        # last process took down with it — fail them before serving, so
        # the UI shows a terminal state instead of an infinite spinner.
        # Paused statuses resume via decisions/inputs — left untouched.
        engine.reconcile_interrupted()
        yield

    app = FastAPI(title="EWCP intake", version="0.2", lifespan=_lifespan)
    # pipelines hold ingest/recon context needed to build close() checks;
    # when absent (restart) decide() rebuilds it from the persisted inputs.
    app.state.pipelines = {}

    # key_func param must be named `request` — slowapi inspects the
    # signature to decide whether to pass it. Only *valid* keys get a
    # per-key bucket — bogus/rotating keys share the client-IP bucket,
    # so they can't mint fresh quotas to brute-force or bypass limits.
    def _api_key(request: Request) -> str:
        """Tenant key from X-Ewcp-Api-Key (extension contract) or the
        legacy X-Api-Key name direct clients still use."""
        return request.headers.get("x-ewcp-api-key") or request.headers.get(
            "x-api-key", ""
        )

    limiter = Limiter(
        key_func=lambda request: (
            _api_key(request)
            if _api_key(request) in tenant_keys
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
        tenant = tenant_keys.get(_api_key(request))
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
                    "skipped": getattr(pipeline, "skipped", []),
                    "n_invoices": len(getattr(pipeline, "invoices", [])),
                    "n_book_rows": len(getattr(pipeline, "books", [])),
                    "n_docs": len(getattr(pipeline, "docs", [])),
                },
                ensure_ascii=False,
            )
        )

    _STEP_LABELS = {
        "received": "Đã nhận yêu cầu",
        "running": "Đang xử lý…",
        "awaiting_input": "Chờ thêm đầu vào",
        "awaiting_approval": "Chờ phê duyệt",
        "candidate_complete": "Kết quả chờ duyệt",
        "verified": "Đã xác minh và niêm phong",
        "failed": "Lỗi",
        "cancelled": "Đã hủy",
    }

    def _run_view(run) -> dict:
        view = {
            "workrun_id": run.workrun_id,
            "tenant_id": run.task.tenant_id,
            "outcome_type": run.task.outcome_type,
            "status": run.status.value,
            "step_label": _STEP_LABELS.get(
                run.status.value, run.status.value
            ),
            "intent": run.task.intent,
            "thread_id": run.task.context.get("thread_id"),
            "pending_questions": [
                {
                    "decision_id": d.decision_id,
                    "kind": d.kind,
                    "prompt": d.prompt,
                    "options": list(d.options),
                }
                for d in store.list_pending_decisions(run.workrun_id)
            ],
            "deliverables": [
                {
                    "deliverable_id": d.deliverable_id,
                    "kind": d.kind,
                    "sha256": d.sha256,
                    "uri": d.uri,
                    "name": Path(d.uri).name if d.uri else "",
                }
                for d in run.deliverables
            ],
            "ingest_errors": [],
            "skipped": [],
        }
        decided = max(
            (
                d
                for d in store.list_decisions(run.workrun_id)
                if d.status is DecisionStatus.DECIDED
            ),
            key=lambda d: (d.decided_at or 0, d.created_at),
            default=None,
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
                    "docs": summary.get("n_docs", 0),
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

    def _read_zip_payloads(zbytes: bytes) -> list[tuple[str, bytes]]:
        """Validate caps + read invoice docs out of an uploaded zip.
        Everything stays in memory until all checks pass — a rejected
        upload leaves no orphaned input files behind."""
        if len(zbytes) > max_zip_bytes:
            raise HTTPException(
                413, f"invoices_zip exceeds {max_zip_bytes} bytes"
            )
        try:
            z = zipfile.ZipFile(io.BytesIO(zbytes))
        except zipfile.BadZipFile as exc:
            raise HTTPException(400, f"invoices_zip: not a zip ({exc})")
        with z:
            infos = [i for i in z.infolist() if not i.filename.endswith("/")]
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
                n
                for n in z.namelist()
                if not n.endswith("/")
                and Path(n).suffix.lower() in _DOC_SUFFIXES
            ]
            if not doc_entries:
                raise HTTPException(
                    400, "invoices_zip: no .xml/.pdf/.txt invoices inside"
                )
            return [(n, z.read(n)) for n in doc_entries]

    def _write_inputs(
        task_id: str,
        payloads: list[tuple[str, bytes]],
        bbytes: bytes | None,
        zip_slot: str = "invoices",
    ) -> None:
        """Persist provided inputs into the task's input dir. Slots are
        independent (ask-back supplies only the missing slot): a fresh
        upload of a slot replaces that slot's contents wholesale so a
        corrected zip/csv never stacks on top of its predecessor."""
        run_input = work_dir / task_id / "input"
        inv_dir = run_input / zip_slot
        if payloads:
            if inv_dir.is_dir():
                shutil.rmtree(inv_dir)
            inv_dir.mkdir(parents=True, exist_ok=True)
            # index-prefixed basenames — two archive entries sharing a
            # basename must not overwrite each other
            for i, (name, data) in enumerate(payloads):
                (inv_dir / f"{i:04d}-{Path(name).name}").write_bytes(data)
        if bbytes is not None:
            run_input.mkdir(parents=True, exist_ok=True)
            (run_input / "books.csv").write_bytes(bbytes)

    def _engine_for(
        task: TaskRequest, pipeline: InvoiceReconPipeline
    ) -> WorkRunEngine:
        executor = DeterministicExecutor(
            steps=pipeline.steps(),
            gateway=CapabilityGateway(),
            grant=_grant(task, pipeline),
        )
        # per-request registry + engine — mutating a shared registry
        # here lets a concurrent upload replace this request's executor
        # before its dispatch (cross-wired runs/artifacts)
        req_registry = ExecutorRegistry()
        req_registry.register(ExecutionStrategy.DETERMINISTIC, executor)
        return WorkRunEngine(req_registry, outcomes=outcomes, store=store)

    def _pipeline_for(task: TaskRequest):
        run_input = work_dir / task.task_id / "input"
        if task.outcome_type == "dossier_check":
            return DossierCheckPipeline(
                run_input / "dossier",
                work_dir / task.task_id / "out",
            )
        return InvoiceReconPipeline(
            run_input / "invoices",
            run_input / "books.csv",
            work_dir / task.task_id / "out",
            exclude_sources=frozenset(
                task.context.get("exclude_sources", ())
            ),
            expected_buyer_mst=task.context.get("mst_doanh_nghiep", ""),
            ky=task.context.get("ky", ""),
        )

    def _sync_execute(
        task: TaskRequest, workrun_id: str | None = None
    ) -> tuple[WorkRun, InvoiceReconPipeline]:
        pipeline = _pipeline_for(task)
        req_engine = _engine_for(task, pipeline)
        run = req_engine.run(
            task, ExecutionStrategy.DETERMINISTIC, workrun_id=workrun_id
        )
        return run, pipeline

    def _sync_resume(run: WorkRun) -> tuple[WorkRun, InvoiceReconPipeline]:
        pipeline = _pipeline_for(run.task)
        req_engine = _engine_for(run.task, pipeline)
        req_engine.resume(run, ExecutionStrategy.DETERMINISTIC)
        return run, pipeline

    # rows needing a human eye before the result can be sealed
    _ANOMALY_STATUSES = {
        ReconStatus.NEEDS_REVIEW,
        ReconStatus.AMOUNT_MISMATCH,
        ReconStatus.UNVERIFIED_SOURCE,
    }
    _EXC_STATUSES = {
        ReconStatus.MISSING_BOOK,
        ReconStatus.MISSING_INVOICE,
        ReconStatus.DUPLICATE,
    }

    def _post_run_decisions(
        run: WorkRun, pipeline
    ) -> None:
        """Ask-back chain (spec 002): after a candidate completes, open
        pending decisions for anomaly/exc rows before the approval ask.

        Every call site is immediately after a fresh pipeline run — any
        still-pending non-missing_input decision therefore refers to a
        *previous* attempt's result. Supersede them (the new result
        either re-flags the same issue in a fresh question or it's
        gone), then post questions for the new result: a stale warning
        must never mask new failures."""
        for d in store.list_pending_decisions(run.workrun_id):
            if d.kind != "missing_input":
                store.save_decision(
                    replace(
                        d,
                        status=DecisionStatus.DECIDED,
                        decided_by="system:rerun",
                        answer="superseded (đã chạy lại)",
                        decided_at=time.time(),
                    )
                )
        # a disposition binds the attempt it answered — a fresh run must
        # re-earn it, not inherit an approval of different failures
        if run.task.context.get("dossier_disposed"):
            run.task = replace(
                run.task,
                context={
                    k: v
                    for k, v in run.task.context.items()
                    if k != "dossier_disposed"
                },
            )
            store.save_run(run)
        # unreadable inputs are surfaced for a human call instead of
        # silently counted out of the result — continue means the run
        # stands with the files that did parse, fix pauses for a
        # corrected upload
        errs = list(getattr(pipeline, "ingest_errors", None) or [])
        if errs:
            store.save_decision(
                HumanDecision(
                    workrun_id=run.workrun_id,
                    prompt=(
                        f"{len(errs)} file không đọc được "
                        f"({'; '.join(errs[:3])}"
                        f"{'…' if len(errs) > 3 else ''}) "
                        "— xử lý thế nào?"
                    ),
                    options=(
                        "tiếp tục bỏ qua file lỗi",
                        "dừng lại sửa file rồi chạy lại",
                    ),
                    kind="option_choice",
                )
            )
        if run.task.outcome_type == "dossier_check":
            _post_dossier_decisions(run, pipeline)
            return
        rows = pipeline.result.rows if pipeline.result else []
        n_exc = sum(1 for r in rows if r.status in _EXC_STATUSES)
        n_anom = sum(1 for r in rows if r.status in _ANOMALY_STATUSES)
        if n_exc:
            store.save_decision(
                HumanDecision(
                    workrun_id=run.workrun_id,
                    prompt=(
                        f"{n_exc} dòng lệch không khớp với sổ kế toán "
                        "— xử lý thế nào?"
                    ),
                    options=(
                        "giữ nguyên và trình duyệt",
                        "bỏ qua dòng lệch và chạy lại",
                        "sửa sổ rồi chạy lại",
                    ),
                    kind="option_choice",
                )
            )
        if n_anom:
            store.save_decision(
                HumanDecision(
                    workrun_id=run.workrun_id,
                    prompt=(
                        f"{n_anom} hóa đơn có giá trị bất thường hoặc "
                        "cần xem xét — xác nhận kết quả vẫn đúng?"
                    ),
                    options=(
                        "xác nhận đúng",
                        "đánh dấu xem xét thủ công",
                    ),
                    kind="anomaly_confirm",
                )
            )

    def _post_dossier_decisions(
        run: WorkRun, pipeline: DossierCheckPipeline
    ) -> None:
        """Dossier ask-backs: FAIL checks must be dispositioned (submit
        with warnings vs. supply more docs); WARNs need confirmation."""
        rows = pipeline.result.rows if pipeline.result else []
        fails = [r for r in rows if r.status is CheckRowStatus.FAIL]
        warns = [r for r in rows if r.status is CheckRowStatus.WARN]
        if fails:
            store.save_decision(
                HumanDecision(
                    workrun_id=run.workrun_id,
                    prompt=(
                        f"{len(fails)} check thất bại "
                        f"({', '.join(r.check for r in fails)}) "
                        "— xử lý thế nào?"
                    ),
                    options=(
                        "vẫn trình duyệt kèm cảnh báo",
                        "bổ sung chứng từ rồi chạy lại",
                    ),
                    kind="option_choice",
                )
            )
        if warns:
            store.save_decision(
                HumanDecision(
                    workrun_id=run.workrun_id,
                    prompt=(
                        f"{len(warns)} cảnh báo trong hồ sơ "
                        "— xác nhận chấp nhận?"
                    ),
                    options=(
                        "xác nhận chấp nhận",
                        "đánh dấu xem xét thủ công",
                    ),
                    kind="anomaly_confirm",
                )
            )

    def _rebuild_pipeline(run):
        """Reconstruct the ingest/check context of a candidate run from
        its persisted input dir (restart-safe recovery)."""
        run_input = work_dir / run.task.task_id / "input"
        out_parent = work_dir / run.task.task_id / "out"
        run_id = (
            Path(run.deliverables[0].uri).parent.name
            if run.deliverables else None
        )
        if run.task.outcome_type == "dossier_check":
            dossier_dir = run_input / "dossier"
            if not dossier_dir.is_dir():
                return None
            pipeline: object = DossierCheckPipeline(
                dossier_dir, out_parent, run_id=run_id
            )
            pipeline.ingest()
            pipeline.check()
            return pipeline
        inv_dir, books_path = run_input / "invoices", run_input / "books.csv"
        if not inv_dir.is_dir() or not books_path.is_file():
            return None
        # out_dir must equal the dir the deliverable uris point at —
        # deliverable_integrity re-hashes those exact files
        pipeline = InvoiceReconPipeline(
            inv_dir,
            books_path,
            out_parent,
            run_id=run_id,
            expected_buyer_mst=run.task.context.get("mst_doanh_nghiep", ""),
            ky=run.task.context.get("ky", ""),
            exclude_sources=frozenset(
                run.task.context.get("exclude_sources", ())
            ),
        )
        pipeline.ingest()
        pipeline.recon()
        return pipeline

    def _dossier_recorded_hashes(pipeline) -> dict[str, str] | None:
        """file→sha256 recorded in the exported dossier_result.json — the
        sealed deliverable. A rebuilt pipeline re-ingests CURRENT bytes,
        so d.source_sha256 alone can't catch post-run input edits; the
        report's recorded hashes can. None => fall back to doc hashes."""
        try:
            js = json.loads(
                (Path(pipeline.out_dir) / "dossier_result.json").read_text()
            )
            docs = js["documents"]
            return {d["file"]: d["sha256"] for d in docs}
        except Exception:
            return None

    def _grant(task: TaskRequest, pipeline):
        if task.outcome_type == "dossier_check":
            scopes = {
                ("read", _res(pipeline.dossier_dir)),
                ("write", _res(pipeline.out_dir)),
            }
        else:
            scopes = {
                ("read", _res(pipeline.invoices_dir)),
                ("read", _res(pipeline.books_file)),
                ("write", _res(pipeline.out_dir)),
            }
        return GrantIssuer().issue(
            workrun_id=task.task_id,
            scopes=scopes,
            ttl_s=3600,
        )

    def _sweep_retention() -> None:
        """Demo/public instances have no operator to empty the volume —
        sweep runs past retention so uploads can never fill the disk.
        Artifacts first, rows second: a removal failure keeps the run
        deletable on the next sweep instead of orphaning its files."""
        if retention_days < 0:
            return
        cutoff = time.time() - retention_days * 86400
        for wid, tid in store.stale_runs(cutoff):
            try:
                shutil.rmtree(work_dir / tid)
            except FileNotFoundError:
                pass
            except OSError:
                continue
            store.delete_run(wid)
            app.state.pipelines.pop(wid, None)
        store.sweep_idempotency_keys(time.time() - idempotency_ttl_s)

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
        _sweep_retention()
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
        payloads = _read_zip_payloads(zbytes)
        bbytes = await books.read(max_books_bytes + 1)
        if len(bbytes) > max_books_bytes:
            raise HTTPException(413, f"books exceeds {max_books_bytes} bytes")

        task = TaskRequest(
            intent=f"Đối soát hóa đơn kỳ {ky}",
            mode=TaskMode.GOVERNED_OUTCOME,
            outcome_type="invoice_recon",
            tenant_id=tenant,
            context={"mst_doanh_nghiep": mst_doanh_nghiep, "ky": ky},
        )
        _write_inputs(task.task_id, payloads, bbytes)
        pipeline = _pipeline_for(task)
        try:
            # worker thread — ingest/recon CPU must not stall the loop
            run, pipeline = await run_in_threadpool(_sync_execute, task)
        except Exception as exc:
            raise HTTPException(
                422, f"pipeline failed: {type(exc).__name__}"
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
    async def decide(workrun_id: str, body: DecisionIn, request: Request):
        run = _load_scoped(workrun_id, request)

        if body.decision_id:
            # ask-back answer — the pending decision carries its own
            # options/kind; the run may be awaiting input or candidate
            try:
                pending = store.load_decision(body.decision_id)
            except Exception:
                raise HTTPException(
                    404, f"unknown decision {body.decision_id}"
                )
            if pending.workrun_id != workrun_id:
                raise HTTPException(404, "decision does not belong to run")
            try:
                decided = pending.decide(
                    by=body.decided_by, answer=body.answer
                )
            except ValueError as exc:
                raise HTTPException(422, str(exc))
            store.save_decision(decided)
            if (
                pending.kind == "option_choice"
                and body.answer == "sửa sổ rồi chạy lại"
            ):
                run.mark_awaiting_input()
                store.save_run(run)
                store.save_decision(
                    HumanDecision(
                        workrun_id=workrun_id,
                        prompt="Upload sổ kế toán đã sửa (csv)",
                        options=("provided",),
                        kind="missing_input",
                    )
                )
                return _run_view(run)
            if (
                pending.kind == "option_choice"
                and body.answer == "bổ sung chứng từ rồi chạy lại"
            ):
                # dossier exception: pause for a corrected/extended zip —
                # the dossier slot is replaced wholesale on resume
                run.mark_awaiting_input()
                store.save_run(run)
                store.save_decision(
                    HumanDecision(
                        workrun_id=workrun_id,
                        prompt="Upload zip chứng từ đã bổ sung (dossier_zip)",
                        options=("provided",),
                        kind="missing_input",
                    )
                )
                return _run_view(run)
            if (
                pending.kind == "option_choice"
                and body.answer == "vẫn trình duyệt kèm cảnh báo"
                and run.task.outcome_type == "dossier_check"
            ):
                # explicit human disposition of a failed dossier — recorded
                # on the task context so the seal can bind it: the manifest
                # outcome check reads verdict=fail + disposed=true instead
                # of an unexplained all-green
                run.task = replace(
                    run.task,
                    context={
                        **run.task.context,
                        "dossier_disposed": True,
                    },
                )
                store.save_run(run)
                return _run_view(run)
            if (
                pending.kind == "option_choice"
                and body.answer == "dừng lại sửa file rồi chạy lại"
            ):
                # ingest-error fix path: pause for corrected inputs —
                # the slot dir is replaced wholesale on resume
                run.mark_awaiting_input()
                store.save_run(run)
                store.save_decision(
                    HumanDecision(
                        workrun_id=workrun_id,
                        prompt="Upload file đã sửa (zip và/hoặc csv)",
                        options=("provided",),
                        kind="missing_input",
                    )
                )
                return _run_view(run)
            if (
                pending.kind == "option_choice"
                and body.answer == "bỏ qua dòng lệch và chạy lại"
            ):
                pipeline = app.state.pipelines.get(
                    workrun_id
                ) or _rebuild_pipeline(run)
                if pipeline is None or pipeline.result is None:
                    raise HTTPException(
                        409, "cannot rebuild result for exclusion re-run"
                    )
                excl = {
                    s
                    for r in pipeline.result.rows
                    if r.status in _EXC_STATUSES
                    for s in (*r.invoice_refs, *r.book_refs)
                }
                run.task = replace(
                    run.task,
                    context={
                        **run.task.context,
                        "exclude_sources": sorted(excl),
                    },
                )
                try:
                    run, pipeline = await run_in_threadpool(
                        _sync_resume, run
                    )
                except Exception as exc:
                    raise HTTPException(
                        422, f"pipeline failed: {type(exc).__name__}",
                    )
                finally:
                    _write_summary(run.task.task_id, pipeline)
                app.state.pipelines[run.workrun_id] = pipeline
                _post_run_decisions(run, pipeline)
                return _run_view(run)
            # anomaly_confirm answers and the remaining option_choice
            # path only record the answer — the approval ask opens once
            # every ask-back is decided
            return _run_view(run)

        # decisions only exist on a candidate awaiting review — terminal
        # or in-flight runs cannot accumulate decisions
        if run.status is not TaskStatus.CANDIDATE_COMPLETE:
            raise HTTPException(
                409,
                f"run is {run.status.value} — only candidate runs "
                "accept decisions",
            )
        if any(
            d.status is DecisionStatus.PENDING
            for d in store.list_pending_decisions(workrun_id)
        ):
            # ask-back questions first — the approval only opens once
            # every question in the chain is answered
            raise HTTPException(409, "run has unanswered questions")
        # only the *latest* approval-kind decision gates: a reject may
        # be superseded by request_changes (new attempt) — an older
        # reject must not wedge the corrected run forever. reject still
        # blocks approve/request_changes… except request_changes itself
        # stays reachable so a rejected result can be corrected at all.
        decided_approvals = [
            d
            for d in store.list_decisions(workrun_id)
            if d.status is DecisionStatus.DECIDED
            and d.kind == "approval"
        ]
        if (
            decided_approvals
            and decided_approvals[-1].answer == "reject"
            and body.answer != "request_changes"
        ):
            raise HTTPException(409, "run already rejected")
        try:
            decision = HumanDecision(
                workrun_id=workrun_id,
                prompt="Duyệt kết quả outcome",
                options=("approve", "reject", "request_changes"),
            ).decide(by=body.decided_by, answer=body.answer)
        except ValueError as exc:
            raise HTTPException(422, str(exc))
        store.save_decision(decision)

        if body.answer == "request_changes":
            # correction = new attempt on the same run (spec 002 AC3):
            # pause for fixed inputs instead of opening a fresh run
            run.mark_awaiting_input()
            store.save_run(run)
            store.save_decision(
                HumanDecision(
                    workrun_id=workrun_id,
                    prompt="Upload file đã sửa (zip hóa đơn và/hoặc sổ csv)",
                    options=("provided",),
                    kind="missing_input",
                )
            )
            return _run_view(run)
        if body.answer != "approve":
            # rejected: run stays candidate, decision recorded
            return {**_run_view(run), "decision": decision.status.value}
        pipeline = app.state.pipelines.get(
            workrun_id
        ) or _rebuild_pipeline(run)
        if pipeline is None:
            raise HTTPException(
                409, "pipeline inputs not persisted — cannot rebuild"
            )
        if run.task.outcome_type == "dossier_check":
            checks = build_dossier_checks(
                pipeline.docs,
                pipeline.result,
                deliverables=run.deliverables,
                source_dir=pipeline.dossier_dir,
                recorded=_dossier_recorded_hashes(pipeline),
                disposed=bool(
                    run.task.context.get("dossier_disposed")
                ),
            )
        else:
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

    # -- request-agent endpoints (spec 002) ---------------------------------

    @app.post("/tasks")
    @limiter.limit(run_rate_limit)
    async def create_task(
        request: Request,
        tenant_id: str | None = Form(None),
        intent: str = Form(...),
        mst_doanh_nghiep: str | None = Form(None),
        ky: str | None = Form(None),
        invoices_zip: UploadFile | None = File(None),
        books: UploadFile | None = File(None),
        dossier_zip: UploadFile | None = File(None),
    ):
        """User request intake: free-text VN intent -> router -> governed
        run, or AWAITING_INPUT + a missing_input question when required
        inputs are absent.

        `Idempotency-Key` (optional header): a repeat request carrying
        the same key under the same tenant returns the run minted by the
        first request (200 + `Idempotent-Replay: true`) instead of
        spawning a duplicate — keys expire after `idempotency_ttl_s`.
        Requests without a key are never deduped: identical intents
        minutes apart may be legitimate repeat work."""
        tenant = _auth_tenant(request) or tenant_id
        if not tenant:
            raise HTTPException(
                422, "tenant_id required when no api keys are configured"
            )
        intent = intent.strip()
        if not intent:
            raise HTTPException(422, "intent is empty")
        idem_key = (request.headers.get("idempotency-key") or "").strip()
        if len(idem_key) > 255:
            raise HTTPException(
                422, "Idempotency-Key too long (max 255 chars)"
            )
        if idem_key:
            wid = store.lookup_idempotency_key(
                tenant, idem_key, idempotency_ttl_s
            )
            if wid is not None:
                try:
                    run = store.load_run(wid)
                except Exception:
                    run = None  # stale key — run deleted under it
                if run is not None:
                    return JSONResponse(
                        _run_view(run),
                        headers={"Idempotent-Replay": "true"},
                    )
        _sweep_retention()

        guard = BudgetGuard(
            workrun_id=f"intent:{tenant}:{time.time_ns()}",
            cap_usd=llm_budget,
        )
        try:
            routed = route_intent(
                intent,
                outcomes,
                llm=llm_gateway,
                guard=guard,
                model=llm_model,
            )
        except Exception:
            # budget exhausted / provider down — degrade to keyword
            routed = route_intent(intent, outcomes)
        if routed.outcome_type is None:
            return {
                "status": "clarify",
                "clarify_question": routed.clarify_question
                or "Anh mô tả lại việc cần làm?",
                "router_via": routed.via,
            }

        provided: set[str] = set()
        zbytes = await invoices_zip.read(max_zip_bytes + 1) if (
            invoices_zip is not None and invoices_zip.filename
        ) else b""
        bbytes = await books.read(max_books_bytes + 1) if (
            books is not None and books.filename
        ) else b""
        dbytes = await dossier_zip.read(max_zip_bytes + 1) if (
            dossier_zip is not None and dossier_zip.filename
        ) else b""
        if zbytes and dbytes:
            # one outcome per request — accepting both archives doubles
            # the upload/disk allowance for zero benefit
            raise HTTPException(
                400,
                "chỉ nhận một zip mỗi yêu cầu "
                "(invoices_zip hoặc dossier_zip)",
            )
        payloads: list[tuple[str, bytes]] = []
        dossier_payloads: list[tuple[str, bytes]] = []
        if zbytes:
            payloads = _read_zip_payloads(zbytes)
            provided.add("invoices_zip")
        if dbytes:
            dossier_payloads = _read_zip_payloads(dbytes)
            provided.add("dossier_zip")
        if bbytes:
            if len(bbytes) > max_books_bytes:
                raise HTTPException(
                    413, f"books exceeds {max_books_bytes} bytes"
                )
            provided.add("books")

        spec = outcomes.get(routed.outcome_type)
        missing = [
            i
            for i in spec.requires_inputs
            if i.required and i.name not in provided
        ]
        ctx = {
            "thread_id": "",  # filled with task_id below
            "intent": intent,
            "router_via": routed.via,
            **routed.context,
        }
        if mst_doanh_nghiep:
            ctx["mst_doanh_nghiep"] = mst_doanh_nghiep
        if ky:
            ctx["ky"] = ky
        task = TaskRequest(
            intent=intent,
            mode=TaskMode.GOVERNED_OUTCOME,
            outcome_type=routed.outcome_type,
            tenant_id=tenant,
            context=ctx,
        )
        task = replace(task, context={**task.context, "thread_id": task.task_id})

        # pre-allocate the run so an idempotency claim can name it
        # before dispatch: claim+stub persist is one transaction, so a
        # concurrent same-key request always finds a loadable run row
        # behind the key (insert-first-wins on the UNIQUE constraint).
        run = WorkRun(task=task)
        if idem_key:
            claimed_wid = store.claim_idempotency_key(
                tenant, idem_key, run, idempotency_ttl_s
            )
            if claimed_wid != run.workrun_id:
                return JSONResponse(
                    _run_view(store.load_run(claimed_wid)),
                    headers={"Idempotent-Replay": "true"},
                )

        if missing:
            # intake pauses — the run exists so the thread survives
            # restarts, but no attempt has started. Persist what was
            # already supplied: a partial upload must still be on disk
            # when the remaining inputs arrive or the run can never
            # resume (supply_inputs checks the slot dirs, not memory)
            _write_inputs(task.task_id, payloads, bbytes or None)
            _write_inputs(
                task.task_id, dossier_payloads, None, zip_slot="dossier"
            )
            run.mark_awaiting_input()
            store.save_run(run)
            store.save_decision(
                HumanDecision(
                    workrun_id=run.workrun_id,
                    prompt="Thiếu đầu vào: "
                    + ", ".join(i.label_vn for i in missing),
                    options=("provided",),
                    kind="missing_input",
                )
            )
            return _run_view(run)

        _write_inputs(task.task_id, payloads, bbytes or None)
        _write_inputs(
            task.task_id, dossier_payloads, None, zip_slot="dossier"
        )
        pipeline = _pipeline_for(task)
        try:
            run, pipeline = await run_in_threadpool(
                _sync_execute, task, run.workrun_id
            )
        except Exception as exc:
            raise HTTPException(
                422, f"pipeline failed: {type(exc).__name__}"
            )
        finally:
            _write_summary(task.task_id, pipeline)
        app.state.pipelines[run.workrun_id] = pipeline
        _post_run_decisions(run, pipeline)
        return _run_view(run)

    @app.post("/tasks/{workrun_id}/inputs")
    @limiter.limit(run_rate_limit)
    async def supply_inputs(
        workrun_id: str,
        request: Request,
        invoices_zip: UploadFile | None = File(None),
        books: UploadFile | None = File(None),
        dossier_zip: UploadFile | None = File(None),
    ):
        """Ask-back continuation: upload the missing inputs, then resume
        the same run (attempt #2 — thread keeps one run id)."""
        run = _load_scoped(workrun_id, request)
        if run.status is not TaskStatus.AWAITING_INPUT:
            raise HTTPException(
                409, f"run is {run.status.value} — not awaiting input"
            )
        pending = next(
            (
                d
                for d in store.list_pending_decisions(workrun_id)
                if d.kind == "missing_input"
            ),
            None,
        )
        if pending is None:
            raise HTTPException(409, "no input request pending")

        zbytes = await invoices_zip.read(max_zip_bytes + 1) if (
            invoices_zip is not None and invoices_zip.filename
        ) else b""
        bbytes = await books.read(max_books_bytes + 1) if (
            books is not None and books.filename
        ) else b""
        dbytes = await dossier_zip.read(max_zip_bytes + 1) if (
            dossier_zip is not None and dossier_zip.filename
        ) else b""
        if zbytes and dbytes:
            raise HTTPException(
                400,
                "chỉ nhận một zip mỗi yêu cầu "
                "(invoices_zip hoặc dossier_zip)",
            )
        payloads = _read_zip_payloads(zbytes) if zbytes else []
        dossier_payloads = _read_zip_payloads(dbytes) if dbytes else []
        if bbytes and len(bbytes) > max_books_bytes:
            raise HTTPException(
                413, f"books exceeds {max_books_bytes} bytes"
            )
        if not payloads and not bbytes and not dossier_payloads:
            raise HTTPException(422, "no inputs supplied")
        _write_inputs(run.task.task_id, payloads, bbytes or None)
        _write_inputs(
            run.task.task_id, dossier_payloads, None, zip_slot="dossier"
        )

        # a partial delivery keeps the run paused — the question stays
        # pending until every required input is on disk
        spec = outcomes.get(run.task.outcome_type)
        run_input = work_dir / run.task.task_id / "input"
        have: set[str] = set()
        inv_dir = run_input / "invoices"
        if inv_dir.is_dir() and any(inv_dir.iterdir()):
            have.add("invoices_zip")
        books_path = run_input / "books.csv"
        if books_path.is_file() and books_path.stat().st_size > 0:
            have.add("books")
        dossier_dir = run_input / "dossier"
        if dossier_dir.is_dir() and any(dossier_dir.iterdir()):
            have.add("dossier_zip")
        if any(
            i.required and i.name not in have for i in spec.requires_inputs
        ):
            return _run_view(run)

        store.save_decision(
            pending.decide(by=run.task.tenant_id, answer="provided")
        )
        pipeline = _pipeline_for(run.task)
        try:
            run, pipeline = await run_in_threadpool(_sync_resume, run)
        except Exception as exc:
            raise HTTPException(
                422, f"pipeline failed: {type(exc).__name__}"
            )
        finally:
            _write_summary(run.task.task_id, pipeline)
        app.state.pipelines[run.workrun_id] = pipeline
        _post_run_decisions(run, pipeline)
        return _run_view(run)

    @app.get("/tasks/{thread_id}")
    def get_thread(thread_id: str, request: Request):
        """Thread view: every run of one user request + open questions —
        the UI's single poll target."""
        tenant = _auth_tenant(request) or request.query_params.get(
            "tenant_id", ""
        )
        runs = store.list_runs_by_thread(tenant, thread_id)
        if not runs:
            raise HTTPException(404, f"unknown thread {thread_id}")
        return {
            "thread_id": thread_id,
            "runs": [_run_view(r) for r in runs],
        }

    @app.get("/workruns/{workrun_id}/outcome")
    def outcome_detail(workrun_id: str, request: Request):
        """Structured outcome result for the studio pane: dossier
        verdict+checks+documents or recon rows — served only through the
        run's DECLARED deliverables (never a directory scan), inside the
        work boundary."""
        run = _load_scoped(workrun_id, request)
        want = {
            "dossier_check": "dossier_result.json",
            "invoice_recon": "reconciliation.json",
        }.get(run.task.outcome_type)
        d = next(
            (
                x
                for x in run.deliverables
                if x.uri and Path(x.uri).name == want
            ),
            None,
        ) if want else None
        if d is None:
            raise HTTPException(404, "no outcome result for run")
        p = Path(d.uri).resolve()
        try:
            # bound to THIS task's dir — a shared work_dir ancestor must
            # not let a declared URI serve another run's result
            p.relative_to((work_dir / run.task.task_id).resolve())
        except ValueError:
            raise HTTPException(403, "outcome outside work boundary")
        if not p.is_file():
            raise HTTPException(404, "outcome file missing")
        try:
            result = json.loads(p.read_text())
        except (OSError, json.JSONDecodeError):
            raise HTTPException(500, "outcome unreadable")
        return {"outcome_type": run.task.outcome_type, "result": result}

    def _evidence_view(run: WorkRun) -> dict:
        """Evidence export — what a verifier needs to check the result
        independently: sealed manifest + declared digests of every
        deliverable (spec 002 AC4)."""
        m = store.load_manifest(run.workrun_id)  # raises -> caller 404s
        return {
            "workrun_id": run.workrun_id,
            "intent": run.task.intent,
            "outcome_type": run.task.outcome_type,
            "manifest": _manifest_view(m),
            "deliverables": [
                {
                    "deliverable_id": d.deliverable_id,
                    "kind": d.kind,
                    "sha256": d.sha256,
                    "name": Path(d.uri).name if d.uri else "",
                }
                for d in run.deliverables
            ],
        }

    @app.get("/workruns/{workrun_id}/evidence")
    def evidence(workrun_id: str, request: Request):
        run = _load_scoped(workrun_id, request)
        try:
            return _evidence_view(run)
        except Exception:
            raise HTTPException(
                404, f"no manifest for workrun {workrun_id}"
            )

    @app.get("/workruns/{workrun_id}/evidence.zip")
    def evidence_zip(workrun_id: str, request: Request):
        """Evidence bundle as a downloadable zip: `evidence.json`
        (identical to GET /evidence) plus every declared deliverable
        under `deliverables/` — the one-shot export an auditor feeds to
        POST /verify. Tenant-scoped like the other workrun reads; a
        declared uri resolving outside this task's work dir -> 403
        (same containment rule as the outcome/deliverable endpoints)."""
        run = _load_scoped(workrun_id, request)
        try:
            ev = _evidence_view(run)
        except Exception:
            raise HTTPException(
                404, f"no manifest for workrun {workrun_id}"
            )
        task_dir = (work_dir / run.task.task_id).resolve()
        buf = io.BytesIO()
        used: set[str] = set()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr(
                "evidence.json",
                json.dumps(ev, ensure_ascii=False, indent=2),
            )
            for d in run.deliverables:
                if not d.uri:
                    continue
                p = Path(d.uri).resolve()
                try:
                    p.relative_to(task_dir)
                except ValueError:
                    raise HTTPException(
                        403, "deliverable outside work boundary"
                    )
                if not p.is_file():
                    # declared but missing on disk — the bundle must not
                    # pretend it exists; verify-by-them reports it absent
                    continue
                name = p.name
                if name in used:
                    name = f"{d.deliverable_id}-{p.name}"
                used.add(name)
                z.write(p, f"deliverables/{name}")
        return Response(
            content=buf.getvalue(),
            media_type="application/zip",
            headers={
                "Content-Disposition": (
                    f'attachment; filename="evidence-{workrun_id}.zip"'
                )
            },
        )

    @app.get("/verify/{manifest_hash}")
    @limiter.limit(rate_limit)
    def verify_permalink(manifest_hash: str, request: Request):
        """Verify permalink — proves a sealed manifest EXISTS for this
        hash without any upload: returns the stored manifest plus
        `seal_ok` (the HMAC seal recomputed server-side; null when no
        seal key is configured). Public and cross-tenant by design —
        the hash is the capability: anyone holding it can already
        recompute it from the sealed bytes.

        Scope: this attests a seal exists for the manifest — it does
        NOT verify the deliverables' bytes. Byte-integrity still
        requires the POST /verify upload path (evidence.json + files)."""
        try:
            m = store.load_manifest_by_hash(manifest_hash)
        except Exception:
            raise HTTPException(
                404, f"unknown manifest hash {manifest_hash}"
            )
        seal_ok: bool | None = None
        if seal_key is not None:
            seal_ok = hmac.compare_digest(
                compute_seal(m.manifest_hash or "", seal_key) or "",
                m.seal or "",
            )
        return {
            "manifest": _manifest_view(m),
            "seal_ok": seal_ok,
            "workrun_id": m.workrun_id,
        }

    @app.post("/verify")
    @limiter.limit(rate_limit)
    async def verify(
        request: Request,
        evidence_json: UploadFile = File(...),
        files: list[UploadFile] = File(...),
    ):
        """Public verify-by-them: upload an evidence export + the
        artifacts it declares. PASS = every declared digest matches a
        supplied file AND the sealed manifest_hash recomputes AND the
        manifest's HMAC seal verifies (when a seal key is configured —
        without it, anyone can fabricate a consistent manifest). No auth
        — verification must work without trusting this service."""
        cl = request.headers.get("content-length")
        try:
            if cl is not None and int(cl) > max_unpacked_bytes + (
                _MULTIPART_OVERHEAD
            ):
                raise HTTPException(413, "request body exceeds upload caps")
        except ValueError:
            pass
        if len(files) > max_zip_entries:
            raise HTTPException(
                413, f"{len(files)} files > cap {max_zip_entries}"
            )
        try:
            ev_bytes = await evidence_json.read(max_unpacked_bytes + 1)
            ev = json.loads(ev_bytes)
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise HTTPException(400, f"evidence_json: not json ({exc})")
        # per-file caps alone can't bound a many-file request — track
        # aggregate so chunked-without-Content-Length uploads stop at
        # the same combined limit
        total_read = len(ev_bytes)
        supplied: dict[str, tuple[str, str]] = {}
        for f in files:
            data = await f.read(max_unpacked_bytes + 1)
            total_read += len(data)
            if total_read > max_unpacked_bytes:
                raise HTTPException(
                    413, "combined upload exceeds upload caps"
                )
            supplied[f.filename or ""] = (
                hashlib.sha256(data).hexdigest(),
                f.filename or "",
            )
        # declared digests come from the *manifest* (sealed + hashed),
        # not the evidence bundle's loose array — a substituted
        # deliverable declaration cannot survive the seal. Names only
        # steer diagnostics (missing vs tampered), never the verdict —
        # the loose array may supply them for manifests sealed before
        # name was recorded.
        man_pre = ev.get("manifest", {})
        loose_names = {
            d.get("deliverable_id"): d.get("name")
            for d in ev.get("deliverables", [])
        }
        declared = {
            d["deliverable_id"]: (
                d.get("sha256", ""),
                d.get("name")
                or loose_names.get(d["deliverable_id"])
                or d["deliverable_id"],
            )
            for d in man_pre.get("deliverables", ev.get("deliverables", []))
        }
        artifacts = []
        for did, (want_sha, want_name) in declared.items():
            got = next(
                (
                    (name, sha)
                    for name, (sha, _) in supplied.items()
                    if name == want_name or sha == want_sha
                ),
                None,
            )
            artifacts.append(
                {
                    "deliverable_id": did,
                    "name": want_name,
                    "expected_sha256": want_sha,
                    "got_sha256": got[1] if got else None,
                    "ok": bool(got and got[1] == want_sha),
                    # distinct from a digest mismatch: nothing to compare
                    # when the file simply was not uploaded
                    "missing": got is None,
                }
            )
        # manifest_hash recomputed over the sealed view's canonical form
        man = ev.get("manifest", {})
        checks = man.get("checks", [])
        canonical = json.dumps(
            {
                "workrun_id": man.get("workrun_id") or ev.get("workrun_id"),
                "checks": [
                    [
                        c.get("name"),
                        c.get("result"),
                        c.get("detail"),
                        c.get("validator_ref"),
                        c.get("evidence_hash"),
                    ]
                    for c in checks
                ],
                "deliverables": [
                    [d.get("deliverable_id"), d.get("kind"), d.get("sha256")]
                    for d in man.get("deliverables", [])
                ],
            },
            sort_keys=True,
            separators=(",", ":"),
        ).encode()
        manifest_ok = (
            hashlib.sha256(canonical).hexdigest()
            == man.get("manifest_hash")
        )
        # authenticity: the seal is an HMAC over the hash — only this
        # service's seal key can mint one. When a key is configured a
        # manifest without a valid seal fails closed; without a key
        # (dev) authenticity is unprovable and reported as such
        seal_ok: bool | None = None
        if seal_key is not None:
            expected_seal = compute_seal(
                man.get("manifest_hash") or "", seal_key
            )
            seal_ok = hmac.compare_digest(
                expected_seal or "", man.get("seal") or ""
            )
        ok = (
            manifest_ok
            and seal_ok is not False
            and bool(artifacts)
            and all(a["ok"] for a in artifacts)
        )
        return {
            "verdict": "PASS" if ok else "FAIL",
            "manifest_ok": manifest_ok,
            "seal_ok": seal_ok,
            "manifest_hash": man.get("manifest_hash"),
            "recomputed_hash": hashlib.sha256(canonical).hexdigest(),
            "artifacts": artifacts,
        }

    # -- demo fixtures ------------------------------------------------------
    # Public sample data so a first-time user can drive the whole flow
    # (ask-back -> decision -> seal -> verify) without their own files.
    # An allowlist maps names to repo-bundled fixture dirs/files — no
    # path traversal, nothing tenant-scoped, nothing secret (the data
    # ships in the public repo anyway).
    _fixture_env = os.environ.get("EWCP_FIXTURES_DIR")
    if _fixture_env:
        _fixtures_root = Path(_fixture_env)
    else:
        # installed/package deployments have no repo-relative fixtures —
        # fall back to the working dir (Docker WORKDIR /app has them)
        _fixtures_root = next(
            (
                p
                for p in (
                    Path(__file__).resolve().parents[3] / "fixtures",
                    Path.cwd() / "fixtures",
                )
                if p.is_dir()
            ),
            Path(__file__).resolve().parents[3] / "fixtures",
        )

    def _zip_dir(src: Path, skip_prefixes: tuple[str, ...] = ()) -> bytes:
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for p in sorted(src.rglob("*")):
                if not p.is_file():
                    continue
                if p.name.startswith(("_", "README")) or any(
                    p.name.startswith(s) for s in skip_prefixes
                ):
                    continue
                z.write(p, str(p.relative_to(src)))
        return buf.getvalue()

    def _fixture_entry(name: str) -> tuple[bytes, str, str] | None:
        """(content, media_type, filename) for allowlisted names."""
        recon = _fixtures_root / "recon"
        table: dict[
            str, tuple[str, Path, tuple[str, ...]]
        ] = {
            "invoices": ("zip", recon / "invoices", ()),
            "invoices_corrupt": (
                "zip", recon / "demo_corrupt" / "invoices", ()
            ),
            "books": ("file", recon / "books" / "misa_export.csv", ()),
            "books_corrupt": (
                "file", recon / "demo_corrupt" / "misa_export.csv", ()
            ),
            "dossier": (
                "zip", recon / "real_anonymized", ("Hồ_Sơ_TT",)
            ),
            "dossier_sea": ("zip", _fixtures_root / "dossier_sea", ()),
        }
        entry = table.get(name)
        if entry is None:
            return None
        kind, src, skips = entry
        if not src.exists():
            return None
        if kind == "zip":
            return (
                _zip_dir(src, skips),
                "application/zip",
                f"{name}.zip",
            )
        return (
            src.read_bytes(),
            "text/csv",
            src.name,
        )

    @app.get("/demo/fixtures/{name}")
    def demo_fixture(name: str):
        got = _fixture_entry(name)
        if got is None:
            raise HTTPException(404, f"unknown fixture {name!r}")
        content, media_type, fname = got
        return Response(
            content=content,
            media_type=media_type,
            headers={
                "Content-Disposition": (
                    f'attachment; filename="{fname}"'
                )
            },
        )

    return app


def main() -> None:  # pragma: no cover
    import uvicorn

    uvicorn.run(create_app(), host="0.0.0.0", port=8080)


__all__ = ["create_app", "main"]
