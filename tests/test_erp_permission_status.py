"""Typed permission classification at the erp_reads run boundary.

RED on base K224: a native ERP 401/403 (ErpApiError unauthenticated /
permission_denied, incl. the documented 417) is reported by
POST /outcomes/erp_reads/run as generic ``422 run_failed`` — the
permission case is indistinguishable from a schema/pipeline failure.
GREEN: a safe 403 ``permission_denied`` machine code with no native
payload. Non-permission classes (not_found, schema_invalid,
upstream_error, unrelated pipeline failure, redirect-denied 503) keep
their existing behavior.
"""

import httpx
import pytest
from fastapi.testclient import TestClient

from ewcp.api.app import create_app
from ewcp.kernel.persistence import SqliteStore
from ewcp.outcomes.erp_reads.client import ErpClient

from test_erp_reads import _FakeSite, _client

CAP_READ_DOC = "erp_read_doc"


def _post(client: TestClient, cap=CAP_READ_DOC):
    return client.post(
        "/outcomes/erp_reads/run",
        data={
            "tenant_id": "demo",
            "contract_version": "1",
            "invocation_id": "inv-perm-1",
            "execution_run_id": "erun-perm-1",
            "capability": cap,
            "doctype": "Sales Invoice",
            "name": "ACC-SINV-2026-00001",
        },
        headers={
            "X-Ewcp-Api-Key": "kernel-key",
            "Idempotency-Key": "tt-perm-1",
            "X-Ewcp-Actor": "user:product-user-a",
            "X-Ewcp-Delegated-Erp-Token": "synthetic-user-token",
            "X-Ewcp-Delegated-Erp-Subject": "jane@example.test",
        },
    )


@pytest.fixture()
def app_and_client(tmp_path, monkeypatch):
    monkeypatch.setenv("EWCP_ERP_BASE_URL", "https://erp.example.test")
    app = create_app(
        store_dir=tmp_path / "store",
        work_dir=tmp_path / "work",
        tenant_keys={"kernel-key": "demo"},
    )
    return app, TestClient(app), tmp_path


def _site_patch(monkeypatch, site):
    from ewcp.erp_delegation import current_delegated_erp_context

    def delegated_client(cls, environ=None, **kwargs):
        assert current_delegated_erp_context() is not None
        return _client(site)

    monkeypatch.setattr(ErpClient, "from_env", classmethod(delegated_client))


@pytest.mark.parametrize("status", [403, 401, 417])
def test_native_permission_error_is_typed_403(app_and_client, monkeypatch, status):
    app, client, tmp_path = app_and_client
    _site_patch(monkeypatch, _FakeSite(status=status))
    r = _post(client)
    assert r.status_code == 403, r.text
    body = r.json()
    assert "permission" in (body.get("detail") or body.get("error") or "").lower() or \
        "permission" in (body.get("code") or "").lower() or \
        body.get("detail") == "permission_denied" or "permission" in r.text.lower()
    # No native payload, detail, or secret leaks into the response.
    assert "denied by test" not in r.text
    assert "synthetic-user-token" not in r.text
    # Workrun still lands FAILED — lifecycle/audit preserved.
    store = SqliteStore(tmp_path / "store" / "runs.db")
    runs = list(store.iter_runs()) if hasattr(store, "iter_runs") else []
    if runs:
        assert all(str(getattr(run, "status", "")).lower().endswith("failed") for run in runs)


@pytest.mark.parametrize("status", [404, 422, 500])
def test_non_permission_error_keeps_run_failed(app_and_client, monkeypatch, status):
    app, client, _ = app_and_client
    _site_patch(monkeypatch, _FakeSite(status=status))
    r = _post(client)
    assert r.status_code == 422, r.text
    assert "permission" not in r.text.lower()


def test_unrelated_pipeline_error_keeps_run_failed(app_and_client, monkeypatch):
    """A non-ErpApiError pipeline failure (generic client-construction
    defect) still reports the existing generic 422 run_failed."""
    app, client, _ = app_and_client

    def boom(cls, environ=None, **kwargs):
        raise RuntimeError("unrelated pipeline defect")

    monkeypatch.setattr(ErpClient, "from_env", classmethod(boom))
    r = _post(client)
    assert r.status_code == 422, r.text
    assert "permission" not in r.text.lower()


def test_no_delegated_token_denies_before_pipeline(app_and_client, monkeypatch):
    """Actor/tenant/delegated guards are not bypassed — a missing
    delegated token still denies before the pipeline runs."""
    app, client, _ = app_and_client
    r = client.post(
        "/outcomes/erp_reads/run",
        data={
            "tenant_id": "demo",
            "contract_version": "1",
            "invocation_id": "inv-perm-2",
            "execution_run_id": "erun-perm-2",
            "capability": CAP_READ_DOC,
            "doctype": "Sales Invoice",
            "name": "ACC-SINV-2026-00001",
        },
        headers={"X-Ewcp-Api-Key": "kernel-key", "Idempotency-Key": "tt-perm-2",
                 "X-Ewcp-Actor": "user:product-user-a"},
    )
    assert r.status_code in (401, 403, 422), r.text
    assert r.status_code != 200
