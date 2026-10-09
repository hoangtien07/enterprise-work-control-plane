# Spec 006 — Typed capability invoke contract (WP-A5a, kernel side)

Status: IMPLEMENTED (Wave 1 / synthetic). Parent plan:
`docs/program/plans/2026-10-09-A5a-capability-contract.md` (merged #114).
Sibling spec: `005-foundation-agent-slice.md` §D11 (in-process
`CapabilityInvoker` — this spec is the same contract on the HTTP wire).

Một capability là một governed outcome a machine caller có thể discover
và invoke. Descriptor là projection của `OutcomeSpec` — derived, never
stored; `capability_id = "pack:" + outcome_type` (cùng convention
`capability/registry.py:96`). `CAPABILITY_CONTRACT_VERSION = "1"`
version the *wire contract*, không phải pack — không có per-pack semver.

## 1. Descriptor surface

| Field | Source |
|---|---|
| `capability_id` | `"pack:" + spec.outcome_type` |
| `contract_version` | `CAPABILITY_CONTRACT_VERSION` (`capability/descriptor.py`) |
| `kind` | `"pack"` |
| `summary` / `when_to_use` | `spec.description` + route label/example (same derivation as `register_pack_capabilities`) |
| `input_schema` | `{inputs: [...], context: [...], required_context: [...]}` — per-field shape khớp `GET /outcomes` wire |
| `output_schema` | `{kind: "run_view", fields: {...}}` — output IS `_run_view`; không invent result envelope |
| `grant_requirements` | `{transport: "tenant_key", actor_binding: "X-Ewcp-Actor optional", required_scopes: [[verb,resource]...]}` — probed từ pipeline step `requires` (những gì kernel mints, `run.py`); `None` khi không derive được. Informational only — caller KHÔNG BAO GIỜ supply grants |
| `side_effect_class` | `OutcomeSpec.side_effect_class` ∈ `{read_only, workspace_write (default), external_write}`; `register()` REJECTS `external_write` (unlock = founder-gated A5b) |
| `idempotency` | `{key_header: "Idempotency-Key", ttl_s, conflict: "409 idempotency_payload_mismatch", replay: "200 + Idempotent-Replay"}` |
| `timeout` | `{timeout_s: None, enforced: false}` — declared-only; A5a không enforce |
| `evidence` | `{manifest_fields, verify_url: GET /verify/{manifest_hash}, accept_url: POST /workruns/{id}/accept}` |

Wire routes: `GET /outcomes` items carry a `capability` block;
`GET /outcomes/{outcome_type}` returns the single descriptor
(404 `unknown_capability`).

## 2. Invoke path — `POST /outcomes/{outcome_type}/run`

Ordered sequence: spec → auth → sweep → Content-Length cap → form parse
→ declared-tenant check → contract-version gate → correlation fields →
context extract (reserved-key strip) → validate → inputs → idempotency
→ task build + `ctx["invoke"]` stamp → claim → dispatch → `_run_view`.

- **Tenant:** body `tenant_id` ≠ authenticated key → `403
  tenant_mismatch` (budget-admit parity). Dev mode (no keys) honors the
  declared tenant.
- **`contract_version`:** optional; `≠ "1"` → `409 unsupported_version`.
- **Correlation fields:** `invocation_id` (≤255 chars; absent → kernel
  mints `inv-<uuid4>`), `execution_run_id` (≤255, optional — the same
  key the budget ledger uses, so `GET /budget/accounts/{id}` joins).
  Stamped into `task.context["invoke"]` alongside `capability_id`,
  `contract_version`, `fingerprint`; echoed top-level in `_run_view`
  (null on non-invoke intakes — `/tasks`, schedules, email).
- **Reserved-key strip:** `_KERNEL_CTX_KEYS` (`foundation/invoke.py`)
  + `{invoke, capability_id, contract_version, invocation_id,
  execution_run_id}` + grant/scope-looking fields (`granted_scopes`,
  `grant`, `capability_grant` — inert by construction since grants are
  minted kernel-side from executor `required_scopes`; stripped anyway)
  are removed from caller context BEFORE `_validate_context` — a spec
  declaring a reserved name gets the kernel's value or nothing.
- **Idempotency:** `Idempotency-Key` header →
  `store.claim_idempotency_key` (tenant,key) replay → `200 +
  Idempotent-Replay: true` + stored `_run_view`. Payload binding:
  `fingerprint = sha256(capability_id ‖ canonical(form fields + file
  sha256s))` persisted in `ctx["invoke"]["fingerprint"]`; same key +
  different fingerprint → `409 idempotency_payload_mismatch`.
  Correlation fields `invocation_id`/`execution_run_id` are per-attempt
  metadata (stripped from run context, kernel-stamped) and are excluded
  from the fingerprint — ADR 0006.
- **Structured errors:** every failure emits `{detail, error, message,
  ...}` — `detail` preserves the plain-HTTP contract.

| Status | `error` |
|---|---|
| 401 | `unauthenticated` |
| 403 | `tenant_mismatch` |
| 404 | `unknown_capability` |
| 409 | `unsupported_version` / `idempotency_payload_mismatch` |
| 413 | `payload_too_large` |
| 422 | `schema_invalid` / `missing_required_input` (+`missing:[...]`) / `invalid_request` |
| 429 | existing SlowAPI rate limit |

## 3. Non-goals (A5a)

No `/capabilities` index; no ERP writes; no second invoke path (`/tasks`
unchanged); no grants over HTTP; no timeout enforcement machinery; no
`/tasks` idempotency change; no product-repo code. Wave 2 binds the
product consumer — `ewcp_execution_runs.workrun_id` already stores the
kernel link; the kernel only echoes `execution_run_id` so ledger ↔ run
↔ invocation join.

## 4. Tests

`tests/test_app_invoke_http.py` (matrix rows 1,2,3,5,6,7,8,9,10,11 +
correlation echo), `tests/test_capability_descriptor.py` (rows 12,13 +
scope probe), `tests/test_capability_e2e.py` (row 14 synthetic E2E:
descriptor → budget admit → invoke → replay → run echo → decide →
manifest → verify → deliverable → budget-account join). Row 4 pinned by
`tests/test_gateway.py::test_expired_grant_denies`.
