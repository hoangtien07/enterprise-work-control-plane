# WP-A4b — Hybrid governed-ERP E2E through the PRODUCT lane (live G1′)

Date: 2026-10-09 UTC. Session: devin-114a7c3637f94ffdb15e77caa97586bb.
Companion PRs: evidence doc only — the idempotency fix it surfaced is PR
`devin/1791550253-idem-fingerprint-correlation` (ADR 0006), kept separate
per WP rules.

**Claim:** the full product lane — capability discovery → invoke →
governed run cross-link → seal → public `/verify/{hash}` — ran LIVE
against the G1′ ERPNext dev site, with real services end to end. One
real contract bug was found and fixed mid-run (see §6). `external_write`
was never exercised — every capability used is `read_only` and the
sealed manifest's `read_only_surface` check proves GET-only calls.

## Stack under test (all real, no stubs)

| Component | Where | Revision |
|---|---|---|
| Kernel | `uvicorn app.main:app` on `:8090`, `EWCP_REQUIRE_AUTH=1`, `EWCP_TENANT_KEYS=ewcp-demo-7f3a:demo`, `EWCP_SEAL_KEY` set, `EWCP_STORE_DIR=var/ewcp-a4b`, `EWCP_WORK_DIR=var/work-a4b`, `EWCP_ERP_*` env → `ErpClient.from_env` | `main@18dca9d` + fingerprint fix (PR above) |
| G1′ ERPNext | docker compose, site `ewcp-dev.localhost` on `:8080` (`erp-platform-deploy@9f04be2`); scoped user `ewcp-agent@ewcp.dev` (role `Accounts User`, User Permissions → Company A + Customer A1, `apply_strict_user_permissions=1`) | ERPNext v16.50.0 |
| Product gateway | `uvicorn app.gateway.app:app` on `:8001`, `DEER_FLOW_AUTH_DISABLED=1`, `EWCP_KERNEL_URL=http://127.0.0.1:8090`, `EWCP_KERNEL_API_KEY=ewcp-demo-7f3a`; `ewcp_core` extension enabled (`config.yaml` plugins block per `docs/vnext/A3_SMOKE_RERUN.md`) | `product/vnext@0351f24f` |
| Product frontend | `pnpm dev` on `:3000` (webpack) — used only for the `/verify` page shell | same |

Sanity: `GET :8001/api/ewcp/_status` → `kernel_configured: true,
client_started: true, store_started: true`. `GET :8080/api/resource/Customer`
as the scoped user returns only `EWCP Dev Customer A1` — ERP user
permissions enforced server-side before any EWCP layer runs.

## (a) Capability discovery — `erp_reads` visible through the product surface

`GET http://localhost:8001/api/ewcp/outcomes` (gateway route →
`KernelClient.list_outcomes` → kernel `GET /outcomes`):

```
dossier_check   | pack:dossier_check   | workspace_write | 1
erp_reads       | pack:erp_reads       | read_only       | 1
congno_doi_chieu| pack:congno_doi_chieu| workspace_write | 1
three_way_match | pack:three_way_match | workspace_write | 1
invoice_recon   | pack:invoice_recon   | workspace_write | 1
```

Tool-impl layer (`capabilities_impl` — the exact function the
`@tool ewcp_capabilities` wrapper calls) returned the same list;
`capabilities_impl(outcome_type="erp_reads")` returned the full contract
descriptor with `required_context: ["capability"]`.

**Agent-driven (a):** in the governed run below, the product agent
(gemini-3.1-flash-lite) autonomously called `ewcp_capabilities`
(tool_call `75f635ae-…`, receipt logged) to pick a capability before
asking a clarification — the agent build does wire the tools.

## (b) Invokes — `ewcp_invoke` → kernel → live ERP

Layer note, stated honestly: **both** layers exercised.

- **Agent layer (real LLM):** a fresh product run prompted to call
  `ewcp_invoke(erp_reads, {capability: erp_read_doc, doctype: "Sales
  Invoice", name: "ACC-SINV-2026-00001", fields: …})` — the agent issued
  TWO `ewcp_invoke` tool calls (tool_call_ids `576971f9-…`,
  `b8cd7266-…`, both `status: success` in `deerflow_tool_receipt`),
  producing kernel workruns `wr-36009e52f155` and `wr-adfb12d083d7`,
  both `candidate_complete` with `execution_run_id` bound to the product
  run (`71262d3a-…`). Two runs for one logical ask because the model did
  not supply `idempotency_key` — see §6 for why that mattered.
