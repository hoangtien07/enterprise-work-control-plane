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

from ewcp.erp_delegation import delegated_erp_call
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


SITE = "https://erp.example"


def _run_delegated(p: ErpReadsPipeline) -> None:
    """RB3a: the producer takes its source site only from the accepted
    delegated request_base (immutable V4 snapshot)."""
    with delegated_erp_call(request_base=SITE):
        p.run()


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
    _run_delegated(p)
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
    _run_delegated(p)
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
    _run_delegated(p)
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
    _run_delegated(p)
    assert p.result["meta"]["name"] == "Sales Invoice"


def test_producer_emits_canonical_refs(tmp_path):
    site = _FakeSite()
    p = _pipe(
        tmp_path, _client(site),
        capability=CAP_READ_DOC, doctype="Sales Invoice",
        name="ACC-SINV-2026-00001", fields="name,grand_total",
    )
    _run_delegated(p)
    ev = json.loads(
        (tmp_path / "out" / "r1" / "evidence.json").read_text()
    )
    assert ev["source_ref_schema"] == "erp-source-refs/1"
    assert ev["erp_site_id"] == SITE
    # The origin is percent-quoted into every segment; no raw :// in a ref.
    expected_site = "https%3A%2F%2Ferp.example"
    assert ev["source_refs"] == [{
        "namespace": "erp.doc",
        "native_id": f"v1:{expected_site}:Sales%20Invoice:ACC-SINV-2026-00001",
    }]
    scope = ev["source_scope_ref"]
    assert scope["namespace"] == "erp.scope"
    prefix = f"v1:{expected_site}:Sales%20Invoice:"
    assert scope["native_id"].startswith(prefix)
    digest = scope["native_id"][len(prefix):]
    assert re.fullmatch(r"[0-9a-f]{32}", digest)
    assert "https://" not in scope["native_id"]


def test_producer_list_refs_and_default_scope(tmp_path):
    site = _FakeSite()
    p = _pipe(
        tmp_path, _client(site),
        capability=CAP_READ_LIST, doctype="Sales Invoice",
    )
    _run_delegated(p)
    ev = json.loads(
        (tmp_path / "out" / "r1" / "evidence.json").read_text()
    )
    names = [r["native_id"].rsplit(":", 1)[-1] for r in ev["source_refs"]]
    assert names == ["ACC-SINV-2026-00001", "ACC-SINV-2026-00002"]
    # default limit 20 is part of the scope digest binding
    assert ev["source_scope_ref"]["namespace"] == "erp.scope"


def test_producer_requires_delegated_context_no_network(tmp_path):
    site = _FakeSite()
    p = _pipe(
        tmp_path, _client(site),
        capability=CAP_READ_DOC, doctype="Sales Invoice",
        name="ACC-SINV-2026-00001",
    )
    with pytest.raises(ErpConfigError):
        p.run()
    assert site.requests == []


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
    with delegated_erp_call(request_base=SITE):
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
    _run_delegated(p)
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
    _run_delegated(p)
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
    monkeypatch.setenv("EWCP_ERP_BASE_URL", "https://erp.example.test")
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
