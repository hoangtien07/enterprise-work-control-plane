"""MCP governed-backend shim — EWCP over stdio JSON-RPC (P2b).

External agents (Claude Desktop, Cursor, ...) reach the governed lane
through MCP tools. This process is a plumbing layer over the running
EWCP intake REST API — it never embeds the kernel.

Surface (intake + read + verify — governance stays in the pane):
    ewcp_submit_task   POST /tasks (router intake + Idempotency-Key),
                       or POST /outcomes/{type}/run when outcome_type is
                       given (spec-driven dispatch)
    ewcp_get_run       GET /workruns/{id} — status + pending questions
    ewcp_verify        GET /verify/{manifest_hash} — public seal permalink

Deliberately NOT exposed: the exploratory lane, file uploads (a run
missing required inputs lands awaiting_input and a human supplies the
files in the pane), decisions/approvals, deletions. An MCP caller can
start and observe governed work; it cannot approve it.

Transport: newline-delimited JSON-RPC 2.0 on stdin/stdout (MCP stdio
transport). Hand-rolled — the `mcp` SDK is not a project dependency and
the surface is three tools. stdout carries protocol frames only; logs
go to stderr.

Auth (fail-closed, caller-scoped): EWCP_BASE_URL + EWCP_API_KEY are read
once at startup; the process refuses to boot without either — the
tenant key is never a tool argument. EWCP_TENANT_ID is optional and
only needed against dev-mode servers (no tenant keys configured).
"""

from __future__ import annotations

import json
import logging
import os
import sys
from urllib.parse import quote
from typing import IO

import httpx

logger = logging.getLogger("ewcp.mcp")

SERVER_INFO = {"name": "ewcp-mcp", "version": "0.1.0"}
SUPPORTED_PROTOCOL_VERSIONS = ("2024-11-05", "2025-03-26", "2025-06-18")
DEFAULT_PROTOCOL_VERSION = SUPPORTED_PROTOCOL_VERSIONS[-1]

PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
INTERNAL_ERROR = -32603

_MISSING = object()


class UpstreamError(Exception):
    """Non-2xx or transport failure talking to the EWCP REST API.

    `status` is None when the request never got a response (timeout,
    connection refused)."""

    def __init__(self, status: int | None, detail: str):
        super().__init__(detail)
        self.status = status
        self.detail = detail


