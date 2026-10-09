# WP-A5b wave 2 — GP-03 live E2E: governed draft-PO write on G1′

Date: 2026-10-09 UTC. Session: devin-7cda33cba21c428eafcd0c21c66e04ec.
Companion merge work: kernel wave-1 `main@fe135b9` (#125), ERP bridge
`erp-enterprise-app@60ceede` (#3), deploy `erp-platform-deploy@9f04be2` +
seed branch `devin/1791554297-seed-ewcp-write` (EWCP Write role grant +
`EWCP Dev Supplier A1` — the two seed lines the live run needs; the rest
of the G1′ recipe is on main).

**Claim:** the kernel-side governed-write contract executed a REAL
external write end-to-end on G1′ — propose → payload-hash-bound approval
→ dispatch through the live Frappe bridge → draft PO landed → ERP
read-back → sealed manifest joining the write evidence. Draft-only, on
synthetic seed data; no document was submitted. `erp_reads` untouched.

## Stack under test (all real, no stubs)

| Component | Where | Revision |
|---|---|---|
| Kernel | `uvicorn --factory ewcp.api.app:create_app` on `127.0.0.1:8010`, `store_dir=var/ewcp` under `/home/ubuntu/a5b-live` | this PR's branch |
| G1′ ERPNext | docker compose `ewcp-erp-dev`, site `ewcp-dev.localhost` on `:8080`; scoped principal `ewcp-agent@ewcp.dev` (roles `Accounts User` + `EWCP Write`, UP Company→A, strict UP on) | ERPNext v16.50.0, `erp_enterprise_app@60ceede` |
| Deploy | `erp-platform-deploy` compose, submodule bumped to `60ceede` locally, `seed_dev.py` from the pending seed branch | local-only, not committed |

Kernel env for the live run (the write surface — §9 in the plan):

```
EWCP_TENANT_KEYS='dev-key:tenant-a'          # dev API key → tenant-a
EWCP_REQUIRE_AUTH=1
EWCP_EXTERNAL_WRITE_ALLOWLIST='erp_write_po' # ADR 0007 §7 admission list
EWCP_WRITE_APPROVERS='user:op@tenant:tenant-a'
EWCP_SEAL_KEY='dev-seal-key-2026-10'  EWCP_SEAL_KEY_ID='k2026-10'
EWCP_ERP_BASE_URL='http://localhost:8080'    # → ErpWriteClient.from_env
EWCP_ERP_API_KEY=…   EWCP_ERP_API_SECRET=…   # from secrets/ewcp-agent.env
```

Unset `EWCP_EXTERNAL_WRITE_ALLOWLIST` → the `erp_write_po` capability is
absent (`invoke` → 404 `unknown_capability`) and the app still boots —
fail-closed, never a crash. `EWCP_ERP_*` absent → `execute` → 422
`write_client_unconfigured` (configure fault, never a fabricated write).

## The ProposedAction wire (§2.1 shape)

`POST /outcomes/erp_write_po/run` form field `proposed_action`:

```json
{"version":"1","action_type":"erp.draft_po","capability_id":"pack:erp_write_po",
 "method":"create_draft_po","tenant_id":"tenant-a","company":"EWCP Dev Company A",
 "supplier":"EWCP Dev Supplier A1",
 "items":[{"item_code":"EWCP-ITEM-002","qty":"2","rate":"450000"}],
 "currency":"VND","transaction_date":"2026-10-10",
 "source_refs":{"source_doc_ids":["gp03-e2e"]},
 "requester":"user:req@tenant:tenant-a",
 "permission_policy":{"role":"EWCP Write",
   "user_permissions":{"Company":["EWCP Dev Company A"]},
   "strict_user_permissions":true},
 "idempotency_key":"gp03-po-0001","expires_at":1893456000}
```

Headers: `X-Ewcp-Api-Key: dev-key`, `X-Ewcp-Actor: user:req` (propose /
execute) and `user:op` (approve — approver ≠ requester, and named in
`EWCP_WRITE_APPROVERS`).

## Row-by-row record (traces under `a5b-live/traces/`)

### 1. Propose — parks AWAITING_APPROVAL, hash bound

`POST /outcomes/erp_write_po/run` → 200, `workrun_id=wr-c7e921266a4e`,
`status=awaiting_approval`,
`proposed_action.payload_hash=19f05279…98cc`, `status=proposed`.
The pending question carries `payload_hash` — the approval binds the
exact bytes, not the intent.

### 2. Bound approval — `user:op@tenant:tenant-a`

`POST /workruns/wr-c7e921266a4e/decisions`
`{"decision_id":"…","answer":"approve"}` → 200 (approver≠requester and
allowlisted).

### 3. Execute — separate act, real write

`POST /workruns/wr-c7e921266a4e/execute` → 200,
`status=candidate_complete`,
`write.state=created`, `write.po_name=PUR-ORD-2026-00001`,
event `kind=create, request_id=f4e219fe…03c2` (uuid4-hex —
`X-Frappe-Request-Id` correlation, `[0-9a-fA-F-]{8,64}`-clean).

### 4. ERP read-back by `ewcp_idempotency_key` (§6 oracle)

`GET /api/resource/Purchase Order?filters=[["ewcp_idempotency_key","=","gp03-po-0001"]]` →
exactly one row:

```json
{"name":"PUR-ORD-2026-00001","docstatus":0,
 "ewcp_idempotency_key":"gp03-po-0001",
 "ewcp_payload_hash":"19f052790aceb595…",
 "ewcp_approved_by":"user:op@tenant:tenant-a","grand_total":900000}
```

Draft (`docstatus=0`), hash + approver stamped on the ERP row itself —
the ERP-side anchor the manifest joins. `ewcp_workrun_id` is null
because this payload's `source_refs` didn't carry `workrun_id` (bridge
only stamps it when provided — see Follow-ups).

### 5. Seal — manifest evidence join

`POST …/decisions {"decided_by":"op@x.vn","answer":"approve"}` →
`status=verified`,
`manifest_hash=28cffe73cb1cbc7ea39089de2039fdd97c4552a007dfe928216f2f27d6d97446`.
`GET /verify/{manifest_hash}` → `seal=05390231…` under key `k2026-10`,
checks all PASS:

| check | verdict | detail highlights |
|---|---|---|
| `write_reconciled` | pass | state=created, po_name set, pa executed |
| `approval_binding` | pass | decision.payload_hash == recomputed == stored |
| `evidence_join` | pass | idem key + request ids + po_name named |
| `human_approval` | pass | decided_by recorded |

### 6. Replay — exactly one PO

Kernel-level re-dispatch is structurally blocked: a second
`POST /workruns/{wid}/execute` on the sealed run → 409
`proposal_not_approved` (the proposal's `executed` status fails
`verify_executable` — fail-closed, not a retry). The bridge's own
idempotent-replay surface is exercised live through `ErpWriteClient`
directly (same wire dict, fresh `request_id`, key `gp03-po-0002`):

```
create#1 → {"po_name":"PUR-ORD-2026-00002","replayed":false}
create#2 → {"po_name":"PUR-ORD-2026-00002","replayed":true}
lookup   → 1 row, docstatus 0
```

Repeated `create` calls with the same key+hash converge on the stored
row — never a second document. (traces: `r6b-client-replay.log`)

### 7. Mutated payload under the same key → 409 converge

New proposal, SAME `idempotency_key=gp03-po-0001`, qty 9 vs 2 (payload
hash `a3d1e3c5…8642` ≠ bound `19f05279…`). Approve → execute →

```json
{"status":"failed",
 "write":{"state":"mismatch","po_name":"PUR-ORD-2026-00001",
          "error":"idempotency_payload_mismatch",
          "events":[{"kind":"create","request_id":"7aa24e52…"}]}}
```

The bridge's 409 `idempotency_payload_mismatch` converged by read-back
to the stored row — the run FAILED honestly naming the winner's PO
(`PUR-ORD-2026-00001`), and the ERP still shows exactly one row for the
key. No blind retry, no second write.

### 8. Transport failure → reconcile → AWAITING_INPUT → nothing landed

Proposal `wr-ced5f0f34f5b` (key `gp03-po-0003`) approved, then
`docker compose stop backend` before `execute`:

```json
{"status":"awaiting_input",
 "write":{"state":"unknown","error":"reconcile_unreachable",
  "events":[{"kind":"create","request_id":"e8a99c15…","outcome":"timeout"},
            {"kind":"lookup","detail":"gp03-po-0003","outcome":"error"}]}}
```

The create hit the 30 s client read timeout behind a dead backend
(indeterminate — never claimed failed), the reconcile lookup was
unreachable → `unknown` → run parked AWAITING_INPUT (ops decision, no
auto-retry). After `docker compose start backend`:
`GET …/Purchase Order?ewcp_idempotency_key=gp03-po-0003` → `[]` — the
write never committed; zero unaccounted writes.

## Kernel seam adjustments made for wave 2 (documented per task rules)

1. `bridge_payload` emits the bound `decision` as the nested object the
   bridge reads (`decision.approved_by`/`decision.payload_hash`), not a
   flattened `approved_by`/`decision_id` — W1's projection would have
   hit `schema_invalid` on the wire. W1 tests updated to the nested
   shape (`test_governed_write.py`).
2. Seal path: `decide` previously rebuilt a pipeline for every spec;
   pipeline-less `external_write` specs (`pipeline_factory=None`) now
   take a dedicated branch — contract checks re-measure the bound task
   context (`proposed_action` + write evidence). Without it a governed
   write could never seal (422 "pipeline inputs not persisted").
3. `execute` wraps `write_client_factory(spec)` failures (e.g.
   `ErpConfigError`) as 422 `write_client_unconfigured` — a deploy that
   allowlists but doesn't configure surfaces a config fault, not a 500.

## Env surface (also `docs/ops/A5B_WRITE_ENV.md`)

| var | consumer | meaning |
|---|---|---|
| `EWCP_EXTERNAL_WRITE_ALLOWLIST` | app boot | comma-list of external_write outcome_types admitted (empty=deny-all) |
| `EWCP_WRITE_APPROVERS` | `check_approval_allowed` | optional approver allowlist |
| `EWCP_WRITE_ALLOW_SELF_APPROVAL` | same | demo-lane opt-out of approver≠requester |
| `EWCP_ERP_BASE_URL`/`EWCP_ERP_API_KEY`/`EWCP_ERP_API_SECRET` | `ErpWriteClient.from_env` | bridge endpoint + agent creds |

## Verdict

GP-03 PASS on live G1′. Every write was draft-only (`docstatus=0`),
hash-bound to a named approver, exactly-once under replay and key
collision, and the sealed manifest joins the ERP record
(`PUR-ORD-2026-00001`) to the kernel's write evidence.

## Rework re-verify (2026-10-09, council P0 — observed-evidence hardening)

After the council rework (required read-back anchors + `defect`
verdict + `write.observed` in the manifest join), the live path was
re-run end-to-end on a fresh G1′ boot (`erp_enterprise_app@ebc4140`,
seed as above):

- propose → approve (`user:op`) → execute → `PUR-ORD-2026-00001`
  `docstatus=0` landed under key `gp03-rw-po-0001` (payload hash
  `34277c45…ffa4`); `write.observed` carries the real read-back row
  (key/hash/docstatus/company/supplier/grand_total) verbatim.
- Direct `GET /api/resource/Purchase Order` confirms exactly one row,
  `ewcp_payload_hash` == the bound proposal hash,
  `ewcp_approved_by=user:op@tenant:tenant-a`.
- Seal → `verified`; `evidence_join` detail reports the OBSERVED
  anchors (po_name/key/hash/`docstatus:0` from the stored row).
- Client-level replay on the same key+hash → `replayed` with observed
  anchors intact; still exactly one PO.
- Kernel: `.venv/bin/python -m pytest -q` → **1016 passed**.

## Follow-ups

- `ewcp_workrun_id` un-stamped on these rows (payload didn't carry
  `source_refs.workrun_id`); whether the kernel should inject the
  workrun_id into `source_refs` at invoke time is a W3 decision.
- Live timeout row used transport failure (backend down), not a
  committed-then-timeout race — that window is covered by unit-level
  `BridgeTimeout`→lookup→retry→`replayed` tests; a fault-injection
  mid-commit demo needs a slower bridge hook, out of scope here.
- `EWCP_WRITE_APPROVERS` must be set in prod or any tenant principal can
  approve (C05 policy surface — plan §12 Q1 still founder-open).
