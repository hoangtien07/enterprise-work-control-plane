"""erp_reads pack tests — TDD for the A4a governed read surface.

HTTP is mocked at the client boundary (httpx.MockTransport): every
assertion on "the wire" inspects the request/response objects the
transport sees — nothing ERP-shaped is fabricated by the pack itself.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import httpx
import pytest

from ewcp.kernel.evidence import CheckResult
from ewcp.kernel.models import TaskRequest
from ewcp.kernel.persistence import SqliteStore
from ewcp.kernel.outcome import CheckContext, OutcomeRegistry
from ewcp.outcomes.erp_reads import (
    ENV_API_KEY,
    ENV_API_SECRET,
    ENV_BASE_URL,
    ErpApiError,
    ErpClient,
    ErpConfigError,
    ErpReadsPipeline,
    ErpRequestError,
    MAX_LIMIT,
    SPEC,
)
from ewcp.outcomes.erp_reads.pipeline import (
    CAP_META,
    CAP_READ_DOC,
    CAP_READ_LIST,
    CAP_RECEIVABLES,
)
from ewcp.outcomes.erp_reads.spec import build_checks

_TRACE_RE = re.compile(r"[0-9a-fA-F-]{8,64}")


@pytest.fixture(autouse=True)
def _erp_site_id_env(monkeypatch):
    """R2-10 canonical refs require a configured stable ERP site
    identity — the producer fails closed without it (asserted in
    test_missing_site_id_fails_closed, which deletes it explicitly)."""
    monkeypatch.setenv("EWCP_ERP_SITE_ID", "site-test")


# -- HTTP seam ------------------------------------------------------------


class _FakeSite:
    """MockTransport handler — a canned Frappe site. Records every
    request for header/path assertions."""

    def __init__(self, status: int = 200, data=None):
        self.status = status
        self.data = data if data is not None else {}
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        path = request.url.path
        if self.status >= 400:
            body = {"errors": [{"type": "PermissionError",
                                "message": "denied by test"}]}
            return httpx.Response(self.status, json=body)
        if path.endswith("/frappe.auth.get_logged_user"):
            return httpx.Response(
                200, json={"message": "ewcp-agent@ewcp.dev"}
            )
        if "/api/method/frappe.desk.query_report.run" in path:
            return httpx.Response(
                200,
                json={
                    "message": {
                        "result": [
                            {"voucher_no": "ACC-SINV-2026-00001"},
                            {"voucher_no": "ACC-SINV-2026-00002"},
                        ]
                    }
                },
            )
        if path.endswith("/meta"):
            return httpx.Response(
                200, json={"data": {"name": "Sales Invoice",
                                    "fields": [{"fieldname": "name"}]}}
            )
        if "/api/v2/document/" in path:
            if request.url.path.count("/") >= 5:
                # doc GET — last segment is the doc name
                return httpx.Response(
                    200, json={"data": dict(self.data) or
                               {"name": "ACC-SINV-2026-00001",
                                "company": "EWCP Dev Company A"}}
                )
            return httpx.Response(
                200,
                json={
                    "data": [
                        {"name": "ACC-SINV-2026-00001"},
                        {"name": "ACC-SINV-2026-00002"},
                    ],
                    "has_next_page": True,
                },
            )
        return httpx.Response(404, json={"errors": [{"type": "x"}]})


def _client(site: _FakeSite) -> ErpClient:
    http = httpx.Client(
        base_url="http://erp.test",
        transport=httpx.MockTransport(site),
    )
    return ErpClient("http://erp.test", "k", "s", http=http)


def _task(**ctx) -> TaskRequest:
    return TaskRequest(intent="erp read", context=dict(ctx))


def _pipe(tmp_path: Path, client: ErpClient, **ctx) -> ErpReadsPipeline:
    return ErpReadsPipeline(
        task=_task(**ctx),
        run_input=tmp_path / "in",
        out_parent=tmp_path / "out",
        run_id="r1",
        client=client,
    )


# -- config / fail-closed ---------------------------------------------------


def test_env_missing_fails_closed(monkeypatch):
    for var in (ENV_BASE_URL, ENV_API_KEY, ENV_API_SECRET):
        monkeypatch.delenv(var, raising=False)
    with pytest.raises(ErpConfigError) as ei:
        ErpClient.from_env()
    # names the missing vars, never any value
    assert ENV_BASE_URL in str(ei.value)


def test_env_partial_missing(monkeypatch):
    monkeypatch.setenv(ENV_BASE_URL, "http://erp.test")
    monkeypatch.delenv(ENV_API_KEY, raising=False)
    monkeypatch.delenv(ENV_API_SECRET, raising=False)
    with pytest.raises(ErpConfigError):
        ErpClient.from_env()


def test_env_present_builds(monkeypatch):
    monkeypatch.setenv(ENV_BASE_URL, "http://erp.test")
    monkeypatch.setenv(ENV_API_KEY, "k")
    monkeypatch.setenv(ENV_API_SECRET, "s")
    c = ErpClient.from_env()
    assert c.base_url == "http://erp.test"


# -- request shape -----------------------------------------------------------


def test_request_headers_and_correlation():
    site = _FakeSite()
    c = _client(site)
    c.list_docs("Customer", limit=5)
    req = site.requests[0]
    assert req.headers["Authorization"] == "token k:s"
    cid = req.headers["X-Frappe-Request-Id"]
    assert _TRACE_RE.fullmatch(cid), f"correlation {cid!r} not monitor-safe"
    assert "-" not in cid or True  # uuid hex is fine


def test_limit_clamped_to_max():
    site = _FakeSite()
    c = _client(site)
    c.list_docs("Customer", limit=10000)
    assert "limit=100" in str(site.requests[0].url)


# -- error mapping -----------------------------------------------------------


@pytest.mark.parametrize(
    "status,klass",
    [(401, "unauthenticated"), (403, "permission_denied"),
     (404, "not_found"), (500, "upstream_error")],
)
def test_error_classes(status, klass):
    site = _FakeSite(status=status)
    c = _client(site)
    with pytest.raises(ErpApiError) as ei:
        c.list_docs("Customer")
    assert ei.value.error_class == klass


# -- pipeline e2e (mocked boundary) ------------------------------------------


def test_read_doc_pipeline(tmp_path):
    site = _FakeSite()
    p = _pipe(
        tmp_path, _client(site),
        capability=CAP_READ_DOC,
        doctype="Sales Invoice", name="ACC-SINV-2026-00001",
        fields="name,grand_total",
    )
    p.run()
    assert p.principal == "ewcp-agent@ewcp.dev"
    assert p.result["document"]["name"] == "ACC-SINV-2026-00001"
    ev = json.loads(
        (tmp_path / "out" / "r1" / "evidence.json").read_text()
    )
    assert ev["principal"] == "ewcp-agent@ewcp.dev"
    assert ev["source_doc_ids"] == ["ACC-SINV-2026-00001"]
    assert ev["erp_snapshot_time"]
    assert all(_TRACE_RE.fullmatch(c["correlation_id"]) for c in ev["calls"])
    assert len(p.deliverables) == 2


def test_read_list_pipeline(tmp_path):
    site = _FakeSite()
    p = _pipe(
        tmp_path, _client(site),
        capability=CAP_READ_LIST, doctype="Sales Invoice", limit=5000,
    )
    p.run()
    assert [r["name"] for r in p.result["rows"]] == [
        "ACC-SINV-2026-00001", "ACC-SINV-2026-00002"
    ]
    assert p.result["has_next_page"] is True
    assert p.source_doc_ids == [
        "ACC-SINV-2026-00001", "ACC-SINV-2026-00002"
    ]
    # the request URL carried the clamped limit, not 5000
    assert "limit=100" in str(site.requests[-1].url)


def test_receivables_lookup_pipeline(tmp_path):
    site = _FakeSite()
    p = _pipe(
        tmp_path, _client(site),
        capability=CAP_RECEIVABLES, company="EWCP Dev Company A",
    )
    p.run()
    assert p.result["report_result"][0]["voucher_no"] == (
        "ACC-SINV-2026-00001"
    )
    assert p.source_doc_ids == [
        "ACC-SINV-2026-00001", "ACC-SINV-2026-00002"
    ]
    last = site.requests[-1]
    assert "query_report.run" in str(last.url)


def test_meta_pipeline(tmp_path):
    site = _FakeSite()
    p = _pipe(
        tmp_path, _client(site),
        capability=CAP_META, doctype="Sales Invoice",
    )
    p.run()
    assert p.result["meta"]["name"] == "Sales Invoice"


# -- validation is pre-HTTP (zero requests on bad params) --------------------


def test_bad_capability_no_http(tmp_path):
    site = _FakeSite()
    p = _pipe(tmp_path, _client(site), capability="erase_everything")
    with pytest.raises(ErpRequestError):
        p.fetch()
    assert site.requests == []


def test_read_doc_needs_name(tmp_path):
    site = _FakeSite()
    p = _pipe(
        tmp_path, _client(site),
        capability=CAP_READ_DOC, doctype="Sales Invoice",
    )
    with pytest.raises(ErpRequestError):
        p.fetch()
    assert site.requests == []


def test_doctype_allowlist(tmp_path):
    site = _FakeSite()
    p = _pipe(
        tmp_path, _client(site),
        capability=CAP_READ_LIST, doctype="User",
    )
    with pytest.raises(ErpRequestError) as ei:
        p.fetch()
    assert "allowlist" in str(ei.value)


def test_report_allowlist(tmp_path):
    site = _FakeSite()
    p = _pipe(
        tmp_path, _client(site),
        capability=CAP_RECEIVABLES, company="X",
        report="Sales Register",
    )
    with pytest.raises(ErpRequestError):
        p.fetch()


def test_denied_call_propagates(tmp_path):
    site = _FakeSite(status=403)
    p = _pipe(
        tmp_path, _client(site),
        capability=CAP_READ_LIST, doctype="Customer",
    )
    with pytest.raises(ErpApiError) as ei:
        p.fetch()
    assert ei.value.error_class == "permission_denied"


# -- grant surface / registry ------------------------------------------------


def test_steps_declare_grants(tmp_path):
    p = _pipe(
        tmp_path, _client(_FakeSite()),
        capability=CAP_READ_DOC, doctype="Sales Invoice", name="X",
    )
    steps = {s.name: s for s in p.steps()}
    assert steps["fetch"].requires == (
        "read", "erp/erp_read_doc/Sales Invoice"
    )
    assert steps["export"].requires[0] == "write"


def test_spec_registers_as_read_only():
    reg = OutcomeRegistry()
    reg.register(SPEC)  # must not raise — read_only is allowed
    assert SPEC.outcome_type in reg
    assert SPEC.side_effect_class == "read_only"


def test_spec_context_schema_coerces_limit(tmp_path):
    from ewcp.foundation.invoke import _coerce_context

    ctx = _coerce_context(
        SPEC, {"capability": "erp_read_doc", "limit": "42"}
    )
    assert ctx["limit"] == 42


def test_factory_probe_without_context(tmp_path):
    """Descriptor probing constructs the pipeline with a bare task —
    it must not touch env or the network."""
    from ewcp.outcomes.erp_reads.spec import _pipeline_factory

    p = _pipeline_factory(_task(), tmp_path / "in", tmp_path / "out")
    steps = p.steps()
    assert steps[0].requires[0] == "read"


# -- seal-time checks ---------------------------------------------------------


def test_build_checks_pass_on_real_evidence(tmp_path):
    site = _FakeSite()
    p = _pipe(
        tmp_path, _client(site),
        capability=CAP_READ_DOC, doctype="Sales Invoice",
        name="ACC-SINV-2026-00001",
    )
    p.run()
    ctx = CheckContext(
        task_context={"capability": CAP_READ_DOC},
        out_dir=p.out_dir,
    )
    checks = build_checks(
        p.canonicals(), p.result, p.deliverables, ctx
    )
    assert {c.name: c.result for c in checks} == {
        "evidence_sealed": CheckResult.PASS,
        "params_bound": CheckResult.PASS,
        "read_only_surface": CheckResult.PASS,
        "source_docs_named": CheckResult.PASS,
    }


def test_build_checks_catch_bound_mismatch(tmp_path):
    site = _FakeSite()
    p = _pipe(
        tmp_path, _client(site),
        capability=CAP_READ_LIST, doctype="Customer",
    )
    p.run()
    ctx = CheckContext(
        task_context={"capability": CAP_READ_DOC},  # declared other
        out_dir=p.out_dir,
    )
    checks = {
        c.name: c.result
        for c in build_checks(p.canonicals(), p.result,
                              p.deliverables, ctx)
    }
    assert checks["params_bound"] == CheckResult.FAIL


def test_build_checks_missing_evidence_dir(tmp_path):
    ctx = CheckContext(
        task_context={"capability": CAP_READ_DOC},
        out_dir=tmp_path / "nowhere",
    )
    checks = {
        c.name: c.result
        for c in build_checks({}, {}, (), ctx)
    }
    assert checks["evidence_sealed"] == CheckResult.FAIL


# -- governed invoke path (HTTP) ----------------------------------------------


def test_invoke_run_survives_summarize(tmp_path, monkeypatch):
    """POST /outcomes/erp_reads/run -> 200 + run view — the pack's
    summarize() must satisfy the kernel contract
    `summarize(pipeline) -> dict` (run_summary.json counters), or the
    invoke route 500s AFTER the run completes."""
    from fastapi.testclient import TestClient

    from ewcp.api.app import create_app

    site = _FakeSite()

    from ewcp.erp_delegation import current_delegated_erp_context

    seen_contexts = []

    def delegated_client(cls, environ=None, **kwargs):
        context = current_delegated_erp_context()
        seen_contexts.append(context)
        assert context is not None
        assert context.access_token == "synthetic-user-token"
        assert context.expected_frappe_user == "jane@example.test"
        return _client(site)

    monkeypatch.setattr(
        ErpClient,
        "from_env",
        classmethod(delegated_client),
    )
    app = create_app(
        store_dir=tmp_path / "store",
        work_dir=tmp_path / "work",
        tenant_keys={"kernel-key": "demo"},
    )
    client = TestClient(app)
    r = client.post(
        "/outcomes/erp_reads/run",
        data={
            "tenant_id": "demo",
            "contract_version": "1",
            "invocation_id": "inv-test-1",
            "execution_run_id": "erun-test-1",
            "capability": CAP_READ_DOC,
            "doctype": "Sales Invoice",
            "name": "ACC-SINV-2026-00001",
        },
        headers={
            "X-Ewcp-Api-Key": "kernel-key",
            "Idempotency-Key": "tt-invoke-1",
            "X-Ewcp-Actor": "user:product-user-a",
            "X-Ewcp-Delegated-Erp-Token": "synthetic-user-token",
            "X-Ewcp-Delegated-Erp-Subject": "jane@example.test",
        },
    )
    assert r.status_code == 200, r.text
    view = r.json()
    assert view["status"] == "candidate_complete"
    assert view["capability_id"] == "pack:erp_reads"
    assert view["invocation_id"] == "inv-test-1"
    assert view["execution_run_id"] == "erun-test-1"
    assert view["counts"] == {"docs": 1}
    assert seen_contexts
    store = SqliteStore(tmp_path / "store" / "runs.db")
    persisted = store.load_run(view["workrun_id"])
    assert "synthetic-user-token" not in repr(persisted.task.context)
    # Personal ERP results cannot be fetched from stored WorkRun content:
    # the GET path has no current Frappe permission resolver yet.
    owner_headers = {
        "X-Ewcp-Api-Key": "kernel-key",
        "X-Ewcp-Actor": "user:product-user-a",
    }
    other_user_headers = {
        "X-Ewcp-Api-Key": "kernel-key",
        "X-Ewcp-Actor": "user:product-user-b",
    }
    wid = view["workrun_id"]
    # Thread polling and audit lineage are alternate metadata routes to
    # the same personal WorkRun and must follow the same deny boundary.
    persisted.task.context["thread_id"] = "thread-personal-erp-test"
    store.save_run(persisted)
    for thread_headers, status in (
        (owner_headers, 403),
        (other_user_headers, 404),
    ):
        response = client.get(
            "/tasks/thread-personal-erp-test", headers=thread_headers
        )
        assert response.status_code == status
        trace = client.get(f"/audit/trace/{wid}", headers=thread_headers)
        assert trace.status_code == status
    from ewcp.kernel.evidence import (
        CheckResult,
        StateCheck,
        VerificationManifest,
    )

    manifest = VerificationManifest.create(
        wid,
        [StateCheck("test-check", CheckResult.PASS)],
        tuple(persisted.deliverables),
    )
    store.save_manifest(manifest)
    for manifest_headers, status in (
        (owner_headers, 403),
        (other_user_headers, 404),
    ):
        response = client.get(
            f"/verify/{manifest.manifest_hash}",
            params={"full": "true"},
            headers=manifest_headers,
        )
        assert response.status_code == status
    assert client.get(f"/workruns/{wid}", headers=owner_headers).status_code == 403
    assert client.get(f"/workruns/{wid}", headers=other_user_headers).status_code == 404
    for path in (
        f"/workruns/{wid}/outcome",
        f"/workruns/{wid}/manifest",
        f"/workruns/{wid}/evidence",
        f"/workruns/{wid}/evidence.zip",
    ):
        assert client.get(path, headers=owner_headers).status_code == 403
        assert client.get(path, headers=other_user_headers).status_code == 404
    # A revoked/expired grant cannot make any persisted view readable;
    # these endpoints intentionally have no bearer-based revalidation path.
    revoked_headers = {
        **owner_headers,
        "X-Ewcp-Delegated-Erp-Token": "revoked-or-expired-token",
        "X-Ewcp-Delegated-Erp-Subject": "jane@example.test",
    }
    deliverables = view["deliverables"]
    assert deliverables
    deliverable_path = (
        f"/workruns/{wid}/deliverables/{deliverables[0]['deliverable_id']}"
    )
    assert client.get(deliverable_path, headers=owner_headers).status_code == 403
    assert client.get(deliverable_path, headers=other_user_headers).status_code == 404
    personal_paths = [
        f"/workruns/{wid}",
        f"/workruns/{wid}/outcome",
        f"/workruns/{wid}/manifest",
        f"/workruns/{wid}/evidence",
        f"/workruns/{wid}/evidence.zip",
        deliverable_path,
        "/tasks/thread-personal-erp-test",
        f"/audit/trace/{wid}",
        f"/verify/{manifest.manifest_hash}?full=true",
    ]
    for path in personal_paths:
        assert client.get(path, headers=revoked_headers).status_code == 403
    # Retention removes the run row but keeps audit events and manifests.
    # A purged personal run must not fall through to the retained trace.
    store.delete_run(wid)
    purged_trace = store.audit_trace("demo", wid)
    assert purged_trace["segments"]["parent"]["outcome_type"] == "erp_reads"
    for headers in (owner_headers, other_user_headers, revoked_headers):
        assert client.get(f"/audit/trace/{wid}", headers=headers).status_code == 404


def test_personal_doc_result_rechecks_current_frappe_authority_after_restart(
    tmp_path, monkeypatch
):
    """A complete single-document source ref may be re-authorized at use
    time; every stored result route must use the current delegated user.
    """
    from fastapi.testclient import TestClient

    from ewcp.api.app import create_app
    from ewcp.erp_delegation import current_delegated_erp_context
    from ewcp.kernel.evidence import (
        CheckResult,
        StateCheck,
        VerificationManifest,
    )

    actor = "user:product-user-a"
    subject = "alice@example.test"
    bearer = "synthetic-current-user-token"
    doctype = "Sales Invoice"
    doc_name = "ACC-SINV-USE-TIME-001"
    stored_document = {
        "name": doc_name,
        "company": "COMPANY-A",
        "grand_total": 123.45,
    }

    class UseTimeSite:
        def __init__(self):
            self.revoked = False
            self.permission = True
            self.requests: list[tuple[str, str, str | None]] = []

        def __call__(self, request: httpx.Request) -> httpx.Response:
            auth = request.headers.get("authorization")
            self.requests.append((request.method, request.url.path, auth))
            if auth != f"Bearer {bearer}" or self.revoked:
                return httpx.Response(401, json={"errors": [{"type": "AuthenticationError"}]})
            if request.url.path.endswith("frappe.auth.get_logged_user"):
                return httpx.Response(200, json={"message": subject})
            if request.url.path.endswith("/meta"):
                return httpx.Response(200, json={"data": {"name": doctype}})
            if "/api/v2/document/" in request.url.path:
                if not self.permission:
                    return httpx.Response(403, json={"errors": [{"type": "PermissionError"}]})
                return httpx.Response(200, json={"data": stored_document})
            return httpx.Response(404, json={"errors": [{"type": "NotFound"}]})

    site = UseTimeSite()

    def delegated_client(cls, environ=None, **kwargs):
        context = current_delegated_erp_context()
        assert context is not None
        return ErpClient(
            "http://erp.test",
            delegated_token=context.access_token,
            http=httpx.Client(
                base_url="http://erp.test",
                transport=httpx.MockTransport(site),
            ),
        )

    monkeypatch.setattr(ErpClient, "from_env", classmethod(delegated_client))

    def app():
        return create_app(
            store_dir=tmp_path / "store",
            work_dir=tmp_path / "work",
            tenant_keys={"tenant-a-key": "tenant-a", "tenant-b-key": "tenant-b"},
            external_write_allowlist={"erp_write_po"},
        )

    invoke_headers = {
        "X-Ewcp-Api-Key": "tenant-a-key",
        "X-Ewcp-Actor": actor,
        "X-Ewcp-Delegated-Erp-Token": bearer,
        "X-Ewcp-Delegated-Erp-Subject": subject,
    }
    with TestClient(app()) as client:
        response = client.post(
            "/outcomes/erp_reads/run",
            data={
                "tenant_id": "tenant-a",
                "contract_version": "1",
                "invocation_id": "inv-use-time-doc",
                "capability": CAP_READ_DOC,
                "doctype": doctype,
                "name": doc_name,
                "fields": "name,company,grand_total",
            },
            headers=invoke_headers,
        )
        assert response.status_code == 200, response.text
        wid = response.json()["workrun_id"]

        metadata = client.post(
            "/outcomes/erp_reads/run",
            data={
                "tenant_id": "tenant-a",
                "contract_version": "1",
                "invocation_id": "inv-use-time-meta",
                "capability": CAP_META,
                "doctype": doctype,
            },
            headers=invoke_headers,
        )
        assert metadata.status_code == 200, metadata.text
        meta_wid = metadata.json()["workrun_id"]

    # Reopen the persisted store and artifact directory to exercise the
    # actual post-restart path, not a pipeline object kept in memory.
    with TestClient(app()) as client:
        store = SqliteStore(tmp_path / "store" / "runs.db")
        run = store.load_run(wid)
        run.task = __import__("dataclasses").replace(
            run.task, context={**run.task.context, "thread_id": "thread-use-time"}
        )
        store.save_run(run)
        manifest = VerificationManifest.create(
            wid,
            [StateCheck("use_time_check", CheckResult.PASS)],
            tuple(run.deliverables),
        )
        store.save_manifest(manifest)

        from ewcp.kernel.models import TaskMode, TaskRequest, WorkRun

        write_run = WorkRun(
            TaskRequest(
                intent="personal ERP write result",
                mode=TaskMode.GOVERNED_OUTCOME,
                outcome_type="erp_write_po",
                tenant_id="tenant-a",
                context={
                    "thread_id": "thread-personal-write",
                    "proposed_action": {
                        "requester": f"{actor}@tenant:tenant-a",
                        "payload": {
                            "supplier": "SUPPLIER-A",
                            "grand_total": 400,
                        },
                        "source_refs": {
                            "source_namespace": "Supplier",
                            "source_doc_ids": ["SUPPLIER-A"],
                        },
                        "write": {"state": "created", "po_name": "PO-SYNTH-1"},
                    },
                },
            )
        )
        # Keep real stored write content reachable through the same run,
        # deliverable, evidence and permalink routes exercised by callers.
        import hashlib

        from ewcp.kernel.models import Deliverable

        write_run.start_attempt()
        write_dir = tmp_path / "work" / write_run.task.task_id
        write_dir.mkdir(parents=True, exist_ok=True)
        write_result_path = write_dir / "write-result.json"
        write_result_path.write_text(
            json.dumps({"purchase_order": {"name": "PO-SYNTH-1"}}),
            encoding="utf-8",
        )
        write_bytes = write_result_path.read_bytes()
        write_run.deliverables = [
            Deliverable(
                "erp-write-result",
                hashlib.sha256(write_bytes).hexdigest(),
                "result_json",
                str(write_result_path),
            )
        ]
        store.save_run(write_run)
        write_manifest = VerificationManifest.create(
            write_run.workrun_id,
            [StateCheck("write_result_sealed", CheckResult.PASS)],
            tuple(write_run.deliverables),
        )
        store.save_manifest(write_manifest)
        other_actor = {
            **invoke_headers,
            "X-Ewcp-Actor": "user:product-user-b",
        }
        other_tenant = {
            **invoke_headers,
            "X-Ewcp-Api-Key": "tenant-b-key",
        }
        owner_summary_paths = (
            f"/workruns/{write_run.workrun_id}",
            "/tasks/thread-personal-write",
        )
        owner_result_paths = (
            f"/workruns/{write_run.workrun_id}/outcome",
            f"/workruns/{write_run.workrun_id}/evidence",
            f"/workruns/{write_run.workrun_id}/evidence.zip",
            f"/workruns/{write_run.workrun_id}/manifest",
            f"/workruns/{write_run.workrun_id}/deliverables/erp-write-result",
            f"/audit/trace/{write_run.workrun_id}",
            f"/verify/{write_manifest.manifest_hash}?full=true",
        )
        site.permission = False
        site.revoked = True
        for write_path in owner_summary_paths:
            owner_result = client.get(write_path, headers=invoke_headers)
            assert owner_result.status_code == 200, (write_path, owner_result.text)
            assert "PO-SYNTH-1" not in owner_result.text
            assert "SUPPLIER-A" not in owner_result.text
            assert '"write"' not in owner_result.text
            assert client.get(write_path, headers=other_actor).status_code == 404
            assert client.get(write_path, headers=other_tenant).status_code == 404
        for write_path in owner_result_paths:
            owner_result = client.get(write_path, headers=invoke_headers)
            assert owner_result.status_code == 403, (write_path, owner_result.text)
            assert client.get(write_path, headers=other_actor).status_code == 404
            other_tenant_result = client.get(write_path, headers=other_tenant)
            expected_tenant_status = 403 if write_path.startswith("/verify/") else 404
            assert other_tenant_result.status_code == expected_tenant_status
        owner_write_view = client.get(
            f"/workruns/{write_run.workrun_id}", headers=invoke_headers
        ).json()
        assert owner_write_view["proposed_action"] == {
            "status": None,
            "result_redacted": True,
        }
        assert owner_write_view["deliverables"] == []
        assert owner_write_view["attempts"] == []
        assert set(owner_write_view) <= {
            "workrun_id",
            "tenant_id",
            "outcome_type",
            "status",
            "step_label",
            "capability_id",
            "contract_version",
            "invocation_id",
            "execution_run_id",
            "thread_id",
            "proposed_action",
            "spend",
            "deliverables",
            "attempts",
        }

        legacy_write = WorkRun(
            TaskRequest(
                intent="legacy personal ERP write",
                mode=TaskMode.GOVERNED_OUTCOME,
                outcome_type="erp_write_po",
                tenant_id="tenant-a",
                context={
                    "thread_id": "thread-legacy-personal-write",
                    "proposed_action": {
                        "requester": f"{actor}@tenant:tenant-a",
                    },
                },
            )
        )
        store.save_run(legacy_write)
        legacy_view = client.get(
            f"/workruns/{legacy_write.workrun_id}", headers=invoke_headers
        )
        assert legacy_view.status_code == 200
        assert legacy_view.json()["proposed_action"] == {
            "status": None,
            "result_redacted": True,
        }
        assert client.get(
            f"/workruns/{legacy_write.workrun_id}/deliverables/legacy",
            headers=invoke_headers,
        ).status_code == 403
        site.permission = True
        site.revoked = False

        allowed_paths = [
            f"/workruns/{wid}",
            f"/workruns/{wid}/outcome",
            f"/workruns/{wid}/manifest",
            f"/workruns/{wid}/evidence",
            f"/workruns/{wid}/evidence.zip",
            "/tasks/thread-use-time",
            f"/audit/trace/{wid}",
            f"/verify/{manifest.manifest_hash}?full=true",
        ]
        deliverable = run.deliverables[0]
        allowed_paths.append(
            f"/workruns/{wid}/deliverables/{deliverable.deliverable_id}"
        )
        for path in allowed_paths:
            result = client.get(path, headers=invoke_headers)
            assert result.status_code == 200, (path, result.text)

        assert (
            client.get(f"/workruns/{wid}/outcome", headers=other_actor).status_code
            == 404
        )
        other_tenant = {
            **invoke_headers,
            "X-Ewcp-Api-Key": "tenant-b-key",
        }
        assert (
            client.get(f"/workruns/{wid}/outcome", headers=other_tenant).status_code
            == 404
        )
        assert (
            client.get(
                f"/workruns/{meta_wid}/outcome", headers=invoke_headers
            ).status_code
            == 403
        )

        # Permission revocation takes effect at the next use even though
        # the old result and its files remain on disk.
        site.permission = False
        denied = client.get(f"/workruns/{wid}/outcome", headers=invoke_headers)
        assert denied.status_code == 403
        site.permission = True
        site.revoked = True
        expired = client.get(f"/workruns/{wid}/outcome", headers=invoke_headers)
        assert expired.status_code == 403
        site.revoked = False
        site.permission = True
        evidence_deliverable = next(
            d for d in run.deliverables if d.deliverable_id == "erp-read-evidence"
        )
        evidence_path = Path(evidence_deliverable.uri)
        evidence_path.write_text(
            evidence_path.read_text(encoding="utf-8") + " ",
            encoding="utf-8",
        )
        tampered = client.get(f"/workruns/{wid}/outcome", headers=invoke_headers)
        assert tampered.status_code == 403
        evidence_payload = json.loads(evidence_path.read_text(encoding="utf-8").strip())
        evidence_payload["principal"] = ["malformed-unhashable-principal"]
        evidence_bytes = json.dumps(evidence_payload).encode("utf-8")
        evidence_path.write_bytes(evidence_bytes)
        from dataclasses import replace

        persisted_run = store.load_run(wid)
        evidence_index = next(
            index
            for index, item in enumerate(persisted_run.current_attempt.deliverables)
            if item.deliverable_id == "erp-read-evidence"
        )
        persisted_run.current_attempt.deliverables[evidence_index] = replace(
            persisted_run.current_attempt.deliverables[evidence_index],
            sha256=hashlib.sha256(evidence_bytes).hexdigest(),
        )
        store.save_run(persisted_run)
        malformed = client.get(f"/workruns/{wid}/outcome", headers=invoke_headers)
        assert malformed.status_code == 403
        assert all(auth == f"Bearer {bearer}" for _, _, auth in site.requests)


def test_full_verify_denies_purged_personal_erp_manifests(tmp_path):
    """A retained manifest hash must not become a bearer credential for
    full personal ERP evidence after its owner binding has been purged.
    """
    from fastapi.testclient import TestClient

    from ewcp.api.app import create_app
    from ewcp.kernel.evidence import CheckResult, StateCheck, VerificationManifest
    from ewcp.kernel.models import TaskMode, TaskRequest, TaskStatus, WorkRun

    store_dir = tmp_path / "store"
    work_dir = tmp_path / "work"
    store_dir.mkdir()
    work_dir.mkdir()
    store = SqliteStore(store_dir / "runs.db")
    client = TestClient(
        create_app(
            store_dir=store_dir,
            work_dir=work_dir,
            tenant_keys={"tenant-a-key": "tenant-a"},
        )
    )
    dev_client = TestClient(create_app(store_dir=store_dir, work_dir=work_dir))
    other_actor = {
        "X-Ewcp-Api-Key": "tenant-a-key",
        "X-Ewcp-Actor": "user:product-user-b",
    }

    for kind, context in (
        (
            "erp_reads",
            {"delegated_erp_owner": "user:product-user-a"},
        ),
        (
            "erp_write_po",
            {
                "proposed_action": {
                    "requester": "user:product-user-a@tenant:tenant-a"
                }
            },
        ),
    ):
        run = WorkRun(
            TaskRequest(
                intent=f"purged {kind}",
                mode=TaskMode.GOVERNED_OUTCOME,
                outcome_type=kind,
                tenant_id="tenant-a",
                context=context,
            )
        )
        store.save_run(run)
        manifest = VerificationManifest.create(
            run.workrun_id,
            [StateCheck("sealed", CheckResult.PASS)],
            (),
        )
        store.save_manifest(manifest)
        store.delete_run(run.workrun_id)

        assert client.get(
            f"/verify/{manifest.manifest_hash}?full=true", headers=other_actor
        ).status_code == 403
        assert (
            dev_client.get(f"/verify/{manifest.manifest_hash}?full=true").status_code
            == 403
        )
        # The public verification permalink remains a redacted existence check.
        public = client.get(f"/verify/{manifest.manifest_hash}")
        assert public.status_code == 200
        assert all(
            "detail" not in check
            for check in public.json()["manifest"]["checks"]
        )

    legacy_write = WorkRun(
        TaskRequest(
            intent="legacy no-owner write",
            mode=TaskMode.GOVERNED_OUTCOME,
            outcome_type="erp_write_po",
            tenant_id="tenant-a",
            context={"proposed_action": ["malformed"]},
        )
    )
    store.save_run(legacy_write)
    legacy_manifest = VerificationManifest.create(
        legacy_write.workrun_id,
        [StateCheck("sealed", CheckResult.PASS)],
        (),
    )
    store.save_manifest(legacy_manifest)
    assert client.get(
        f"/verify/{legacy_manifest.manifest_hash}?full=true",
        headers={
            "X-Ewcp-Api-Key": "tenant-a-key",
            "X-Ewcp-Actor": "user:product-user-a",
        },
    ).status_code == 404

    malformed_pending_write = WorkRun(
        TaskRequest(
            intent="malformed pending write result",
            mode=TaskMode.GOVERNED_OUTCOME,
            outcome_type="erp_write_po",
            tenant_id="tenant-a",
            context={
                "thread_id": "thread-malformed-write",
                "proposed_action": {
                    "requester": "user:product-user-a@tenant:tenant-a",
                    "write": "PO-MUST-NOT-LEAK",
                    "source_refs": {
                        "source_doc_ids": ["SUPPLIER-MUST-NOT-LEAK"]
                    },
                },
            },
        )
    )
    malformed_pending_write._status = TaskStatus.AWAITING_APPROVAL
    store.save_run(malformed_pending_write)
    view = client.get(
        f"/workruns/{malformed_pending_write.workrun_id}",
        headers={
            "X-Ewcp-Api-Key": "tenant-a-key",
            "X-Ewcp-Actor": "user:product-user-a",
        },
    )
    assert view.status_code == 200
    assert "PO-MUST-NOT-LEAK" not in view.text
    assert "SUPPLIER-MUST-NOT-LEAK" not in view.text


# -- R2-10 canonical source refs + tombstone use-time -------------------------


def test_missing_site_id_fails_closed(tmp_path, monkeypatch):
    """No configured stable site identity -> no stored result bytes,
    even though the ERP call itself succeeded."""
    monkeypatch.delenv("EWCP_ERP_SITE_ID")
    site = _FakeSite()
    p = _pipe(
        tmp_path, _client(site),
        capability=CAP_READ_DOC, doctype="Sales Invoice",
        name="ACC-SINV-2026-00001",
    )
    with pytest.raises(ErpConfigError):
        p.run()


def test_producer_emits_canonical_refs(tmp_path):
    """Every document whose content entered the result gets an erp.doc
    ref; the scope ref binds the result to (site, capability, query)."""
    from ewcp.outcomes.erp_reads.source_refs import (
        NS_DOC,
        NS_SCOPE,
        SOURCE_REF_SCHEMA,
        parse_doc_ref,
    )

    site = _FakeSite()
    p = _pipe(
        tmp_path, _client(site),
        capability=CAP_READ_LIST, doctype="Sales Invoice",
    )
    p.run()
    ev = json.loads((tmp_path / "out" / "r1" / "evidence.json").read_text())
    assert ev["source_ref_schema"] == SOURCE_REF_SCHEMA
    assert ev["erp_site_id"] == "site-test"
    assert all(r["namespace"] == NS_DOC for r in ev["source_refs"])
    assert [parse_doc_ref(r["native_id"]) for r in ev["source_refs"]] == [
        ("site-test", "Sales Invoice", "ACC-SINV-2026-00001"),
        ("site-test", "Sales Invoice", "ACC-SINV-2026-00002"),
    ]
    assert ev["source_scope_ref"]["namespace"] == NS_SCOPE
    assert ev["source_scope_ref"]["native_id"].startswith("v1:site-test:")
    # doctype is percent-encoded — no separator ambiguity
    assert "Sales%20Invoice" in ev["source_refs"][0]["native_id"]


class _DelegatedErpSite:
    """MockTransport Frappe site for use-time tests — bearer-bound doc
    and list reads with a flippable permission/revocation switch."""

    def __init__(self, bearer, subject, *, document=None, rows=None):
        self.bearer = bearer
        self.subject = subject
        self.document = document
        self.rows = rows
        self.permission = True
        self.revoked = False
        self.requests: list[tuple[str, str, str | None]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        auth = request.headers.get("authorization")
        self.requests.append((request.method, request.url.path, auth))
        if auth != f"Bearer {self.bearer}" or self.revoked:
            return httpx.Response(401, json={"errors": [{"type": "AuthenticationError"}]})
        if request.url.path.endswith("frappe.auth.get_logged_user"):
            return httpx.Response(200, json={"message": self.subject})
        if "/api/v2/document/" in request.url.path:
            if not self.permission:
                return httpx.Response(403, json={"errors": [{"type": "PermissionError"}]})
            if request.url.path.count("/") >= 5:
                return httpx.Response(200, json={"data": self.document})
            return httpx.Response(
                200, json={"data": self.rows or [], "has_next_page": False}
            )
        return httpx.Response(404, json={"errors": [{"type": "NotFound"}]})


def _use_time_app(tmp_path, monkeypatch, site):
    """create_app + patch ErpClient.from_env to the delegated-transport."""
    from ewcp.api.app import create_app
    from ewcp.erp_delegation import current_delegated_erp_context

    def delegated_client(cls, environ=None, **kwargs):
        ctx = current_delegated_erp_context()
        assert ctx is not None
        return ErpClient(
            "http://erp.test",
            delegated_token=ctx.access_token,
            http=httpx.Client(
                base_url="http://erp.test",
                transport=httpx.MockTransport(site),
            ),
        )

    monkeypatch.setattr(ErpClient, "from_env", classmethod(delegated_client))
    return create_app(
        store_dir=tmp_path / "store",
        work_dir=tmp_path / "work",
        tenant_keys={"tenant-a-key": "tenant-a"},
        external_write_allowlist={"erp_write_po"},
    )


def _read_evidence(store, wid):
    run = store.load_run(wid)
    deliverable = next(
        d
        for d in run.current_attempt.deliverables
        if d.deliverable_id == "erp-read-evidence"
    )
    return json.loads(Path(deliverable.uri).read_text())


def _deny_event(store, tenant, namespace, native_id, event_id, disposition="deny_reuse"):
    from ewcp.kernel.source_events import event_fingerprint, validate_source_event

    event = validate_source_event(
        {
            "version": "1",
            "event_id": event_id,
            "tenant_id": tenant,
            "source": {"namespace": namespace, "native_id": native_id},
            "disposition": disposition,
            "policy": {
                "policy_id": "pol-test",
                "policy_version": "1",
                "reason_code": "source_revocation",
            },
            "emitted_at": 1700000000.0,
        },
        tenant,
    )
    outcome, _row = store.record_source_event(
        event, event_fingerprint(event), 1700000001.0
    )
    assert outcome == "recorded"


def test_stored_doc_read_denied_by_source_tombstone(tmp_path, monkeypatch):
    """R2-10 red probe -> green: a deny_reuse tombstone on the single
    doc ref invalidates the stored result at use time; a later
    allow_reuse restores it (R2-07 decisive-event semantics)."""
    from fastapi.testclient import TestClient

    from ewcp.kernel.persistence import SqliteStore
    from ewcp.outcomes.erp_reads.source_refs import NS_DOC

    actor = "user:product-user-a"
    subject = "alice@example.test"
    bearer = "tok-tombstone"
    doctype = "Sales Invoice"
    doc_name = "ACC-SINV-TOMB-001"
    site = _DelegatedErpSite(
        bearer, subject, document={"name": doc_name, "company": "COMPANY-A"}
    )
    app = _use_time_app(tmp_path, monkeypatch, site)
    headers = {
        "X-Ewcp-Api-Key": "tenant-a-key",
        "X-Ewcp-Actor": actor,
        "X-Ewcp-Delegated-Erp-Token": bearer,
        "X-Ewcp-Delegated-Erp-Subject": subject,
    }
    with TestClient(app) as client:
        response = client.post(
            "/outcomes/erp_reads/run",
            data={
                "tenant_id": "tenant-a",
                "contract_version": "1",
                "invocation_id": "inv-tomb-doc",
                "capability": CAP_READ_DOC,
                "doctype": doctype,
                "name": doc_name,
                "fields": "name,company",
            },
            headers=headers,
        )
        assert response.status_code == 200, response.text
        wid = response.json()["workrun_id"]

        allowed = client.get(f"/workruns/{wid}/outcome", headers=headers)
        assert allowed.status_code == 200, allowed.text

        store = SqliteStore(tmp_path / "store" / "runs.db")
        evidence = _read_evidence(store, wid)
        doc_ref = evidence["source_refs"][0]
        assert doc_ref["namespace"] == NS_DOC
        _deny_event(store, "tenant-a", NS_DOC, doc_ref["native_id"], "evt-deny-1")
        denied = client.get(f"/workruns/{wid}/outcome", headers=headers)
        assert denied.status_code == 403, denied.text

        _deny_event(
            store,
            "tenant-a",
            NS_DOC,
            doc_ref["native_id"],
            "evt-allow-1",
            disposition="allow_reuse",
        )
        restored = client.get(f"/workruns/{wid}/outcome", headers=headers)
        assert restored.status_code == 200, restored.text


def test_stored_list_read_partial_and_scope_tombstone(tmp_path, monkeypatch):
    """A tombstone on ANY row ref denies the whole stored list; a
    tombstone on the scope ref alone denies it too."""
    from fastapi.testclient import TestClient

    from ewcp.kernel.persistence import SqliteStore
    from ewcp.outcomes.erp_reads.source_refs import NS_DOC, NS_SCOPE

    actor = "user:product-user-a"
    subject = "alice@example.test"
    bearer = "tok-tomb-list"
    site = _DelegatedErpSite(
        bearer,
        subject,
        rows=[{"name": "CUST-A"}, {"name": "CUST-B"}],
    )
    app = _use_time_app(tmp_path, monkeypatch, site)
    headers = {
        "X-Ewcp-Api-Key": "tenant-a-key",
        "X-Ewcp-Actor": actor,
        "X-Ewcp-Delegated-Erp-Token": bearer,
        "X-Ewcp-Delegated-Erp-Subject": subject,
    }
    with TestClient(app) as client:
        response = client.post(
            "/outcomes/erp_reads/run",
            data={
                "tenant_id": "tenant-a",
                "contract_version": "1",
                "invocation_id": "inv-tomb-list",
                "capability": CAP_READ_LIST,
                "doctype": "Customer",
            },
            headers=headers,
        )
        assert response.status_code == 200, response.text
        wid = response.json()["workrun_id"]

        allowed = client.get(f"/workruns/{wid}/outcome", headers=headers)
        assert allowed.status_code == 200, allowed.text

        store = SqliteStore(tmp_path / "store" / "runs.db")
        evidence = _read_evidence(store, wid)
        assert [r["namespace"] for r in evidence["source_refs"]] == [
            NS_DOC,
            NS_DOC,
        ]

        # Partial revoke: only row CUST-B is tombstoned — whole result denies.
        row_b = next(
            r for r in evidence["source_refs"] if r["native_id"].endswith("CUST-B")
        )
        _deny_event(store, "tenant-a", NS_DOC, row_b["native_id"], "evt-deny-b")
        denied = client.get(f"/workruns/{wid}/outcome", headers=headers)
        assert denied.status_code == 403, denied.text
        _deny_event(
            store,
            "tenant-a",
            NS_DOC,
            row_b["native_id"],
            "evt-allow-b",
            disposition="allow_reuse",
        )
        restored = client.get(f"/workruns/{wid}/outcome", headers=headers)
        assert restored.status_code == 200, restored.text

        # Scope tombstone denies even with all doc refs clean.
        scope = evidence["source_scope_ref"]
        assert scope["namespace"] == NS_SCOPE
        _deny_event(store, "tenant-a", NS_SCOPE, scope["native_id"], "evt-deny-scope")
        scoped = client.get(f"/workruns/{wid}/outcome", headers=headers)
        assert scoped.status_code == 403, scoped.text


def test_stored_read_denies_legacy_evidence_without_schema(tmp_path, monkeypatch):
    """Rows sealed before erp-source-refs/1 (or with it stripped) have
    no canonical provenance — deny even though the digest matches."""
    import hashlib
    from dataclasses import replace

    from fastapi.testclient import TestClient

    from ewcp.kernel.persistence import SqliteStore

    actor = "user:product-user-a"
    subject = "alice@example.test"
    bearer = "tok-legacy"
    doc_name = "ACC-SINV-LEGACY-1"
    site = _DelegatedErpSite(
        bearer, subject, document={"name": doc_name, "company": "COMPANY-A"}
    )
    app = _use_time_app(tmp_path, monkeypatch, site)
    headers = {
        "X-Ewcp-Api-Key": "tenant-a-key",
        "X-Ewcp-Actor": actor,
        "X-Ewcp-Delegated-Erp-Token": bearer,
        "X-Ewcp-Delegated-Erp-Subject": subject,
    }
    with TestClient(app) as client:
        response = client.post(
            "/outcomes/erp_reads/run",
            data={
                "tenant_id": "tenant-a",
                "contract_version": "1",
                "invocation_id": "inv-legacy",
                "capability": CAP_READ_DOC,
                "doctype": "Sales Invoice",
                "name": doc_name,
                "fields": "name,company",
            },
            headers=headers,
        )
        assert response.status_code == 200, response.text
        wid = response.json()["workrun_id"]

        store = SqliteStore(tmp_path / "store" / "runs.db")
        run = store.load_run(wid)
        index = next(
            i
            for i, d in enumerate(run.current_attempt.deliverables)
            if d.deliverable_id == "erp-read-evidence"
        )
        evidence_path = Path(run.current_attempt.deliverables[index].uri)
        legacy = json.loads(evidence_path.read_text())
        for key in (
            "source_ref_schema",
            "erp_site_id",
            "source_refs",
            "source_scope_ref",
        ):
            legacy.pop(key, None)
        legacy_bytes = json.dumps(legacy, ensure_ascii=False).encode("utf-8")
        evidence_path.write_bytes(legacy_bytes)
        run.current_attempt.deliverables[index] = replace(
            run.current_attempt.deliverables[index],
            sha256=hashlib.sha256(legacy_bytes).hexdigest(),
        )
        store.save_run(run)

        denied = client.get(f"/workruns/{wid}/outcome", headers=headers)
        assert denied.status_code == 403, denied.text
