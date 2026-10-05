"""MCP governed-backend shim tests (P2b).

Layers pinned:
- tool surface: tools/list emits exactly the three governed tools —
  intake, read, verify. No decision/approval/upload tool exists
  (governance: MCP callers observe, humans decide).
- wire shape: EwcpClient hits the real REST paths with the tenant key
  on X-Ewcp-Api-Key and Idempotency-Key pass-through.
- protocol: initialize negotiation, notification silence, JSON-RPC
  error codes, and a full serve() stdio roundtrip over StringIO.
- integration: tools/call -> EwcpClient -> the REAL FastAPI app via
  an injected TestClient (app in-process; no live socket).
- fail-closed: main() refuses to boot without EWCP_BASE_URL/EWCP_API_KEY.
"""
import io
import json
import urllib.parse

import httpx
import pytest
from fastapi.testclient import TestClient

from ewcp.api.app import create_app
from ewcp.mcp import server as srv
from ewcp.mcp.server import EwcpClient, handle_message, main, serve


def _client(handler=None, **kw):
    transport = None
    if handler is not None:
        transport = httpx.MockTransport(handler)
    return EwcpClient(
        "http://ewcp.test", "k-secret", transport=transport, **kw
    )


def _rpc(mid, method, params=None):
    msg = {"jsonrpc": "2.0", "id": mid, "method": method}
    if params is not None:
        msg["params"] = params
    return msg


def _call(mid, name, arguments):
    return _rpc(
        mid, "tools/call", {"name": name, "arguments": arguments}
    )


RUN_VIEW = {
    "workrun_id": "w1",
    "tenant_id": "demo",
    "outcome_type": "invoice_recon",
    "status": "awaiting_input",
    "step_label": "Chờ đầu vào",
    "intent": "đối soát hóa đơn tháng 9",
    "thread_id": "t1",
    "input_flags": [],
    "pending_questions": [
        {
            "decision_id": "d1",
            "kind": "missing_input",
            "prompt": "Thiếu đầu vào: Zip chứa file hóa đơn",
            "options": ["provided"],
            "options_v2": [{"id": "provided", "label": "provided"}],
        }
    ],
    "deliverables": [],
    "ingest_errors": [],
    "skipped": [],
}


# -- tool surface ---------------------------------------------------------


def test_tools_list_pins_governed_surface():
    client = _client(lambda r: httpx.Response(200, json={}))
    res = handle_message(client, _rpc(1, "tools/list"))
    assert res["id"] == 1 and "error" not in res
    tools = res["result"]["tools"]
    names = {t["name"] for t in tools}
    assert names == {"ewcp_submit_task", "ewcp_get_run", "ewcp_verify"}
    for t in tools:
        assert t["inputSchema"]["type"] == "object"
        assert t["description"]
    # governance pin: nothing on the surface mutates decisions or
    # uploads — approvals stay human-only in the pane
    assert not any(
        w in n for n in names for w in ("decision", "approve", "input")
    )


# -- wire shape ------------------------------------------------------------


def test_submit_task_posts_router_intake():
    seen = {}

    def handler(request):
        seen["req"] = request
        return httpx.Response(200, json=RUN_VIEW)

    client = _client(handler)
    res = handle_message(
        client,
        _call(
            7,
            "ewcp_submit_task",
            {
                "intent": "đối soát hóa đơn tháng 9",
                "context": {"ky": "2025-09", "mst_doanh_nghiep": "0123"},
                "idempotency_key": "k-1",
            },
        ),
    )
    assert "error" not in res
    out = res["result"]
    assert out["isError"] is False
    sc = out["structuredContent"]
    assert sc["status"] == "awaiting_input"
    # compact projection: options normalized to the slug contract
    assert sc["pending_questions"][0]["options"] == [
        {"id": "provided", "label": "provided"}
    ]
    req = seen["req"]
    assert req.method == "POST"
    assert req.url.path == "/tasks"
    assert req.headers["x-ewcp-api-key"] == "k-secret"
    assert req.headers["idempotency-key"] == "k-1"
    body = urllib.parse.parse_qs(req.content.decode())
    assert body["intent"] == ["đối soát hóa đơn tháng 9"]
    assert body["ky"] == ["2025-09"]
    assert body["mst_doanh_nghiep"] == ["0123"]


def test_submit_task_idempotent_replay_flagged():
    def handler(request):
        return httpx.Response(
            200, json=RUN_VIEW, headers={"Idempotent-Replay": "true"}
        )

    client = _client(handler)
    res = handle_message(
        client,
        _call(
            1,
            "ewcp_submit_task",
            {"intent": "đối soát", "idempotency_key": "dup"},
        ),
    )
    assert res["result"]["structuredContent"]["idempotent_replay"] is True