class RpcError(Exception):
    def __init__(self, code: int, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def _form_context(context: dict | None) -> dict[str, str]:
    """MCP `context` object -> flat string form fields the intake
    endpoints read (declared spec context keys only — undeclared keys
    are dropped server-side)."""
    out: dict[str, str] = {}
    for k, v in (context or {}).items():
        if not isinstance(k, str) or not k:
            raise RpcError(INVALID_PARAMS, "context keys must be strings")
        if isinstance(v, bool):
            out[k] = "true" if v else "false"
        elif isinstance(v, (int, float)):
            out[k] = str(v)
        elif isinstance(v, str):
            out[k] = v
        elif v is None:
            continue
        else:
            raise RpcError(
                INVALID_PARAMS,
                f"context[{k!r}] must be a string/number/bool",
            )
    return out


def _project_run(view: dict, *, idempotent_replay: bool = False) -> dict:
    """Compact, stable view of a run for MCP callers — pending
    questions keep the options_v2 {id,label} shape (the slug is what a
    human answer posts back; the pane decides, we only read)."""
    if view.get("status") == "clarify":
        return {
            "status": "clarify",
            "clarify_question": view.get("clarify_question"),
            "router_via": view.get("router_via"),
            "assist_available": view.get("assist_available"),
        }
    out: dict = {}
    for k in (
        "workrun_id",
        "outcome_type",
        "status",
        "step_label",
        "input_flags",
        "counts",
        "ingest_errors",
        "skipped",
        "decision",
        "error",
    ):
        if k in view:
            out[k] = view[k]
    out["pending_questions"] = [
        {
            "decision_id": q.get("decision_id"),
            "kind": q.get("kind"),
            "prompt": q.get("prompt"),
            # options_v2 wins: {id,label} — id is the dispatch slug a
            # human answer posts back; fall back to bare labels.
            "options": q.get("options_v2")
            or [{"id": o, "label": o} for o in q.get("options") or ()],
        }
        for q in view.get("pending_questions") or ()
    ]
    out["deliverables"] = [
        {
            "deliverable_id": d.get("deliverable_id"),
            "kind": d.get("kind"),
            "name": d.get("name"),
            "sha256": d.get("sha256"),
        }
        for d in view.get("deliverables") or ()
    ]
    if idempotent_replay:
        out["idempotent_replay"] = True
    return out


class EwcpClient:
    """Thin httpx wrapper over the governed REST surface. The tenant
    api key rides on every request as X-Ewcp-Api-Key (extension contract
    header; the app also accepts X-Api-Key)."""

    def __init__(
        self,
        base_url: str,
        api_key: str,
        *,
        tenant_id: str | None = None,
        timeout_s: float = 120.0,
        transport: httpx.BaseTransport | None = None,
        http_client: httpx.Client | None = None,
    ):
        self.tenant_id = tenant_id
        self._api_key = api_key
        # http_client injection point: tests pass a TestClient (the real
        # app in-process); the auth header still rides on every request.
        self._http = http_client or httpx.Client(
            base_url=base_url.rstrip("/"),
            timeout=timeout_s,
            transport=transport,
        )

    def close(self) -> None:
        self._http.close()

    def _request(
        self,
        method: str,
        path: str,
        *,
        data: dict | None = None,
        headers: dict | None = None,
    ) -> httpx.Response:
        h = {"X-Ewcp-Api-Key": self._api_key}
        if headers:
            h.update(headers)
        try:
            resp = self._http.request(method, path, data=data, headers=h)
        except httpx.TimeoutException:
            raise UpstreamError(None, "EWCP request timed out")
        except httpx.HTTPError as exc:
            raise UpstreamError(None, f"EWCP unreachable: {exc}")
        if resp.status_code >= 400:
            detail = resp.text[:500]
            try:
                body = resp.json()
                if isinstance(body, dict) and body.get("detail"):
                    detail = str(body["detail"])
            except (json.JSONDecodeError, ValueError):
                pass
            raise UpstreamError(resp.status_code, detail)
        return resp

    def submit_task(
        self,
        *,
        intent: str,
        outcome_type: str | None = None,
        context: dict | None = None,
        idempotency_key: str | None = None,
    ) -> dict:
        """POST /tasks (router intake) or /outcomes/{type}/run when a
        pack slug is pinned. No file uploads: a governed run missing
        required inputs persists as awaiting_input for a human to feed."""
        form = _form_context(context)
        if self.tenant_id:
            form["tenant_id"] = self.tenant_id
        if outcome_type:
            resp = self._request(
                "POST",
                "/outcomes/" + quote(outcome_type, safe="") + "/run",
                data=form,
            )
            return _project_run(resp.json())
        form["intent"] = intent
        headers = {}
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key
        resp = self._request("POST", "/tasks", data=form, headers=headers)
        replayed = (
            resp.headers.get("idempotent-replay", "").lower() == "true"
        )
        return _project_run(resp.json(), idempotent_replay=replayed)

    def get_run(self, workrun_id: str) -> dict:
        resp = self._request(
            "GET", "/workruns/" + quote(workrun_id, safe="")
        )
        return _project_run(resp.json())

    def verify(self, manifest_hash: str) -> dict:
        """Public seal permalink — attests a sealed manifest exists for
        this hash. Does NOT re-check deliverable bytes (that is the
        POST /verify upload path, out of scope here)."""
        resp = self._request(
            "GET", "/verify/" + quote(manifest_hash, safe="")
        )
        body = resp.json()
        manifest = body.get("manifest") or {}
        manifest.pop("seal", None)  # HMAC value is noise for callers
        return {
            "workrun_id": body.get("workrun_id"),
            "seal_ok": body.get("seal_ok"),
            "manifest": manifest,
        }


TOOLS = [
    {
        "name": "ewcp_submit_task",
        "description": (
            "Submit work to the EWCP governed lane. By default the "
            "intent router picks the outcome pack (POST /tasks); pass "
            "outcome_type to dispatch a registered pack directly "
            "(POST /outcomes/{type}/run — the pack stamps its own "
            "intent, so `intent` is unused on that path). Returns the "
            "run view: status awaiting_input means a human must supply "
            "files or answer a pending question in the pane; clarify "
            "means the router needs a clearer intent. Approving "
            "decisions is deliberately not available over MCP."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "intent": {
                    "type": "string",
                    "description": "Free-form work request (Vietnamese ok)",
                },
                "outcome_type": {
                    "type": "string",
                    "description": (
                        "Optional registered pack slug (e.g. "
                        "invoice_recon, dossier_check) — direct "
                        "spec-driven dispatch instead of routing"
                    ),
                },
                "context": {
                    "type": "object",
                    "description": (
                        "Declared context fields for the pack (e.g. "
                        "ky=YYYY-MM, mst_doanh_nghiep for invoice_recon)"
                    ),
                    "additionalProperties": {
                        "type": ["string", "number", "boolean"],
                    },
                },
                "idempotency_key": {
                    "type": "string",
                    "description": (
                        "Caller-chosen dedupe key for router intake; a "
                        "repeat key returns the first run instead of "
                        "spawning a duplicate"
                    ),
                },
            },
            "required": ["intent"],
            "additionalProperties": False,
        },
        "annotations": {
            "readOnlyHint": False,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False,
        },
    },
    {
        "name": "ewcp_get_run",
        "description": (
            "Read a governed run: status, step_label, pending questions "
            "(options are {id,label} — the id slug is what a human "
            "answer posts back in the pane), deliverables, ingest "
            "errors, latest decision."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "workrun_id": {
                    "type": "string",
                    "description": "Run id returned by ewcp_submit_task",
                }
            },
            "required": ["workrun_id"],
            "additionalProperties": False,
        },
        "annotations": {
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False,
        },
    },
    {
        "name": "ewcp_verify",
        "description": (
            "Verify a sealed manifest by its hash (public permalink): "
            "returns the manifest (checks + declared deliverable "
            "digests) and seal_ok — true when the HMAC seal recomputes "
            "server-side, null when the server has no seal key. This "
            "attests the seal exists; byte-level file integrity needs "
            "the upload verify path."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "manifest_hash": {
                    "type": "string",
                    "description": "manifest_hash from a verified run",
                }
            },
            "required": ["manifest_hash"],
            "additionalProperties": False,
        },
        "annotations": {
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False,
        },
    },
]