- **Tool-impl layer (deterministic):** `invoke_impl` driven directly
  against the same live `KernelClient`/`InvokeDeps` wiring — the same
  code path under the `@tool` decorator, minus the LLM.

| Call (tool-impl) | Context | Kernel result |
|---|---|---|
| `erp_read_doc` | `doctype=Sales Invoice, name=ACC-SINV-2026-00001, fields=name,company,outstanding_amount,customer` | `wr-4d02866e96cd` → `candidate_complete` |
| `erp_read_list` | `doctype=Sales Invoice, fields=name,company,outstanding_amount, limit=10` | `wr-8e43bf3f6227` → `candidate_complete` |
| `erp_receivables_lookup` | `company=EWCP Dev Company A` | `wr-497bba9c9210` → `candidate_complete` |

`erp_read_doc` returned the real submitted invoice:
`{"name": "ACC-SINV-2026-00001", "company": "EWCP Dev Company A",
"customer": "EWCP Dev Customer A1", "docstatus": 1, …}` from
`var/work-a4b/task-f85cedf839b1/out/erp-read/erp_read_result.json`;
`erp_receivables_lookup` returned the Accounts Receivable row
`voucher_no=ACC-SINV-2026-00001, party=EWCP Dev Customer A1,
outstanding=300.0 USD`.

## (c) Governed run — product intake → thread cross-link

`POST http://localhost:8001/api/ewcp/runs` (multipart):

```
intent=Bao cao cong no phai thu cua EWCP Dev Company A tren ERP
task_mode=governed
outcome_type=erp_reads
tenant_id=demo
idempotency_key=a4b-gov-run-001
capability=erp_receivables_lookup
company=EWCP Dev Company A
```

→ `200` `{"run": {"execution_run_id":
"er_a3ecd7f6eef6469d8a2a16264011a4b6", "thread_id":
"1b63a1e4-31bc-4a4c-bf76-3b8e9e929c70", "run_id": "b9cadbe6-…",
"workrun_id": "wr-7b16a9997565", "task_mode": "governed"},
"idempotent_replay": false}` — kernel-first intake (run_outcome →
synchronous pack dispatch) then product thread+run bound.

`GET /api/ewcp/runs` lists the row with **both** identities —
`execution_run_id`/`thread_id` (product) + `workrun_id` (kernel) — i.e.
the governed run list IS the cross-link. Kernel side:
`GET :8090/workruns/wr-7b16a9997565` → `status:
candidate_complete`, `invocation_id: inv-afa69e56…` minted by the
kernel-first intake.

## (d) Seal → `/verify/{hash}` — evidence artifacts render

`POST :8001/api/ewcp/runs/er_a3ecd7f6eef6469d8a2a16264011a4b6/decisions`
`{"answer":"approve"}` (product route → kernel `decide` with
`X-Ewcp-Actor` actor binding) → run view `status: verified`, `step_label:
"Đã xác minh và niêm phong"`.

`manifest_hash =
428b86c863e32ba95f7656f63430f9110028ef4d512c273c48dae5aae6047a7a`
(`GET /api/ewcp/runs/er_…/manifest`).

`GET http://localhost:8001/api/ewcp/verify/428b86c8…` → `seal_ok: true`,
deliverables `erp-read-evidence` (evidence_json) + `erp-read-result`
(result_json) with sha256s; checks all `pass`: `evidence_sealed`
(`calls: 2, correlation_ids_ok: true`), `params_bound`
(`declared=evidence=erp_receivables_lookup`), `read_only_surface`
(`methods: [GET]`), `source_docs_named` (`count: 1`), `human_approval`.

`evidence.json` (manifest-pinned artifact) names the required fields:

```json
{"capability": "erp_receivables_lookup",
 "principal": "ewcp-agent@ewcp.dev",
 "erp_snapshot_time": "2026-10-09T12:54:03.840900+00:00",
 "source_doc_ids": ["ACC-SINV-2026-00001"],
 "calls": [["GET", "/api/method/frappe.auth.get_logged_user", 200],
           ["GET", "/api/method/frappe.desk.query_report.run", 200]]}
```

