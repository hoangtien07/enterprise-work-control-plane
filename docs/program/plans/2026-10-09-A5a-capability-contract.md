# Stage Plan — WP-A5a: Typed capability invoke contract (general agent → Kernel)

- **Package:** WP-A5a (synthetic/contract phase only — Wave 1 of the A5 entry in `docs/program/MASTER_EXECUTION_PLAN.md` §3)
- **Status:** draft, review-gated per master plan §7.1 (stage plan PR precedes implementation when the change crosses a trust boundary / cross-repo API)
- **Base:** `main` @ `d7dd11b63af5c55f6958bf5ba4819c5b927f3ce4` (merge of #109). All `file:line` anchors verified against this HEAD.
- **Owner of this plan:** scoped worker session; implementation owner per item = `kernel lane (Devin)`, review = founder.
- **Note on `docs/program/`:** the program ledger lands on `main` via #112; this file creates `docs/program/plans/` on `main` independently (no conflict — sibling files differ).

## 0. Goal & scope

Give the product-side general agent **one typed, governed way to invoke a Kernel capability over HTTP** — without inventing a registry service and without forking DeerFlow core. The synthetic phase ends when: (a) a `CapabilityDescriptor` projection exists over the existing pack registry, (b) one governed invoke path honors the contract end-to-end inside the kernel test suite (TestClient-level — "synthetic"), and (c) every red-test row in §4 is green.

Out of scope: Wave 2 (integrated typed invocation inside a real DeerFlow ExecutionRun), ERP capability packs (WP-A4b), any write side-effecting capability.

---

## 1. Inventory — the real HTTP surface on `main`

There is **no `/capabilities` registry endpoint** today. The catalog is `GET /outcomes` — a wire view of `OutcomeRegistry`/`OutcomeSpec`. Grants never cross HTTP: they are minted kernel-side per attempt from the executor's declared scopes (`src/ewcp/kernel/run.py:81-106`) and checked fail-closed (`src/ewcp/kernel/gateway.py:115-154`).

### 1.1 Discovery / contract surface

| Endpoint / object | Anchor | What it gives today | Gap vs contract |
|---|---|---|---|
| `GET /outcomes` | `app.py:1694` | Pack wire view per spec: `outcome_type`, `description`, `required_checks`, `requires_inputs` (name/accept/label_vn/required/multiple/on_missing/missing_flag), `context_schema` (name/type/required/default/label_vn) | No version, no grant/side-effect metadata, no idempotency/timeout declaration |
| `OutcomeSpec` (dispatch contract) | `kernel/outcome.py:216-244` | route, `required_context`, `context_schema`, `pipeline_factory`, `required_checks`, `build_checks`, `on_crash` | No `side_effect_class`, no `contract_version` |
| `InputReq` / `ContextField` | `kernel/outcome.py:66`, `:158` | Typed slots: accept patterns, `on_missing` ask/flag/proceed, typed context `str|int|float|bool` + defaults | — (sufficient as input-schema source) |
| `OutcomeRegistry` | `kernel/outcome.py:247-287` | `register()` rejects `general` and `__`-prefixed names (@253); `get()` → `UnregisteredOutcome` | — |
| `CapabilityRegistry`/`CapabilityEntry` | `capability/registry.py:19-29`, `:35` | In-process catalog for the general lane: name `pack:<outcome_type>`, kind tool/skill/pack/mcp, summary, when_to_use, inputs/outputs, cost_hint, load_ref, source, doc | In-process only — no HTTP projection |
| `materialize()` | `capability/materialize.py:66-98` | Writes `ewcp/catalog.json` + per-capability `.md`; pack docs inline the `invoke_capability` envelope contract (:36-62) | — (reference for consumer binding) |

### 1.2 Invocation / run lifecycle

| Endpoint | Anchor | Behavior |
|---|---|---|
| `POST /outcomes/{outcome_type}/run` | `app.py:1735` | Direct-run: 404 unknown outcome; 413 upload-cap precheck; 422 context/input validation (`_validate_context` @1078, typed coercion + undeclared keys pass through); builds `TaskRequest` @1808; sync dispatch via `_sync_execute` @1305 → `run_in_threadpool` |
| `POST /tasks` | `app.py:2859` | Router intake: `Idempotency-Key` replay @2883-2909 (200 + `Idempotent-Replay: true`), claim @3032-3048 via `store.claim_idempotency_key` (`persistence.py:763`); general-lane fallback @2930-2987 (`GENERAL_OUTCOME_TYPE`, `kernel/outcome.py:60`); pack path @2998+ |
| `GET /workruns`, `GET /workruns/{id}` | `app.py:1834`, `:1843` | `_run_view` @880: status + `step_label` (`_STEP_LABELS` @855), `pending_questions` (options_v2), `deliverables` (sha256), attempts+receipt events+findings, spend, `input_flags`, general/sandbox ctx |
| `GET /tasks/{thread_id}` | `app.py:3177` | Thread-scoped run listing — thread correlation primitive |
| `POST /workruns/{id}/decisions` | `app.py:2162` | `OptionAction` dispatch: approve_contract @2199, await_input @2239, set_context @2255, exclude_rerun @2264, resume_run @2299; approval path @2346+ (reject gating @2366-2377, request_changes, approve → `spec.build_checks` + `_approval_check` + `engine.close` @2476-2484) |
| `POST /workruns/{id}/accept` | `app.py:2486` | Outcome acceptance event (idempotent; trust levels documented, #109) |
| `GET /workruns/{id}/manifest` | `app.py:2524` | `VerificationManifest` (`evidence.py:58-132`: manifest_hash over canonical {workrun_id,checks,deliverables}, HMAC seal, key_id) |
| `GET /workruns/{id}/outcome` / `/evidence` / `/evidence.zip` | `app.py:3473`, `:3538`, `:3548` | Outcome payload, evidence bundle, zip export |
| `GET /verify/{manifest_hash}`, `POST /verify` | `app.py:3604`, `:3629` | Public verification — no tenant scope |
| `GET /workruns/{id}/deliverables/{did}` | `app.py:2141` | Deliverable download (sha256-bound in manifest) |
| `DELETE /workruns/{id}` + `_sweep_retention` | `app.py:2533`, `:1669` | Status-gated retention sweep; #113 (open) adds retention-stable CpAO rows + `reconcile_unaccepted_policy` — **not on HEAD**, plan must not depend on it |

### 1.3 Auth / tenancy / budget

| Mechanism | Anchor | Behavior |
|---|---|---|
| API key → tenant | `app.py:674-679` (`_api_key`: `X-Ewcp-Api-Key` or legacy `X-Api-Key`), `app.py:699-707` (`_auth_tenant`) | `tenant_keys` map from env (`_tenant_keys_from_env` @274, `create_app` param @292); no keys → dev mode returns `None`; configured + bad key → 401. Keys are constructor-time config — revocation is env change + restart |
| `X-Ewcp-Actor` actor binding | `app.py:709-750` (`_actor`, #108) | With tenant-key auth: `<actor>@tenant:<tenant>` principal on decisions; malformed/absent → tenant principal |
| Tenant scoping | `app.py:752` (`_load_scoped`), `:2672-2681` | Cross-tenant reads → 404 (not 403 — existence is hidden) |
| Budget admission | `app.py:2593` (admit), `:2683` (settle), `:2712` (release), `:2727` (`GET /budget/accounts/{execution_run_id}`) | precheck+reserve, `Idempotency-Key` dedupe, 402 `budget_exceeded`, 409 `cap_mismatch`; ledger keyed by **caller-supplied `execution_run_id`**; body `tenant_id` ≠ auth tenant → 403 @2605-2612 |
| Structured error precedent | `app.py:2590` (`_budget_detail`) | `{"error": <code>, "message": str(exc), **extra}` — the only structured error shape on HEAD |

### 1.4 Governed invocation primitives (in-process — reference semantics for the HTTP contract)

| Mechanism | Anchor | Contract semantics to reuse |
|---|---|---|
| `CapabilityGrant`/`GrantIssuer`/`CapabilityGateway` | `kernel/gateway.py:44-69`, `:72-106`, `:115-154` | Fail-closed check; grant bound to (workrun, attempt, tenant); expiry enforced (`allows()` @60); wildcard `*` only on read verbs; `write_guard` keyed serialization @156-179 (`KeyedWriteLocks` @182-199) |
| Grant minting per attempt | `kernel/run.py:81-106` | `_attempt_context` mints grant from executor `required_scopes` — caller can never supply one |
| Step `requires` | `runtime/deterministic.py:21-25`, `:36-39` | Declared (verb, resource) tuples → unioned into required_scopes; e.g. invoice_recon export `("write", out_dir)` (`outcomes/invoice_recon/pipeline.py:273-293`) |
| `CapabilityInvoker` | `foundation/invoke.py:168+` | `dedup_key` sha256(capability+payload) @98; `invoke_idem_key` sha256(parent_wid, capability, attempt_seq, payload) @106; `_KERNEL_CTX_KEYS` strip @70-80 `{thread_id,parent_workrun_id,router_via,general,input_flags,intent,tenant_id}`; `_coerce_context` @131-165 mirrors `_validate_context`; claim loop @283-317 respawns FAILED/CANCELLED/RECEIVED via `:rN` suffix; missing inputs → AWAITING_INPUT + missing_input decision @337-350; `_compose` @397-496 inbox `{capability,status,run_view,manifest_hash?,deliverable_refs}`; invocations recorded in `task.context["general"]["invocations"]` @214-215 |
| Outbox envelope | `foundation/outbox.py:20` | `OUTBOX_TYPES = {propose_contract, ask_human, invoke_capability, declare_done}` — model output is a selection, not code |
| `FoundationAgentExecutor` | `foundation/executor.py:65-72` (`GENERAL_SCOPES`), `:193-200` (grant gate), `:480-515` (`_handle_invoke`) | `(invoke,capability)` grant required before dispatch; `invoke_unavailable` without dispatch |
| `FoundationConfig` | `foundation/port.py:62-163` | `turn_timeout_s=600`, `run_budget_s=3600`, `max_attempts=8`, `budget_usd=2.0`, `net_mode="deny_all"` — general-lane timeouts only; pack invokes have no timeout concept |
| MCP stdio shim | `mcp/server.py:261-373` | `ewcp_submit_task`/`ewcp_get_run`/`ewcp_verify`; `EwcpClient` @151-258 (Idempotency-Key passthrough @215-236); fail-closed env auth @559-575 — precedent for tool-style consumption |

### 1.5 Findings → gaps the contract must close

1. **No descriptor.** `GET /outcomes` lacks version, grant requirements, timeout, idempotency, side-effect class, evidence metadata.
2. **`POST /outcomes/{type}/run` has no `Idempotency-Key`** — retry-unsafe for M2M callers (only `/tasks` and `/budget/*` honor it).
3. **No invocation correlation.** Nothing carries an external `invocation_id`/`execution_run_id` into the run view (budget ledger is already `execution_run_id`-keyed but unlinked to run_view).
4. **No contract version** — version mismatch is unrepresentable.
5. **No side-effect class** — consumer cannot distinguish read-only from write-capable invocations.
6. **Errors are unstructured strings** outside `/budget/*` — M2M callers need stable error codes.
7. **Kernel-owned context keys are not stripped on HTTP intake** — `_KERNEL_CTX_KEYS` stripping exists only in the in-process invoker (`invoke.py:70-80`); `_validate_context` passes undeclared keys through @1078.

---

## 2. Proposed minimal `CapabilityDescriptor`

A **projection** of `OutcomeSpec` — no new storage, no registry service. `capability_id` = `pack:<outcome_type>` (matches the in-process catalog naming, `registry.py:96`).

| Field | Type | Source / semantics |
|---|---|---|
| `capability_id` | str | `"pack:" + spec.outcome_type` |
| `contract_version` | str | `CAPABILITY_CONTRACT_VERSION = "1"` — contract-level constant, not per-pack semver |
| `kind` | str | `"pack"` (A5a only; tool/skill/mcp kinds already exist in `CapabilityEntry`, `registry.py:19-29`, for future descriptors) |
| `summary` / `when_to_use` | str | `spec.description` / derived from `spec.route` label+example (same derivation as `register_pack_capabilities` @77-109) |
| `input_schema` | object | `{inputs: [InputReq...], context: [ContextField...], required_context: [str...]}` — verbatim from `requires_inputs` + `context_schema` + `required_context` (`outcome.py:66`, `:158`, `:216-244`) |
| `output_schema` | object | Declares the `_run_view` shape (`app.py:880`): `workrun_id`, `status`, `deliverables[{id,kind,sha256,uri}]`, `manifest_hash` (on seal), plus `invocation_id`/`execution_run_id` echo (§3). Output = the run view — say so explicitly rather than inventing a result envelope |
| `grant_requirements` | object | `{transport: "tenant_key", actor_binding: "X-Ewcp-Actor optional", required_scopes: [(verb,resource)...]}` — scopes derived from pipeline steps' `requires` (pattern at `deterministic.py:36-39`); informational only, grants are minted kernel-side |
| `side_effect_class` | enum | `read_only` \| `workspace_write` — new optional `OutcomeSpec.side_effect_class` attr, default `"workspace_write"`. `external_write` is **rejected at `register()` in A5a** (fail-closed; unlock is an A5b founder-gated change) |
| `idempotency` | object | `{key_header: "Idempotency-Key", ttl_s: <idempotency_ttl_s>, conflict: "409 idempotency_payload_mismatch", replay: "200 + Idempotent-Replay"}` |
| `timeout_s` | int \| null | Declared ceiling for the sync invoke path. A5a: informational default from server config; enforcement deferred to Wave 2 **[giả định]** — flag in descriptor as `enforced: false` so consumers don't rely on it |
| `evidence` | object | `{manifest_fields: "kernel/evidence.py:58-132", verify_url: "GET /verify/{manifest_hash}", accept_url: "POST /workruns/{id}/accept"}` |

**Wire surface:** extend each `GET /outcomes` item with a `capability` block containing the descriptor (additive — existing consumers ignore unknown keys), and add `GET /outcomes/{outcome_type}` returning the single descriptor (new read route; no route exists there today — verified @1694/@1735 only).

**Rejected alternative:** a separate `GET /capabilities` index — the MEP forbids inventing `/capabilities` without a producer PR and there is no second source of truth to justify it in A5a. Revisit when non-pack capabilities exist (A4b/A5b).

---

## 3. Single governed invocation path — reuse `POST /outcomes/{outcome_type}/run`

**Decision: extend the existing run API; do not create a second invoke path.** It already satisfies tenant auth, typed validation, and governed dispatch; the missing pieces are additive and enumerated below. A parallel `/invoke` route would duplicate `TaskRequest` construction (@1808) and `_sync_execute` (@1305) for zero contract gain.

### 3.1 Request contract (additive to current behavior)

- **Auth:** `X-Ewcp-Api-Key` → `_auth_tenant` (@699) — unchanged; `X-Ewcp-Actor` honored per #108 (`_actor` @709-750) for any decisions the run generates.
- **`Idempotency-Key` header (new on this route):** same replay contract as `/tasks` — `store.lookup_idempotency_key`/`claim_idempotency_key` (`persistence.py:741-815`) keyed (tenant, key); replay → `200 + Idempotent-Replay: true` + `_run_view`. **Plus payload binding (new):** store `request_fingerprint = sha256(capability_id ‖ canonical(form fields + context))` in `task.context["invoke"]["fingerprint"]`; replay with same key + different fingerprint → `409 {error:"idempotency_payload_mismatch"}`. No schema change (fingerprint lives in context). `/tasks` semantics untouched.
- **Correlation fields (new, optional form fields):** `invocation_id` (opaque, ≤255 chars; absent → kernel mints `inv-<uuid4>`) and `execution_run_id` (caller-side correlation, e.g. product `ewcp_execution_runs.execution_run_id` — same keying the budget ledger already uses, `app.py:2727`). Stamped into `task.context["invoke"]` (kernel-reserved subtree, added to the strip list); echoed top-level in `_run_view` (@880): `capability_id`, `contract_version`, `invocation_id`, `execution_run_id` (null when absent).
- **`contract_version` field (new, optional):** if present and ≠ `CAPABILITY_CONTRACT_VERSION` → `409 {error:"unsupported_version"}`. Absent = accept (v1 is the only version).
- **Reserved-key stripping (new on HTTP intake):** apply `_KERNEL_CTX_KEYS` (`invoke.py:70-80`) + `{"invoke", "capability_id", "contract_version", "invocation_id", "execution_run_id"}` to caller-supplied context before validation — prevents prompt/caller-injected authority fields reaching run state. Grant/scope-looking fields (`granted_scopes`, `grant`, `capability_grant`) are inert by construction (grant minted from executor `required_scopes`, `run.py:81-106`) — strip anyway and codify by test.
- **Typed validation:** unchanged — `_validate_context` (@1078) + declared `requires_inputs`; missing required slot → `422 {error:"missing_required_input", missing:[...]}` (structured shape is the new part).

### 3.2 Response contract

- Success = `_run_view` (+ echo fields in §3.1). Status vocabulary unchanged (`_STEP_LABELS` @855; `TaskStatus` `models.py:30-47`).
- Error envelope on this route: `{"error": <code>, "message": <str>, ...}` — `_budget_detail` shape (@2590), applied additively (keep `detail` for backward compat).

| Condition | Status | `error` code |
|---|---|---|
| unknown capability / outcome | 404 | `unknown_capability` |
| missing/invalid tenant key | 401 | `unauthenticated` |
| tenant claim ≠ auth tenant | 403 | `tenant_mismatch` (precedent @2605-2612) |
| body exceeds upload caps | 413 | `payload_too_large` |
| schema-invalid context / missing required input | 422 | `schema_invalid` / `missing_required_input` |
| contract_version mismatch | 409 | `unsupported_version` |
| Idempotency-Key + different payload | 409 | `idempotency_payload_mismatch` |
| rate limited | 429 | (existing SlowAPI handler) |

### 3.3 Correlation chain (ExecutionRun ↔ WorkRun ↔ invocation_id)

Product `ExecutionRun.execution_run_id` → invoke field `execution_run_id` + budget admissions (same key, `app.py:2727`) ↔ kernel `WorkRun.workrun_id` (response) ↔ kernel `invocation_id` (echoed). Product `ewcp_execution_runs.workrun_id` column (`ewcp-product backend/extensions/ewcp-core/ewcp_core/execution_run_store.py:39-56`) already stores the kernel link — the kernel only needs to echo `execution_run_id` back in `run_view` so auditors can join ledger ↔ run ↔ invocation.

---

## 4. Red-test matrix

New test files: `tests/test_capability_descriptor.py`, `tests/test_app_invoke_http.py`, `tests/test_capability_e2e.py`. "Expected on HEAD" = behavior verified by reading `d7dd11b`; **RED** = fails today (new behavior required), **PASS-codify** = already holds (locks the contract).

| # | Case | Test (file::name) | Expected on HEAD |
|---|---|---|---|
| 1 | Forged grant — bad/absent tenant key | `test_app_invoke_http.py::test_invoke_forged_key_401` | PASS-codify (`_auth_tenant` → 401, @699-707) |
| 2 | Forged grant — scope-like fields in payload (`granted_scopes`, `grant`, `capability_grant`) | `test_app_invoke_http.py::test_invoke_authority_fields_stripped` | **RED** — undeclared keys pass `_validate_context` today; strip + assert inertness (grant still minted only from `required_scopes`, `run.py:81-106`) |
| 3 | Revoked grant — key removed from `tenant_keys` | `test_app_invoke_http.py::test_invoke_revoked_key_401` | PASS-codify after app rebuild — keys are constructor-time config (@292, @324-325): revocation = env change + restart, documented as such |
| 4 | Revoked grant — expired `CapabilityGrant` in-process | `tests/test_gateway.py::test_expired_grant_denies` (exists @37) | PASS — `allows()` expiry check `gateway.py:60`; keep as regression pin |
| 5 | Wrong tenant — tenant B key reads tenant A run | `test_app_invoke_http.py::test_cross_tenant_run_404` | PASS-codify (`_load_scoped` → 404, @752) |
| 6 | Wrong tenant — body `tenant_id` ≠ auth tenant | `test_app_invoke_http.py::test_tenant_mismatch_403` | **RED** — budget endpoints enforce @2605-2612, invoke path does not check declared tenant fields (stripped as reserved key — assert strip instead of honoring) |
| 7 | Schema-invalid args | `test_app_invoke_http.py::test_schema_invalid_422` | Partially PASS — 422 exists today (@1078); **RED** on structured `error` code key |
| 8 | Duplicate idempotency — retry replay | `test_app_invoke_http.py::test_idempotent_replay` | **RED** — `Idempotency-Key` ignored on this route (@1735; only `/tasks` @2883-2909 honors it) |
| 9 | Duplicate idempotency — same key, different payload | `test_app_invoke_http.py::test_idem_conflict_409` | **RED** — no fingerprint binding anywhere on HEAD |
| 10 | Unsupported version | `test_app_invoke_http.py::test_unsupported_version_409` | **RED** — no version concept exists |
| 11 | Prompt-injected side effect — reserved context keys (`thread_id`, `tenant_id`, `general`, `invoke`) in payload | `test_app_invoke_http.py::test_reserved_keys_stripped` | **RED** — stripping exists only in-process (`invoke.py:70-80`), not on HTTP intake |
| 12 | Side-effect escalation — capability declares `external_write` | `test_capability_descriptor.py::test_external_write_rejected_at_register` | **RED** — no `side_effect_class` exists; register() must reject |
| 13 | Descriptor shape | `test_capability_descriptor.py::test_descriptor_fields` | **RED** — no descriptor exists |
| 14 | Synthetic E2E | `test_capability_e2e.py::test_descriptor_invoke_verify_e2e` — GET descriptor → invoke (files+context, Idempotency-Key, invocation_id, execution_run_id) → `GET /workruns/{id}` echo → `GET /workruns/{id}/manifest` → `GET /verify/{manifest_hash}` → deliverable download → `GET /budget/accounts/{execution_run_id}` joins | **RED** — composed path doesn't exist; parts verified individually |

---

## 5. Consumer-side sketch (DeerFlow extension — names only, no product code)

The product extension already wraps every kernel endpoint needed; A5a adds no product code. Binding model **[giả định — product-side mechanism names verified on `origin/product/vnext`, contribution-point details deferred to Wave 2 plan]**:

- **One tool, not per-pack tools:** the extension contributes a single agent tool (working name `ewcp_invoke`, arg `capability_id` enum + typed args) whose description/schema is generated from descriptors fetched via `KernelClient.list_outcomes` (`ewcp-product/.../ewcp_core/kernel_client.py:218`). Agent picks the capability as a *tool argument* — no user-facing pack picker, no per-function agent (MEP requirement).
- **Mechanisms already present (name-only references):** `KernelClient` (`kernel_client.py:149` — per-request key header @181-187, `X-Ewcp-Actor` @410, bounded retry on {408,429,500,502,503,504} @60); `ewcp_execution_runs` store (`execution_run_store.py:39-56` — execution_run_id↔workrun_id link, `uq(created_by,idempotency_key)`); `RunLauncher` (`run_launcher.py` — AgentRuns-bound launch, namespaced idempotency, SSE paths); `EwcpCoreService` + `contribute_middlewares` (`plugin.py:39` — `BudgetAdmissionMiddleware`, `user_actor_binding`); `/api/ewcp` router (`api_routes.py:139-321` — POST /runs @160, POST /decisions @291, GET /outcomes @313); `ModelPolicyConfig`/`KernelBudgetClient` (`model_policy.py`); `EgressPolicy` (`egress_policy.py`); `RunRecovery` (`recovery.py`).
- **Forbid tool bypass:** invocation goes only through `KernelClient` (tenant key + actor binding + budget admission via `BudgetAdmissionMiddleware`); the agent never receives the raw tenant key or a generic HTTP tool for kernel routes.
- **Alternative considered:** kernel's stdio MCP shim (`mcp/server.py:261-373`) already exposes `ewcp_submit_task` — but it lacks invoke/decisions/deliverable coverage (@14-17 deliberately omits them). Extension-tool binding keeps budget middleware and actor binding in the call path; recommend it over MCP binding for A5a. **[suy luận]**

---

## 6. Non-goals (explicit)

- No `/capabilities` registry service or new storage — descriptor is a projection of `OutcomeRegistry`.
- No ERP writes / ERP capability — `external_write` is rejected at register() in A5a.
- No DeerFlow core fork — consumer binding is extension-mechanism only; if integration forces a core fork, escalate per the package kill criterion (MEP §3).
- No second invocation path — `POST /tasks` router intake unchanged; `POST /outcomes/{type}/run` extended, not duplicated.
- No grants over HTTP — grants remain kernel-minted per attempt; nothing caller-supplied is honored.
- No timeout enforcement machinery — `timeout_s` is declared-only in A5a.
- No change to `/tasks` idempotency semantics.
- No product-repo code in this stage; consumer sketch is design-only.

---

## 7. Checklist (test-first; owner = kernel lane (Devin), review = founder §7.1)

| # | Item | Files | Tests | DoD |
|---|---|---|---|---|
| 0 | This stage plan | `docs/program/plans/2026-10-09-A5a-capability-contract.md` | n/a (docs-only) | PR open, founder-approved or amended; §4 matrix agreed |
| 1 | `OutcomeSpec.side_effect_class` (`"workspace_write"` default; `register()` rejects `external_write`); descriptor builder `src/ewcp/capability/descriptor.py` (`CAPABILITY_CONTRACT_VERSION`, `descriptor_for(spec)`); `GET /outcomes` items gain `capability` block; new `GET /outcomes/{type}` | `kernel/outcome.py` (@216-244, @253), `capability/descriptor.py` (new), `api/app.py` (@1694 + new detail route) | `tests/test_capability_descriptor.py` — rows 12-13 of §4 red→green; `required_scopes` derived per `deterministic.py:36-39` | Descriptor round-trips real specs; `invoice_recon`/`three_way_match` expose correct schema; `.venv/bin/python -m pytest -q` green |
| 2 | Governed-invoke extensions on `run_outcome`: `Idempotency-Key` replay + fingerprint conflict; `invocation_id`/`execution_run_id`/`contract_version` fields; reserved-key strip; structured errors | `api/app.py` (@1735-1833, new helpers; reuse `persistence.py:741-815`, `invoke.py:70-80` keys, `_budget_detail` shape @2590) | `tests/test_app_invoke_http.py` — rows 1,2,6,7,8,9,10,11 of §4 | All invoke-path rows green; `/tasks` + `/budget/*` behavior unchanged (existing tests pass unmodified — invariant 9) |
| 3 | Correlation echo: `task.context["invoke"]` stamping at `TaskRequest` build (@1808); `_run_view` top-level echo (@880) | `api/app.py` @1808, @880 | `test_app_invoke_http.py::test_run_view_echoes_correlation` | `workrun_id`/`invocation_id`/`execution_run_id`/`capability_id`/`contract_version` present and stable across replay + `GET /workruns/{id}` |
| 4 | Wrong-tenant/structured-error codify rows | `tests/test_app_invoke_http.py` | rows 5,6 | Green; 404-not-403 hiding preserved |
| 5 | Synthetic E2E | `tests/test_capability_e2e.py` | row 14 | Full join descriptor→invoke→manifest→verify→deliverable→budget account passes on `invoice_recon` (and one more pack if cheap) |
| 6 | Spec doc + status pointer | `docs/specs/006-capability-invoke-contract.md` (new); `docs/program/PROGRAM_STATUS.md` WP-A5a row — **only if #112 merged; else skip** | n/a | Contract doc mirrors implemented wire; status row updated |

Global verification per item: `.venv/bin/python -m pytest -q` (currently ~861 tests). Per AGENTS.md: no test/fixture edits to force green; ADR required only if `OutcomeSpec.side_effect_class` is judged an ontology/manifest/gateway/strategy change — it is an additive optional attr on the dispatch contract, classified as non-ADR (PR description documents it); escalate if reviewer disagrees.

---

## 8. Open questions for founder

1. **Fingerprint-bound idempotency on the invoke path** — same key + different payload → `409` (proposed) vs current `/tasks` behavior (silent replay of first run). Proposal applies to invoke only; do you want `/tasks` tightened to match later?
2. **`contract_version` transport** — multipart field (proposed, consistent with the route's form model) vs `Ewcp-Contract-Version` header. Either is defensible; field chosen for symmetry with `/tasks` idempotency header precedent being transport-level.
3. **Descriptor home** — additive `capability` block inside `GET /outcomes` + `GET /outcomes/{type}` detail (proposed) vs a dedicated `GET /capabilities` index. Proposal avoids the forbidden-registry smell; a real index may make sense once non-pack capabilities exist.
4. **`timeout_s` declared-but-unenforced in A5a** — acceptable, or must the sync invoke path actually enforce a ceiling now? Wave 2 can add enforcement via the existing run machinery.
5. **`X-Ewcp-Actor` on invoke** — optional (proposed, matches decisions-path binding) or required for M2M calls so generated decisions always carry a user principal?

## 9. Assumptions / not-yet-verified register

- **[giả định]** Product `product/vnext` blob refs (kernel_client.py, execution_run_store.py, api_routes.py, plugin.py) read via `git show origin/product/vnext:<path>` at checkout `50b0a7fc…`; extension tool-contribution point (`AgentBuildContext`/`MiddlewarePlacement` in plugin.py imports) not fully traced — Wave 2 plan must verify the exact contribution hook.
- **[giả định]** `invocation_id`/`execution_run_id` are additive form fields; FastAPI `UploadFile`-mixed multipart parsing already tolerates extra text fields (pattern used by `/tasks` generic-field intake @2859).
- **[suy luận]** Packs' only side effects today are workspace/store writes (deliverables under `work_dir`, ledger rows) — `workspace_write` is the honest default class; verified per-step `requires` for `invoice_recon` (`pipeline.py:273-293`) but not audited across every registered pack — descriptor derivation will surface actual scopes anyway.
- **[giả định]** `GET /outcomes/{type}` route is free to add — verified no existing GET there (@1694 list, @1735 POST run only).
- #113 (retention-stable CpAO) is **open, not on HEAD** — nothing here depends on it; if it merges first, E2E test row 14 stays valid (additive).
- Tenant-key revocation requires restart (constructor-time `tenant_keys`, @292/324-325) — documented as the contract's revocation semantics; live-revocation is a later concern.