_TOOL_NAMES = {t["name"] for t in TOOLS}

_INSTRUCTIONS = (
    "EWCP governed lane. ewcp_submit_task starts work; a run needing "
    "inputs or judgment returns pending_questions that only a human "
    "answers in the pane — poll with ewcp_get_run, never try to decide "
    "via this server (no decision tool exists by design). ewcp_verify "
    "checks a sealed manifest hash."
)


def _require_str(args: dict, name: str) -> str:
    v = args.get(name)
    if not isinstance(v, str) or not v.strip():
        raise RpcError(INVALID_PARAMS, f"{name}: non-empty string required")
    return v


def _tool_submit(client: EwcpClient, args: dict) -> dict:
    intent = _require_str(args, "intent")
    outcome_type = args.get("outcome_type")
    if outcome_type is not None:
        outcome_type = _require_str(args, "outcome_type")
    idem = args.get("idempotency_key")
    if idem is not None and not isinstance(idem, str):
        raise RpcError(INVALID_PARAMS, "idempotency_key must be a string")
    context = args.get("context")
    if context is not None and not isinstance(context, dict):
        raise RpcError(INVALID_PARAMS, "context must be an object")
    return client.submit_task(
        intent=intent,
        outcome_type=outcome_type,
        context=context,
        idempotency_key=idem,
    )


def _tool_get_run(client: EwcpClient, args: dict) -> dict:
    return client.get_run(_require_str(args, "workrun_id"))


def _tool_verify(client: EwcpClient, args: dict) -> dict:
    return client.verify(_require_str(args, "manifest_hash"))


_TOOL_FUNCS = {
    "ewcp_submit_task": _tool_submit,
    "ewcp_get_run": _tool_get_run,
    "ewcp_verify": _tool_verify,
}


def _tools_call(client: EwcpClient, params) -> dict:
    if not isinstance(params, dict):
        raise RpcError(INVALID_PARAMS, "tools/call params must be an object")
    name = params.get("name")
    args = params.get("arguments") or {}
    if not isinstance(name, str) or name not in _TOOL_NAMES:
        raise RpcError(INVALID_PARAMS, f"unknown tool: {name!r}")
    if not isinstance(args, dict):
        raise RpcError(INVALID_PARAMS, "arguments must be an object")
    try:
        structured = _TOOL_FUNCS[name](client, args)
    except RpcError:
        raise
    except UpstreamError as exc:
        status = f"HTTP {exc.status}" if exc.status else "unreachable"
        return {
            "content": [
                {"type": "text", "text": f"EWCP {status}: {exc.detail}"}
            ],
            "isError": True,
        }
    return {
        "content": [
            {
                "type": "text",
                "text": json.dumps(structured, ensure_ascii=False),
            }
        ],
        "structuredContent": structured,
        "isError": False,
    }


