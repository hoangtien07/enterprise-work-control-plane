# WP-A4a E2E evidence — governed invoke path for `erp_reads`

Date: 2026-10-09. Worker: scoped E2E session. Base: `main@0d93bea` + the
two pack-contract fixes in this PR (see "Contract bugs found").

**Topology (all live, nothing stubbed):**

- ERP: G1′ local dev site (`erp-platform-deploy@9f04be2`,
  `docker compose up`), site `ewcp-dev.localhost` at
  `http://localhost:8080` — ERPNext v16.50.0.
- Scoped principal: `ewcp-agent@ewcp.dev` (role `Accounts User` only,
  NOT Administrator; User Permissions Company→A apply_to_all + Customer→A1;
  `apply_strict_user_permissions=1`). Token from
  `secrets/ewcp-agent.env`.
- Kernel: `app.main:app` on `:8090`, dev mode (no tenant keys →
  `tenant_id` form field honored), `EWCP_ERP_BASE_URL/API_KEY/API_SECRET`
  pointed at the site, `EWCP_SEAL_KEY=dev-e2e-a4a-seal-key` so
  `/verify` can check the HMAC seal.
- A second kernel on `:8091` booted **without** `EWCP_ERP_*` for the
  fail-closed case.

Every block below is a real command + real response excerpt. Scenario
verdicts: **PASS** / **FAIL** labeled.

## S0. Descriptor

```
$ curl -s http://localhost:8090/outcomes/erp_reads | jq .
{"capability_id": "pack:erp_reads", "contract_version": "1",
 "kind": "pack", "side_effect_class": "read_only",
 "grant_requirements": {"transport": "tenant_key",
  "required_scopes": [["read","erp/-/-"],["write","<task>/out/<run>"]]},
 "idempotency": {"key_header": "Idempotency-Key", "ttl_s": 86400,
  "conflict": "409 idempotency_payload_mismatch",
  "replay": "200 + Idempotent-Replay"},
 "evidence": {"verify_url": "GET /verify/{manifest_hash}", ...}}
```

## S1. Invoke — `erp_read_doc` (PASS)

```
$ curl -i -X POST http://localhost:8090/outcomes/erp_reads/run \
    -H "Idempotency-Key: e2e2-a4a-read-doc-001" \
    -F tenant_id=demo -F contract_version=1 \
    -F invocation_id=inv-e2e2-read-doc-001 \
    -F execution_run_id=erun-e2e-101 \
    -F capability=erp_read_doc -F doctype="Sales Invoice" \
    -F name=ACC-SINV-2026-00001 \
    -F fields="name,company,outstanding_amount,customer"

HTTP/1.1 200 OK
{"workrun_id":"wr-cc81a81fb825","status":"candidate_complete",
 "capability_id":"pack:erp_reads","contract_version":"1",
 "invocation_id":"inv-e2e2-read-doc-001",
 "execution_run_id":"erun-e2e-101",
 "deliverables":[
  {"deliverable_id":"erp-read-result","kind":"result_json",
   "sha256":"…","name":"erp_read_result.json"},
  {"deliverable_id":"erp-read-evidence","kind":"evidence_json",
   "sha256":"…","name":"evidence.json"}],
 "attempts":[{"receipt":[
   {"type":"grant_issued","workrun_id":"wr-cc81a81fb825",
    "attempt_id":"att-…","tenant_id":"demo","scopes":2},
   {"type":"terminal","status":"candidate_complete"}]}],
 "counts":{"docs":1}}
```

Grant minted kernel-side (`grant_issued`, 2 scopes:
`read erp/erp_read_doc/Sales Invoice` + `write <task>/out/<run>`).
`GET /workruns/wr-cc81a81fb825/outcome` → `200`
`{"result":{"document":{"name":"ACC-SINV-2026-00001",
"company":"EWCP Dev Company A","outstanding_amount":300.0,
"customer":"EWCP Dev Customer A1"}}}` — real row off the live site.

## S2. Invoke — `erp_read_list` (PASS)

`-F capability=erp_read_list -F doctype="Sales Invoice" -F
fields="name,company,outstanding_amount" -F limit=10`
→ `wr-b474273e8645` candidate_complete, `counts":{"rows":1}`.
Outcome: `{"rows":[{"name":"ACC-SINV-2026-00001",
"company":"EWCP Dev Company A","outstanding_amount":300.0}],
"has_next_page":false}` — User-Permission-scoped list (Company B
invisible to this principal).

