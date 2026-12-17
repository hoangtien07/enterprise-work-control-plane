# ERP Write-Guard Design — kernel-bound write authorization for governed doctypes

Design: EWCP Overnight V2 W12 (design track) · session devin-864704a3808e4e8aa95d29af60dbc37a · 2026-10-10
**Revision 2 (council REVISE P0, WS-B) · 2026-10-11** — adds §1 business-payload
binding (B1), §4 least-privilege principals (B2), §2.3 single-consumption spec
(B3), §3.5–3.6 token protection + post-seal attestation semantics (B4), §5
staged rollout (B5), §6 evidence-labeled proof matrix (B6).

**Revision 3 (final design review — 4 defects closed) · 2026-10-11** —
§1.5 restricted-field policy (excluded-field bypass), §2.3 re-entry digest
re-verification (same-txn mutation), §2.2/§3.6 audited human-override lane +
drift-as-separate-observable (seal immutability), §6 rows G54–G59. Canonical
form v1, the claims set, consumption atomicity and the fail-closed posture are
all unchanged.

Base: `main` @ `f720e02` (merge of #144). Closes the P0 gap measured in
`docs/program/ERP_WRITE_BYPASS_THREAT_MODEL.md` (PR #145 — rows N1–N4, wider
surface N5). **DOCS-ONLY — no implementation. The trust-boundary change below
is a founder decision; nothing here ships on this PR.**

Verified pins used for every file:line citation in this doc:

- `erp-enterprise-app@ebc4140` (deployed G1′ app)
- `frappe/frappe@6b450a1` (v16.51.0, inside the `frappe/erpnext:v16.50.0`
  image pinned at `erp-platform-deploy/.env.example:10`)
- `frappe/erpnext@7474d9e` (v16.50.0 — the pinned ERPNext)
- this repo @ PR #148 head — kernel anchors

## Verdict — primary design selected

**Primary: kernel-minted HMAC-SHA256 write token verified locally by a
`doc_events` deny-hook on governed doctypes, bound to the document's own
business content by a second digest (`erp_doc_hash`, canonical form v1) the
hook RECOMPUTES over `doc` fields — never trusted from stamps — with
single-use consumption enforced by a Frappe-side registry row committed
inside the same request transaction.** Fallback: ERP-side hook calls a
kernel verify endpoint per write. Stamp-presence enforcement (the threat
model's own fix-direction sketch) is **rejected** (§0.2), and a
proposal-hash stamp check *alone* is also rejected — it leaves the
stamp-vs-content hole of §0.4.

## 0. What the guard must do

### 0.1 Invariant

For every `doc.insert()`/`doc.save()` on a governed doctype where the write
lands under the agent's trust boundary, the document must carry a
**kernel-minted write token** that is:

- unforgeable without a secret the ERP principal never holds (HMAC under a
  deploy-shared key — the principal's `api_key:api_secret` is NOT the key);
- bound to one real governed workrun (`workrun_id`), one action
  (`create|update`), one doctype, one `payload_hash`, **one `erp_doc_hash`
  (business-content digest, §1)**, one `idempotency_key`, one site/tenant
  audience (`site_id`/`tenant_id`, §1.4);
- single-use (consumed atomically with the write that uses it — §2.3) and
  short-lived (≤ 300 s, capped by the ProposedAction's own `expires_at`).

The kernel mints the token **only inside the execute path, after
`verify_executable` has re-proven the approval binding** — there is no
public mint surface (§3.1). A write token is therefore proof that a real
`proposed_action` subtree on a real `WorkRun` passed the approval gate;
it is the cryptographic join between "the document changed" and "a
governed workrun authorized exactly this change" — where "exactly" is
measured by recomputing the business-payload digest on the stored doc
fields, not by trusting what the caller asserted.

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
2. **Bridge-lane forgery.** `create_draft_po` validates the `decision`
   object for **shape only** — "the bridge validates shape only — the
   *binding* between approval and payload hash is enforced kernel-side"
   (`erp-enterprise-app@ebc4140:.../ewcp_bridge/write.py:162-170`). The
   principal can `POST /api/method/...create_draft_po` directly with a
   self-asserted `decision.approved_by`, a self-minted `idempotency_key`,
   and a payload_hash computed locally (the canonicalization is public
   knowledge — `src/ewcp/kernel/proposed_action.py:107-129`). Every
   stamp-level check passes; the result is a PO that claims governance
   that never happened in any workrun. Stamp-presence does not even
   detect this, let alone prevent it.

Any correct design must therefore verify **mint authority**, not stamp
presence: something the kernel has and the ERP principal does not.

### 0.3 Boundary statement

Guarded = writes landing **through any Frappe document-layer path while
authenticated as a principal holding `EWCP Write`, OR carrying any
`ewcp_*` stamp field**. Outside the boundary (documented, not defended
here):

- direct MariaDB writes, `bench console`/`bench execute` as another
  user, and writes by ERP principals that never hold the agent role and
  set no stamps (ordinary human ERP use — ungoverned by design, §3.6;
  note a non-agent write on an ALREADY-stamped doc is inside the
  boundary and routed to the §3.6 audited override lane, not this
  clause);
- server-side paths that skip `doc_events` entirely: `doc.db_set(...)`,
  `frappe.db.set_value`, `frappe.db.sql` (no HTTP surface — reachable only
  from server code, which is inside the host trust boundary). An
  implementation-time audit must grep the pinned erpnext tree for any
  **whitelisted** method reaching PO writes through these — listed as an
  impl task (§10);
- `doc.insert(ignore_permissions=True)` does NOT escape the guard:
  `ignore_permissions` skips `check_permission` only — `doc_events` still
  fire (`document.py:481,:487`). The role/stamp test applies regardless.

### 0.4 Why hash-of-proposal alone is NOT enough (the B1 hole)

Rev.1 of this doc bound the token to `payload_hash` and compared
`claim.payload_hash == doc.ewcp_payload_hash` (§1.4 step 5 of rev.1).
That check is **stamp-vs-claim consistency only** — it proves the
document *asserts* the same hash the token carries, never that the
document's business fields *are* the approved ones:

- `payload_hash` is computed kernel-side over `canonical_payload(pa)` —
  the proposal dict (`proposed_action.py:63-79,:115-129`), not the doc.
- The bridge's `idempotency.validate_payload_hash` verifies **shape
  only** — "recomputing the canonical hash is the kernel's binding step"
  (`erp-enterprise-app@ebc4140:.../ewcp_bridge/idempotency.py:57-73`).
- An attacker who observes a valid (token, `payload_hash`,
  `idempotency_key`) triple — all three travel inside one request body —
  can call the bridge or generic REST with **modified `supplier`,
  `company`, `items`, `qty`, `rate`, `uom`** while stamping the original
  `payload_hash`. Stamp == claim ⇒ rev.1's check passes ⇒ a forged PO
  lands carrying a real minted token. The HMAC covered audit metadata,
  not the business operation.

Fix is §1: the token carries a **second digest computed over the
caller-intent business payload** (`erp_doc_hash`), and the hook
recomputes that digest from `doc`'s actual fields. The recomputation is
the enforcement; every stamp field is at most an audit join, never
evidence.

## 1. Business-payload binding (B1)

### 1.1 Canonical form v1 — the allowlist + normalization contract

`erp_doc_hash` is `sha256` over `canonical_json` (same convention as the
kernel: `sort_keys`, compact separators, UTF-8 —
`proposed_action.py:107-112`) of the **v1 projection**:

```text
doc_v1 = {
  "company":          <str>,      # PO.company — stripped, exact
  "supplier":         <str>,      # PO.supplier
  "currency":         <str>,      # PO.currency — ISO-4217 as stored
  "conversion_rate":  <dec>,      # PO.conversion_rate — REQUIRED explicit, §1.2
  "transaction_date": <iso-date>, # PO.transaction_date — "YYYY-MM-DD"
  "items": [ {                    # doc.items rows, IN ORDER (order is semantic)
      "item_code":     <str>,
      "qty":           <dec>,
      "rate":          <dec>,
      "uom":           <str>,     # REQUIRED explicit, §1.2
      "schedule_date": <iso-date>,# normalized: value or transaction_date
      "warehouse":     <str>,     # REQUIRED explicit, §1.2
  } ]
}
erp_doc_hash = sha256(canonical_json(doc_v1))
```

Normalization rules — identical on the kernel projection (over the
payload) and the guard recompute (over `doc.as_dict()`):

- **Decimals** (`qty`, `rate`, `conversion_rate`): coerce through
  `Decimal(str(v))`, emit `f"{d.normalize():f}"` — `"10"`, `10.0`,
  `"10.00"` all → `"10"`; `0.5` → `"0.5"`. Wire strings and stored
  floats converge. (The kernel already demands decimal *strings* on the
  wire — `proposed_action.py:135-139` — so the payload side is exact.)
- **Dates**: `getdate(v).isoformat()` → `YYYY-MM-DD`.
- **Strings**: `.strip()`; case-sensitive (Link names are).
- **Optional/absent**: a field is either REQUIRED-explicit (§1.2) or in
  the excluded set (§1.3) — there is no "include if non-empty" rule,
  because doc-side presence cannot distinguish "caller sent it" from
  "ERPNext derived it".
- **Item order**: preserved as supplied (the `items` list order is part
  of the intent; `_build_doc` appends in payload order —
  `write.py:277-281` — so doc order == payload order).

Worked test vector (computed, not asserted):

```text
doc_v1 = {"company":"Company A","conversion_rate":"1","currency":"VND",
  "items":[{"item_code":"ITEM-001","qty":"10","rate":"250000",
  "schedule_date":"2026-10-10","uom":"Nos","warehouse":"Stores - A"}],
  "supplier":"Supplier A","transaction_date":"2026-10-10"}
erp_doc_hash = a1b3256cb588759d46c286dffba86f023c5d763b8a05e008841eee2d1dd593ea
```

This vector becomes a conformance test at implementation: kernel
projection and guard recompute must produce the identical digest.

### 1.2 The derived-fields problem → explicit-or-absent rule

A naive raw-doc compare is impossible: ERPNext fills fields the caller
never sent — `naming_series` (bridge constant, `write.py:46,:273-274`),
`buying_price_list` (`write.py:275`), `grand_total`/taxes/status (PO
validation), `item_name`/`description`/`item_group`/`stock_uom`
(Item-master derivation), `name`/`creation`/`modified`/`owner` (server).
Worse, three *business* fields are derived **when absent**:

- `uom` — filled from Item `stock_uom` by PO item-detail defaulting;
- `warehouse` — filled from Buying Settings / item defaults;
- `conversion_rate` — filled from exchange-rate fetch or 1.0.

If the hash covered these fields with an "include-if-present" rule, a
legit write would hash-mismatch (kernel projected absent, doc carries a
derived value) — denial of the sanctioned lane itself. If it excluded
them, `uom`/`warehouse`/`conversion_rate` forgery walks through — and
`uom` changes the meaning of `qty`. **v1 resolution: the contract
requires every hash-covered field to be caller-explicit.** For
`create_draft_po` that means `uom`, `warehouse` and `conversion_rate`
become REQUIRED in the payload (today optional —
`write.py:138-143,:241-243`), and `schedule_date` is normalized by the
already-deterministic bridge default (`=transaction_date`,
`write.py:280`). Doc-side and payload-side then carry only caller
intent; derivation can only touch excluded fields, which by definition
the caller cannot set anyway (schema allowlists —
`write.py:52-54,:62-81`).

This is a contract change (payload `version` field, `write.py:43`) —
listed on the founder checklist (§11 item 6). The rejected alternative —
"exclude derivable fields from the hash" — is weaker binding and is
documented only so its cost is explicit: it would leave `uom`,
`warehouse`, `conversion_rate` forgeable under a valid token.

### 1.3 Two digests, two different jobs

| Digest | Computed over | Bound by | Proves |
|---|---|---|---|
| `payload_hash` | `canonical_payload(pa)` — the §2.1 proposal fields (`proposed_action.py:63-79`) | the approval decision (`verify_executable` recompute, `:540-548`) | the approver approved THIS proposal; the seal's `approval_binding`/`evidence_join` join it (`spec.py:97-199`) |
| `erp_doc_hash` | `doc_v1` — the §1.1 business projection | the token claim + guard-side recompute | the stored document's covered fields EQUAL the approved business operation |

`erp_doc_hash` is derived from the same `pa` the approval binds, so a
minted token attests *both* the approval join (`payload_hash`) and the
intended doc content (`erp_doc_hash`). The guard checks:

1. recompute `erp_doc_hash_v1(doc)` == `claim.erp_doc_hash` — **content
   binding** (forged business fields → `ewcp_write_doc_mismatch`, 403);
2. `doc.ewcp_payload_hash` == `claim.payload_hash` — **stamp-vs-claim
   consistency** (a forged `ewcp_payload_hash` stamp →
   `ewcp_write_token_mismatch`, 403) — keeps the stamp honest as the
   seal's audit join;
3. `doc.ewcp_write_token_id` == `sha256(token)` — the stamped
   correlation id matches the presented bearer (§3.5 — mismatched
   pair → `ewcp_write_token_mismatch`).

Two disjoint sets sit outside the hash (neither is ever caller-
settable — §1.5):

- **Excluded-derived** (server fills them; never hashed):
  `name`/`naming_series`, `docstatus`/`status`, `grand_total` and all
  computed money fields, `buying_price_list`, `item_name`,
  `description`, `item_group`, `stock_uom` (distinct from `uom`), any
  `base_*`/company-currency mirror field, `creation`/`modified`/`owner`
  /`modified_by`, child-row `name`/`parent*` system fields.
- **Restricted** (business-impacting, caller-must-never-set — denied
  by the §1.5 field policy, not merely unhashed): `taxes`, discounts,
  `payment_schedule`, `supplied_items`, item-level `conversion_factor`
  /margins/discounts/accounts and the rest of the §1.5 lists.

`docname` is bound separately on `update` tokens via its own claim
(§3.2), not via the hash.

### 1.4 Audience binding + replay boundaries

- **`site_id` claim** — kernel stamps the configured site audience
  (`EWCP_ERP_SITE_ID`, deploy config, same env family as
  `EWCP_ERP_BASE_URL` — `client.py:49-51`); the guard compares it
  against `frappe.conf.ewcp_site_id` (set per site in
  `site_config.json`). A token minted for site A presented on site B
  fails signature *and* audience — cross-site substitution denied even
  if an operator ever copied a keyring (§3.5 hardening: one keyring per
  site makes this belt-and-suspenders with the `site_id` claim).
- **`tenant_id` claim** — taken from the stored `pa["tenant_id"]`
  (already inside `PAYLOAD_FIELDS`, `proposed_action.py:68`). The guard
  binds it to the document: `doc.ewcp_requester` must carry the
  `@tenant:<t>` segment equal to the claim (`requester` shape is
  bridge-validated — `write.py:172-176`). A token minted under tenant A
  cannot back a document stamped for tenant B.
- **Replay boundaries, four independent layers** —
  (i) `expires_at` ≤ `min(now+ttl, pa.expires_at)` (time);
  (ii) registry `name = sha256(token)` unique insert (token);
  (iii) `ewcp_idempotency_key` unique index (document);
  (iv) `nonce` per mint (attempts are distinguishable).

### 1.5 Restricted-field policy — the excluded-field bypass closed (rev.3 defect A)

The v1 hash covers only caller-intent fields. Everything else was
previously lumped under "excluded" — but that set contains
business-impacting fields a transport caller CAN set and the digest
will never see: a doc carrying `taxes` rows
(`account_head`/`charge_type`/`rate` on the pinned
`purchase_taxes_and_charges` child — direct payable/GL impact), an
`additional_discount_percentage`, a `payment_terms_template` link that
pulls a server-side `payment_schedule`, or a per-line
`conversion_factor` (qty→stock_qty multiplier) recomputes to the SAME
`erp_doc_hash` while describing a materially different PO. The bridge
payload cannot express those fields (`_build_doc` allowlists —
`write.py:52-54,:62-81,:263-291`), but the guard enforces at the
document layer, below every transport (§2.1) — the moment any
bearer-carrying write path can set them, the token stops attesting
"exactly this document".

**Chosen fix — a deny-list field policy, not wider hashing.** The two
alternatives are rejected:

- *Extend canonical coverage* — impossible under the §1.2
  explicit-or-absent rule: restricted fields are precisely the ones
  the governed payload cannot express, and their server-side shapes
  carry dozens of derived columns (`taxes` alone: 32 fields on the
  pinned child schema). Hashing them would force the kernel to
  re-implement ERPNext defaulting — version-fragile, and it
  false-positive-denies every legit write the derivation touched.
- *"Include-if-present" hashing* — re-opens the absence asymmetry
  §1.2 closed: payload-side the field is absent (the bridge cannot
  send it), doc-side presence is the attack — binding presence would
  mint a hash the approver's payload never contained.

So rev.3 splits the excluded set into two enforceable classes. The
check runs FIRST at `before_insert`, because that hook sees the doc
carrying exactly transport-supplied fields — `set_new_name` and
business defaulting have not run (`document.py:481` fires before
`:482` and before the `:487`→`:1414` validate chain). A restricted
field non-empty at `before_insert` can only be caller-set → deny
`ewcp_write_field_policy` (403).

| Class | Caller may set? | `before_insert` | `validate` / re-entry | Why |
|---|---|---|---|---|
| `RESTRICTED_ABSENT` | no — any non-empty value → `ewcp_write_field_policy` | must be empty | must STILL be empty (post-derivation) — if server defaulting populated a money-bearing field the approved digest cannot attest, the write denies rather than silently absorbing it | no legit derivation is allowed to exist on governed deployments (boot assertion, §10) |
| `RESTRICTED_DERIVED` | no — caller-set → `ewcp_write_field_policy` | must be empty | derived value passes: each field is pinned as a pure function of bound inputs + agent-unwritable master data (§10 derivation-integrity pin; anything caller-influencable moves to ABSENT) | ERPNext fills them for EVERY legit write — denying derivation itself would kill the sanctioned lane |

Enumerated on the pinned schemas (`purchase_order.json` 157 fields,
`purchase_order_item.json` 107 fields, `purchase_taxes_and_charges`
32 fields @ `erpnext@7474d9e`):

`RESTRICTED_ABSENT["Purchase Order"]` — doc level:
`taxes`, `taxes_and_charges`, `tax_category`, `apply_discount_on`,
`additional_discount_percentage`, `discount_amount`,
`payment_terms_template`, `payment_schedule`, `supplied_items`,
`is_subcontracted`, `tax_withholding_category`, `apply_tds`,
`advance_paid`, `ignore_pricing_rule`, `set_warehouse`,
`set_from_warehouse`, `set_reserve_warehouse`, `supplier_warehouse`,
`shipping_address`, `shipping_address_display`, `billing_address`,
`address_display`, `contact_person`, `contact_display`,
`contact_email`, `contact_mobile`, `shipping_rule`, `incoterm`,
`named_place`, `is_internal_supplier`, `represents_company`,
`party_account_currency`, `ref_sq`, `supplier_quotation`,
`order_confirmation_no`, `order_confirmation_date`, `amended_from`,
`group_same_items`, `update_stock`, `scan_barcode`.

`RESTRICTED_ABSENT["Purchase Order"]` — item level:
`margin_type`, `margin_rate_or_amount`, `rate_with_margin`,
`discount_percentage`, `discount_amount`, `item_tax_rate`,
`is_free_item`, `from_warehouse`, `bom`, `include_exploded_items`,
`material_request`, `material_request_item`, `sales_order`,
`sales_order_item`, `production_plan`, `blanket_order`,
`blanket_order_rate`, `delivered_by_supplier`,
`against_supplier_quotation`, `supplier_quotation_item`,
`manufacturer`, `manufacturer_part_no`, `supplier_part_no`,
`expected_delivery_date`, `apply_material_request`, `product_bundle`.

`RESTRICTED_DERIVED["Purchase Order"]` — doc level:
`price_list_currency`, `plc_conversion_rate` (functions of the bound
`buying_price_list` bridge constant + bound `currency`).

`RESTRICTED_DERIVED` — item level:
`conversion_factor` (UOM-Conversion function of bound `item_code` +
`uom`), `stock_uom_rate` (`rate`/`conversion_factor`),
`price_list_rate` (function of the bound `buying_price_list` +
`rate`), `weight_per_unit`, `total_weight`, `expense_account`,
`cost_center`, `project`, `last_purchase_rate` (Item-master/history
functions of bound `item_code`/`company`).

Two consequences worth stating:

- **Proof, not just policy:** with the field policy armed, a minted
  token can only land a doc whose covered fields equal the approved
  digest AND whose restricted-absent fields are empty AND whose
  derived fields are functions of bound inputs — the stored PO is
  materially identical to the approved operation by construction.
  §6 G54–G55 are the tamper rows.
- **The bearer channel matters for completeness:** the token travels
  in-memory as `doc.flags.ewcp_write_token`, set in-process by the
  bridge only (§3.7.2). `doc.flags` sits in `RESERVED_KEYWORDS`
  (`base_document.py`) — `update()`/`set()` skip it, so no REST/RPC
  payload can inject either the bearer or the consumed flag. Generic
  document APIs can never present a token at all; the field policy is
  the second layer for any future in-process surface that can.

## 2. Enforcement point

### 2.1 Where the hook sits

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
| `POST /api/resource/PO` | `v1.py:44-47` `create_doc` → `new_doc(...).insert()` | `before_insert` + `validate` (insert order: `check_permission` → `before_insert` → `set_new_name` → `validate` → `db_insert` — `document.py:478-498`) |
| `PUT /api/resource/PO/<n>` | `v1.py:50-64` `update_doc` → `doc.save()` at `:58` | `validate` (inside `_save` → `run_before_save_methods`, `document.py:560-595,:1413-1415`) |
| `frappe.client.set_value` | `client.py:184-215` → `doc.save()` at `:215` (parent save for child rows) | `validate` |
| `frappe.client.insert` / `insert_many` | `client.py:221,544` → `.insert()` | `before_insert` + `validate`, per row |
| `frappe.client.save` | `client.py:246-254` → `doc.save()` | `validate` |
| `frappe.desk.form.save.savedocs` | `save.py:16-43` → `doc.save()` or `doc.submit()` | `validate` (submit also denied earlier by DocPerm — D2) |
| `frappe.client.submit`/`cancel`/`delete`, `DELETE /api/resource` | `client.py:271-296`, `v1.py:67` | DocPerm `submit/cancel/delete=0` denies first (`fixtures.py:80-96`); hook is second layer |
| REST doc-method `run_method=...` | `v1.py:115-128` | whatever lands in `save()` → `validate` |
| `frappe.rename_doc` | `rename_doc.py:155` `before_rename` hook → `:320` direct `qb.update` on `name` (verified: rename does NOT route through `save`) | `before_rename` — required, not optional |
| Background jobs (`frappe.enqueue`, `queue_submission` `save.py:35-38`) | job runs with the enqueuer's session user | same `doc_events` fire under the job's user — the role check still binds |
| FAC/any whitelisted method that calls `doc.insert()`/`save()` | document layer | `validate`/`before_insert` — the guard is below every transport |
| `doc.insert(ignore_permissions=True)` | `document.py:439-528` | hooks fire regardless — flag skips `check_permission` only (§0.3) |

`validate` alone already covers both insert and save paths;
`before_insert` is kept for the earliest possible deny on create
(before naming/business validation work runs — `document.py:481` fires
before `set_new_name` at `:482`) and for clearer audit events.

### 2.2 The deny rule (`guard.validate_write`)

```text
def validate_write(doc, method):
    if doc.doctype not in GOVERNED_DOCTYPES:            # registry, §3.3
        return
    stamped = any(doc.get(f) for f in EWCP_STAMP_FIELDS)
    agent   = REQUIRED_ROLE in frappe.get_roles(frappe.session.user)
    if agent:
        _verify_write_token(doc, method)                # raises → deny
        return
    if stamped:
        _enforce_human_override(doc, method)            # §3.6 — audited lane
        return
    # non-agent + unstamped → ordinary ERP use, hook exits
```

Rev.3 changes the rule's shape, and the reason is defect (c): the
rev.2 rule (`stamped OR agent → token required`) *denied every
human edit to a stamped doc* — a stamped PO under any session entered
`_verify_write_token`, no bearer exists outside the bridge lane, so
Administrator desk edits 403'd. That contradicted §3.6's own "legal
ERP use" line and made EWCP-created docs uneditable by the humans who
legitimately own them. The rev.3 rule routes on authority class:

- **agent session** (the user holds `EWCP Write` — the only
  write-capable non-human principal post-split, §4.2): every write on
  a governed doctype needs a valid token, stamps or not. An agent
  forging stamps still dies at signature — the stamps buy it nothing.
- **non-agent session on a stamped doc** → the §3.6 human-override
  lane: stamp-immutability enforced, business fields editable, an
  audit event emitted. Humans never need a bearer they cannot
  possess.
- **non-agent + unstamped** → hook exits; ordinary ERP use stays
  ordinary (K7).

Every raise is `EWCPBridgeError`-family (`errors.py:19-94` —
`http_status_code` 403, stable `errcode`), message fixed per failure
class so the matrix is assertable byte-for-byte. Errcodes added
across rev.2+rev.3: `ewcp_write_doc_mismatch` (§1.3 check 1),
`ewcp_write_site_mismatch`, `ewcp_write_tenant_mismatch` (§1.4),
`ewcp_write_registry_unavailable` (§2.3),
`ewcp_write_field_policy` (§1.5 restricted-field deny),
`ewcp_write_stamp_forbidden` (§3.6 stamp-immutability on the
override lane).

### 2.3 Exactly-one consumption point (B3)

`before_insert` AND `validate` both fire on `doc.insert()`
(`document.py:481` then `:487`→`:1414`). If both consumed, the second
would hit the unique PK and deny the legitimate write — the
double-consumption bug the council flagged. The design has exactly ONE
consumption point:

- **`validate_write` is the only consumer.** It runs the full §2.5
  verify + the registry `INSERT`. It sits last in the hook chain before
  `db_insert` (`document.py:487`→`:1414`, then `:498`), so consumption
  is as close to commit as the hook layer allows.
- **`before_insert` verifies but never consumes.** It runs signature,
  shape, expiry, claim↔stamp binding — and the `erp_doc_hash` recompute
  (§1.3 check 1) — for the cheap early deny and the audit event; it
  performs **no registry write**. A doc that passes `before_insert`
  still owes the atomic consume+write inside `validate`.
- **Same-txn re-entry — digest re-verified, never flag-skipped
  (rev.3 defect B):** after a successful verify+consume the hook sets
  `doc.flags.ewcp_token_consumed = sha256(token)`. A second
  `validate` on the same doc object in the same txn (a `doc.save()`
  inside a doc-method after `insert`) re-enters with the flag set.
  Rev.2 short-circuited there — a mutation between the consume and
  the re-entry would land unverified. Rev.3: a flag match dedupes
  **consumption only**; the hook still re-runs verification against
  the presented token — re-parse claims, re-check claim↔stamp
  binding, **recompute `erp_doc_hash_v1(doc)` ==
  `claim.erp_doc_hash`** (the ORIGINAL approved business digest), and
  re-check `RESTRICTED_ABSENT` emptiness (§1.5). A doc mutated
  post-consume → `ewcp_write_doc_mismatch` / `ewcp_write_field_policy`,
  and the raise rolls the whole request txn back — consumption row
  included — so the token is left unconsumed and the kernel sees
  `rejected`, never a silently-attested mutation. No false-positive:
  `set_new_name` and server defaults touch only non-canonical fields
  (§1.2 — every covered field is caller-explicit, so legit derivation
  cannot move the digest). The flag is in-memory only — cross-request
  deduplication stays exclusively the registry's job. Trust note:
  `flags` sits in `RESERVED_KEYWORDS` (`base_document.py`), so
  `update()`/`set()` skip it — neither the flag nor the
  `doc.flags.ewcp_write_token` bearer can be injected over REST/RPC;
  both are server-side markers set by in-process code only (§1.5,
  §3.7.2).

**Atomicity** is the request-txn boundary (`frappe/app.py:458-468`
commit-on-UNSAFE + `:181-186` rollback-on-exception): consume `INSERT`
and the guarded `db_insert` live in the same transaction. Rollback
semantics per failure case:

| Failure inside request txn | Consumption row | Token state after | Correct? |
|---|---|---|---|
| Business validation throw after `validate` (e.g. `assert_draft`, a later hook) | rolled back | unconsumed — legit retry by kernel is NOT burned | yes — §6 K3 |
| `db_insert` `DuplicateEntryError` on the idempotency index (two-worker race) | rolled back **within bridge catch** → but bridge `resolve_after_collision` returns `replayed` in the SAME txn → request commits | consumed | yes — the attempt did land (winner's row); token dies, correctly single-use (`write.py:344-350`) |
| Guard deny raise | whole txn rolled back | unconsumed (nothing consumed yet — deny happens pre-insert of the registry row or at signature stage) | yes |
| Transport timeout mid-request, txn committed server-side | committed | consumed | yes — kernel reconcile finds the row via `lookup` (`write_dispatch.py:366-379`) and returns `replayed`; a later retry hits `check_preexisting` (`write.py:335-339`) before any insert → hook never sees it |
| Transport timeout mid-request, txn rolled back | rolled back | unconsumed | yes — kernel re-attempts with the same token (TTL window, §3.4) |

**Concurrency:** two requests presenting the SAME token race at the
registry `INSERT` — InnoDB unique-PK serialization makes exactly one
commit; the loser raises `DuplicateEntryError`/`UniqueValidationError`
→ `ewcp_write_token_consumed` (403). Same doctrine as the
idempotency-key unique index (`idempotency.py:6-8`). No read-check
before insert: the PK is the serialization point, a `get_list` precheck
would be a TOCTOU no-op.

**No alternative doc-write path bypasses enforcement:** every
HTTP-reachable write to a governed doctype routes through
`doc.insert()`/`doc.save()`/`rename_doc` (§2.1 table) → `validate`/
`before_insert`/`before_rename`. Paths that skip hooks (`db_set`,
`db.set_value`, raw SQL) have no HTTP surface — §0.3 boundary + the
pinned-tree audit item in §10.

### 2.4 Option evaluation

| Option | How it proves governance | Latency / calls | Replay resistance | Kernel-down at write time | Revocation | Verdict |
|---|---|---|---|---|---|---|
| **A — kernel-signed write token (HMAC) + Frappe-side consumption registry** | `verify()` recomputes `HMAC_SHA256(secret, claims)` locally under a key in `site_config` the agent cannot read; **content binding via `erp_doc_hash` recompute on the doc** | +0 RTT; µs HMAC + 1 registry insert inside the request txn | Consumed-token registry (unique PK = `token_sha256`) committed in the same txn — a replayed token hits a committed row → deny | **Unaffected** — verify is offline; minted tokens still land, unminted writes deny (fail-closed without an availability dependency) | Rotate key (all outstanding tokens die — TTL ≤300 s makes this cheap); per-token via registry | **PRIMARY** |
| **B — hook queries kernel verify endpoint** (`POST {kernel}/internal/erp/write-tokens/verify`) | kernel is the system of record for "does this token name a real approved workrun"; kernel still recomputes `erp_doc_hash` server-side from the presented doc fields | +1 RTT per guarded write (~5–50 ms same-LAN; the validate path is on every save) | kernel-side consumed set (authoritative, single store) | **Total write freeze** — fail-closed, but every governed write now depends on kernel availability AND network path ERP→kernel; a retry loop inside the hook reintroduces indeterminacy | Instant, central | **FALLBACK** — used when shared-secret provisioning into `site_config` is impossible |
| **C — bridge-minted pre-approval nonce consumed once** | `create_draft_po` writes a nonce row; hook checks presence+consumption | +0 RTT | registry, same as A | unaffected | registry | **REJECTED as standalone** — closes generic-surface bypass but NOT the bridge-lane forgery of §0.2: `create_draft_po` trusts caller-supplied `decision` by shape (`write.py:162-194`), so the agent mints "governed" nonces at will. C's registry mechanism survives inside A as the consumption store. |
| **D — stamp-presence check** | ewcp_* fields non-empty | +0 | none | unaffected | none | **REJECTED** — §0.2; both forgery paths pass it. |
| **E — payload_hash stamp-vs-claim check only** | `doc.ewcp_payload_hash == claim.payload_hash` | +0 | registry | unaffected | registry | **REJECTED as sufficient** — §0.4: forged doc + copied stamp passes. The check survives as §1.3 step 2 (consistency), never as the binding. |
| **B′ — kernel-registered pending-write record (Frappe-side table written by a second, privileged principal)** | hook finds an unconsumed row keyed (workrun_id, doctype, idempotency_key) | +0 local reads; +1 kernel→ERP register call per write (ordering: register must commit before the guarded write) | row consumption | register leg dies → governed writes deny (fail-closed); hook leg unaffected | row delete | Sound, but strictly more machinery than A (second Frappe principal + perms + ordering) for weaker properties — the registrar credential is just another shared secret with more plumbing. Noted, not chosen. |
| REST-surface filter / narrower DocPerm / prompt-level | — | — | — | — | — | **REJECTED** (threat model "Fix direction": RPC remains; the bridge itself needs the perms; invariant 2 — permission is never enforced at prompt) |

### 2.5 Option A detail — verify algorithm

```text
token   = "v1.<key_id>.<nonce>.<expires_at>.<hmac64>"
claims  = {v, key_id, workrun_id, action, doctype, docname,
           idempotency_key, payload_hash, erp_doc_hash,
           site_id, tenant_id, nonce, expires_at}
hmac64  = HMAC_SHA256(key[key_id], canonical_json(claims))
```

`guard._verify_write_token(doc, method)`:

1. Parse; reject malformed → `ewcp_write_token_invalid` (403).
2. `key_id` lookup in `frappe.conf.ewcp_write_token_keys` (JSON map
   `{key_id: hex}`) — unknown key → `ewcp_write_token_invalid`.
   No keys configured at all → `ewcp_write_guard_unconfigured` (403 +
   defect log — fail-closed, never silently open).
3. `expires_at <= now` → `ewcp_write_token_expired`.
4. `hmac.compare_digest` recompute → mismatch → `ewcp_write_token_invalid`.
5. Claim↔document binding (each failure has its own errcode) — and,
   first at `before_insert`, the §1.5 **field policy**: every
   `RESTRICTED_ABSENT`/`RESTRICTED_DERIVED` field must be empty on the
   transport-supplied doc → else `ewcp_write_field_policy` (403). On
   `validate` re-check `RESTRICTED_ABSENT` stays empty
   (post-derivation) — a server-defaulted money field denies the
   write and names a deployment defect, not a forgery (§10 boot
   assertions). Then:
   - `action` ∈ {`create` for `__islocal` insert, `update` for save on a
     persisted doc} → else `ewcp_write_token_mismatch`;
   - `doctype == doc.doctype`; `idempotency_key ==
     doc.ewcp_idempotency_key`; `payload_hash == doc.ewcp_payload_hash`;
     `workrun_id == doc.ewcp_workrun_id`; for `update` also
     `docname == doc.name` (for `create` the docname is server-assigned
     — `set_new_name` runs AFTER `before_insert` at
     `document.py:482` — so the claim carries `docname=""` and the
     binding lands via `idempotency_key`) → else
     `ewcp_write_token_mismatch`;
   - `site_id == frappe.conf.ewcp_site_id` → else
     `ewcp_write_site_mismatch`;
   - `tenant_id ==` the `@tenant:` segment of `doc.ewcp_requester` →
     else `ewcp_write_tenant_mismatch`;
   - `doc.ewcp_write_token_id == sha256(token)` → else
     `ewcp_write_token_mismatch` (a stamped foreign token-id means the
     row was primed by a different bearer);
   - **`erp_doc_hash_v1(doc)` recompute == `claim.erp_doc_hash`** →
     else `ewcp_write_doc_mismatch` — the §0.4 hole's closure.
6. Single-use (`validate` only, §2.3): first check
   `doc.flags.ewcp_token_consumed == sha256(token)` — on match, the
   registry `INSERT` is SKIPPED (already consumed in this txn; the
   flag is only the same-txn dedup marker, §2.3). Otherwise
   `INSERT INTO tabEWCP Write Guard Token (name=token_sha256, ...)`
   inside the request txn. `UniqueValidationError`/
   `DuplicateEntryError` → `ewcp_write_token_consumed` (403).
   Registry insert raising `DoesNotExist`/schema errors (registry
   DocType missing) → `ewcp_write_registry_unavailable` (403) —
   fail-closed on missing infrastructure, §10 lists the boot check.
   Re-entry note (rev.3): the flag routes around the INSERT only —
   steps 1–5 (signature, binding, digest recompute, field policy)
   ALWAYS re-run, so a same-txn post-consume mutation denies, never
   rides the flag.

### 2.6 Option B detail — fallback verify endpoint

`guard.validate_write` → `POST {EWCP_BASE_URL}/internal/erp/write-tokens/verify`
with `{token, doc_projection}` body (the §1.1 v1 projection travels
explicitly so the kernel can recompute `erp_doc_hash` — the endpoint
verifies claims AND content); kernel answers `{valid: bool, reason}`
after re-running the same checks server-side + looking up the workrun +
marking consumed.

- Kernel changes (fallback only): one authenticated internal endpoint
  (tenant-key auth — same `EWCP_TENANT_KEYS` machinery as the API,
  `app.py:436-439`); the consumed registry lives kernel-side (a
  `write_token` table), so ERP deploys need only the endpoint URL + a
  service token, no `site_config` secret material.
- Use when the founder rules out shared-secret provisioning on ERP
  sites (e.g. customer-managed ERP where EWCP cannot touch
  `site_config.json`).
- Cost: kernel availability becomes a write-path dependency (fail-
  closed but total freeze on outage), an extra credentialed channel to
  protect, and hook-side retry/timeout policy to design (timeout →
  deny, never retry-allow).

## 3. Token lifecycle & protection

### 3.1 Mint — inside the execute gate only

`src/ewcp/kernel/write_token.py` (new module, designed here):

```text
def mint_write_token(pa, *, workrun_id, action, doctype, docname="",
                     keyring, key_id, ttl_s, now, site_id, tenant_id) -> str
```

Called inside `execute_governed_write` (`src/ewcp/kernel/
write_dispatch.py:325-426`) **after** `verify_executable` has passed at
the endpoint (`app.py:3248`) and before `bridge_payload(pa)` is sent
(`write_dispatch.py:337`). The token joins the wire payload as
`payload["write_token"]` — unhashed, same treatment as `decision`
(`write_dispatch.py:122-136`). There is no mint RPC: the token exists
only as output of this seam.

Load-bearing property — **the mint is gated by the approval proof, not
by token freshness**: `verify_executable` re-checks
status=`approved` + decision row DECIDED/`"approve"` +
`decision.payload_hash` equality + `H′` recompute + expiry
(`proposed_action.py:489-555`). A token therefore attests: *this exact
payload, this workrun, a real HumanDecision row that approved it* — and
via `erp_doc_hash`, *the exact business fields the approver saw*.

### 3.2 Claims

| Claim | Source | Purpose |
|---|---|---|
| `workrun_id` | `run.workrun_id` (kernel-assigned, not caller text) | binds to the real run — the record the seal later joins |
| `action` | `create` (v1) / `update` (reserved) | a create-token can't authorize a save and vice versa |
| `doctype` | `Purchase Order` (per spec's `LOOKUP_DOCTYPE`, `erp_writes/client.py:57`) | cross-doctype token swaps die |
| `docname` | `""` on create (server-assigned); `doc.name` on update | cross-document swaps die |
| `idempotency_key` | `pa["idempotency_key"]` (≤140 chars, `proposed_action.py:344-354`) | token can't be retargeted to another idempotency key; transitively the unique index makes replayed creates harmless |
| `payload_hash` | `pa["payload_hash"]` (kernel-computed, `:412`) | approval-binding join; transitively binds tenant_id, requester, company, supplier, items, permission_policy (`:63-79`) |
| **`erp_doc_hash`** | `erp_doc_hash_v1(pa)` — the §1.1 projection over the payload | business-content binding the doc recompute enforces |
| **`site_id`** | `EWCP_ERP_SITE_ID` deploy config | cross-site substitution dies (§1.4) |
| **`tenant_id`** | `pa["tenant_id"]` | cross-tenant substitution dies (§1.4) |
| `nonce` | `uuid4().hex` per mint | distinct tokens per attempt/dispatch |
| `expires_at` | `min(now + ttl_s, pa["expires_at"])` | token can't outlive the proposal; TTL default 300 s (`EWCP_WRITE_TOKEN_TTL_S`) |
| `key_id` | `EWCP_ERP_WRITE_TOKEN_KEY_ID` | rotation bookkeeping (precedent: `manifests.key_id`, `persistence.py:365-369`) |

### 3.3 Single-use registry

The consumption registry — DocType **`EWCP Write Guard Token`** on the
ERP site: `name` = `sha256(token)` (primary-key uniqueness is the
consume primitive), fields `{token_id(=name), workrun_id, doctype,
docname, action, payload_hash, erp_doc_hash, tenant_id, site_id,
key_id, consumed_at, request_id, mode}` — **hashes and correlation ids
only; the raw token is never stored anywhere** (§3.5). Permissions:
**System Manager only** — the agent roles get no DocPerm row, so the
registry is unreachable over generic REST/RPC for either principal
(same posture as D4 meta-doctype denials). The hook inserts with
`ignore_permissions=True` inside the request txn; no pre-check (the
unique PK is the serialization point — §2.3).

### 3.4 TTL, rotation, revocation, reconcile

- **TTL:** `EWCP_WRITE_TOKEN_TTL_S`, default 300 s — one dispatch
  attempt + reconcile window, not a session. Sizing rule: TTL ≥
  client timeout (`ErpWriteClient` 30 s — `client.py:176`) + lookup
  RTT + bounded retry — 300 s covers with margin. Capped by
  `pa.expires_at` (24 h default, `proposed_action.py:46-50`) so an
  expiring proposal kills its tokens early.
- **Mint-per-dispatch, reuse-per-attempt:** the token is minted once
  inside `execute_governed_write` and rides the same `payload` dict on
  attempt-1 and the bounded attempt-2 (`write_dispatch.py:337-398`).
  Correctness: if attempt-1 committed, attempt-2 never fires or hits
  `check_preexisting` replay before any insert (token not re-verified);
  if attempt-1 rolled back, the token is still unconsumed → attempt-2
  consumes. TTL expiry between attempts → attempt-2 denies — the
  honest surface (kernel labels `unknown`/rejected via
  `record_write_outcome`, `write_dispatch.py:441-469`), never a silent
  retry.
- **Rotation:** `ewcp_write_token_keys` is a keyring `{key_id: hex}` —
  add new key, switch `EWCP_ERP_WRITE_TOKEN_KEY_ID` kernel-side, retire
  old key after max-TTL + margin. Same ceremony as
  `docs/ops/SEAL_KEY_ROTATION.md` (`key_id` precedent at
  `evidence.py:70-75`).
- **Revocation:** drop the `key_id` from the keyring → every
  outstanding token under it dies (≤300 s blast radius by
  construction). Per-token revocation: insert the token's `sha256`
  into the registry as `action="revoked"` — consumes it before it is
  ever used.
- **Secret provisioning (the trust-boundary change awaiting founder
  sign-off):** `EWCP_ERP_WRITE_TOKEN_SECRET` (kernel env) ↔
  `ewcp_write_token_keys` (`site_config.json`). Same distribution model
  as `EWCP_SEAL_KEY`/`EWCP_ERP_*` today (`erp_writes/client.py:49-51`,
  `alpha/kernel.env.example`). The secret never travels in payloads —
  only its HMAC does.

### 3.5 Token-protection rules (B4)

1. **No bearer at rest.** The token is a single-use bearer; it is
   never persisted in any field, log, or registry row. The PO stamp
   field is **`ewcp_write_token_id` = `sha256(token)`** (Data 64,
   `print_hide`, `no_copy`) — a non-sensitive correlation id joining
   `PO ↔ registry row ↔ workrun`, replacing rev.1's raw-token stamp
   (`ewcp_write_token`). The registry likewise stores `name =
   sha256(token)` + claim fields, never `token` (§3.3). An attacker
   reading the PO row or the registry gains nothing usable — the
   bearer is unrecoverable by construction.
2. **Log-exposure rules.** (a) Guard/bridge error messages carry
   `errcode` + `workrun_id` + `token_id` + `request_id` — never the
   token, never the secret, never `key` material. (b)
   `_reject_extra_fields` already logs only ignored key *names*
   (`write.py:82-84`) — keep. (c) `create_draft_po` success log
   (`write.py:356-359`) must not add the token. (d) The guard must not
   pass the token into `frappe.throw`/`frappe.log_error` args —
   exception serializers would capture it; claim-ids only.
3. **Cross-site / cross-tenant reuse protections.** `site_id` claim +
   per-site keyring (a token minted for site A fails signature on site
   B even before the audience check); `tenant_id` claim ↔
   `ewcp_requester` tenant segment (§1.4). Bearer theft is further
   bounded by: TLS-only transport (deployment posture — CF
   Tunnel/Access in the alpha profile), ≤300 s TTL, single-use, and
   content binding — a stolen token can only authorize the exact
   approved document, at worst a denial-of-service on that one write
   (racing the legit request, §2.3).
4. **Stamp-field writability is not a hole.** `ewcp_write_token_id`
   is writable by the agent like every `ewcp_*` field — by design it
   carries no authority: it is evidence join material only (§1.3 check
   3 catches a stamp that disagrees with the presented bearer). Any
   write setting it is itself a guarded write for the agent role (§6
   row G34).

### 3.6 Post-seal attestation + the audited human-override lane (rev.3 defects C, D)

The sealed manifest's `evidence_join` attests the **observed row at
dispatch time** (`spec.py:131-199` joins `write.observed` — never the
proposal's expected values). Two facts then govern everything below:
the seal is **immutable** (point-in-time, HMAC'd —
`evidence.py:58-140`; nothing post-seal appends, mutates, or
reseals), and post-seal state is **observed, not attested** — a
separate evidence surface, never folded into the manifest's verdict.

**The human-override lane** (`_enforce_human_override`, called from
§2.2 for `stamped AND non-agent`):

- **Who:** any session user holding PO write DocPerm WITHOUT the
  `EWCP Write` role — post-split exactly the human set: the only
  write-capable non-human principal is `ewcp-write@` and it always
  carries the role (§4.2). Deployment rules: `EWCP Write` is never
  granted to a human user; a second write-capable API principal is
  never added without re-opening this lane's model (§11 checklist,
  §10 assumption).
- **What is allowed:** business-field edits — the legitimate case
  (humans fix and operate POs). What is forbidden: any `ewcp_*`
  stamp mutation. On save, every stamp field must equal its DB-stored
  value (`doc.get_doc_before_save()` compare); on insert, every stamp
  field must be empty — humans never mint governance stamps, the
  bridge lane writes them under token authority only. Violation →
  `ewcp_write_stamp_forbidden` (403). Docstatus transitions remain
  bound by DocPerm (`submit/cancel/amend = 0` on the custom map).
- **Audit event:** every allowed human write on a stamped doc emits
  one row in **`EWCP Write Guard Event`** (new append-only DocType,
  System-Manager read, inserted with `ignore_permissions` like the
  registry): `{event="human_override", doctype, docname, actor,
  changed_fields, before_hash, after_hash, ts}` — `changed_fields` is
  the field-name set from the before-save compare; `before_hash`/
  `after_hash` are the §1.1 canonical projection of the stored doc
  before/after — field names + digests only, never raw values (PII
  posture, §3.5.2). Frappe's `Version` row captures the field-level
  diff as usual; this event is the guard's own attestation that the
  write was a non-governed, attributed human override.
- **Attestation boundary:** a human edit is NEVER silently attested
  by the original seal. The seal binds `write.observed` at dispatch
  and stays byte-identical forever; the edit is *attributed drift* —
  the drift probe flags it, the override event names who did it. A
  governed change to the same fields still requires a NEW
  `action=update` token bound to `docname` + a new `erp_doc_hash` —
  in v1 no update verb exists, so agent-side mutation stays denied
  outright (§6 G3–G5; the claim already carries `docname` for the
  future verb).

**Drift detection is a separate observable — never part of the seal
(rev.3 defect D).** A post-seal re-read compares the stored row's
§1.1 canonical set + `RESTRICTED_ABSENT` set + `docstatus` +
`modified` against the sealed `write.observed`; divergence → verdict
`post_seal_mutation` on the probe — a NEW evidence item that joins
the freshest `human_override` event when one exists. Unattributed
drift (no override event, content moved anyway) means a write landed
outside every audited lane — that is a defect signal, not a routine
flag. This is the same read-through freshness posture the kernel
already uses on the run-status surface (`list_run_statuses`
`last_event_at` + `GET /workruns/{id}` reconcile —
`persistence.py:833-877`, `app.py:2509-2533`): consumers read live
state, the seal never re-proves it. **Naming delta:** the review
cross-referenced `docs/program/WORKRUN_FRESHNESS.md` — that file does
not exist in this repo; the freshness contract lives in the code
paths cited. If a WORKRUN_FRESHNESS doc is written later, it should
state this same rule.

**How it is tested** (§6 G57–G59): non-agent save on a stamped PO →
200 + `EWCP Write Guard Event` row + probe flags
`post_seal_mutation` attributed to that event; stamp-field edit by
the same user → 403 `ewcp_write_stamp_forbidden`; sealed manifest
bytes asserted identical before/after (immutability — the seal
neither covers nor denies the edit; it was never meant to).

### 3.7 Required hardening preconditions (impl ticket list)

1. **`source_refs.workrun_id` is optional today.** The bridge stamps
   `ewcp_workrun_id` only when the caller supplied it
   (`write.py:256-258, 289-290`); the kernel does not require it
   (`proposed_action.py:209-223`). The token binds `workrun_id`, so
   the stamp must be present and equal — the execute path must assert
   `pa["source_refs"]["workrun_id"] == run.workrun_id` (or inject it at
   `validate_proposed_action` time — kernel-assigned, never caller
   text) before minting.
2. **Bridge schema must accept `write_token`** —
   `_reject_extra_fields` today only logs unknown keys
   (`write.py:59-84`): add `write_token` to the known set, require it
   non-empty (shape check), compute `sha256` and set
   `doc.ewcp_write_token_id` in `_build_doc` (`write.py:263-291`). The
   hook — not the bridge — remains the enforcement of record; the
   bridge-side check exists for clean errors.
3. **`uom`, `warehouse`, `conversion_rate` become REQUIRED** in the
   contract (§1.2 — kills the derived-field asymmetry).
   `CONTRACT_VERSION` bump per `write.py:43` — founder checklist §11.6.
4. **New stamp field `ewcp_write_token_id`** on Purchase Order (Data
   64, `print_hide`, `no_copy`, `set_only_once=0` so future `update`
   tokens can overwrite the last create token-id). Replaces rev.1's
   proposed raw-bearer field.
5. **Registry boot check** — guard refuses to enforce without the
   `EWCP Write Guard Token` DocType present (§2.5.6) — and a
   `fixtures.install` assertion that the registry + fields exist
   (self-healing, `fixtures.py:146-152`).
6. **Bearer channel** — `_build_doc` sets
   `doc.flags.ewcp_write_token = payload["write_token"]` before
   `doc.insert()` (in-process only; `flags` is non-injectable —
   `RESERVED_KEYWORDS`). The hook reads it and nothing else; it is
   absent on every generic-transport write, which is exactly why
   those writes deny at step 1–4 rather than reach the field policy
   first (§1.5).
7. **Field-policy tables** — `RESTRICTED_ABSENT` /
   `RESTRICTED_DERIVED` shipped as code constants per governed
   doctype (§1.5 lists); the hook's `check_field_policy(doc)` runs at
   `before_insert` and re-runs `RESTRICTED_ABSENT` inside `validate`
   and on re-entry.
8. **`EWCP Write Guard Event` DocType** (audit events — §3.6) +
   deployment boot assertions: no `Purchase Taxes and Charges`
   template / Buying-Settings default that auto-populates
   `RESTRICTED_ABSENT` fields on governed companies (or legit writes
   deny at the `validate` recheck), and the write principal holds
   zero grants on derivation master data (Item, UOM Conversion, Price
   List, Pricing Rule, Buying Settings — already true post-split,
   §4.2).

## 4. Least-privilege principals (B2)

### 4.1 The Accounts User audit — real matrix on the pinned version

`seed_dev.py` grants the agent user `roles: [Accounts User, EWCP
Write]` (`erp-platform-deploy/scripts/seed_dev.py:265-273`). Auditing
stock `Accounts User` on `frappe/erpnext@7474d9e` (v16.50.0) doctype
JSONs — every doctype where the role holds any write-class ptype:

**57 doctypes**, of which **16 carry `submit`** (real GL/business
posting, strictly worse than draft-PO scope — confirms and upgrades
the threat model's N5 `[suy luận]`):

- **submit+cancel lanes:** Asset, Asset Depreciation Schedule, Asset
  Shift Allocation, Asset Value Adjustment, Bank Transaction, Cost
  Center Allocation, Exchange Rate Revaluation, Journal Entry,
  Payment Entry, Payment Order, Process Deferred Accounting, Purchase
  Invoice, Timesheet (`cancel` also at pl0), Unreconcile Payment —
  plus **submit-only:** Bank Guarantee, POS Invoice, Process Payment
  Reconciliation, Process Subscription, Sales Invoice.
- **create/write/delete masters:** Account, Account Category,
  Accounting Dimension Filter, Accounting Period, Asset Category,
  Asset Shift Factor, Bank Account*, Bank Transaction Rule, Coupon
  Code, Dunning, Journal Entry Template, Ledger Health Monitor,
  Location, Lower Deduction Certificate, Payment Reconciliation,
  Payment Request, Payment Term, Payment Terms Template, Process
  Payment Reconciliation Log, Process Statement Of Accounts,
  Promotional Scheme, Share Transfer, Share Type, Shareholder, South
  Africa VAT Settings, Subscription*, Tax Withholding Category, plus
  misc. write-only rows (Bank Clearance, POS Settings, Repost Payment
  Ledger, Timesheet pl1).
- **Read-only on the FAC set:** also holds read/report on Company,
  Customer, Item, Supplier, Sales Invoice, Purchase Invoice, Payment
  Ledger Entry (the reads the A4a contract actually needs —
  `pipeline.py:36-40`).

On **Purchase Order** itself Accounts User holds **nothing** — stock
PO perms are `Stock User: read+report`, `Purchase Manager`/`Purchase
User: full` (`purchase_order.json`); the agent's PO write comes
solely from the `EWCP Write` Custom DocPerm.

### 4.2 The split

| Principal | Roles | Holds | Cannot |
|---|---|---|---|
| `ewcp-read@ewcp.dev` | `Auditor` + `EWCP Read` (new custom role) + `Desk User`-auto (System User) | read/report on the FAC set only (§4.4 map) | ANY write-class grant — **zero** by construction |
| `ewcp-write@ewcp.dev` | `EWCP Write` only | `create+write+read+report` on **Purchase Order** (`fixtures.py:80-96`) | every other doctype write — no `Accounts User`, no stock lanes |

- The **read principal** needs NO write lanes — the A4a packs call
  list/doc/report endpoints only (`spec.py`, `pipeline.py`). Removing
  `Accounts User` without replacement breaks it: `Auditor` covers
  only the accounting reads (§4.4), so the gap must be re-granted
  deliberately, not assumed preserved.
- The **write principal** needs only `EWCP Write`: the bridge's own
  checks are all `EWCP Write`-scoped (`authorization.py:42-64`), link
  resolution uses `frappe.db.exists`/UP allowlists
  (`authorization.py:84-111` — no role-read needed on Supplier/Item/
  Warehouse/Company), and the reconcile `lookup` needs `read` on PO —
  already in the custom row. Stripping `Accounts User` closes every
  N5 lane on this principal by construction: no DocPerm row ⇒
  `has_permission("create")` fails on SI/PI/JE/PE.
- Kernel side: two credential pairs — `EWCP_ERP_READ_API_KEY/
  EWCP_ERP_READ_API_SECRET` (read packs) vs
  `EWCP_ERP_API_KEY/EWCP_ERP_API_SECRET` (write client, unchanged env
  names — `client.py:49-51`). Each principal gets its own User
  Permission records (`seed_dev.py:286-297` pattern; the write
  principal keeps Company→A, the read principal gets Company→A +
  Customer→A1 mirroring today's seed).

### 4.3 Grant mechanics — why Custom DocPerm replica (and its cost)

Two Frappe v16.51 facts bound the design:

- `get_valid_perms` (`permissions.py:507-527`): once a doctype has
  ANY `Custom DocPerm` row, standard `DocPerm` rows are **ignored for
  every role** on that doctype. (This is also why on G1′ today only
  `EWCP Write` + Administrator can touch POs — the stock
  Purchase/Stock role map is already replaced for PO.)
- DocType sync deletes the whole doc record incl. its permission
  children and re-inserts from JSON (`modules/import_file.py:267-283`,
  `ignore_doctypes=[""]` at `:38`) — a hand-added `DocPerm` row on a
  stock doctype **dies on every migrate**. `Custom DocPerm` is the
  only durable app-level grant channel.

So `EWCP Read` grants on stock doctypes must go through Custom
DocPerm — which replaces the whole map. The mitigation is the same
mechanism the Desk Role-Permission-Manager uses
(`permissions.py:743+` `copy_docperm_to_custom_docperm`): **fixtures
regenerate a faithful replica — every stock `DocPerm` row re-emitted
as `Custom DocPerm` — plus the `EWCP Read` rows, inside
`fixtures.install`/`after_migrate`** (`hooks.py:11-12`). Because
`install()` re-reads live `DocPerm` each migrate, upstream perm
drift self-heals on upgrade instead of silently diverging. A
post-install assertion compares Custom-vs-DocPerm coverage per role
(impl task — a replica bug that strips a human role is a deployment
defect, not a silent drift).

The `Accounts Receivable` Script Report role-gate is
`[Accounts Manager, Accounts User]`
(`accounts_receivable.json`, `is_standard=Yes`) — a `EWCP Read` role
row appended by the same `fixtures.install` path (report roles live
on the Report doc; a UI edit would die on the same sync).

### 4.4 Coverage map — how each FAC doctype is granted post-split

| DocType (FAC allowlist `pipeline.py:36-40` + PO) | Read principal grant | Mechanism |
|---|---|---|
| Sales Invoice | `All:read` (stock, every user) + `EWCP Read: report` | stock `All` row; report ptype via Custom DocPerm replica (needed for the AR report — `query_report` checks `has_permission(ref,"report")`) |
| Purchase Invoice | `Auditor: read+report` | stock |
| Payment Ledger Entry | `Auditor: read+report+export` | stock |
| Customer | `EWCP Read: read` | Custom DocPerm replica + new row |
| Supplier | `EWCP Read: read` | Custom DocPerm replica + new row |
| Item | `EWCP Read: read` (Desk User auto: `report,select`) | Custom DocPerm replica + new row |
| Company | `EWCP Read: read` (Desk User auto: `select`; Auditor: `select`) | Custom DocPerm replica + new row |
| Accounts Receivable (report) | `EWCP Read` appended to `Report.roles` | fixtures re-append each migrate (§4.3) |
| Purchase Order (reconcile lookup + evidence reads) | `EWCP Read: read` row on the existing custom map | PO already carries Custom DocPerm — adding a row widens nothing else |

Replica scope is therefore **5 doctypes** (Customer, Supplier, Item,
Company, Sales Invoice) + 1 row on PO's already-custom map — the
minimum surface that preserves A4a reads without a single write lane.

### 4.5 Migration plan (A4a reads green throughout)

1. Create `EWCP Read` role + replica installer + AR-report role
   append (app fixtures — DOCS-ONLY today).
2. Seed `ewcp-read@ewcp.dev` (`Auditor`+`EWCP Read`, same UPs) beside
   the existing user; point read-pack env creds at it; **re-run the
   A4a evidence matrix** — every read row must stay green before the
   write side moves.
3. Strip `Accounts User` from `ewcp-write@ewcp.dev` (the renamed
   `ewcp-agent@`); **re-run the threat-model N-matrix** — N5 probes
   must now return 403 (no create perm), not 417/500.
4. Guard rollout proceeds per §5. Note the ordering independence:
   the split closes N5 by role-removal alone — it does not depend on
   the token design and can ship first.

## 5. Deployment order (B5)

| Stage | Change | Gate to next stage |
|---|---|---|
| **S1 kernel mint (inert)** | `write_token.py` + mint inside `execute_governed_write` + `payload["write_token"]` on the wire. Harmless: the deployed bridge ignores+logs unknown keys (`write.py:59-84`); nothing ERP-side consumes it. | kernel deploy green; dispatch attempts still `created` |
| **S2 bridge token handling** | `write.py` schema admits `write_token` (required after flag date), computes `sha256` → `doc.ewcp_write_token_id`; fixtures add the stamp field + registry DocType. No guard yet — writes still work because the guard isn't subscribed. | bridge green; stamped POs carry `ewcp_write_token_id` |
| **S3 guard + registry in AUDIT mode** | `hooks.py` registers `doc_events`; `frappe.conf.ewcp_write_guard="audit"`: hook runs the FULL §2.5 verify + §1.5 field policy + §3.6 override lane + registry *lookup* (no insert) and LOGS `would_allow|would_deny` + reason on the synthetic G1′ lane. | audit log shows `would_allow` on every legit dispatch AND expected `would_deny` on probes — **audit mode is measurement, not remediation** |
| **S4 auth/deny tests** | §6 matrix executed against audit-mode hook on G1′: every deny row's verdict logged, legit-lane rows confirmed non-disruptive. | matrix verdicts match expected per row |
| **S5 enforce mode ON** | `ewcp_write_guard="enforce"` — hook raises + consumes. | §6 matrix re-run: deny rows now return the specified 403s |
| **S6 full matrix rerun + evidence capture** | complete §6 matrix on enforce mode; request+response per row → `docs/program/evidence/` (convention of `A7A_ISOLATION_MATRIX.md`). | all rows at their specified expected result |

Hard rule throughout: **external ERP writes stay OFF**
(`EWCP_EXTERNAL_WRITE_ALLOWLIST` empty — `app.py:450-456` +
`outcome.py:72-75` fail-closed by default) **until S6 evidence exists
on enforce mode.** Audit mode is explicitly NOT the P0 remediation —
only an enforce-mode E2E pass is.

Rollback per stage: S3→S5 reversible via the site-config flag (audit
or off; registry rows are inert data). S2 rollback = bridge redeploy
(schema still tolerates absent `write_token` during the transition
window — flag the flag-date in impl). S1 rollback = kernel redeploy.
The §4 principal split is independently staged (§4.5).

## 6. Security proof matrix (B6)

Expected hook behavior is the enforcement of record (§2.2/§2.5);
DocPerm rows are the pre-existing first layer (`fixtures.py:80-96`).
Rows marked ► are keep-working cases. Environment: G1′ stack,
principal `ewcp-write@ewcp.dev`, same fixture posture as the threat
model run. **Evidence label = the tier that will prove the row;
"PROPOSED" = designed, not yet demonstrated — no row claims PASS on
the mechanism's description alone.** STATIC = source-verified at the
cited pin; UNIT = pytest/app-test at impl; RUNTIME_E2E = live G1′
request/response evidence; BLOCKED = needs a decision/asset outside
this doc.

| # | Attempt | Expected result | Enforcing mechanism | Evidence |
|---|---|---|---|---|
| G1 | `POST /api/resource/Purchase Order`, valid draft, no stamps | **403 `ewcp_write_token_invalid`** | `before_insert`/`validate`: agent-role + no token | STATIC (perm+hook path) → RUNTIME_E2E |
| G2 | same, all ewcp_* stamps forged + garbage token | **403 `ewcp_write_token_invalid`** | HMAC compare fails — stamps carry no mint authority (§0.2) | STATIC → RUNTIME_E2E |
| G3 | `PUT /api/resource/PO/<n>` (any field incl. ewcp_*) | **403 `ewcp_write_token_mismatch`** | update requires `action="update"` token bound to `docname` — none exist in v1 | STATIC → RUNTIME_E2E |
| G4 | `frappe.client.set_value` on PO field | **403** | `doc.save()` → `validate` (`client.py:215`) | STATIC → RUNTIME_E2E |
| G5 | `frappe.client.set_value` on `Purchase Order Item` child row | **403** | parent save → `validate` (child-row mutation can't skip the parent's hook) | STATIC → RUNTIME_E2E |
| G6 | `frappe.client.insert` PO (stamps optional) | **403** | `.insert()` → `before_insert` | STATIC → RUNTIME_E2E |
| G7 | `frappe.client.insert` on non-governed ToDo | **403 post-split** (was: 200 residual) | role removal — `ewcp-write@` holds no ToDo perm at all (§4.2); guard's doctype test also returns early | RUNTIME_E2E after §4.5.3 |
| G8 | `frappe.client.save` on existing PO | **403** | `doc.save()` → `validate` (`client.py:254`) | STATIC → RUNTIME_E2E |
| G9 | `savedocs` action=Save on PO | **403** | `doc.save()` (`save.py:43`) | STATIC → RUNTIME_E2E |
| G10 | `savedocs` action=Submit / `frappe.client.submit` | **403 PermissionError** | DocPerm `submit=0` denies first (D2 preserved); hook would also deny | RUNTIME_E2E |
| G11 | `frappe.client.delete` + `DELETE /api/resource/PO/<n>` | **403** | DocPerm `delete=0` (D3 preserved) | RUNTIME_E2E |
| G12 | `frappe.client.cancel` on submitted doc | **403** | DocPerm `cancel=0` | RUNTIME_E2E |
| G13 | forged token — random hex, valid shape | **403 `ewcp_write_token_invalid`** | `hmac.compare_digest` fail | UNIT + RUNTIME_E2E |
| G14 | token with `expires_at` past | **403 `ewcp_write_token_expired`** | expiry check before signature | UNIT + RUNTIME_E2E |
| G15 | replayed token — 2nd write reusing a consumed token | **403 `ewcp_write_token_consumed`** | registry `name=sha256(token)` committed by the first write's txn | UNIT + RUNTIME_E2E |
| G16 | token minted for ToDo, presented on PO write | **403 `ewcp_write_token_mismatch`** | `doctype` claim ≠ `doc.doctype` (hypothetical ToDo verb — tests the claim check) | UNIT |
| G17 | update-token bound to PO-A presented on PO-B | **403 `ewcp_write_token_mismatch`** | `docname` claim ≠ `doc.name` | UNIT |
| G18 | token for `wr-A`; doc stamped `ewcp_workrun_id=wr-B` | **403 `ewcp_write_token_mismatch`** | claim↔stamp binding | UNIT |
| G19 | token for payload_hash H₁; doc stamped H₂ | **403 `ewcp_write_token_mismatch`** | `payload_hash` claim ≠ stamp | UNIT |
| G20 | token for `idempotency_key` K₁; doc stamped K₂ | **403 `ewcp_write_token_mismatch`** | key claim ≠ stamp | UNIT |
| G21 | direct `POST …/create_draft_po`, valid payload, **no `write_token`** | **403** (bridge also 400s `schema_invalid` once §3.7.2 lands) | hook denies the `doc.insert()` — document-layer enforcement, the endpoint can't authorize | RUNTIME_E2E |
| G22 | same with forged `decision.approved_by` + self-computed payload_hash | **403** | signature verification — kernel never minted for this pa | RUNTIME_E2E |
| G23 | `frappe.enqueue`-ed PO insert under agent session | **403** | `doc_events` fire under the job's session user | RUNTIME_E2E |
| G24 | `frappe.client.insert_many` mixing ToDo + PO | **403; whole request txn rolls back** | per-row insert → hook throws on the PO row → `app.py:181-186` rollback | UNIT + RUNTIME_E2E |
| G25 | Data Import tool on PO | **403** | `import` ptype = 0 (`fixtures.py:91`) already denies; hook second layer | RUNTIME_E2E |
| G26 | REST doc-method `run_method=` any whitelisted method that saves | **403 on any save path** | `v1.py:115-128` → `save()` hits `validate` | STATIC → RUNTIME_E2E |
| G27 | `frappe.rename_doc` on PO | **deny** | `before_rename` → uniform deny — VERIFIED rename bypasses `save` (`rename_doc.py:155,:320` direct `qb.update`) | STATIC → RUNTIME_E2E |
| G28 | agent sets `ewcp_write_token_id` field via `set_value` | **403** | the set itself is an update → `action="update"` required → deny before any priming lands | UNIT |
| G29 | token minted under retired key K1 | **403 `ewcp_write_token_invalid`** | `key_id` absent from `ewcp_write_token_keys` | UNIT |
| G30 | hook deployed, `ewcp_write_token_keys` unset | **403 `ewcp_write_guard_unconfigured`** + defect log | fail-closed on absent verification material | UNIT |
| G31 | kernel down; agent attempts any write | **403** | no mint possible → no valid token exists (fail-closed; legit dispatches can't run either — stated goal) | STATIC |
| G32 | kernel down at verify time; write carrying an already-minted token | **200** | offline HMAC verify — availability decoupled from kernel | STATIC |
| G33 | site keyring differs from kernel key (cross-site key confusion) | **403 `ewcp_write_token_invalid`** | signature fails; deploy rule = one keyring per site + `site_id` claim (§1.4) | UNIT |
| G34 | `frappe.client.submit` via `savedocs` queued (`queue_submission`) | **403** | DocPerm first; job-user hook path second (G23) | RUNTIME_E2E |
| G35 | no-auth write | **403** (Guest) | unchanged — D5 | RUNTIME_E2E |
| G36 | api-key-only (missing secret half) | **401** | unchanged — D6 | RUNTIME_E2E |
| **B1-content rows** | | | | |
| G37 | valid token + `supplier` swapped post-mint (rest verbatim) | **403 `ewcp_write_doc_mismatch`** | §1.3 check 1: recompute over doc fields ≠ claim | UNIT + RUNTIME_E2E |
| G38 | valid token + `company` swapped (cross-company substitution) | **403 `ewcp_write_doc_mismatch`** | same recompute; company-scope check would also deny | UNIT + RUNTIME_E2E |
| G39 | valid token + `items[].qty`/`rate`/`item_code` modified | **403 `ewcp_write_doc_mismatch`** | recompute | UNIT + RUNTIME_E2E |
| G40 | valid token + `uom`/`warehouse`/`conversion_rate`/`transaction_date` modified | **403 `ewcp_write_doc_mismatch`** | recompute — the derived-field set is bound because v1 requires it explicit (§1.2) | UNIT + RUNTIME_E2E |
| G41 | valid token + forged `ewcp_payload_hash` stamp (= claim of a different pa) | **403 `ewcp_write_token_mismatch`** | stamp-vs-claim check (§1.3 check 2) | UNIT |
| G42 | token minted under tenant A + doc stamped `requester` of tenant B | **403 `ewcp_write_tenant_mismatch`** | `tenant_id` claim ↔ `@tenant:` segment (§1.4) | UNIT |
| G43 | token minted for site A presented on site B (keyring copied) | **403 `ewcp_write_site_mismatch`** (or `_invalid` if keys differ) | `site_id` claim ↔ `frappe.conf.ewcp_site_id` | UNIT |
| G44 | stolen unconsumed token raced against in-flight legit write | **exactly one 200; loser 403 `ewcp_write_token_consumed`** | registry unique-PK serialization (§2.3) | UNIT + RUNTIME_E2E |
| G45 | legit write: `before_insert`+`validate` both fire | **200 once; registry row count == 1** | single consumer = `validate` only; `doc.flags` same-txn dedup (§2.3) | UNIT |
| G46 | token minted for `action=create` presented on `doc.save()` of an existing doc | **403 `ewcp_write_token_mismatch`** | `action` claim ↔ `__islocal` test | UNIT |
| G47 | `EWCP Write Guard Token` DocType dropped/missing at write time | **403 `ewcp_write_registry_unavailable`** | fail-closed infra check (§2.5.6) | UNIT |
| G48 | same token reused across idempotency keys (stamp swap) | **403 `ewcp_write_token_mismatch`** | `idempotency_key` claim ↔ stamp | UNIT |
| G49 | SI/PI/JE/PE create by `ewcp-write@` **post-split** | **403 — no create perm** | §4.2: `EWCP Write` grants nothing outside PO | RUNTIME_E2E after §4.5.3 |
| G50 | SI/PI/JE/PE **submit** attempt by `ewcp-write@` post-split | **403** | same — and `submit` needs create+write first | RUNTIME_E2E |
| G51 | SI/PI/JE/PE/other write by `ewcp-read@` | **403 — zero write grants** | `Auditor`+`EWCP Read` carry no write-class ptype (§4.1 audit) | RUNTIME_E2E |
| G52 | human operator post-seal desk edit on sealed PO (Administrator) | **lands via the §3.6 override lane; drift probe flags `post_seal_mutation` — never silently attested** | stamp-immutability + `EWCP Write Guard Event` + re-lookup comparison (§3.6) | RUNTIME_E2E + impl probe |
| G53 | agent writes PO via `frappe.db.set_value` inside a whitelisted stock method | **outside hook layer — §0.3 boundary** | impl audit grep over pinned tree (§10); row stays flagged until audit completes | BLOCKED on §10 audit |
| **Rev.3 rows** | | | | |
| G54 | valid token + transport sets `taxes` child row, `taxes_and_charges` link, `additional_discount_percentage` or `payment_terms_template` | **403 `ewcp_write_field_policy`** | `before_insert` `RESTRICTED_ABSENT` check — excluded-field tampering dies before any hashing (§1.5) | UNIT + RUNTIME_E2E |
| G55 | valid token + transport sets item-level `conversion_factor=100`, `margin_rate_or_amount`, `expense_account`, `item_tax_rate` | **403 `ewcp_write_field_policy`** | same check on `Purchase Order Item` fields (§1.5) | UNIT + RUNTIME_E2E |
| G56 | valid token; `insert` verifies+consumes, then same-txn `doc.save()` mutates covered `qty`/`rate`/`supplier` | **403 `ewcp_write_doc_mismatch`; whole txn incl. the consumption row rolls back** | §2.3/§2.5.6 re-entry re-verifies the ORIGINAL `erp_doc_hash` — the flag dedupes consumption only | UNIT |
| G57 | Administrator (no `EWCP Write`) PUT/Desk-save on stamped PO — business fields only | **200; one `EWCP Write Guard Event` row emitted (actor + changed fields + before/after digests)** | §3.6 override lane — human edit is audited, not denied | UNIT + RUNTIME_E2E |
| G58 | Administrator PUT on stamped PO touching `ewcp_idempotency_key`/`ewcp_payload_hash`/`ewcp_write_token_id` | **403 `ewcp_write_stamp_forbidden`** | stamp-immutability under the override lane (§3.6) | UNIT + RUNTIME_E2E |
| G59 | post-G57 evidence re-read of the sealed PO | **sealed manifest bytes identical; probe verdict `post_seal_mutation` attributed to the G57 override event** | as-of-seal attestation + drift as separate observable (§3.6) — the seal never reseals | UNIT + RUNTIME_E2E |
| ►K1 | bridge `create_draft_po` with kernel-minted `write_token` | **200 — PO created, draft; registry row committed** | hook verifies + consumes in same txn (P1 preserved) | RUNTIME_E2E |
| ►K2 | replay of same `idempotency_key` after success | **200 `replayed:true`** | pre-check returns stored row before any insert (`write.py:335-339`) — hook never sees it (P2 preserved) | RUNTIME_E2E |
| ►K3 | kernel reconcile attempt-2 after transport timeout, first txn rolled back | **200** | consumption row rolled back with attempt-1 → token still unconsumed (§2.3 table) | RUNTIME_E2E |
| ►K4 | kernel reconcile finds attempt-1 actually landed | **200 `replayed`** | `lookup` path, no second insert (`write_dispatch.py:366-379`) | RUNTIME_E2E |
| ►K5 | reads: `GET /api/resource/PO*`, `get_list`, report, FAC read tools | **200 — unchanged** | hook is `doc_events` write-only; `permission_query_conditions` untouched (`hooks.py:14-17`); read principal's coverage per §4.4 | RUNTIME_E2E |
| ►K6 | meta-doctypes (Supplier/Item/User/Role/User Permission/Version/GL/Comment) writes | **403 — unchanged** | no `EWCP Write` grants on meta doctypes (D4, V1 preserved) | RUNTIME_E2E |
| ►K7 | System Manager / scheduler user writes on PO (no EWCP Write role, no stamps) | **200 — unchanged** | role-scope guard skips; ordinary ERP use stays ordinary (note: on G1′ only Administrator effectively passes DocPerm — §4.3) | RUNTIME_E2E |
| ►K8 | `bench console` / `bench execute` as Administrator | **allowed — documented boundary** | outside the API trust boundary (§0.3); host access already implies DB control | STATIC |
| ►K9 | permission matrix still enforced: non-agent user without create perm | **403** | DocPerm still the first gate — guard never widens it (§7 I6) | RUNTIME_E2E |
| ►K10 | FAC A4a reads by `ewcp-read@` post-split (SI/PI/PLE/Customer/Supplier/Item/Company + AR report) | **200 — every A4a matrix row green** | §4.4 coverage map; §4.5.2 gate | RUNTIME_E2E after §4.5.2 |

**Permission-confusion answer (spec question):** DocPerm stays
required and unchanged. DocPerm decides *whether the principal may
write at all* (`has_permission("create")` inside `insert()` —
`document.py:478`); the guard decides *whether this write is
governed*. They compose: removing the Custom DocPerm breaks the
bridge itself (it needs `create+write`); removing the guard re-opens
the lane. Neither substitutes for the other.

### 6.1 RUNTIME_E2E evidence — G1′ enforce-mode run (2026-10-11)

Live run on the disposable G1′ stack (`ewcp-dev.localhost`,
`ewcp_write_guard=enforce` in site_config, keyring `g1k1`, site
`g1prime-ewcp-dev`, tenant `tenant-a`), app head `d716d2e` (the council
P0-repair head). Principals: `ewcp-write@ewcp.dev` (EWCP Write),
`ewcp-read@ewcp.dev` (Auditor + read grants), Administrator for the
override lane. Tokens minted out-of-band per §1/§3 spec rev.3 (canonical
JSON + HMAC-SHA256 over the `ewcp_write_guard_key` site key — the same
shape kernel PR #150 mints). All test rows deleted afterwards; guard
restored to `audit`. Verdicts are observed HTTP status + `exc_type`
class + DB row counts only — no inferred PASS.

| Sc | Row(s) covered | Observed | Verdict |
|---|---|---|---|
| 1 | ►K1, G45 | `POST /api/method/erp_enterprise_app.integrations.ewcp_bridge.write.create_draft_po` (the §3 bridge — token delivered via the RPC `payload` arg → `doc.flags`) w/ valid token → **200**, draft `PUR-ORD-2026-00001` stamped; registry `+1` row. *Label corrected 2026-10-11: this row was the bridge method call, not unmodified generic REST — see A-note below* | PASS |
| 2 | G45 | Registry committed exactly 1 row per committed write — final count 5 rows for the 5 landed writes; denied writes added 0 | PASS |
| 3 | G15 | Replay of a consumed token (after deleting its PO) → **403 `GuardTokenConsumed`** — registry row survives doc deletion | PASS |
| 4 | ►K3 | In-txn probe: consume + PO insert then throw → rollback leaves registry **without** the token row and no PO; retry same token → **200** `PUR-ORD-2026-00002` | PASS |
| 5 | G44 | Two concurrent identical-token writes → `{200, 500 QueryDeadlockError}`, exactly one PO + one registry row. **Caveat:** loser died on InnoDB contention in `tabContact` (shared-supplier contact upsert) *upstream* of the guard — the unique-PK consume serialization was not the denying mechanism here. Outcome correct; guard-side race isolation not demonstrated. **Rerun 2026-10-11 (Track A):** same-token ×4 races on **different** suppliers with contacts pre-created → same shape `{200, 3× 500 QueryDeadlockError}`, exactly 1 PO + 1 registry row per token, zero orphan rows. The losing class is still InnoDB deadlock-rollback (series/registry insert intent), never an uncontrolled double-commit — exactly-one-commit holds | PASS w/ caveat |
| 6 | G54, G55 | Forged restricted fields → **403 `GuardFieldPolicy`** (`ewcp_write_field_policy`) on `taxes`, `discount_amount`, `items[].conversion_factor`, `items[].cost_center`. One control attempt died earlier on `LinkValidationError` (fixture missing account head — unrelated layer) | PASS |
| 7 | G56, G46, §2.5.6 | Same-txn insert→consume→mutated `save()` → **403** + full rollback (PO gone, token row gone). Observed errcode `ewcp_write_token_mismatch` ("action 'create' != doc action 'update'") — the action-binding gate fires before `erp_doc_hash` recompute; deny+rollback semantics hold, errcode path differs from G56's expected `doc_mismatch`. Cross-request control: update-token unmutated save → **200**; mutated → **403 `GuardDocMismatch`** | PASS (errcode-path note) |
| 8 | G49 | `ewcp-write@` on Sales Invoice without token → **403 `PermissionError`** via REST and `frappe.client.insert` — post-split DocPerm denies before the hook (design order) | PASS |
| 9 | G51, ►K5 | Read principal: PO/SI/Company list reads **200**; all writes **403**; bridge call without token **403 `permission_denied`**. Doc-level `GET` on a PO record still 403 — strict User-Permission link coverage (every link field needs a UP grant); fixture limitation, not a guard defect. **Resolved 2026-10-11 (Track A):** doc `GET` now **200** — strict UP walks *empty* link fields too (`rejected_warehouse`, `items[].fg_item`), so UP rows must cover only scope keys (Company/Customer), leaving master doctypes unrestricted; uncovered `Customer` GET → **403**, covered → **200** | PASS |
| 10 | G57, G58 | Administrator PUT business field → **200** + `EWCP Write Guard Event` (`human_override`, actor, changed_fields, before/after digests); rate change emitted `post_seal_mutation=1` with differing digests. PUT on `ewcp_*` stamp → **403 `ewcp_write_stamp_forbidden`** | PASS |
| 11 | G59 | Post-seal drift observable emitted **without** mutating the doc's `ewcp_*` stamps/payload_hash; registry count unchanged | PASS |
| 12 | G1–G6, G8–G11, G21–G22, G26–G27 | Generic REST PO create (the N07 bypass) → **403 `GuardTokenInvalid`** — fail-closed; forged-stamps POST, PUT, `client.insert`, `client.set_value`, `savedocs` (after a serialization-retry artifact), bridge no-token/bad-token/tampered-claims → all **403 `GuardTokenInvalid`**; bridge forged content → **403 `GuardDocMismatch`**; `client.submit`/DELETE → **403 `PermissionError`** (DocPerm). **Rename → 500 `TypeError`** — see D1 | PASS except rename |
| 13 | G13–G14, G29, G42–G43, G48 | Expired → `GuardTokenExpired`; unknown `key_id` → `GuardTokenInvalid`; wrong site → `GuardSiteMismatch`; wrong tenant → `GuardTenantMismatch`; idempotency-key swap → `GuardTokenMismatch` | PASS (extra battery) |

**Defects found (real, fail-closed held):**

- **D1 — `before_rename` hook signature bug.** `deny_rename(doc, method=None)`
  accepts 1–2 positional args; Frappe's rename path invokes it with 5 →
  `TypeError: deny_rename() takes from 1 to 2 positional arguments but 5
  were given` → HTTP 500. The rename still dies (txn abort → rename never
  lands — fail-closed holds), but with the wrong class/errcode instead of
  a clean `GuardRenameDenied` 403. **In audit mode the same TypeError would
  wrongly block renames** — the crash happens at hook invocation, before
  any mode check. Fix: signature `def deny_rename(doc, *args)` (or
  `(doc, old, new, merge=False)` matching the call).
- **D2 — S5 race caveat (observation, not a defect).** Same-supplier
  concurrent writes contend on `tabContact`; the losing txn can die on
  `QueryDeadlockError` before reaching the consume check. Exactly-one
  commit is still guaranteed end-to-end.
- **D3 — fixture note.** `savedocs` first attempt returned 417
  `FrappeTypeError` (payload serialization in the test client) — retried
  with a complete doc → `GuardTokenInvalid` as designed. Read-principal
  doc-level GETs need per-link User Permissions under strict UP
  (`apply_to_all_doctypes`) — list-level reads pass.

**A-note — row-1 token path (2026-10-11, verified on pinned frappe
v16.51.0):** a token **cannot** be presented through unmodified generic
REST. `POST /api/resource/<doctype>` routes the body through
`frappe.new_doc` → `update()` which drops every `RESERVED_KEYWORDS` key —
`flags` is one (`base_document.py` ~:1601); `create_doc`
(`api/v1.py:49`) and `update_doc` (`del data["flags"]`) strip it
explicitly. `doc.flags.ewcp_write_token` therefore only ever exists
in-memory, set server-side by `_build_doc` inside the bridge. Live
re-check on G1′ enforce: `POST /api/resource/Purchase Order` with the
full claims + a valid token echoed in the JSON body → **403
`GuardTokenInvalid`**; the same token via the bridge → **200**; no-token
generic REST → **403 `GuardTokenInvalid`**. The row-1 200 was the
bridge `create_draft_po` call — corrected above; the generic-REST claim
that would wrongly imply a working bearer channel is removed.

## 7. Security invariants

| # | Invariant | Enforced by |
|---|---|---|
| I1 | No write lands on a governed doctype under the agent boundary without a token whose claims re-derive from the document itself | §2.2 deny rule + §1 recompute |
| I2 | Tokens exist only as output of the approval-gated execute path — no public mint, no caller-supplied mint input | §3.1 + `app.py:3216-3295` |
| I3 | A token is consumed exactly once, atomically with the write that uses it; a rolled-back write never consumes | §2.3 registry-in-txn |
| I4 | The bearer never persists — only `sha256(token)` touches storage; logs carry claim-ids, never token or secret | §3.5 |
| I5 | Business content is bound by doc-side recompute (canonical form v1), never by stamp assertion | §1.1-1.3 |
| I6 | The guard composes with DocPerm: it can only deny, never widen | §6 permission-confusion answer |
| I7 | Fail-closed on absent key material, absent registry, absent kernel | §2.5.2/.6, §6 G30/G31/G47 |
| I8 | Writes outside the stated boundary stay ungoverned by design — documented, not silently missed | §0.3 + §9 |
| I9 | Least-privilege: the write principal holds exactly one write-capable grant; the read principal holds zero | §4 |
| I10 | Ordinary ERP use is unimpeded; post-seal mutation is detected drift, never silently attested | §3.6 |
| I11 | A token attests exactly one document: covered fields equal the approved digest AND restricted fields carry no caller-set values — there is no unhashed business field a bearer can authorize | §1.5 field policy |
| I12 | The consumed-flag dedupes consumption only; same-txn re-entry re-verifies the original digest — nothing inside a transaction can mutate after approval | §2.3/§2.5.6 |
| I13 | Every write on a stamped doc carries an authority class — token (agent) or audited human override (non-agent); stamps are immutable for humans, and no lane silently attests a post-seal edit | §2.2/§3.6 |

## 8. What stays unchanged

| Layer | Posture | Evidence |
|---|---|---|
| DocPerm deny set | `submit/cancel/amend/delete/share/export/import/select/if_owner = 0` untouched | `fixtures.py:80-96`; threat model D1–D3 |
| Read contracts (A4a) | `permission_query_conditions` still commented read-side stub; no list/get changes; FAC set covered per §4.4 | `hooks.py:14-17`; `authorization.py` `name_in_scope` |
| Meta-doctype denial | no `EWCP Write` grants on meta doctypes | D4 (`Supplier, Item, User, Comment, Company, GL Entry, Role, User Permission`) |
| Auth boundary | token-pair auth, Guest deny | D5/D6 |
| Audit stamps | `ewcp_idempotency_key` unique anchor + payload_hash/requester/approved_by/workrun_id — evidence join; `ewcp_write_token_id` adds the consumed-token correlation | `fixtures.py:26-77`, `idempotency.py:27-32`, `spec.py:131-199` (`evidence_join` incl. `obs_wid == stamped_wid`) |
| Kernel approval gate | `verify_executable` semantics untouched — token mints *after* it | `proposed_action.py:489-555`, `app.py:3248` |
| Exactly-once reconcile | `lookup`-before-retry, `unknown` label, `defect` on missing anchors | `write_dispatch.py:325-469`, `spec.py:70-95` |
| Seal machinery | manifest HMAC under `EWCP_SEAL_KEY` — the token reuses the precedent, doesn't alter it. Post-seal the manifest is byte-immutable: human edits never reseal, never get attested — drift is a separate observable (§3.6) | `evidence.py:58-140` |
| `external_write` admission | `EWCP_EXTERNAL_WRITE_ALLOWLIST` founder gate — stays empty through S5 | `outcome.py:68-77`, `app.py:450-456,:535-537` |

## 9. Residual risks (explicit)

- **SI/PI/JE/PE and other Accounts-User lanes** close by §4 principal
  split, not by the guard. Until §4.5.3 lands they remain open (the
  guard covers governed doctypes only). Interim mitigation: the split
  ships before/independently of the token workstream.
- **Non-governed doctypes** under future principals: any new write
  verb/doctype pair requires a `GOVERNED_DOCTYPES` entry + contract —
  the registry pattern covers them, but nothing is invented here.
- **`bench console`/operator writes, direct `db_set`/`db.sql`, and
  whitelisted stock methods reaching PO through non-hook paths** —
  §0.3 boundary; the pinned-tree audit (§10) closes the last unknown
  before S5 arms.
- **Custom-DocPerm replica drift/bug** on the 5 replicated doctypes —
  a wrong replica strips human roles. Mitigated by migrate-time
  regeneration + post-install coverage assertion (§4.3); still a new
  failure class to watch.
- **Token theft in-flight** — bounded to DoS-on-that-write (§3.5.3);
  not an impersonation risk because claims bind content+site+tenant.
- **Post-seal human edits** — detected AND attributed in v1 via the
  §3.6 override lane (audit event per edit + `post_seal_mutation`
  probe verdict); prevention would need UP tightening or workflow
  gates — listed, not decided.
- **Derivation-integrity (§1.5 `RESTRICTED_DERIVED`)** — the derived
  class trusts that each listed field's server-side derivation reads
  only bound inputs + master data the agent cannot write (post-split
  the write principal holds zero grants on Item/UOM Conversion/Price
  List/Pricing Rule/Buying Settings — §4.2). An attacker with
  master-data write access (e.g. a human principal editing Item
  defaults) could move a derived value without touching the doc —
  ordinary ERP territory, visible to the drift probe as unattributed
  drift. The §10 audit pins each derivation at impl; any field that
  consumes an unbound caller input moves to `RESTRICTED_ABSENT`.
- **Human-override trust shape** — the lane trusts every non-`EWCP
  Write` write-capable principal to be a human (§3.6). Granting the
  role to a service account, or adding a second non-human write
  principal, re-opens an unaudited lane — deployment rules in §3.6 /
  §11, not enforced by the guard.
- **Fallback mode (§2.6)** adds kernel availability as a write-path
  dependency — only if shared-secret provisioning is rejected.
- **Audit mode is not remediation** — explicitly per B5; S6 evidence
  is the only PASS signal.

## 10. Held assumptions / unverified

- `doc_events` handler signature `(doc, method)` and `validate`
  firing on both insert and save paths — VERIFIED at
  `document.py:439-528,:560-595,:1394-1424` (this revision re-read the
  pinned tree; removed from the old assumptions list).
- `frappe.rename_doc` routes around `save()` — VERIFIED: `before_rename`
  hook at `rename_doc.py:155`, the name write is a direct
  `frappe.qb.update` at `:320` — `before_rename` deny is required
  (design already subscribes it).
- Whether a second whitelisted method exists that writes PO without
  `doc.insert()/save()` (stock `db.set_value`/`db_set` inside
  whitelisted methods) — **open impl audit**: grep the pinned
  `erpnext@7474d9e` tree for PO-targeting `set_value`/`db_set` call
  sites reachable via `@frappe.whitelist` methods. Gate: must complete
  before S5 (§9).
- `queue_submission` executes under the enqueuing user's session —
  G23/G34 assume the v16 job-user contract; verify at impl.
- Whether `uom`/`warehouse`/`conversion_rate` derivation happens at
  `insert` (before `db_insert`) or `on_update`-later — the §1.2
  contract rule makes this moot by requiring explicit fields, but the
  impl test should pin WHERE derivation fires to keep the canonical
  projection honest.
- `Decimal(str(v)).normalize()` edge cases beyond the tested set
  (very large/precise rates, scientific-notation input on the wire —
  wire strings are decimal-strings already per
  `proposed_action.py:135-139`; pin a fuzz vector at impl).
- Whether Frappe `frappe.conf` JSON-map site_config values parse as
  expected for the keyring (`ewcp_write_token_keys`) — impl-verified
  (`site_config` accepts JSON; the precedent is `EWCP_TENANT_KEYS`'s
  comma/JSON forms at `app.py:436-439` kernel-side, not site-side).
- `doc.flags` non-injectability — VERIFIED at the pinned tree:
  `flags` sits in `RESERVED_KEYWORDS` (`base_document.py`), so
  `doc.update()`/`doc.set()` skip it — neither
  `doc.flags.ewcp_write_token` (the bearer channel, §3.7.6) nor
  `doc.flags.ewcp_token_consumed` (§2.3) can be set over REST/RPC.
  Both are trustworthy server-side markers; neither is authority.
- **Derivation-integrity pin (§1.5 `RESTRICTED_DERIVED`)** — at impl,
  each derived-class field's ERPNext fill site must be located and
  confirmed to read only bound inputs + agent-unwritable master data
  (e.g. `conversion_factor` ← UOM Conversion keyed by
  `item_code`+`uom`; `expense_account`/`cost_center` ← Item/Company
  defaults; `price_list_rate`/`plc_conversion_rate` ← the bound
  `buying_price_list` constant). Any field found to consume an
  unbound caller input moves to `RESTRICTED_ABSENT`.
- **No auto-fill into `RESTRICTED_ABSENT`** — a Buying Settings /
  `Purchase Taxes and Charges` template default that populates
  `taxes` (or any other restricted-absent field) during `validate`
  would deny EVERY legit write at the §1.5 recheck. The boot
  assertion (§3.7.8) must prove no such default exists on governed
  companies — or the deployment config is fixed before S5.

## 11. Founder decision checklist

1. **Shared-secret boundary** — approve `EWCP_ERP_WRITE_TOKEN_SECRET`
   (kernel) ↔ `ewcp_write_token_keys` (`site_config.json`) provisioning
   per site, or reject shared secrets on customer ERP → fallback §2.6
   (kernel verify endpoint + kernel-held service credential).
2. **v1 governed scope** — `GOVERNED_DOCTYPES = {"Purchase Order"}`.
3. **Deny-all-updates posture** — agent cannot mutate governed docs
   at all until update verbs ship (G3–G5, G8–G9).
4. **Rollout** — S1–S6 order in §5, incl. "external writes stay OFF
   until S6 evidence" and audit-flag lifecycle (audit is staging, not
   standing bypass).
5. **New ERP objects** — `ewcp_write_token_id` custom field + `EWCP
   Write Guard Token` DocType + `EWCP Read` role + Custom-DocPerm
   replicas on {Customer, Supplier, Item, Company, Sales Invoice} +
   `EWCP Read` row on PO + `EWCP Read` appended to the AR report.
6. **Contract change** — `uom`, `warehouse`, `conversion_rate`
   required-explicit in the governed-write payload (§1.2;
   `CONTRACT_VERSION` bump). Rejecting it weakens binding: derivable
   fields leave the hash.
7. **Principal split** — retire `Accounts User` on the agent user;
   provision `ewcp-read@` (`Auditor`+`EWCP Read`) + `ewcp-write@`
   (`EWCP Write` only) + dual credential pairs; accept the 57-doctype
   Accounts-User audit (§4.1) as the thing being removed.
8. **Registry visibility** — `EWCP Write Guard Token` readable by
   System Manager only (matches privileged-detection posture, V1).
9. **Post-seal drift semantics** — as-of-seal attestation +
   detect-only probe in v1 (§3.6); decide if prevention is ever
   required later.
10. **Field-policy lists (rev.3)** — approve the `RESTRICTED_ABSENT` /
    `RESTRICTED_DERIVED` field sets per §1.5 (enumerated on the pinned
    PO/PO-Item schemas). Approving means accepting the §10 pins:
    derivation reads bound inputs only, and no auto-fill default may
    populate a restricted-absent field on governed companies.
11. **Human-override lane (rev.3)** — approve the §3.6 authority
    split: non-`EWCP Write` principals with PO DocPerm are trusted as
    humans (stamp-immutable, audit-evented, drift-flagged — not
    denied). Deployment rules it depends on: never grant `EWCP Write`
    to a human user, never add a second write-capable non-human
    principal without re-reviewing this lane.
12. **New audit object (rev.3)** — `EWCP Write Guard Event` DocType
    (append-only, System-Manager read) joining human overrides to
    drift probes (§3.6).