def test_submit_task_direct_outcome_dispatch():
    seen = {}

    def handler(request):
        seen["req"] = request
        return httpx.Response(200, json=RUN_VIEW)

    client = _client(handler)
    res = handle_message(
        client,
        _call(
            2,
            "ewcp_submit_task",
            {
                "intent": "ignored by the pack",
                "outcome_type": "invoice_recon",
                "context": {"ky": "2025-09", "mst_doanh_nghiep": "0123"},
            },
        ),
    )
    assert "error" not in res
    req = seen["req"]
    assert req.method == "POST"
    assert req.url.path == "/outcomes/invoice_recon/run"
    body = urllib.parse.parse_qs(req.content.decode())
    # spec-driven dispatch stamps intent from intent_template — the
    # caller's free text is not forwarded on this path
    assert "intent" not in body
    assert body["ky"] == ["2025-09"]


def test_get_run_roundtrip():
    seen = {}

    def handler(request):
        seen["req"] = request
        return httpx.Response(200, json=RUN_VIEW)

    client = _client(handler)
    res = handle_message(
        client, _call(3, "ewcp_get_run", {"workrun_id": "w1"})
    )
    assert seen["req"].method == "GET"
    assert seen["req"].url.path == "/workruns/w1"
    assert seen["req"].headers["x-ewcp-api-key"] == "k-secret"
    sc = res["result"]["structuredContent"]
    assert sc["workrun_id"] == "w1"
    assert sc["status"] == "awaiting_input"


def test_verify_roundtrip_trims_seal():
    seen = {}

    def handler(request):
        seen["req"] = request
        return httpx.Response(
            200,
            json={
                "manifest": {
                    "workrun_id": "w1",
                    "manifest_hash": "h123",
                    "seal": "hmac-value",
                    "deliverables": [
                        {
                            "deliverable_id": "d1",
                            "kind": "recon-json",
                            "sha256": "ab",
                            "name": "reconciliation.json",
                        }
                    ],
                    "checks": [
                        {
                            "name": "totals_match",
                            "result": "pass",
                            "detail": "{}",
                            "validator_ref": "v",
                            "evidence_hash": "e",
                        }
                    ],
                },
                "seal_ok": True,
                "workrun_id": "w1",
            },
        )

    client = _client(handler)
    res = handle_message(
        client, _call(4, "ewcp_verify", {"manifest_hash": "h123"})
    )
    assert seen["req"].url.path == "/verify/h123"
    sc = res["result"]["structuredContent"]
    assert sc["seal_ok"] is True
    assert sc["manifest"]["manifest_hash"] == "h123"
    assert "seal" not in sc["manifest"]
    assert sc["manifest"]["checks"][0]["result"] == "pass"


def test_upstream_error_is_tool_error_not_rpc():
    def handler(request):
        return httpx.Response(422, json={"detail": "intent is empty"})

    client = _client(handler)
    res = handle_message(
        client, _call(5, "ewcp_submit_task", {"intent": "x"})
    )
    # tool-level failure: JSON-RPC responds normally, isError flags it
    assert "error" not in res
    out = res["result"]
    assert out["isError"] is True
    assert "intent is empty" in out["content"][0]["text"]


def test_tools_never_hit_mutation_paths():
    """Governance pin: across every tool the client may only touch
    intake (/tasks, /outcomes/*/run) + read + verify paths — never
    decisions, inputs upload, or delete."""
    calls = []

    def handler(request):
        calls.append((request.method, request.url.path))
        return httpx.Response(200, json=RUN_VIEW)

    client = _client(handler)
    for call in (
        _call(1, "ewcp_submit_task", {"intent": "x"}),
        _call(
            2,
            "ewcp_submit_task",
            {"intent": "x", "outcome_type": "invoice_recon"},
        ),
        _call(3, "ewcp_get_run", {"workrun_id": "w1"}),
        _call(4, "ewcp_verify", {"manifest_hash": "h"}),
    ):
        handle_message(client, call)
    for method, path in calls:
        assert "/decisions" not in path
        assert "/inputs" not in path
        assert method != "DELETE"
        assert method == "GET" or path in ("/tasks",) or (
            path.startswith("/outcomes/") and path.endswith("/run")
        )


# -- protocol --------------------------------------------------------------


def test_initialize_negotiates_version():
    client = _client(lambda r: httpx.Response(200, json={}))
    res = handle_message(
        client,
        _rpc(
            1,
            "initialize",
            {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "t", "version": "0"},
            },
        ),
    )
    out = res["result"]
    assert out["protocolVersion"] == "2024-11-05"  # supported -> echo
    assert out["serverInfo"]["name"] == "ewcp-mcp"
    assert "tools" in out["capabilities"]
    # unknown requested version -> our newest supported
    res = handle_message(
        client,
        _rpc(2, "initialize", {"protocolVersion": "1999-01-01"}),
    )
    assert res["result"]["protocolVersion"] == "2025-06-18"


