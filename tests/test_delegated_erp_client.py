from __future__ import annotations

import httpx
import pytest
from fastapi.testclient import TestClient

from ewcp.api.app import create_app
from ewcp.outcomes.erp_reads.client import ErpClient, ErpConfigError
from ewcp.outcomes.erp_writes.client import ErpWriteClient
from ewcp.erp_delegation import delegated_erp_call
from ewcp.kernel.write_dispatch import WriteBridgeError


def test_personal_read_uses_bearer_identity_without_logging_token_or_frappe_pii(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level("INFO", logger="ewcp.erp_delegation")
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers["authorization"])
        return httpx.Response(200, json={"message": "jane@example.test"})

    http = httpx.Client(
        base_url="https://erp.example.test", transport=httpx.MockTransport(handler)
    )
    with delegated_erp_call(
        "user-bearer-token",
        expected_frappe_user="jane@example.test",
        tenant_id="tenant-a",
        actor="user:product-user-a",
        workrun_id="wr-test",
    ):
        client = ErpClient.from_env(
            {
                "EWCP_ERP_BASE_URL": "https://erp.example.test",
                "EWCP_ERP_API_KEY": "shared-key-must-not-be-used",
                "EWCP_ERP_API_SECRET": "shared-secret-must-not-be-used",
            },
            http=http,
        )
        assert client.whoami() == "jane@example.test"
    assert seen == ["Bearer user-bearer-token", "Bearer user-bearer-token"]
    assert "user-bearer-token" not in caplog.text
    assert "jane@example.test" not in caplog.text
    assert "user:product-user-a" not in caplog.text
    assert "frappe_identity_request_id=" in caplog.text


def test_personal_read_fails_closed_when_delegated_binding_is_missing() -> None:
    with pytest.raises(ErpConfigError, match="delegated Frappe identity"):
        with delegated_erp_call(None):
            ErpClient.from_env(
                {
                    "EWCP_ERP_BASE_URL": "https://erp.example.test",
                    "EWCP_ERP_API_KEY": "deployment-key",
                    "EWCP_ERP_API_SECRET": "deployment-secret",
                },
            )


def test_personal_write_uses_bearer_identity() -> None:
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers["authorization"])
        if request.url.path.endswith("frappe.auth.get_logged_user"):
            return httpx.Response(200, json={"message": "jane@example.test"})
        return httpx.Response(200, json={"message": {"name": "PO-1"}})

    http = httpx.Client(
        base_url="https://erp.example.test", transport=httpx.MockTransport(handler)
    )
    with delegated_erp_call(
        "jane-bearer-token",
        expected_frappe_user="jane@example.test",
        tenant_id="tenant-a",
        actor="user:product-user-a",
        workrun_id="wr-test",
    ):
        client = ErpWriteClient.from_env(
            {
                "EWCP_ERP_BASE_URL": "https://erp.example.test",
                "EWCP_ERP_API_KEY": "shared-key-must-not-be-used",
                "EWCP_ERP_API_SECRET": "shared-secret-must-not-be-used",
            },
            http=http,
        )
        client._request("POST", "/api/method/fake", request_id="req-1", json={})
    assert seen == ["Bearer jane-bearer-token", "Bearer jane-bearer-token"]