def _initialize(params) -> dict:
    requested = (params or {}).get("protocolVersion") if isinstance(params, dict) else None
    version = (
        requested
        if requested in SUPPORTED_PROTOCOL_VERSIONS
        else DEFAULT_PROTOCOL_VERSION
    )
    return {
        "protocolVersion": version,
        "capabilities": {"tools": {"listChanged": False}},
        "serverInfo": dict(SERVER_INFO),
        "instructions": _INSTRUCTIONS,
    }


def _dispatch(client: EwcpClient, method: str, params):
    if method == "initialize":
        return _initialize(params)
    if method == "ping":
        return {}
    if method == "tools/list":
        return {"tools": TOOLS}
    if method == "tools/call":
        return _tools_call(client, params)
    raise RpcError(METHOD_NOT_FOUND, f"method not found: {method}")


def handle_message(client: EwcpClient, msg) -> dict | None:
    """One decoded JSON-RPC message -> the response dict to write, or
    None (notifications produce no response — even on error). Never
    raises."""
    if not isinstance(msg, dict):
        return {
            "jsonrpc": "2.0",
            "id": None,
            "error": {"code": INVALID_REQUEST, "message": "invalid request"},
        }
    mid = msg.get("id", _MISSING)
    method = msg.get("method")
    if not isinstance(method, str):
        if mid is _MISSING:
            return None
        return {
            "jsonrpc": "2.0",
            "id": mid,
            "error": {"code": INVALID_REQUEST, "message": "missing method"},
        }
    # notifications/* and requests without an id are fire-and-forget
    is_notification = mid is _MISSING
    if is_notification or method.startswith("notifications/"):
        if method.startswith("notifications/"):
            return None  # initialized / cancelled / progress — ignore
        # a request-shaped message without an id is a notification per
        # JSON-RPC: run it but never answer
        try:
            _dispatch(client, method, msg.get("params"))
        except Exception:  # no response either way — just log
            logger.exception("notification %s failed", method)
        return None
    try:
        result = _dispatch(client, method, msg.get("params"))
    except RpcError as exc:
        return {
            "jsonrpc": "2.0",
            "id": mid,
            "error": {"code": exc.code, "message": exc.message},
        }
    except Exception:
        logger.exception("internal error in %s", method)
        return {
            "jsonrpc": "2.0",
            "id": mid,
            "error": {"code": INTERNAL_ERROR, "message": "internal error"},
        }
    return {"jsonrpc": "2.0", "id": mid, "result": result}


def serve(client: EwcpClient, instream: IO[str], outstream: IO[str]) -> None:
    """MCP stdio loop: one JSON-RPC message per line, one response line
    per request (notifications emit nothing)."""
    for line in instream:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            out = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": PARSE_ERROR, "message": "parse error"},
            }
        else:
            out = handle_message(client, msg)
        if out is not None:
            outstream.write(json.dumps(out, ensure_ascii=False) + "\n")
            outstream.flush()


def main() -> int:
    base_url = os.environ.get("EWCP_BASE_URL", "").strip()
    api_key = os.environ.get("EWCP_API_KEY", "").strip()
    # fail-closed like EWCP_REQUIRE_AUTH: a shim without a tenant key
    # would send unauthenticated intake — refuse to boot instead
    if not base_url or not api_key:
        print(
            "ewcp-mcp: refusing to start — EWCP_BASE_URL and EWCP_API_KEY "
            "must both be set",
            file=sys.stderr,
        )
        return 2
    if not base_url.lower().startswith(("http://", "https://")):
        print(
            f"ewcp-mcp: EWCP_BASE_URL must be http(s) (got {base_url!r})",
            file=sys.stderr,
        )
        return 2
    tenant = os.environ.get("EWCP_TENANT_ID", "").strip() or None
    try:
        timeout_s = float(os.environ.get("EWCP_MCP_TIMEOUT_S", "120"))
    except ValueError:
        timeout_s = 120.0
    logging.basicConfig(
        level=logging.WARNING,
        stream=sys.stderr,
        format="ewcp-mcp %(levelname)s: %(message)s",
    )
    client = EwcpClient(
        base_url, api_key, tenant_id=tenant, timeout_s=timeout_s
    )
    try:
        serve(client, sys.stdin, sys.stdout)
    finally:
        client.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