`GET http://localhost:3000/verify/428b86c8…` → HTTP 200 (Next.js page
shell; manifest data is fetched client-side from the gateway route —
browser-level render not separately recorded this run).

## Contract checks (live)

**Idempotent replay through the product invoke path.** First attempt
(FAILED before the fix): same `idempotency_key="a4b-read-doc-001"` +
byte-identical context → `{"ok": false, "error":
"idempotency_payload_mismatch", "status": 409}`. Root cause + fix: §6.
Post-fix re-run (`idempotency_key="a4b-read-doc-002"`, fresh
`inv-{uuid}` minted per call by the tool):

```
first : ok=True  workrun=wr-63b9290dbec5  idempotent_replay=False
second: ok=True  workrun=wr-63b9290dbec5  idempotent_replay=True
```

— same workrun_id, `idempotent_replay: true`, contract check PASSES
through `ewcp_invoke`'s real code path.

**4xx as agent-readable error.** `invoke_impl(outcome_type="erp_nope")`
→ `{"ok": false, "error": "unknown_capability", "status": 404, "hint":
"call ewcp_capabilities to list valid capability_ids/outcome_types"}` —
the agent-readable contract error shape (error + message + guidance +
hint). Also covered: missing required context → `missing_required_input`
client-side before any HTTP; `capability` outside the pack's accepted
values → kernel `run_failed` 422 (the pack validates `ErpRequestError`
pre-HTTP — surfaces as `run_failed`, not `schema_invalid`; taxonomy gap
already logged in A4a evidence).

## 6. Bug found and fixed mid-run (kept separate per WP rules)

**`idempotency_payload_mismatch` on identical retries.** Kernel
`_request_fingerprint` hashed ALL form fields including `invocation_id`
and `execution_run_id` — per-attempt correlation metadata the kernel
itself strips from run context (`_INVOKE_CTX_STRIP`). Since
`invoke_impl` mints a fresh `inv-{uuid}` per call, no caller could ever
replay through the tool path — `same key + same context` always 409'd,
and the error's own hint ("resend the ORIGINAL payload") was
unsatisfiable. Fixed kernel-side: `_FINGERPRINT_EXCLUDED_FIELDS` skips
both fields (spec 006 updated, ADR 0006, regression test
`test_idem_replay_ignores_correlation_ids`; full kernel suite 909
passed). PR: `devin/1791550253-idem-fingerprint-correlation`.

Second observation (not a bug, a discipline note): the agent issued two
invokes for one logical ask because it omitted `idempotency_key` — the
contract supports retry-safe replay only when callers reuse a key. Worth
a tool-description nudge later ("always set idempotency_key for
retryable intents"); not blocking.

## What this proves for GP-02 — and what it does NOT

**GP-02-relevant (proven live):**
- The product lane drives a governed ERP read end to end with no stubs:
  discovery → invoke → cross-linked governed run → human approve →
  sealed manifest → public verify — all checks pass, read-only surface
  enforced and proven in evidence.
- Principal scoping is real: the ERP call ran as `ewcp-agent@ewcp.dev`
  with User Permissions limiting it to Company A/Customer A1 (verified
  independently: `GET /api/resource/Customer` returns only A1).
- Contract ergonomics hold for agents: structured errors are
  agent-readable; idempotent replay now works through `ewcp_invoke`.

**Still gated on G1 (do NOT overclaim):**
- `ewcp-dev.localhost` is a **local docker site, not prod-shaped**: no
  TLS, loopback only, synthetic fixtures — G1 (prod-shaped site, real
  customer data, accountant-approved CoA) remains open.
- Data is seed fixtures (1 invoice, 2 companies/customers), not real
  customer ledgers; CoA is ERPNext default, not accountant-approved.
- `external_write` remains denied — no governed WRITE was attempted;
  A4b is reads only by rule.
- Tenant/auth posture is dev-grade: `DEER_FLOW_AUTH_DISABLED=1` on the
  gateway (identity = `default`), single tenant key `ewcp-demo-7f3a`;
  no SSO/RBAC exercise of the product lane.
- Frontend verification reached the `/verify` page shell (HTTP 200) +
  the JSON manifest route; full browser click-through of the governed
  run UI is recorded only at API level in this run.
- `run_failed` vs `schema_invalid` taxonomy gap on pack-side validation
  errors (carried from A4a) — cosmetic, not blocking.