def test_unknown_method_and_tool_errors():
    client = _client(lambda r: httpx.Response(200, json={}))
    res = handle_message(client, _rpc(1, "resources/list"))
    assert res["error"]["code"] == -32601
    res = handle_message(
        client, _call(2, "ewcp_decide", {"workrun_id": "w"})
    )
    assert res["error"]["code"] == -32602
    res = handle_message(client, _call(3, "ewcp_get_run", {}))
    assert res["error"]["code"] == -32602


def test_notifications_get_no_response():
    client = _client(lambda r: httpx.Response(200, json={}))
    for notif in (
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "method": "notifications/cancelled"},
        {"jsonrpc": "2.0", "method": "bogus"},
        {"jsonrpc": "2.0", "method": "tools/list"},  # no id
    ):
        assert handle_message(client, notif) is None


def test_ping():
    client = _client(lambda r: httpx.Response(200, json={}))
    res = handle_message(client, _rpc(9, "ping"))
    assert res == {"jsonrpc": "2.0", "id": 9, "result": {}}


def test_serve_stdio_roundtrip():
    def handler(request):
        return httpx.Response(200, json=RUN_VIEW)

    client = _client(handler)
    lines = [
        json.dumps(
            _rpc(
                1,
                "initialize",
                {
                    "protocolVersion": "2025-06-18",
                    "capabilities": {},
                    "clientInfo": {"name": "t", "version": "0"},
                },
            )
        ),
        json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
        json.dumps(_rpc(2, "tools/list")),
        json.dumps(_call(3, "ewcp_get_run", {"workrun_id": "w1"})),
        "not json at all",
    ]
    inp = io.StringIO("\n".join(lines) + "\n")
    out = io.StringIO()
    serve(client, inp, out)
    replies = [json.loads(l) for l in out.getvalue().splitlines()]
    # notification produced no reply line; parse error answered with id null
    assert len(replies) == 4
    assert replies[0]["id"] == 1
    assert replies[0]["result"]["protocolVersion"] == "2025-06-18"
    assert replies[1]["id"] == 2
    assert len(replies[1]["result"]["tools"]) == 3
    assert replies[2]["id"] == 3
    assert replies[2]["result"]["structuredContent"]["workrun_id"] == "w1"
    assert replies[3]["error"]["code"] == -32700


# -- integration against the real FastAPI app -------------------------------


def test_roundtrip_against_real_app(tmp_path, monkeypatch):
    """tools/call -> EwcpClient -> ASGITransport -> real app (auth on).

    The router keyword-matches the intent into invoice_recon; with no
    files uploadable over MCP the run persists awaiting_input with a
    missing_input question — the governed handoff to a human."""
    monkeypatch.setenv("EWCP_SEAL_KEY", "ab" * 32)
    app = create_app(
        store_dir=tmp_path / "store",
        work_dir=tmp_path / "work",
        tenant_keys={"k-secret": "demo"},
        require_auth=True,
    )
    client = EwcpClient(
        "http://testserver", "k-secret", http_client=TestClient(app)
    )
    res = handle_message(
        client,
        _call(
            1,
            "ewcp_submit_task",
            {
                "intent": "đối soát hóa đơn tháng 9",
                "context": {"ky": "2025-09", "mst_doanh_nghiep": "0123"},
                "idempotency_key": "mcp-1",
            },
        ),
    )
    out = res["result"]
    assert out["isError"] is False
    sc = out["structuredContent"]
    assert sc["status"] == "awaiting_input"
    assert sc["outcome_type"] == "invoice_recon"
    wid = sc["workrun_id"]

    res = handle_message(
        client, _call(2, "ewcp_get_run", {"workrun_id": wid})
    )
    sc2 = res["result"]["structuredContent"]
    assert sc2["workrun_id"] == wid
    assert sc2["pending_questions"][0]["kind"] == "missing_input"

    # wrong tenant key -> 401 surfaces as a tool error
    bad = EwcpClient(
        "http://testserver", "wrong-key", http_client=TestClient(app)
    )
    res = handle_message(
        bad, _call(3, "ewcp_get_run", {"workrun_id": wid})
    )
    assert res["result"]["isError"] is True
    assert "401" in res["result"]["content"][0]["text"]


# -- fail-closed startup ----------------------------------------------------


def test_main_refuses_without_env(monkeypatch, capsys):
    monkeypatch.delenv("EWCP_BASE_URL", raising=False)
    monkeypatch.delenv("EWCP_API_KEY", raising=False)
    assert main() == 2
    err = capsys.readouterr().err
    assert "EWCP_BASE_URL" in err and "EWCP_API_KEY" in err


def test_main_refuses_bad_base_url(monkeypatch, capsys):
    monkeypatch.setenv("EWCP_BASE_URL", "not-a-url")
    monkeypatch.setenv("EWCP_API_KEY", "k")
    assert main() == 2
    assert "http" in capsys.readouterr().err