## S3. Invoke — `erp_receivables_lookup` (PASS)

`-F capability=erp_receivables_lookup -F company="EWCP Dev Company A"`
→ `wr-e546d6322d7e` candidate_complete, `counts":{"rows":2}`.
Outcome: `{"report_result":[{"voucher_type":"Sales Invoice",
"voucher_no":"ACC-SINV-2026-00001","party":"EWCP Dev Customer A1",
"party_account":"Debtors - EDA","invoiced":300.0,…}, …]}` — the live
Accounts Receivable report via `frappe.desk.query_report.run`.

## S4. Invoke — `erp_meta` (PASS)

`-F capability=erp_meta -F doctype="Sales Invoice"` →
`wr-8fef77b9e9e1` candidate_complete, `counts":{"fields":234}`.
Outcome: `{"meta":{"name":"Sales Invoice","fields":[234 fields]}}`
via `/api/v2/doctype/.../meta`.

## S5. Contract semantics (all PASS)

**(a) Idempotent replay** — same key + byte-identical form:

```
HTTP/1.1 200 OK
idempotent-replay: true
{"workrun_id":"wr-cc81a81fb825", …}   ← SAME run, no second dispatch
```

**(b) Payload mismatch** — same `Idempotency-Key`, `name` changed to
`ACC-SINV-2026-00002`:

```
HTTP/1.1 409 Conflict
{"error":"idempotency_payload_mismatch",
 "message":"Idempotency-Key already used with a different payload",
 "capability_id":"pack:erp_reads"}
```

**(c) Unsupported version** — `contract_version=2`:

```
HTTP/1.1 409 Conflict
{"error":"unsupported_version",
 "message":"contract_version '2' unsupported (this kernel speaks '1')",
 "supported":["1"]}
```

**(d) Fail-closed on missing env** — kernel `:8091` booted with NO
`EWCP_ERP_*`:

```
HTTP/1.1 422 Unprocessable Entity
{"error":"run_failed","message":"pipeline failed: ErpConfigError"}

$ curl -s "http://localhost:8091/workruns?tenant_id=demo"
wr-361f117c89d9  failed  ErpConfigError
```

`ErpConfigError` (fail-closed, no default site, no fabricated payload)
and the run persisted `failed` — honest, not silent.

**(e) Run view echoes** — shown in S1: `capability_id`,
`contract_version`, `invocation_id`, `execution_run_id` all echoed
top-level on `_run_view` (and post-seal on `GET /workruns/{id}`:
`{"status":"verified","capability_id":"pack:erp_reads",
"invocation_id":"inv-e2e2-read-doc-001",
"execution_run_id":"erun-e2e-101","counts":{"docs":1}}`).

## S6. Seal → `/verify` (4/4 PASS)

`POST /workruns/{wid}/decisions {"answer":"approve","decided_by":"e2e-worker"}`
→ `status:"verified"` + `manifest_hash`. `GET /verify/{manifest_hash}`
(public, no auth):

```
{"manifest":{"workrun_id":"wr-cc81a81fb825",
 "manifest_hash":"821c638a614650cb3640405539672c0898b19affa4eae1c4483e2d2db103d91f",
 "seal":"64add93b…","deliverables":[erp_read_result.json, evidence.json],
 "checks":[
  {"name":"evidence_sealed","result":"pass",
   "detail":"{\"keys_ok\": true, \"calls\": 2, \"correlation_ids_ok\": true}"},
  {"name":"params_bound","result":"pass",
   "detail":"{\"declared\": \"erp_read_doc\", \"evidence\": \"erp_read_doc\"}"},
  {"name":"read_only_surface","result":"pass",
   "detail":"{\"methods\": [\"GET\"]}"},
  {"name":"source_docs_named","result":"pass",
   "detail":"{\"count\": 1, \"capability\": \"erp_read_doc\"}"},
  {"name":"human_approval","result":"pass",
   "detail":"{\"decided_by\": \"e2e-worker\", \"answer\": \"approve\"}"}]},
 "seal_ok": true}
```

| Capability | workrun_id | manifest_hash | seal_ok |
|---|---|---|---|
| erp_read_doc | wr-cc81a81fb825 | `821c638a…` | true |
| erp_read_list | wr-b474273e8645 | `6c68bba7…` | true |
| erp_receivables_lookup | wr-e546d6322d7e | `066bcb34…` | true |
| erp_meta | wr-8fef77b9e9e1 | `3ac5cafc…` | true |

