# ERP Write-Guard Design — kernel-bound write authorization for governed doctypes

Design: EWCP Overnight V2 W12 (design track) · session devin-864704a3808e4e8aa95d29af60dbc37a · 2026-10-10
Base: `main` @ `f720e02` (merge of #144). Closes the P0 gap measured in
`docs/program/ERP_WRITE_BYPASS_THREAT_MODEL.md` (PR #145 — rows N1–N4, wider
surface N5). **DOCS-ONLY — no implementation. The trust-boundary change below
is a founder decision; nothing here ships on this PR.**

## Verdict — primary design selected

**Primary: kernel-signed write token (HMAC-SHA256) verified locally by a
`doc_events` deny-hook on governed doctypes, with single-use consumption
enforced by a Frappe-side registry row committed inside the same request
transaction.** Fallback: ERP-side hook calls a kernel verify endpoint
per write. Stamp-presence enforcement (the threat model's own fix-direction
sketch) is **rejected** — it is forgeable by any caller that can write the
fields (council constraint), and the bridge's own `decision` block proves
why (§0.2).

## 0. What the guard must do

### 0.1 Invariant

For every `doc.insert()`/`doc.save()` on a governed doctype where the write
lands under the agent's trust boundary, the document must carry a
**kernel-minted write token** that is:

- unforgeable without a secret the ERP principal never holds (HMAC under a
  deploy-shared key — the principal's `api_key:api_secret` is NOT the key);
- bound to one real governed workrun (`workrun_id`), one action
  (`create|update`), one doctype, one `payload_hash`, one `idempotency_key`;
- single-use (consumed atomically with the write that uses it) and
  short-lived (≤ 300 s, capped by the ProposedAction's own `expires_at`).

The kernel mints the token **only inside the execute path, after
`verify_executable` has re-proven the approval binding** — there is no
public mint surface (§2.1). A write token is therefore proof that a real
`proposed_action` subtree on a real `WorkRun` passed the approval gate;
it is the cryptographic join between "the document changed" and "a
governed workrun authorized exactly this change".

### 0.2 Why stamp-presence is rejected (two forgery paths, not one)

The threat model's fix-direction sketch proposed a `before_insert`/`validate`
hook that 403s inserts by `EWCP Write` principals whose `ewcp_*` stamps are
empty (`ERP_WRITE_BYPASS_THREAT_MODEL.md`, "Fix direction"). Rejected — the
stamps are plain `Data` fields the same principal can write:

1. **Direct REST forgery.** `ewcp_idempotency_key` / `ewcp_payload_hash` /
   `ewcp_requester` / `ewcp_approved_by` / `ewcp_workrun_id` are writable
   custom fields (`erp-enterprise-app@ebc4140:
   erp_enterprise_app/integrations/ewcp_bridge/fixtures.py:26-77`). The
   principal holds `create+write` on the doctype (`fixtures.py:80-96`), so
   `POST /api/resource/Purchase Order` with all five stamps filled lands a
   fully-stamped, ungoverned PO — indistinguishable from a bridge write by
   any stamp-only check.
2. **Bridge-lane forgery (found during this analysis — new attack row).**
   `create_draft_po` validates the `decision` object for **shape only** —
   "the bridge validates shape only — the *binding* between approval and
   payload hash is enforced kernel-side"
   (`erp-enterprise-app@ebc4140:.../ewcp_bridge/write.py:162-170`). The
   principal can `POST /api/method/...create_draft_po` directly with a
   self-asserted `decision.approved_by`, a self-minted `idempotency_key`,
   and a payload_hash computed locally (the canonicalization is public
   knowledge — `src/ewcp/kernel/proposed_action.py:107-129`). Every
   stamp-level check passes; the result is a PO that claims governance
   that never happened in any workrun. Stamp-presence does not even detect
   this, let alone prevent it.

Any correct design must therefore verify **mint authority**, not stamp
presence: something the kernel has and the ERP principal does not.

### 0.3 Boundary statement

Guarded = writes landing **through any Frappe document-layer path while
authenticated as a principal holding `EWCP Write`, OR carrying any
`ewcp_*` stamp field**. Outside the boundary (documented, not defended
here): direct MariaDB writes, `bench console`/`bench execute` as another
user, and writes by ERP principals that never hold the agent role and set
no stamps (ordinary human ERP use — ungoverned by design, §5.3).

## 1. Enforcement point

### 1.1 Where the hook sits

`doc_events` subscription in `erp_enterprise_app/hooks.py` (currently
commented out — `hooks.py:19-20`):

```python
doc_events = {
    "Purchase Order": {
        "before_insert": "erp_enterprise_app.integrations.ewcp_bridge.guard.before_insert",
        "validate":      "erp_enterprise_app.integrations.ewcp_bridge.guard.validate_write",
        "before_rename": "erp_enterprise_app.integrations.ewcp_bridge.guard.deny_rename",
    }
}
```

Why these events cover every measured bypass path (all v16 anchors,
`frappe/frappe@6b450a1`):

| Surface | Code path | Hook that fires |
|---|---|---|
| `POST /api/resource/PO` | `v1.py:44-47` `create_doc` → `new_doc(...).insert()` | `before_insert` + `validate` (insert order: `check_permission` → `before_insert` → `validate` → `db_insert` — `document.py:439-528`, stage plan §1.1) |
| `PUT /api/resource/PO/<n>` | `v1.py:50-64` `update_doc` → `doc.save()` at `:58` | `validate` (inside `_save` → `run_before_save_methods`, `document.py:561-618`) |
| `frappe.client.set_value` | `client.py:184-215` → `doc.save()` at `:215` (parent save for child rows, `:203-211`) | `validate` |
| `frappe.client.insert` / `insert_many` | `client.py:221,544` → `.insert()` | `before_insert` + `validate`, per row |
| `frappe.client.save` | `client.py:246-254` → `doc.save()` | `validate` |
| `frappe.desk.form.save.savedocs` | `save.py:16-43` → `doc.save()` (`:43`) or `doc.submit()` (`:40`) | `validate` (submit also denied earlier by DocPerm — D2) |
| `frappe.client.submit`/`cancel`/`delete`, `DELETE /api/resource` | `client.py:271-296`, `v1.py:67` | DocPerm `submit/cancel/delete=0` denies first (`fixtures.py:80-96`); hook is second layer |
| REST doc-method `run_method=...` | `v1.py:115-128` | whatever lands in `save()` → `validate` |
| Background jobs (`frappe.enqueue`, `queue_submission` `save.py:35-38`) | job runs with the enqueuer's session user | same `doc_events` fire under the job's user — the role check still binds |
| FAC/any whitelisted method that calls `doc.insert()`/`save()` | document layer | `validate`/`before_insert` — the guard is below every transport |

`validate` alone already covers both insert and save paths; `before_insert`
is kept for the earliest possible deny on create (before naming/business
validation work runs) and for clearer audit events.

### 1.2 The deny rule (`guard.validate_write`)

```text
def validate_write(doc, method):
    if doc.doctype not in GOVERNED_DOCTYPES:            # registry, §4.3
        return
    stamped = any(doc.get(f) for f in EWCP_STAMP_FIELDS)
    agent   = REQUIRED_ROLE in frappe.get_roles(frappe.session.user)
    if not (stamped or agent):
        return                                          # ordinary ERP use
    _verify_write_token(doc, method)                    # raises → deny
```

Every raise is `EWCPBridgeError`-family (`errors.py:19-94` — `http_status_code`
403, stable `errcode`), message fixed per failure class so the matrix is
assertable byte-for-byte. `before_insert` runs the same verification for
`action="create"` inserts (cheaper, clearer deny ordering); `validate_write`
is the single enforcement of record — `before_insert` may defer to it.

### 1.3 Option evaluation

| Option | How it proves governance | Latency / calls | Replay resistance | Kernel-down at write time | Revocation | Verdict |
|---|---|---|---|---|---|---|
| **A — kernel-signed write token (HMAC) + Frappe-side consumption registry** | `verify()` recomputes `HMAC_SHA256(secret, claims)` locally under a key in `site_config` the agent cannot read | +0 RTT; µs HMAC + 1 registry insert inside the request txn | Consumed-token registry (unique PK = `token_sha256`) committed in the same txn — a replayed token hits a committed row → deny | **Unaffected** — verify is offline; minted tokens still land, unminted writes deny (fail-closed without an availability dependency) | Rotate key (all outstanding tokens die — TTL ≤300 s makes this cheap); per-token via registry | **PRIMARY** |
| **B — hook queries kernel verify endpoint** (`POST {kernel}/internal/erp/write-tokens/verify`) | kernel is the system of record for "does this token name a real approved workrun" | +1 RTT per guarded write (~5–50 ms same-LAN; the validate path is on every save) | kernel-side consumed set (authoritative, single store) | **Total write freeze** — fail-closed, but every governed write now depends on kernel availability AND network path ERP→kernel; a retry loop inside the hook reintroduces indeterminacy | Instant, central | **FALLBACK** — used when shared-secret provisioning into `site_config` is impossible |
| **C — bridge-minted pre-approval nonce consumed once** | `create_draft_po` writes a nonce row; hook checks presence+consumption | +0 RTT | registry, same as A | unaffected | registry | **REJECTED as standalone** — closes generic-surface bypass but NOT the bridge-lane forgery of §0.2: `create_draft_po` trusts caller-supplied `decision` by shape (`write.py:162-194`), so the agent mints "governed" nonces at will. C's registry mechanism survives inside A as the consumption store. |
| **D — stamp-presence check** | ewcp_* fields non-empty | +0 | none | unaffected | none | **REJECTED** — §0.2; both forgery paths pass it. |
| **B′ — kernel-registered pending-write record (Frappe-side table written by a second, privileged principal)** | hook finds an unconsumed row keyed (workrun_id, doctype, idempotency_key) | +0 local reads; +1 kernel→ERP register call per write (ordering: register must commit before the guarded write) | row consumption | register leg dies → governed writes deny (fail-closed); hook leg unaffected | row delete | Sound, but strictly more machinery than A (second Frappe principal + perms + ordering) for weaker properties — the registrar credential is just another shared secret with more plumbing. Noted, not chosen. |
| REST-surface filter / narrower DocPerm / prompt-level | — | — | — | — | — | **REJECTED** (threat model "Fix direction": RPC remains; the bridge itself needs the perms; invariant 2 — permission is never enforced at prompt) |

### 1.4 Option A detail — verify algorithm

```text
token   = "v1.<key_id>.<nonce>.<expires_at>.<hmac64>"
hmac64  = HMAC_SHA256(key[key_id],
            "v1|workrun_id|action|doctype|docname|idempotency_key|payload_hash|nonce|expires_at")
```

`guard._verify_write_token(doc, method)`:

1. Parse; reject malformed → `ewcp_write_token_invalid` (403).
2. `key_id` lookup in `frappe.conf.ewcp_write_token_keys` (JSON map
   `{key_id: hex}`) — unknown key → `ewcp_write_token_invalid`.
   No keys configured at all → `ewcp_write_guard_unconfigured` (403 +
   defect log — fail-closed, never silently open).
3. `expires_at <= now` → `ewcp_write_token_expired`.
4. `hmac.compare_digest` recompute → mismatch → `ewcp_write_token_invalid`.
5. Claim↔document binding (all must equal, else `ewcp_write_token_mismatch`):
   `action` ∈ {`create` for a `__islocal` insert, `update` for a save on a
   persisted doc}; `doctype == doc.doctype`; `idempotency_key ==
   doc.ewcp_idempotency_key`; `payload_hash == doc.ewcp_payload_hash`;
   `workrun_id == doc.ewcp_workrun_id`; for `update` also
   `docname == doc.name` (for `create` the docname is server-assigned —
   `naming.py` autoname, stage plan §1.2 — so the claim carries
   `docname=""` and the binding lands via `idempotency_key` instead).
6. Single-use: `INSERT INTO tabEWCP Write Guard Token (name=token_sha256, ...)`
   inside the request txn. `UniqueValidationError`/`DuplicateEntryError` →
   `ewcp_write_token_consumed` (403). Atomicity is the request-txn
   boundary (`frappe/app.py:458-468` + `:181-184`): if the guarded write
   later throws (business validation, `assert_draft`), the consumption row
   rolls back with it and the token stays unconsumed — a legitimate retry
   is never burned by a failed first attempt.

### 1.5 Option B detail — fallback verify endpoint

`guard.validate_write` → `POST {EWCP_BASE_URL}/internal/erp/write-tokens/verify`
with `{token}` body; kernel answers `{valid: bool, reason}` after re-running
the same checks server-side + looking up the workrun + marking consumed.

- Kernel changes (fallback only): one authenticated internal endpoint
  (tenant-key auth — same `EWCP_TENANT_KEYS` machinery as the API); the
  consumed registry lives kernel-side (a `write_token` table), so ERP
  deploys need only the endpoint URL + a service token, no `site_config`
  secret material.
- Use when the founder rules out shared-secret provisioning on ERP sites
  (e.g. customer-managed ERP where EWCP cannot touch `site_config.json`).
- Cost: kernel availability becomes a write-path dependency (fail-closed
  but total freeze on outage), an extra credentialed channel to protect,
  and hook-side retry/timeout policy to design (timeout → deny, never
  retry-allow).

## 2. Token lifecycle

### 2.1 Mint — inside the execute gate only

`src/ewcp/kernel/write_token.py` (new module, designed here):

```text
def mint_write_token(pa, *, workrun_id, action, doctype, docname="",
                     keyring, key_id, ttl_s, now) -> str
```

Called inside `execute_governed_write` (`src/ewcp/kernel/write_dispatch.py:
325-426`) **after** `verify_executable` has passed at the endpoint
(`app.py:3247-3248`) and before `bridge_payload(pa)` is sent
(`write_dispatch.py:337`). The token joins the wire payload as
`payload["write_token"]` — unhashed, same treatment as `decision`
(`write_dispatch.py:122-136`). There is no mint RPC: the token exists only
as output of this seam.

Load-bearing property — **the mint is gated by the approval proof, not by
token freshness**: `verify_executable` re-checks
status=`approved` + decision row DECIDED/`"approve"` +
`decision.payload_hash` equality + `H′` recompute + expiry
(`proposed_action.py:489-555`). A token therefore attests: *this exact
payload, this workrun, a real HumanDecision row that approved it.*

### 2.2 Claims

| Claim | Source | Purpose |
|---|---|---|
| `workrun_id` | `run.workrun_id` (kernel-assigned, not caller text) | binds to the real run — the record the seal later joins |
| `action` | `create` (v1) / `update` (reserved) | a create-token can't authorize a save and vice versa |
| `doctype` | `Purchase Order` (per spec's `LOOKUP_DOCTYPE`, `erp_writes/client.py:57`) | cross-doctype token swaps die |
| `docname` | `""` on create (server-assigned); `doc.name` on update | cross-document swaps die |
| `idempotency_key` | `pa["idempotency_key"]` (≤140 chars, `proposed_action.py:344-354`) | token can't be retargeted to another idempotency key; transitively the unique index makes replayed creates harmless |
| `payload_hash` | `pa["payload_hash"]` (kernel-computed, `:412`) | transitively binds tenant_id, requester, company, supplier, items, permission_policy — everything `canonical_payload` covers (`:63-79`) |
| `nonce` | `uuid4().hex` per mint | distinct tokens per attempt/dispatch |
| `expires_at` | `min(now + ttl_s, pa["expires_at"])` | token can't outlive the proposal; TTL default 300 s (`EWCP_WRITE_TOKEN_TTL_S`) |
| `key_id` | `EWCP_ERP_WRITE_TOKEN_KEY_ID` | rotation bookkeeping (precedent: `manifests.key_id`, `persistence.py:365`) |

### 2.3 Single-use

The consumption registry — DocType **`EWCP Write Guard Token`** on the ERP
site: `name` = `sha256(token)` (primary-key uniqueness is the consume
primitive), fields `{token_hash, workrun_id, doctype, docname, action,
payload_hash, key_id, minted_at}`. Permissions: **System Manager only** —
the agent role gets no DocPerm row, so the registry is unreachable over
generic REST/RPC for the principal (same posture as D4 meta-doctype
denials). The hook inserts with `ignore_permissions=True` inside the
request txn; no pre-check (the unique PK is the serialization point —
same doctrine as `idempotency.py:6-8`).

### 2.4 TTL, rotation, revocation

- **TTL:** `EWCP_WRITE_TOKEN_TTL_S`, default 300 s — a dispatch attempt +
  reconcile window, not a session. Capped by `pa.expires_at` (24 h default,
  `proposed_action.py:50`) so an expiring proposal kills its tokens early.
- **Rotation:** `ewcp_write_token_keys` is a keyring `{key_id: hex}` —
  add new key, switch `EWCP_ERP_WRITE_TOKEN_KEY_ID` kernel-side, retire
  old key after max-TTL + margin. Same ceremony as
  `docs/ops/SEAL_KEY_ROTATION.md` (`key_id` precedent at
  `evidence.py:70-75`).
- **Revocation:** drop the `key_id` from the keyring → every outstanding
  token under it dies (≤300 s blast radius by construction). Per-token
  revocation: insert the token's `sha256` into the registry as
  `action="revoked"` — consumes it before it is ever used.
- **Secret provisioning (the trust-boundary change awaiting founder
  sign-off):** `EWCP_ERP_WRITE_TOKEN_SECRET` (kernel env) ↔
  `ewcp_write_token_keys` (`site_config.json`). Same distribution model
  as `EWCP_SEAL_KEY`/`EWCP_ERP_*` today (`erp_writes/client.py:49-51`,
  `alpha/kernel.env.example`). The secret never travels in payloads —
  only its HMAC does.

### 2.5 Required hardening preconditions (found in analysis — list on the impl ticket)

1. **`source_refs.workrun_id` is optional today.** The bridge stamps
   `ewcp_workrun_id` only when the caller supplied it
   (`write.py:256-258, 289-290`); the kernel does not require it
   (`proposed_action.py:221-223`). The token binds `workrun_id`, so the
   stamp must be present and equal — the execute path must assert
   `pa["source_refs"]["workrun_id"] == run.workrun_id` (or inject it at
   `validate_proposed_action` time — kernel-assigned, never caller text)
   before minting. Otherwise the claim↔document check at §1.4.5 compares
   a token claim to an absent stamp.
2. **Bridge schema must accept `write_token`** — `_reject_extra_fields`
   today only logs unknown keys (`write.py:59-84`): add `write_token` to
   the known set, require it non-empty (shape check), and set it on the
   doc (`_build_doc`, `write.py:263-291`). The hook — not the bridge —
   remains the enforcement of record; the bridge-side check exists for
   clean errors.
3. **New stamp field `ewcp_write_token`** on Purchase Order
   (Data 256 — token is ~130 chars — `print_hide`, `no_copy`,
   `set_only_once=0` so future `update` tokens can overwrite the last
   create token). Keeping it on the row is deliberate: it is the
   ERP-side audit join `PO ↔ token ↔ workrun`, complementary to the
   existing stamp set (`fixtures.py:26-77`).

## 3. Negative-test matrix

Expected hook behavior is the enforcement of record (§1.2/§1.4); the
DocPerm rows are the pre-existing first layer (`fixtures.py:80-96`).
Rows marked ► keep-working cases. Environment: G1′ stack, principal
`ewcp-agent@ewcp.dev`, same fixture posture as the threat model run.

| # | Attempt | Surface | Expected | Proving mechanism |
|---|---|---|---|---|
| G1 | `POST /api/resource/Purchase Order`, valid draft, no stamps | REST create | **403 `ewcp_write_token_invalid`** | `before_insert`/`validate`: agent-role + no token |
| G2 | same, all ewcp_* stamps forged + garbage `ewcp_write_token` | REST create | **403 `ewcp_write_token_invalid`** | HMAC compare fails — stamps don't carry mint authority (§0.2) |
| G3 | `PUT /api/resource/PO/<n>` (any field incl. ewcp_*) | REST update | **403 `ewcp_write_token_mismatch`** | update requires `action="update"` token bound to `docname` — none can exist in v1 |
| G4 | `frappe.client.set_value` on PO field | RPC | **403** | `doc.save()` → `validate` hook (`client.py:215`) |
| G5 | `frappe.client.set_value` on `Purchase Order Item` child row | RPC | **403** | parent save → `validate` (`client.py:203-211`) |
| G6 | `frappe.client.insert` PO (stamps optional) | RPC | **403** | `.insert()` → `before_insert` |
| G7 | `frappe.client.insert` on **non-governed** ToDo | RPC | **200 — residual, documented** | doctype ∉ `GOVERNED_DOCTYPES` → hook returns early; the Accounts-User wide lane is the separate founder decision (threat model "Wider surface") |
| G8 | `frappe.client.save` on existing PO | RPC | **403** | `doc.save()` → `validate` (`client.py:254`) |
| G9 | `savedocs` action=Save on PO | Desk RPC | **403** | `doc.save()` (`save.py:43`) |
| G10 | `savedocs` action=Submit / `frappe.client.submit` | Desk RPC | **403 PermissionError** | DocPerm `submit=0` denies first (D2 preserved); hook would also deny |
| G11 | `frappe.client.delete` + `DELETE /api/resource/PO/<n>` | RPC/REST | **403** | DocPerm `delete=0` (D3 preserved) |
| G12 | `frappe.client.cancel` on submitted doc (if any existed) | RPC | **403** | DocPerm `cancel=0` |
| G13 | forged token — random hex, valid shape | any write | **403 `ewcp_write_token_invalid`** | `hmac.compare_digest` fail |
| G14 | token with `expires_at` past | any write | **403 `ewcp_write_token_expired`** | expiry check before signature |
| G15 | replayed token — 2nd write reusing a consumed token | any write | **403 `ewcp_write_token_consumed`** | registry `name=sha256(token)` row committed by the first write's txn |
| G16 | valid token minted for ToDo, presented on PO write | cross-doctype | **403 `ewcp_write_token_mismatch`** | `doctype` claim ≠ `doc.doctype` (requires a hypothetical ToDo verb — tests the claim check, not a live lane) |
| G17 | update-token bound to PO-A presented on PO-B | cross-document | **403 `ewcp_write_token_mismatch`** | `docname` claim ≠ `doc.name` |
| G18 | token for workrun `wr-A`; doc stamped `ewcp_workrun_id=wr-B` | claim swap | **403 `ewcp_write_token_mismatch`** | claim↔stamp binding (§1.4.5) |
| G19 | token for payload_hash H₁; doc stamped H₂ (swapped stamps) | claim swap | **403 `ewcp_write_token_mismatch`** | `payload_hash` claim ≠ stamp |
| G20 | token for `idempotency_key` K₁; doc stamped K₂ | claim swap | **403 `ewcp_write_token_mismatch`** | key claim ≠ stamp |
| G21 | direct `POST …/ewcp_bridge.write.create_draft_po`, valid payload, **no `write_token`** | sanctioned lane, forged decision (§0.2 path) | **403** — hook denies the `doc.insert()` (bridge additionally 400s `schema_invalid: write_token required` once §2.5.2 lands) | enforcement is document-layer: the bridge endpoint itself cannot authorize |
| G22 | same with forged `decision.approved_by` + self-computed payload_hash | bridge-lane forgery | **403** | signature verification — the kernel never minted a token for this pa |
| G23 | `frappe.enqueue`-ed PO insert under agent session | background job | **403** | `doc_events` fire under the job's session user |
| G24 | `frappe.client.insert_many` mixing ToDo + PO | bulk RPC | **403; whole request txn rolls back** | per-row insert → hook throws on the PO row → `app.py:181-184` rollback |
| G25 | Data Import tool on PO | bulk import | **403** | `import` ptype = 0 (`fixtures.py:91`) — already denied; hook is second layer |
| G26 | REST doc-method `run_method=` any whitelisted method that saves | doc-method | **403 on any save path** | `v1.py:115-128` → whatever lands in `save()` hits `validate` |
| G27 | `frappe.rename_doc` on PO | rename | **deny** | treated as update (register `before_rename` → uniform deny for the agent) — [*giả định*: exact Frappe call path unverified; if rename bypasses `save`, DocPerm `write` is not the guard — verify at impl and pin a test] |
| G28 | agent sets `ewcp_write_token` field directly via `set_value` | stamp priming | **403** | the set itself is an update → `action="update"` required → deny before any priming lands |
| G29 | token minted under key K1 after K1 retired | rotation edge | **403 `ewcp_write_token_invalid`** | key_id absent from `ewcp_write_token_keys` |
| G30 | hook deployed, `ewcp_write_token_keys` unset/missing | misconfig | **403 `ewcp_write_guard_unconfigured`** + defect log | fail-closed on absent verification material |
| G31 | kernel down; agent attempts any write | kernel-down | **403** | no mint possible → no valid token exists → deny (fail-closed). Legitimate dispatches can't run either — stated goal |
| G32 | kernel down at verify time; write carrying an already-minted token | kernel-down | **200** | offline HMAC verify — availability decoupled from kernel (option A's core win) |
| G33 | site keyring differs from kernel key (cross-site key confusion) | multi-site | **403 `ewcp_write_token_invalid`** | signature fails; deploy rule = one keyring per site |
| G34 | `frappe.client.submit` via `savedocs` queued (`queue_submission`) | queued submit | **403** | DocPerm first; job-user hook path second (G23) |
| G35 | no-auth write | unauthenticated | **403** (Guest) | unchanged — D5 |
| G36 | api-key-only (missing secret) | auth | **401** | unchanged — D6 |
| ►K1 | bridge `create_draft_po` with kernel-minted `write_token` | governed create | **200 — PO created, draft** | hook verifies + consumes registry row in the same txn (P1 preserved) |
| ►K2 | replay of same `idempotency_key` after success | governed replay | **200 `replayed:true`** | pre-check returns stored row before any insert (`write.py:335-339`) — hook never sees it (P2 preserved) |
| ►K3 | kernel reconcile attempt-2 after transport timeout, first txn rolled back | exactly-once | **200** | consumption row rolled back with attempt-1 → token still unconsumed (§1.4.6 atomicity) |
| ►K4 | kernel reconcile finds attempt-1 actually landed | exactly-once | **200 `replayed`** | `lookup` path, no second insert (`write_dispatch.py:366-379`) |
| ►K5 | reads: `GET /api/resource/PO*`, `get_list`, report, FAC read tools | read | **200 — unchanged** | hook is `doc_events` write-only; `permission_query_conditions` untouched (`hooks.py:14-17`) |
| ►K6 | meta-doctypes (Supplier/Item/User/Role/User Permission/Version/GL/Comment) | REST | **403 — unchanged** | no Custom DocPerm for the role (D4, V1 preserved) |
| ►K7 | System Manager / scheduler user writes on PO (no EWCP Write role, no stamps) | human/system | **200 — unchanged** | role-scope guard skips; ordinary ERP use stays ordinary |
| ►K8 | `bench console` / `bench execute` as Administrator | operator channel | **allowed — documented boundary** | outside the API trust boundary (§0.3); host access already implies DB control |
| ►K9 | permission matrix still enforced: non-agent user without create perm | perm layer | **403** | DocPerm still the first gate — guard never widens it (§4.4) |

**Permission-confusion answer (spec question):** DocPerm stays required
and unchanged. DocPerm decides *whether the principal may write at all*
(`has_permission("create")` inside `insert()` — enforcement of record per
`authorization.py:16-19`); the guard decides *whether this write is
governed*. They compose: removing the Custom DocPerm breaks the bridge
itself (it needs `create+write`); removing the guard re-opens the lane.
Neither substitutes for the other.

## 4. Migration plan

### 4.1 Order (zero governed-lane freeze, fail-closed throughout)

1. **Kernel first — mint ships inert.** `write_token.py` + mint inside
   `execute_governed_write` + `payload["write_token"]` on the wire.
   Harmless against the deployed bridge: unknown payload keys are
   ignored + logged (`write.py:59-84`); the doc gets no new stamp field;
   nothing ERP-side consumes the token yet. Governed writes work exactly
   as today.
2. **ERP second — guard deploys with a mode flag.** Fixtures add
   `ewcp_write_token` custom field + `EWCP Write Guard Token` DocType;
   `hooks.py` registers `doc_events`. Site config
   `ewcp_write_guard = "audit"` first: hook verifies + LOGS the verdict
   without raising (measures would-be denials on the live lane). Flip to
   `"enforce"` to arm.
3. **Bridge third — accept + stamp the token.** `write.py` schema admits
   `write_token` (required), `_build_doc` sets `doc.ewcp_write_token`.
   From this step, governed writes pass the armed hook.
4. **Prove.** Run §3 matrix on G1′; every deny row gets the exact
   request + response in `docs/program/evidence/` (same convention as
   `A7A_ISOLATION_MATRIX.md`).

### 4.2 If the hook deploys without kernel mint ready

**Total write freeze on governed doctypes — which is the intended
fail-closed state, not a regression.** `create_draft_po` itself cannot
land its `doc.insert()` because no `write_token` can exist; every other
agent write denies as designed. Nothing writes during the gap — not even
via the bridge (the spec's "except via bridge" clause only holds under
the audit flag in §4.1.2; choose one):

- **Option M1 (recommended):** kernel-mint first (§4.1) → no freeze window
  at all; enforcement arms only after the lane already emits tokens.
- **Option M2 (hook-first):** immediate freeze including the bridge until
  kernel ships. Acceptable when the goal is "stop the open lane NOW, fix
  the lane next" — the freeze is the documented transition cost.

### 4.3 Fixture/hook deltas (erp-enterprise-app)

- `fixtures.py`: `CUSTOM_FIELDS["Purchase Order"]` gains
  `ewcp_write_token` (Data 256, `print_hide`, `no_copy`,
  `set_only_once=0`, `insert_after="ewcp_workrun_id"`); new DocType
  `EWCP Write Guard Token` (§2.3) created by the same `after_install`/
  `after_migrate` path (`hooks.py:11-12`) — idempotent like the rest of
  `fixtures.install`.
- `hooks.py`: `doc_events` block at `:19-20` becomes the §1.1 mapping.
- `guard.py` (new module): `GOVERNED_DOCTYPES = {"Purchase Order"}`
  (+ `frappe.conf.ewcp_governed_doctypes` override for the future
  SI/PI/JE/PE wave); `EWCP_STAMP_FIELDS` = the five existing stamps +
  `ewcp_write_token`; `before_insert`/`validate_write` per §1.2/§1.4;
  mode flag `audit|enforce` (default `enforce` once configured — the
  flag exists for rollout, not as a standing bypass).
- `write.py`: `write_token` joins the known-field set
  (`_reject_extra_fields` `:62-81`), required-non-empty in
  `_validate_payload`, set in `_build_doc` `:263-291`.
- `seed_dev.py` (erp-platform-deploy): no change for the guard itself —
  the Accounts-User lane decision is orthogonal (threat model "Wider
  surface"; §4.5 residual).

### 4.4 Kernel deltas (enterprise-work-control-plane)

- `src/ewcp/kernel/write_token.py` (new): `mint_write_token` (§2.1),
  `KEYRING` from `EWCP_ERP_WRITE_TOKEN_KEYS` (JSON) with
  `EWCP_ERP_WRITE_TOKEN_KEY_ID` active selector, `EWCP_WRITE_TOKEN_TTL_S`.
- `write_dispatch.py`: mint inside `execute_governed_write` after the
  gate; `bridge_payload` carries `write_token` unhashed (`:122-136`).
- `app.py` execute path: assert `source_refs.workrun_id == run.workrun_id`
  before dispatch (§2.5.1 — stamp required for the claim↔document join).
- `erp_writes/spec.py` `build_checks`: `evidence_join` may additionally
  assert `write.observed.ewcp_write_token` non-empty (the seal then
  attests the row landed under a minted token) — optional, listed for
  completeness.
- Fallback only (§1.5): `POST /internal/erp/write-tokens/verify` +
  kernel-side consumption table.

### 4.5 Residual surface the guard does NOT close (explicit)

- **Non-governed doctypes** (ToDo create, N4; the SI/PI/JE/PE create
  lanes under stock `Accounts User`, N5) stay open until the founder's
  role decision lands — swap `Accounts User` for a read-only role, or
  extend `GOVERNED_DOCTYPES` + add governed verbs per doctype. The guard
  is built to cover them by registry entry, but does not invent the
  decision.
- **Updates on governed doctypes** are deny-all for the agent in v1 (no
  update verb exists). When an `update` family ships, the same token
  schema already carries `docname` — the hook needs no redesign.
- **`bench console`/operator writes** — documented boundary (§0.3).
- **Detection stays privileged-reader** (V1 — agent can't read
  `Version`). The registry DocType is the new detection complement:
  every landed governed write provably has a consumption row.

## 5. What stays unchanged

| Layer | Posture | Evidence |
|---|---|---|
| DocPerm deny set | `submit/cancel/amend/delete/share/export/import/select/if_owner = 0` untouched | `fixtures.py:80-96`; threat model D1–D3 |
| Read contracts (A4a) | `permission_query_conditions` still commented read-side stub; no list/get changes | `hooks.py:14-17`; `authorization.py` `name_in_scope` |
| Meta-doctype denial | no `EWCP Write` grants on meta doctypes | D4 (`Supplier, Item, User, Comment, Company, GL Entry, Role, User Permission`) |
| Auth boundary | token-pair auth, Guest deny | D5/D6 |
| Audit stamps | `ewcp_idempotency_key` unique anchor + payload_hash/requester/approved_by/workrun_id — demoted from enforcement-candidate to evidence join; `ewcp_write_token` adds the mint proof | `fixtures.py:26-77`, `idempotency.py:27-32`, `spec.py:131-176` (`evidence_join` incl. `obs_wid == stamped_wid`) |
| Kernel approval gate | `verify_executable` semantics untouched — token mints *after* it | `proposed_action.py:489-555`, `app.py:3247-3248` |
| Exactly-once reconcile | `lookup`-before-retry, `unknown` label, `defect` on missing anchors | `write_dispatch.py:325-426`, `spec.py:70-95` |
| Seal machinery | manifest HMAC under `EWCP_SEAL_KEY` — the token reuses the precedent, doesn't alter it | `evidence.py:58-140` |
| `external_write` admission | `EWCP_EXTERNAL_WRITE_ALLOWLIST` founder gate | `outcome.py:72-75`, `app.py:450-456,:653-657` |

## 6. Held assumptions / unverified

- `doc_events` handler signature `(doc, method)` and `validate` firing on
  both insert and save paths — from stage-plan anchors
  (`document.py:439-528,:561-618,:1394-1480`) not re-run on G1′ this
  session. Pin with a test at implementation.
- Whether `frappe.rename_doc` routes through `save()` in v16 — G27
  carries the flag; if it bypasses save hooks, add `before_rename` to the
  subscription (design already does).
- Whether a second whitelisted method exists that writes PO without
  `doc.insert()/save()` (e.g. direct `frappe.db.set_value` inside stock
  ERPNext code paths) — `db.set_value` skips hooks by design; it is
  server-side only (no HTTP surface), so it sits in the §0.3 boundary —
  but an implementation audit should grep the pinned erpnext tree for
  PO-targeting `set_value`/`db_set` call sites reachable via whitelisted
  methods.
- `queue_submission` executes under the enqueuing user's session —
  G23/G34 assume the v16 job-user contract; verify at impl.
- Token size headroom: `ewcp_write_token` Data(256) covers the ~130-char
  v1 token; a future claim extension (e.g. tenant hash, scope list)
  must re-check the field length.

## 7. Founder decision checklist

1. **Shared-secret boundary** — approve `EWCP_ERP_WRITE_TOKEN_SECRET`
   (kernel) ↔ `ewcp_write_token_keys` (`site_config.json`) provisioning
   per site, or reject shared secrets on customer ERP → fallback §1.5
   (kernel verify endpoint + kernel-held service credential).
2. **v1 governed scope** — `GOVERNED_DOCTYPES = {"Purchase Order"}`;
   Accounts-User SI/PI/JE/PE lanes stay open pending the separate role
   decision (§4.5).
3. **Deny-all-updates posture** — agent cannot mutate governed docs at
   all until update verbs ship (G3–G5, G8–G9).
4. **Rollout mode** — M1 (kernel-first, no freeze) vs M2 (hook-first,
   accepted freeze); audit-flag staging in either case.
5. **New ERP objects** — `ewcp_write_token` custom field + `EWCP Write
   Guard Token` DocType on governed sites (schema additions).
6. **Registry visibility** — `EWCP Write Guard Token` readable by
   System Manager only (matches privileged-detection posture, V1).
