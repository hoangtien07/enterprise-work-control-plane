# MCP shim — EWCP as a governed backend for external agents

`python -m ewcp.mcp` (or the `ewcp-mcp` script) exposes EWCP to MCP
clients — Claude Desktop, Cursor, any STDIO-transport agent — so their
work requests land in the **governed lane**: routed or spec-dispatched
into `GOVERNED_OUTCOME` runs with receipts, decisions, and sealed
manifests.

This is plumbing over the running intake REST API; the shim never
embeds the kernel.

## Tools

| Tool | Underlying call | Purpose |
|---|---|---|
| `ewcp_submit_task(intent, outcome_type?, context?, idempotency_key?)` | `POST /tasks` — or `POST /outcomes/{type}/run` when `outcome_type` is set | Submit work. Returns the run view or a `clarify` response when the router can't classify the intent. |
| `ewcp_get_run(workrun_id)` | `GET /workruns/{id}` | Status, `step_label`, `pending_questions` (options as `{id,label}`), deliverables, ingest errors. Poll this to watch a run. |
| `ewcp_verify(manifest_hash)` | `GET /verify/{manifest_hash}` | Public seal permalink: the manifest + `seal_ok`. Attests a sealed manifest exists — byte-level file verify stays on the upload path. |

Notes on `ewcp_submit_task`:

- `outcome_type` = a registered pack slug (`invoice_recon`,
  `dossier_check`, …). Setting it bypasses the intent router via the
  spec-driven dispatch endpoint; the pack stamps its own intent from
  `intent_template`, so `intent` is unused on that path.
- `idempotency_key` maps to the `Idempotency-Key` header on the router
  intake only — a repeat key returns the first run with
  `idempotent_replay: true` instead of duplicating work. The direct
  dispatch endpoint has no idempotency claim.
- There is **no file-upload tool**: when the picked outcome requires
  inputs the run persists `awaiting_input` with a `missing_input`
  pending question, and a human supplies the files in the pane.
  (`POST /outcomes/{type}/run` instead 422s "missing inputs".)

## Governance boundary

Deliberately **not** exposed over MCP:

- Decisions / approvals — pending questions are read-only here; a
  human answers them in the pane. There is no decide tool.
- File uploads, run deletion, the exploratory lane.
- Per-call secrets — the tenant API key is bound at server start.

## Configuration

The server reads env at startup and **refuses to boot** without both
(fail-closed, same posture as `EWCP_REQUIRE_AUTH`):

| Env | Required | Meaning |
|---|---|---|
| `EWCP_BASE_URL` | yes | EWCP intake URL, e.g. `http://localhost:8080` |
| `EWCP_API_KEY` | yes | Tenant API key (a key in `EWCP_TENANT_KEYS` on the server) |
| `EWCP_TENANT_ID` | no | Only for dev-mode servers with no tenant keys — sends `tenant_id` as a form field |
| `EWCP_MCP_TIMEOUT_S` | no | Per-request timeout seconds (default 120) |

`claude_desktop_config.json` sample:

```json
{
  "mcpServers": {
    "ewcp": {
      "command": "/path/to/repo/.venv/bin/python",
      "args": ["-m", "ewcp.mcp"],
      "env": {
        "EWCP_BASE_URL": "http://localhost:8080",
        "EWCP_API_KEY": "ewcp-demo-7f3a"
      }
    }
  }
}
```

If the package is installed (`pip install .`), `command` can just be
`ewcp-mcp`.

## Implementation notes

- Hand-rolled newline-delimited JSON-RPC 2.0 (MCP stdio transport) —
  the `mcp` SDK is intentionally not a dependency; the surface is three
  tools. `initialize` negotiates `2024-11-05` / `2025-03-26` /
  `2025-06-18`.
- stdout carries protocol frames only; logs go to stderr.
- Tool failures (4xx/5xx, timeouts) come back as `isError: true`
  results, not JSON-RPC errors — the caller sees the server's `detail`.
- `structuredContent` mirrors the text payload on `tools/call`.