Sealed `evidence.json` artifact (inside `evidence.zip` deliverable):

```
{"capability":"erp_read_doc","principal":"ewcp-agent@ewcp.dev",
 "erp_snapshot_time":"2026-10-09T12:30:53Z",
 "source_doc_ids":["ACC-SINV-2026-00001"],
 "calls":[{"method":"GET","path":"/api/method/frappe.auth.get_logged_user","status":200,"correlation_id":"e4233a5953f1…"},
          {"method":"GET","path":"/api/v2/document/Sales%20Invoice/ACC-SINV-2026-00001","status":200,"correlation_id":"053cca52923f…"}]}
```

`source_doc_ids` / `principal` / `erp_snapshot_time` present; every
call is GET (or read-only `/api/method` POST) with a monitor-safe
correlation id; principal is the scoped non-admin user.

## S7. UP deny through the governed path (PASS)

`erp_read_doc Customer "EWCP Dev Customer B1"` (exists, UP-denied):

```
HTTP/1.1 422  {"error":"run_failed","message":"pipeline failed: ErpApiError"}
wr-c6768d6c73c9  failed  ErpApiError     ← honest FAILED run, no leak
```

Direct check on the site: `GET /api/v2/document/Customer/EWCP%20Dev%20Customer%20B1`
→ **403** (exists + UP deny); `GET …/Sales%20Invoice/ACC-SINV-2026-00002`
→ **404** (never seeded — nothing to deny).

## Contract bugs found (fixed in this PR, TDD)

1. **`spec.summarize` signature violation → invoke 500s post-run.**
   erp_reads' `_summarize(result,_ctx)->str` broke the kernel contract
   `summarize(pipeline)->dict`; `_write_summary` raised `ValueError` →
   **500 on every `POST /outcomes/erp_reads/run`**, AFTER the run had
   already persisted `candidate_complete` + consumed the idempotency
   key. Reproduced live (first call on this session) and red-tested via
   `tests/test_erp_reads.py::test_invoke_run_survives_summarize`
   (through the real route). Fix: `_summarize(pipeline)->dict` emitting
   `n_docs`/`n_rows`/`n_fields` counters → wire `counts` now correct
   (`{"docs":1}` etc.).
2. **`result_basename` mis-declared → `/workruns/{id}/outcome` 404.**
   Spec said `"erp_read"` but the pipeline wrote `result.json`; the
   declared-deliverable lookup (`Path(uri).name == result_basename`)
   could never match, so the product-consumer result route 404'd on
   every erp_reads run. Fix: pipeline writes `erp_read_result.json`
   (sibling-pack convention) + `result_basename="erp_read_result.json"`;
   pinned in the same test.
3. **Smoke deny case mis-calibrated to the G1′ fixture.**
   `smoke_erp_reads.py` checked deny on `ACC-SINV-2026-00002`, which the
   seed never creates → honest `not_found(404)` showed as FAIL while
   proving nothing about UP enforcement. Repointed at `Customer
   "EWCP Dev Customer B1"` (seeded + UP-denied → `permission_denied
   (403)`). Smoke now 11/11 live.

## Observations (not fixed — logged for the program)

- `evidence.json.workrun_id` carries `task-*` on the HTTP invoke path:
  the pipeline falls back to `task.task_id` because the kernel doesn't
  stamp `ctx["workrun_id"]` at dispatch (the run id is minted inside
  `WorkRun`). The manifest binds `wr-*` correctly; the evidence field
  name is just misleading. [suy luận: a `run_id=workrun_id` pass-through
  at `_pipeline_for` in `_sync_execute` would fix it but renames every
  pack's out dir — not done in this scoped PR]
- `run_failed` error bodies drop the `ErpApiError.error_class`
  (`permission_denied`/`not_found`/`upstream_error`) — a machine caller
  can't distinguish retry-worthy failures. Spec 006's error table
  doesn't list `run_failed` either. [worth a spec follow-up]
- The pre-fix crashed invoke (`wr-08b87e6c7909`) remains persisted
  `candidate_complete` with its idempotency claim intact — replay of
  the same payload correctly returns the stored run (claim binds
  fingerprint at claim time, before dispatch).