def test_personal_write_lookup_verifies_subject_then_uses_bearer_without_service_fallback() -> (
    None
):
    seen: list[tuple[str, str, str | None]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(
            (
                request.method,
                request.url.path,
                request.headers.get("authorization"),
            )
        )
        if request.url.path.endswith("frappe.auth.get_logged_user"):
            return httpx.Response(200, json={"message": "jane@example.test"})
        if request.url.path in {
            "/api/resource/Purchase Order",
            "/api/resource/Purchase%20Order",
        }:
            return httpx.Response(200, json={"data": []})
        return httpx.Response(404, json={"errors": [{"type": "NotFound"}]})

    http = httpx.Client(
        base_url="https://erp.example.test",
        transport=httpx.MockTransport(handler),
    )
    with delegated_erp_call(
        "jane-bearer-token",
        expected_frappe_user="jane@example.test",
        tenant_id="tenant-a",
        actor="user:product-user-a",
        workrun_id="wr-test",
    ):
        client = ErpWriteClient.from_env(
            {
                "EWCP_ERP_BASE_URL": "https://erp.example.test",
                "EWCP_ERP_API_KEY": "shared-key-must-not-be-used",
                "EWCP_ERP_API_SECRET": "shared-secret-must-not-be-used",
            },
            http=http,
        )
        assert client.lookup("synthetic-key") is None

    assert seen == [
        (
            "GET",
            "/api/method/frappe.auth.get_logged_user",
            "Bearer jane-bearer-token",
        ),
        (
            "GET",
            "/api/resource/Purchase Order",
            "Bearer jane-bearer-token",
        ),
    ]


def test_personal_write_source_state_verifies_subject_then_uses_bearer() -> None:
    seen: list[tuple[str, str, str | None]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(
            (
                request.method,
                request.url.path,
                request.headers.get("authorization"),
            )
        )
        if request.url.path.endswith("frappe.auth.get_logged_user"):
            return httpx.Response(200, json={"message": "jane@example.test"})
        if request.url.path == "/api/resource/Customer/CUST-001":
            return httpx.Response(
                200, json={"data": {"modified": "2026-10-17 10:00:00"}}
            )
        return httpx.Response(404, json={"errors": [{"type": "NotFound"}]})

    http = httpx.Client(
        base_url="https://erp.example.test",
        transport=httpx.MockTransport(handler),
    )
    with delegated_erp_call(
        "jane-bearer-token",
        expected_frappe_user="jane@example.test",
        tenant_id="tenant-a",
        actor="user:product-user-a",
        workrun_id="wr-test",
    ):
        client = ErpWriteClient.from_env(
            {
                "EWCP_ERP_BASE_URL": "https://erp.example.test",
                "EWCP_ERP_API_KEY": "shared-key-must-not-be-used",
                "EWCP_ERP_API_SECRET": "shared-secret-must-not-be-used",
            },
            http=http,
        )
        assert client.source_state(
            {"source_namespace": "Customer", "source_doc_ids": ["CUST-001"]}
        ) == {"revision": '[["CUST-001","2026-10-17 10:00:00"]]'}

    assert seen == [
        (
            "GET",
            "/api/method/frappe.auth.get_logged_user",
            "Bearer jane-bearer-token",
        ),
        (
            "GET",
            "/api/resource/Customer/CUST-001",
            "Bearer jane-bearer-token",
        ),
    ]


def test_delegated_identity_mismatch_fails_before_erp_write_and_does_not_log_token(
    caplog: pytest.LogCaptureFixture,
) -> None:
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.path)
        return httpx.Response(200, json={"message": "mallory@example.test"})

    http = httpx.Client(
        base_url="https://erp.example.test", transport=httpx.MockTransport(handler)
    )
    with delegated_erp_call(
        "must-not-appear-in-logs",
        expected_frappe_user="jane@example.test",
        tenant_id="tenant-a",
        actor="user:product-user-a",
    ):
        client = ErpWriteClient.from_env(
            {"EWCP_ERP_BASE_URL": "https://erp.example.test"},
            http=http,
        )
        with pytest.raises(WriteBridgeError, match="verification failed"):
            client._request("POST", "/api/method/fake", request_id="req-1", json={})
    assert seen == ["/api/method/frappe.auth.get_logged_user"]
    assert "must-not-appear-in-logs" not in caplog.text
    assert "mallory@example.test" not in caplog.text


def test_erp_read_endpoint_requires_actor_token_and_frappe_subject_before_admission(
    tmp_path,
    monkeypatch,
) -> None:
    monkeypatch.setenv("EWCP_ERP_BASE_URL", "https://erp.example.test")
    app = create_app(
        store_dir=tmp_path / "store",
        work_dir=tmp_path / "work",
        tenant_keys={"kernel-key": "tenant-a"},
    )
    with TestClient(app) as client:
        response = client.post(
            "/outcomes/erp_reads/run",
            headers={"X-Ewcp-Api-Key": "kernel-key"},
            data={"tenant_id": "tenant-a"},
        )
    assert response.status_code == 401
    assert response.json()["error"] == "delegated_erp_identity_required"
