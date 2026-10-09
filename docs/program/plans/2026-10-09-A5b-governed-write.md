# Stage Plan — WP-A5b: Minimal governed write — draft Purchase Order (GP-03)

- **Package:** WP-A5b (`docs/program/MASTER_EXECUTION_PLAN.md` §3 — "Minimal governed write: draft Purchase Order"). This is the **contract/spec phase** — docs only, no implementation.
- **Status:** draft, review-gated per master plan §7.1 (stage plan precedes implementation across a trust boundary).
- **Base:** `main` @ `c145477` (merge of #122). Kernel anchors verified against this HEAD.
- **External pins verified on this box (2026-10-09):**

| Tree | Ref | Commit | Notes |
|---|---|---|---|
| `hoangtien07/erpnext` (upstream mirror) | `release/erp-v16.x` / `version-16` | `7474d9e` | v16.50.0 — ERPNext app tree only (no frappe framework inside) |
| `frappe/frappe` (not org-forked; upstream clone) | `version-16` | `6b450a1` | v16.51.0 — same pin the A4a read contract used |
| `hoangtien07/erp-enterprise-app` | `main` | `697415c` | bridge home |
| `hoangtien07/erp-platform-deploy` | `main` | `9f04be2` | G1′ local Docker site (seeds `ewcp-dev.localhost`) |

- **Owner of this plan:** scoped worker session; implementation owner = kernel lane + ERP-app lane (Devin), review = founder.
- **Sibling docs:** read contract `erp-enterprise-app/docs/A4A_READ_CONTRACT.md` (pinned source anchors + FAC F1–F10) and `docs/A4A_RUNTIME_EVIDENCE.md` (verified runtime corrections on G1′). This plan does not re-derive the read surface; write claims below cite the write path specifically.

## 0. Goal & scope

Give EWCP **one governed path to create a draft Purchase Order in ERPNext** — proposed, approved, executed, and proven — such that:

- no write reaches ERP without an authenticated approval bound to the exact payload hash;
- a retried or replayed write can never create a second PO;
- a timeout never produces an unaccounted write;
- the created document is a **draft only** — nothing is submitted, cancelled, amended, or paid;
- every write carries an ERP record ID + kernel evidence chain (requester → approver → payload → PO name → manifest).

Out of scope: submit/cancel/amend flows, real (non-draft) writes, payments, production G1 deployment, per-user ERP delegation (tracked gap, §3).

---

## 1. Verified write-path surface (anchor inventory)

### 1.1 Frappe write pipeline — `frappe/frappe` @ `6b450a1`

| Fact | Anchor | Behavior that matters to A5b |
|---|---|---|
| Request txn boundary | `frappe/app.py:458-468` (`sync_database`) | commit only when `request.method in UNSAFE_HTTP_METHODS` or `flags.commit`; else `rollback(chain=True)` — a POST whitelisted method commits **once at request end** |
| Exception → rollback | `frappe/app.py:181-184` | exception in dispatch → `db.rollback(chain=True)` — any throw inside the bridge method atomically undoes all inserts of that request |
| Whitelisted dispatch | `frappe/handler.py:66-84` (`execute_cmd`) | `is_whitelisted` + `is_valid_http_method` then `frappe.call(method, **form_dict)` |
| Whitelist gate | `frappe/__init__.py:439-473` (`whitelist`) | default methods `GET/POST/PUT/DELETE` — the bridge narrows to `methods=["POST"]`; `allow_guest` is opt-in only (F9) |
| Method-not-whitelisted | `frappe/__init__.py:479-495` (`is_whitelisted`) | `PermissionError` (→403) unless registered; guests also need `guest_methods` |
| Per-method HTTP check | `frappe/handler.py:100-110` (`is_valid_http_method`) | `frappe.throw_permission_error()` on wrong verb |
| Arg binding | `frappe/__init__.py:1143-1151` (`call` → `get_newargs` :1171+) | **kwargs not in the function signature are silently dropped** — stray injected args (`ignore_permissions`, `docstatus`, `run_method`) cannot reach a module-level whitelisted method |
| Arg type coercion | `frappe/utils/typing_validations.py:25` (`validate_argument_types`) | whitelisted fn args are pydantic-coerced from type annotations at request time (wired inside `whitelist()` at `__init__.py:465`) |
| `insert()` flow | `frappe/model/document.py:439-528` | order: `check_permission("create")` :473 → `before_insert` :477 → `set_new_name` :478 → `run_before_save_methods()` :483 → `_validate()` :484 → `db_insert()` :495 → children `db_insert()` :498-499 → `after_insert` :502 → `run_post_save_methods()` :507 |
| Hook set — save | `document.py:1394-1424` (`run_before_save_methods`) + `:1448-1480` (`run_post_save_methods`) | draft save fires `before_validate` → `validate` → `before_save` → `on_update` (+ `save_version`, `on_change`) |
| `_validate()` | `document.py:829-860` | mandatory fields, data/select validation, non-negative, length, workflow, sanitize — runs on **draft** insert, not only on submit |
| `_save()` on existing doc | `document.py:561-618` | `check_permission("write", "save")` :584; `__islocal`/no name → routes to `insert()` :578 |
| `submit()` | `document.py:1330-1353` | `@frappe.whitelist()` method — `docstatus=SUBMITTED` then `save()`; draft-only contract never calls it |
| `DocStatus` | `frappe/model/docstatus.py:5-35` | `DRAFT=0`, `SUBMITTED=1`, `CANCELLED=2` (`:31-35`) |
| Doc-method dispatch | `frappe/api/v1.py:115-128` (`execute_doc_method`) | `doc.is_whitelisted(method)` required; GET→`check_permission("read")`, POST→`check_permission("write")`; **kwargs from form_dict pass through unfiltered** (`run_method` `document.py:1247-1267`) — a reason the bridge exposes a module-level function, not a doc method |
| `has_permission` | `frappe/permissions.py:81-219` | `Administrator` short-circuit :107-109; `submit` denied on non-submittable doctypes :155-156, :250-251; ptypes incl. `create`/`submit`/`cancel`/`amend` (`:17-21`); `has_user_permission(doc)` at `:266` inside `get_doc_permissions` :229 |
| User Permission on writes | `frappe/permissions.py:353-477` | STEP 2 `check_user_permission_on_link_fields` (:418-477): every Link field's value (incl. on the **unsaved** doc) is matched against the user's UP allowlist — `UP Company→A` denies `insert` with `company=B` before the row exists |
| Unique enforcement | `frappe/model/base_document.py:728-799` (`db_insert`) | PK collision → `DuplicateEntryError` (:784-793); unique-index collision → `is_unique_key_violation` → `UniqueValidationError` (:795-797, `:857-870`) |
| Custom-field unique index | `frappe/database/mariadb/schema.py:85` | `ADD UNIQUE INDEX` emitted for `unique` DocFields; `frappe/database/schema.py:182` refuses marking a field unique when existing values are non-unique (fresh PO table on G1′ — safe) |
| Naming | `document.py:732` → `frappe/model/naming.py:141` (`set_new_name`), `:271` (`make_autoname`) | series-generated names — PO name is server-assigned, not caller-controllable |
| ERP audit identity | `document.py:799` (`set_user_and_timestamp`); `base_document.py:753-755` | `owner`/`modified_by` = `frappe.session.user` — **the ERP service account**, never the EWCP requester; human identity must ride in stamped fields + kernel evidence |
| Exception→HTTP map | `frappe/exceptions.py` | `PermissionError`→403 (:41), `DoesNotExistError`→404 (:45), `AuthenticationError`→401 (:33), `NameError`/`DuplicateEntryError`→409 (:56, :106), `UniqueValidationError`→417 via `ValidationError` (:25, :194) |
| `commit`/`rollback` | `frappe/database/database.py:1176-1213` | `commit(chain=True)` = SQL `COMMIT AND CHAIN` — a mid-request `frappe.db.commit()` really commits; contract forbids it inside the bridge method |
| Read-back primitive | `frappe/database/database.py:1250` (`db.exists`), `document.py:103` (`frappe.get_doc`) | post-timeout reconcile reads by the stable key |
| Permission-error HTTP | `frappe/app.py:386-424` (`handle_exception`) | maps exception `http_status_code` to response; also rolls back on exception (:181-184) |

### 1.2 ERPNext `Purchase Order` facts — `erpnext` @ `7474d9e`

| Fact | Anchor | Consequence |
|---|---|---|
| Submittable | `erpnext/buying/doctype/purchase_order/purchase_order.json` (`is_submittable:1`) | `insert()` alone yields `docstatus=0` draft; submission is a separate `doc.submit()` — never invoked by the bridge |
| Stock perms | same `.json` `permissions` | `Stock User`: read/report only. `Purchase User` + `Purchase Manager`: create/write/submit/cancel/amend/delete/email/print/share; `Purchase Manager` also permlevel 1 — **no stock role is "create+write but not submit"**; a custom `EWCP Write` role is required for the draft-only guarantee (§4.4) |
| Reqd fields | same `.json` `reqd` | `naming_series`, `supplier`, `company`, `transaction_date`, `currency`, `conversion_rate`, `items`, `status` — the bridge must supply/derive all of them |
| Autoname | same `.json` `autoname` = `naming_series:`, field options `PUR-ORD-.YYYY.-` | names are server-assigned (`PUR-ORD-2026-NNNNN`) — caller cannot dictate `name`; idempotency anchor must be a field, not the PK |
| No unique fields | same `.json` (no `unique` DocField) | the idempotency key needs a custom `unique` field or a dedicated record DocType (§5) |
| `PurchaseOrder.validate` | `purchase_order.py:202-235` | runs on **draft** insert: `set_status`, `validate_supplier`, `validate_schedule_date`, `validate_for_items`, `validate_with_previous_doc`, `validate_for_subcontracting`, `validate_minimum_order_qty`, `validate_against_blanket_order`, `validate_inter_company_party` — business rules are enforced even at draft |
| `PurchaseOrder.on_submit` | `purchase_order.py:480-505` | the real side effects live here: `update_prevdoc_status`, `update_requested_qty`, `update_ordered_qty`, `validate_budget`, `Authorization Control.validate_approving_authority`, `update_blanket_order`, `update_linked_doc`, `auto_create_subcontracting_order` — **none of these run on draft insert** |
| `PurchaseOrder.on_cancel` | `purchase_order.py:507-544` | reverses the above; not reachable from the bridge |
| Controller chain | `buying_controller.py:37` (`BuyingController.validate` → `stock_controller.py:107` → `accounts_controller`) | item/tax/accounting validations execute inside the same request txn — a business-rule throw aborts the whole insert atomically |
| Child table | `purchase_order.json` `items` → `Purchase Order Item` | child rows insert in the same `insert()` txn (`document.py:498-499`) |

### 1.3 Generic write surfaces the contract must NOT use (verified)

These whitelisted/REST surfaces can all create or mutate docs if the principal has the role perms — the bridge method is the **only** sanctioned write route; the rest are denied by role design (§4.4), not by routing convention:

| Surface | Anchor | Why excluded |
|---|---|---|
| `POST /api/resource/<dt>` | `frappe/api/v1.py:44-47` (`create_doc` → `new_doc(**data).insert()`) | caller controls every field incl. `docstatus` — bypasses ProposedAction binding |
| `PUT /api/resource/<dt>/<name>` | `v1.py:50-64` (`update_doc`) | mutation path; out of scope |
| `frappe.client.insert` / `insert_many` | `frappe/client.py:219-243` | generic whitelisted insert |
| `frappe.client.save` | `client.py:245-258` | generic save |
| `frappe.client.submit` / `cancel` / `delete` | `client.py:270-296` | **draft-only contract requires these be denied by role** (`submit` ptype check) |
| `frappe.desk.form.save.savedocs` | `frappe/desk/form/save.py:15-52` | `action` maps straight to `docstatus` (:33-38) — a Submit action would submit through a single call |
| `POST /api/resource/<dt>/<name>` doc-method | `v1.py:115-128` | `doc.submit` is a whitelisted doc method (`document.py:1350`) — reachable only with `write` perm, but the contract denies it anyway via response surface |

### 1.4 Kernel-side anchors — `enterprise-work-control-plane` @ `c145477`

| Mechanism | Anchor | Contract semantics to reuse |
|---|---|---|
| Side-effect gate | `src/ewcp/kernel/outcome.py:70-73` (`SIDE_EFFECT_CLASSES`, `SIDE_EFFECT_DENIED={"external_write"}`) + `:285-292` (`register()` rejects with "not invocable in A5a — externally write-capable capabilities stay unregistered until the founder-gated A5b unlock") | The literal unlock seam A5b must flip (§7) |
| Canonical request fingerprint | `src/ewcp/api/app.py:226-251` (`_request_fingerprint` sha256 over canonical fields+file hashes; `:223` `_FINGERPRINT_EXCLUDED_FIELDS`) | The `payload_hash` binding precedent (§2) |
| Idempotent replay + payload-mismatch conflict | `app.py:1902-2083` (invoke path: `Idempotency-Key` replay + fingerprint compare → `409 idempotency_payload_mismatch`) | Transport-level idempotency shape (§5.3) |
| Actor binding | `app.py:825-863` (`_actor`, #108): `X-Ewcp-Actor` → `<actor>@tenant:<tenant>`; body `decided_by` is display label only | Requester/approver principal shape (§3) |
| Decision machinery | `models.py:317-365` (`HumanDecision`: `workrun_id`, `kind`, `decision_id`, `decided_by`, `answer`, timestamps — **no payload-hash field**); `app.py:2447` `POST /workruns/{id}/decisions` | The human-decision binding gap A5b adds (§2.3) |
| Trust-level honesty precedent | `app.py:2770-2800` (`accept_outcome` docstring: `tenant:<t>` / `user:<u>@tenant:<t>` / `policy:`/`dev:` — "Genuine human-identity acceptance (end-user auth + delegation) is NOT implemented — deferred to the product identity work tracked for A3/A5"; same note on CpAO at `:2314`) | The delegated-identity gap — approver today is a trusted-channel assertion, not verified end-user auth (§3.2) |
| Reserved-ctx strip | `app.py:154-159` (`_INVOKE_CTX_STRIP` = `_KERNEL_CTX_KEYS` ∪ invoke fields) | Authority-field stripping precedent — `ProposedAction` fields join the strip set |
| Invoke correlation | `app.py:1978-2054` (`invocation_id`/`execution_run_id` intake), `:1015-1016` (`_run_view` echo) | Write invocations reuse the same correlation triple |
| `read_only` capability precedent | `src/ewcp/outcomes/erp_reads/spec.py:281` (`side_effect_class="read_only"`) | The sibling class; `external_write` is the new one |
| Descriptor surfaces class | `src/ewcp/capability/descriptor.py:152` | Consumers can distinguish read vs write capabilities already |
| Write serialization precedent | `kernel/gateway.py:156-199` (`write_guard` keyed locks) | In-kernel serialization exists for workspace writes; ERP-level exactly-once is the DB unique index, not this lock (§5) |

### 1.5 Deploy + bridge state — `erp-platform-deploy` @ `9f04be2`, `erp-enterprise-app` @ `697415c`

| Fact | Anchor | Consequence |
|---|---|---|
| Scoped principal | `erp-platform-deploy/scripts/seed_dev.py:240,:248` | `ewcp-agent@ewcp.dev` = **Accounts User role only** — has NO `create`/`write` on Purchase Order today (§1.2 perm matrix). A5b runtime needs a seed change (add a write-capable role) |
| User Permissions | `seed_dev.py:261-272` | `Company→A` + `Customer→A1` with `apply_to_all_doctypes`; `apply_strict_user_permissions=1` — company-scope on the write path is already configured; PO `supplier`/`item_code`/etc. link fields have no UP records, so only `company` (+ `customer` on drop-ship field) scopes writes |
| Bridge stubs | `erp-enterprise-app/erp_enterprise_app/integrations/ewcp_bridge/{__init__,authorization,idempotency}.py` | `write.py` does not exist yet — the candidate path is free; `hooks.py:10` has a commented `permission_query_conditions` stub (read-side hook, not needed for write) |
| Stack | `docker-compose.yml` (project `ewcp-erp-dev`, site `ewcp-dev.localhost`, `http://localhost:8080`) | MariaDB-backed G1′ dev site — the only target the A5b runtime proof can run on |

### 1.6 Findings → gaps the contract must close

1. **No `ProposedAction` exists** — the kernel has decisions (`HumanDecision`) but nothing that binds an approval to a payload hash. `HumanDecision` has no payload field (`models.py:317-365`).
2. **No write principal** — the seeded G1′ user can't create POs (Accounts User only); and no stock role is draft-only anyway.
3. **No write-side idempotency anchor in ERP** — PO has no unique field; an anchor must be deployed.
4. **`external_write` is registered-but-denied** — `register()` rejects it unconditionally (`outcome.py:285-292`); A5b is where the founder-gated unlock lands.
5. **Approval ≠ verified identity** — `X-Ewcp-Actor` is a trusted-channel assertion (documented at `app.py:2770-2800`); adequate for G1′ demo, insufficient for the C05 production gate — say so, don't paper over it.
6. **`UNKNOWN` is unrepresentable** — kernel statuses have no ambiguity state for "write may or may not have landed"; the contract defines the reconcile protocol instead of a new status (§6).

---

## 2. `ProposedAction` canonical payload schema + hash binding

### 2.1 Schema (contract-level, `proposed_action.version = "1"`)

| Field | Type | Binding |
|---|---|---|
| `version` | `"1"` | contract version; mismatch → reject like A5a `unsupported_version` |
| `action_type` | `"erp.draft_po"` | the only value admitted in A5b (enum, single member) |
| `capability_id` | `"pack:erp_write_po"` | must match a registered `external_write` spec |
| `method` | `"create_draft_po"` | literal — the only whitelisted bridge method (§4) |
| `tenant_id` | str | must equal auth tenant (`tenant_mismatch` precedent `app.py:2885-2893`) |
| `company` | str | ERP `Company` name; independently re-checked against ERP-side UP at execute time (§4.3) |
| `supplier` | str | ERP `Supplier` name |
| `items` | array[{`item_code`, `qty`, `uom`?, `rate`, `schedule_date`?, `warehouse`?}] | bounded allowlist of PO item fields; `qty > 0`, `rate >= 0` |
| `currency` | str (ISO 4217) | drives `conversion_rate` derivation ERP-side |
| `transaction_date` | `YYYY-MM-DD` | PO reqd field |
| `source_refs` | {`workrun_id`, `invocation_id`, `execution_run_id`, `source_doc_ids`[]} | provenance join — the GP-02 read evidence rows this write derived from |
| `requester` | principal str | `user:<u>@tenant:<t>` (§3) |
| `permission_policy` | {`role`: `"EWCP Write"`, `user_permissions`: {`Company`: [names]}, `strict_user_permissions`: true} | the declared expectation the ERP principal must satisfy; verified at execute time, not trusted |
| `idempotency_key` | str (uuid4-hex or sha256-derived, ≤140 chars) | the stable dedupe key — §5 |
| `expires_at` | unix ts | approval expiry — past this, the ProposedAction is dead even if approved (§8 row 8) |
| `payload_hash` | str | `sha256` over canonical JSON of all fields **above** (see §2.2) |
| `decision` | {`decision_id`, `approved_by`, `approved_at`, `payload_hash`} | **not hashed** — filled by the approval step; the value it stores for `payload_hash` must equal the computed hash (§2.3) |

### 2.2 Canonical hash

`payload_hash = sha256(json.dumps(canonical_payload, sort_keys=True, separators=(",",":"), ensure_ascii=False))` where `canonical_payload` is every field in §2.1 except `payload_hash` itself and `decision`. Canonicalization rules follow the `_request_fingerprint` precedent (`app.py:226-251`): sorted keys, compact separators, arrays preserved in order (items are order-significant), no whitespace. The hash is computed once at proposal time by the kernel and stored; it is **never** recomputed from caller text at execute time — execution recomputes it from the stored payload and compares to `decision.payload_hash`. **[giả định — canonicalization must tolerate float/int JSON coercion; spec pins `qty`/`rate` as decimal-string transport to remove ambiguity]**

### 2.3 Approval for H invalid for H′

`HumanDecision` today carries no payload field (`models.py:317-365`). A5b adds the binding without a schema migration:

- At proposal, the kernel stores the `ProposedAction` in `task.context["proposed_action"]` (kernel-reserved subtree — added to `_INVOKE_CTX_STRIP`, `app.py:154-159`) and posts a `HumanDecision` (kind `approval`) whose `prompt` includes the human-readable diff **and** the `payload_hash` it covers.
- New optional column/field on the decision record (or `context`-stamped association — checklist decision): `decision.payload_hash = H` recorded when the decision is created.
- At `POST /workruns/{id}/decisions` with `answer=approve`, the kernel binds `decided_by` (authenticated principal via `_actor`, `app.py:825-863`) to that decision id — **the approval references decision_id, which references H**.
- At execution, before any ERP call: recompute `H′ = hash(stored payload)`; require `H′ == decision.payload_hash`. Any post-approval mutation (by prompt injection, a second agent turn, or direct context tamper) → mismatch → `proposal_hash_mismatch` reject; **no ERP call is made**. This is the "approval for H invalid for H′" property.
- Precedent exists: the invoke path already binds `Idempotency-Key` replays to a payload fingerprint (`app.py:2044-2083`).

**Rejected alternative:** signing the payload (HMAC keyed by tenant). Over-engineering for the threat model — the threat is mutation between approval and execution inside kernel state, not wire tampering; a stored-hash compare closes it. Revisit if the ProposedAction ever crosses a non-kernel boundary. **[suy luận]**

---

## 3. Trusted actor model

### 3.1 Three distinct principals

| Principal | Identity | How established | What ERP/audit sees |
|---|---|---|---|
| **Requester** | `user:<u>@tenant:<t>` | product user id → `X-Ewcp-Actor` header → `_actor` (`app.py:825-863`) | stamped into `ProposedAction.requester` + PO custom field `ewcp_requester` + kernel evidence |
| **Approver** | `user:<a>@tenant:<t>` (may = requester on G1′ policy) | `decided_by` recorded by the decisions endpoint — authenticated principal, never body text (`app.py:825-863`, `DecisionIn` `app.py:256-258`) | stamped into `decision.approved_by` + PO custom field `ewcp_approved_by` + kernel evidence |
| **ERP execution principal** | `ewcp-agent@ewcp.dev` (service account, token auth) | `Authorization: token key:secret` → `auth.py:695-745` (A4a §3.1 verified); `frappe.session.user` for the whole request | PO `owner`/`modified_by` (`base_document.py:753-755`) — ERP's own audit fields name the service account, **not** the humans |

The product→kernel hop binds requester/approver via `X-Ewcp-Actor`; the kernel→ERP hop binds **the service account** — there is no per-user ERP identity. Requester/approver live in the payload + stamped PO fields + kernel manifest; they are never `frappe.session.user`.

### 3.2 The delegated-identity gap — stated plainly

`X-Ewcp-Actor` is a **trusted-channel assertion**: the tenant-key holder claims a user id and the kernel records it (`app.py:825-863`). It is not end-user-verified auth — the kernel itself documents this exact caveat at `app.py:2770-2800` ("trusted-channel assertion, not end-user-verified auth … deferred to the product identity work tracked for A3/A5"). **A5b inherits this limitation:** on G1′ a malicious or compromised product peer could assert any `user:` identity. The contract accepts this for the demo scope (C05 default: "demo-only draft PO under scoped test identity") and lists it as a founder question (§12) — production writes require the delegated-identity work (per-user tokens or signed assertions), which is a separate package, not silently assumed here.

### 3.3 Authority rules enforced by the contract

- **Requester ≠ authority:** nothing the requester supplies is executed; only a stored `ProposedAction` + bound approval reaches the bridge.
- **Approver role check is policy, not mechanism:** kernel-side role/allowlist for "who may approve writes" is a C05 decision (§12 Q1); the mechanism records the authenticated approver principal either way.
- **ERP principal is a fixed machine identity:** the ProposedAction's `permission_policy` declares the expected role+UP; the bridge method verifies actual perms at execute time (§4.3) — a policy declaration can't widen ERP rights.
- **Expiry:** `expires_at` is checked at approval and again at execution; a stale ProposedAction dies even after approval.

---

## 4. Whitelisted Frappe server method spec — `erp_enterprise_app.integrations.ewcp_bridge.write.create_draft_po`

### 4.1 Shape

```python
@frappe.whitelist(methods=["POST"])
def create_draft_po(payload: dict) -> dict:
```

- Module-level function (not a doc method): `execute_cmd` calls `frappe.call(method, **form_dict)` (`handler.py:84`) → `get_newargs` **drops every kwarg not in the signature** (`__init__.py:1143-1171`). Injected `ignore_permissions`, `docstatus`, `run_method`, `_action` arguments never reach the function.
- `methods=["POST"]` narrows the default `GET/POST/PUT/DELETE` (`__init__.py:454-456`); a GET → `throw_permission_error` (`handler.py:100-110`) and would have rolled back anyway (`app.py:465-468`).
- Never `allow_guest` (`__init__.py:439-473`; F9 verified: guest → 403).
- `payload: dict` annotation → `validate_argument_types` coercion at request time (`typing_validations.py:25`).
- Return: `{po_name, docstatus, ewcp_idempotency_key, company, grand_total, replayed: bool}` — a read-back of the stored row, never the request echo.

### 4.2 Input validation (before any doc object exists)

1. `payload` decoded and validated against the §2.1 item/company/supplier/currency schema — **allowlist, not passthrough**: only schema fields are read; everything else is ignored (and logged for audit).
2. `doctype` is a server constant `"Purchase Order"` — it is not a payload field at all.
3. `items` non-empty, bounded length (≤ 100 rows [giả định]); each row restricted to the allowed field set.
4. `expires_at`/`idempotency_key`/`payload_hash`/`requester`/`approved_by` are validated for presence and shape — they stamp the PO's custom fields.
5. All Link values (`company`, `supplier`, `items.item_code`, `warehouse`) resolved via `frappe.db.exists` — a nonexistent value fails fast as `not_found`, before `insert()`'s own `LinkValidationError` (`exceptions.py:154`).

### 4.3 Transaction-scope permission checks (independent of declared text)

Inside the method, before `insert()`:

1. `frappe.has_permission("Purchase Order", "create")` — role-level create on the doctype (`permissions.py:81-219`). Deny → `permission_denied`.
2. Construct the doc via `frappe.new_doc("Purchase Order", **allowed_fields)` (`document.py:2257-2276`) — fields copied individually from the validated schema, never `doc.update(payload)`.
3. `doc.insert()` **without** `ignore_permissions` — its internal `check_permission("create")` (`document.py:473`) re-runs role + `has_user_permission` on every link field (`permissions.py:353-477`): a `company=B` PO under `UP Company→A` throws `PermissionError` → 403 → request rollback (`app.py:181-184`). This is the "check independently of user-declared text" property — the declared `company` is verified by ERP's own UP machinery, not by comparing strings.
4. `permission_policy` from the ProposedAction is **verified, not trusted**: the method asserts `frappe.session.user` has the declared role and the effective UP set covers the declared Company allowlist before inserting. Mismatch → `policy_violation`, no write.

### 4.4 Draft-only guarantee — enforced at three layers

1. **Code:** the method calls `doc.insert()` and returns; it contains no `submit()`/`save()`/`db_set("docstatus")` path and no `frappe.db.commit()` — the request txn commits once at `sync_database` (`app.py:461-468`) or rolls back on any throw (`app.py:181-184`).
2. **Role:** the execution principal gets a custom role (working name `EWCP Write`) with **only** `create`+`write`+`read` on `Purchase Order` — no `submit`/`cancel`/`amend`/`delete`/`share` flags (the JSON permission shape at `purchase_order.json` `permissions` shows per-ptype flags; `has_permission(ptype="submit")` at `permissions.py:155-156,:250-251` fails without the flag). Any caller reaching `frappe.client.submit` (`client.py:270`), `savedocs` Submit (`save.py:33-38`), `execute_doc_method` `doc.submit` (`v1.py:115-128`) → 403.
3. **Audit:** every returned PO is asserted `docstatus == 0` post-insert before the response is built; a nonzero docstatus is a defect alarm, not a response.

### 4.5 Atomicity

`insert()` performs parent `db_insert` + child `db_insert` + `after_insert` + post-save methods inside the single request txn (`document.py:495-507`). A business-rule throw anywhere (e.g. `validate_supplier`, `validate_for_items`, `validate_inter_company_party` — `purchase_order.py:202-235` — or `LinkValidationError`, `exceptions.py:154`) propagates → `handle_exception` → `db.rollback(chain=True)` (`app.py:181-184`): **no partial parent, no orphan child rows, no idempotency record.** The contract forbids mid-flow `frappe.db.commit()` (`database.py:1176` — `COMMIT AND CHAIN` would break atomicity and is lint-denied in bridge code).

---

## 5. Exactly-once — ERP-anchored idempotency

### 5.1 The anchor (primary design)

Two custom fields on `Purchase Order`, deployed as app fixtures of `erp_enterprise_app`:

| Field | Type | Properties |
|---|---|---|
| `ewcp_idempotency_key` | Data(140) | `unique: 1`, `set_only_once: 1`, `no_copy: 1`, `print_hide: 1` — MariaDB emits `ADD UNIQUE INDEX` (`mariadb/schema.py:85`) |
| `ewcp_payload_hash` | Data(64) | `set_only_once: 1`, `no_copy: 1` — stores the H the PO was created under |

(plus non-unique audit fields `ewcp_requester`, `ewcp_approved_by`, `ewcp_workrun_id` for evidence display)

**Why the unique field, not just a record:** the key lives *on the PO row itself* — the audit join `PO ↔ ProposedAction` is one field read; the DB index is the serialization point for the two-worker race (§8 row 2); `schema.py:182`'s "unique requires unique existing values" is safe because G1′'s PO table starts empty.

### 5.2 Write algorithm (inside `create_draft_po`, one request txn)

1. Pre-check: `frappe.get_list("Purchase Order", filters={"ewcp_idempotency_key": key}, fields=["name","ewcp_payload_hash"])` → if hit, compare hash: same → `200 {replayed: true, po_name}`; different → `409 idempotency_payload_mismatch`. (Fast path — skips a doomed insert.)
2. `doc.insert()` with the key + hash stamped → unique index enforces: concurrent duplicate → `UniqueValidationError` at `db_insert` (`base_document.py:795-797,:870`).
3. On `UniqueValidationError`/`DuplicateEntryError`: let the request txn roll back (`app.py:181-184`), then read back by key — the winner's PO — and compare `ewcp_payload_hash`: same → `200 replayed`; different → `409`. Both racers converge on the same answer; **exactly one PO exists.**
4. Success → return stored PO fields (read-back, not echo).

### 5.3 Layered semantics (don't confuse the two idempotencies)

| Layer | Mechanism | Scope |
|---|---|---|
| Kernel invoke transport | `Idempotency-Key` + fingerprint replay (`app.py:1902-2083`) | dedupes kernel-side retries *before* ERP is ever called |
| ERP row | `ewcp_idempotency_key` unique field (this §) | dedupes at the system of record — survives kernel retries, two workers, manual bridge calls |

The ERP-side key is the strong guarantee; the kernel key is the cheap guard. `ProposedAction.idempotency_key` is the same value at both layers (kernel forwards it), so a retry is the same logical write end-to-end.

### 5.4 Rejected alternatives

- **PO `name` as the key:** impossible — `autoname = naming_series:` `PUR-ORD-.YYYY.-` is server-generated (`purchase_order.json`); caller can't dictate it.
- **Dedicated `EWCP Idempotency` record DocType** (key unique + `po_name` + `payload_hash`): viable and more general across future write methods, but adds a second insert per write and a second DocType to deploy/govern; the unique-field design carries the same guarantees with the audit trail on the record itself. Revisit if A5b+ adds more write verbs. **[suy luận]**
- **App-level "check then insert" without a unique index:** racy by construction — two workers both pass the check. The DB unique index is the only correct serialization point; the pre-check (§5.2.1) is an optimization only.

---

## 6. `UNKNOWN` state contract

A transport timeout leaves the write's outcome ambiguous: the request may have committed before the connection died, or never arrived. The contract (per MEP F2: "`UNKNOWN`→lookup/read-back; exactly one draft PO; never blind second create"):

| Situation | Detection | Required reconcile | Result |
|---|---|---|---|
| Timeout, request never landed | client timeout; no ERP response | read-back `GET /api/resource/Purchase Order?filters=[["ewcp_idempotency_key","=",key]]` (or a bridge `lookup(key)` method [giả định — convenience endpoint]) → empty | safe retry: same `idempotency_key` create — unique index still guards |
| Timeout, committed before disconnect | client timeout | same read-back → PO row with our key + matching `ewcp_payload_hash` | **done** — return the PO; never a second create |
| Timeout, committed under different hash | client timeout (should be impossible — hash rides the same write) | read-back → row with key but different `ewcp_payload_hash` | `idempotency_payload_mismatch` → operator, no retry |
| Read-back itself fails | second timeout / ERP down | cannot determine state | surface `UNKNOWN` to operator with evidence (attempt times, key, last observed error); **never blind retry** — a blind retry is uniquely-safe (index still guards) but it *hides the ambiguity* and can interleave with a concurrent reconciler |
| 4xx reject | ERP responded | deterministic failure — no reconcile needed | map error (§4.3: `permission_denied`, `not_found`, `schema_invalid`) |
| Read-back row missing anchors | response/row lacks `ewcp_payload_hash`, `docstatus`, `ewcp_idempotency_key`, or a PO name | none — the answer itself violates the contract | `defect` → FAILED; missing fields are never defaulted to expected values |
| Read-back row non-draft or wrong key | `docstatus != 0`, or stored `ewcp_idempotency_key` ≠ ours | deterministic contract violation | `defect` (`non_draft_write` / `idempotency_key_mismatch`) → FAILED |

Honesty rule per `docs/brain` epistemic rules: `UNKNOWN` is reported as unknown — the run evidence records "commit status indeterminate at time T; read-back outcome X". The kernel does **not** need a new TaskStatus; `UNKNOWN` is a reconcile *outcome label* on the invoke result, not a run state [giả định — representable in the existing run-view `step_label`/ctx surface]. `DEFECT` is the deterministic-negative label for read-backs that contradict the write contract — distinct from `rejected` (ERP refused, provably not landed) and `unknown` (commit state unknowable); the sealed manifest joins only OBSERVED row values (`write.observed`), never the proposal's expected fields.

Request-correlation: kernel MUST send a `X-Frappe-Request-Id` in `[0-9a-fA-F-]{8,64}` form per call (A4a runtime evidence §2.2 — raw `wr-` ids are silently dropped by `monitor.py`'s regex), so each create attempt has an ERP-monitor-joinable correlation id recorded in kernel evidence.

---

## 7. `external_write` unlock path

Today: `SIDE_EFFECT_DENIED = frozenset({"external_write"})` (`outcome.py:73`) and `register()` raises for any `external_write` spec (`outcome.py:285-292`, message says "unregistered until the founder-gated A5b unlock").

A5b lands the unlock as **a policy/config gate, not a code deletion:**

1. Keep the deny-by-default: introduce a founder-set admission list (working design: `EWCP_EXTERNAL_WRITE_ALLOWLIST` env of comma-separated outcome_types, parsed at app construction next to `tenant_keys`, `app.py:384,:398-402,:434-435`).
2. `register()` denies `external_write` **unless** `spec.outcome_type ∈ allowlist` — flag unset/empty → identical behavior to today (fail-closed).
3. The A5b implementation PR flips nothing global: it registers `erp_write_po` (the only allowlisted spec), ships the descriptor, and sets the env var only in the G1′ dev harness config. Production enablement is a separate founder act (C05).
4. The descriptor already exposes `side_effect_class` (`descriptor.py:152`) — consumers see `erp_write_po` as `external_write` and treat it accordingly (propose→approve→execute flow, never direct invoke from the general lane without a bound approval — §8 row 12).
5. Kill-switch property: revoking the env var re-denies the class at next boot; a registered spec can't bypass re-registration because specs register at construction.

This mirrors the invariant "prevention > proof": the deny is structural, the unlock is a config surface a founder controls — not a deleted check, not a comment-switched line.

---

## 8. Threat/regression red-test matrix

Frappe-side tests run against the G1′ site (or a `frappe` test harness seeded identically); kernel-side tests are `TestClient`-level like A5a §4. "Expected on HEAD" = verified by reading sources above.

| # | Case | Where | Expected | Mechanism cited |
|---|---|---|---|---|
| 1 | Payload mutated post-approval | kernel test | **RED** — nothing binds decisions to payloads today (`models.py:317-365` has no payload field) | §2.3 hash compare → `proposal_hash_mismatch` before any ERP call |
| 2 | Same write replayed from 2 workers | ERP-side | **PASS by design once field exists** — second insert hits unique index → `UniqueValidationError` → rollback → read-back returns the winner; exactly 1 PO | `mariadb/schema.py:85`, `base_document.py:795-870` |
| 3 | Timeout before commit | ERP-side | read-back empty → same-key retry creates PO; exactly 1 row | §6 |
| 4 | Timeout after commit | ERP-side | read-back finds PO (key+hash match) → replay response; 0 new writes | §5.2, §6 |
| 5 | Duplicate response lost | ERP-side | identical to row 4 — read-back is the only source of truth | §6 |
| 6 | Wrong `company` (`B` under `UP Company→A`) | ERP-side on G1′ | `PermissionError` → 403 `permission_denied`; no PO | `permissions.py:418-477`, `document.py:473` |
| 7 | Missing/revoked approver | kernel | missing approval → refuse dispatch; revoked tenant key → 401 (`_auth_tenant` `app.py:815-820`); `X-Ewcp-Actor` malformed → tenant principal fallback (`app.py:838-860`) | §3 |
| 8 | Expired `ProposedAction` | kernel | `expires_at` past → reject even with approval | §2.1 |
| 9 | Read-doc injection into write args — caller passes `docstatus`, `ignore_permissions`, `run_method`, `doctype`, extra item fields | bridge test | **PASS by construction** — `get_newargs` drops stray kwargs (`__init__.py:1143-1171`); doctype is a constant; allowlist field copy (§4.2); `docstatus` never settable | §4.1–4.2 |
| 10 | Business-rule rollback atomicity — invalid `supplier`/`item_code`, qty ≤ 0, inter-company violation | ERP-side | `LinkValidationError`/`ValidationError`/controller throw → whole request txn rolls back — **no PO, no child rows, no key** | `app.py:181-184`, `purchase_order.py:202-235`, `exceptions.py:154` |
| 11 | Submit via generic surfaces — `frappe.client.submit`, `savedocs` Submit, `execute_doc_method` `submit` | ERP-side | 403 — `EWCP Write` role has no `submit` ptype | `permissions.py:155-156,:250-251`, `client.py:270`, `save.py:33-38`, `v1.py:115-128` |
| 12 | Direct invoke without approval — general lane calls `pack:erp_write_po` with no bound decision | kernel | **RED** — execution requires `decision` binding; `external_write` specs additionally require approved `ProposedAction`, enforced kernel-side | §2.3, §7 |
| 13 | Guest / unauthenticated bridge call | ERP-side | 403 (non-guest whitelist) / 401 (bad token) | `__init__.py:479-495`, A4a runtime evidence F9/R5 |
| 14 | `frappe.db.commit()` inside bridge method | code review + lint | lint deny-list: `db.commit`, `get_all`, `db.sql`, `ignore_permissions=True` banned in `ewcp_bridge/` (extends A4a F5 to write code) | `database.py:1176` |
| 15 | Cross-tenant ProposedAction | kernel | `tenant_id ≠ auth tenant` → 403 `tenant_mismatch` | `app.py:2885-2893` precedent |
| 16 | `permission_policy` mismatch — declared UP/role vs actual | bridge test | `policy_violation`, no write | §4.3.4 |
| 17 | PO returned is draft | ERP-side | assert `docstatus == 0` on every success path + read-back | `docstatus.py:31-35` |

---

## 9. E2E GP-03 shape (the exit proof)

`request → scoped reads (erp_reads pack, `read_only`) → deterministic comparison → report → ProposedAction(H) → authenticated approve (decision bound to H) → kernel dispatches `pack:erp_write_po` → bridge `create_draft_po` → draft PO + `ewcp_idempotency_key` → read-back → sealed manifest`

Evidence the manifest must carry: `proposed_action` (payload + `payload_hash`), `decision_id` + `approved_by` + `approved_at`, `po_name`, `ewcp_idempotency_key`, `ewcp_payload_hash`, `docstatus=0`, per-call `X-Frappe-Request-Id` correlation ids, requester principal, ERP base URL/site, timestamps. All external writes tracked as **draft only** (MEP exit line).

---

## 10. Non-goals (explicit)

- No submit/cancel/amend/delete — draft creation only; `submit` ptype deliberately absent from the role.
- No payments, stock moves, budget reservations — `on_submit` side effects (`purchase_order.py:480-505`) never run.
- No new kernel registry/service — `ProposedAction` lives in `task.context` + decision machinery.
- No per-user ERP identity — service-account principal; delegated identity is the documented A3/A5 gap (§3.2).
- No production G1 dependency — all proof on local G1′.
- No changes to stock ERPNext schema beyond fixture-level custom fields on `Purchase Order`.
- No second write method — `create_draft_po` is the only verb; `method` is a pinned literal, not a dispatch map.
- No kernel `TaskStatus` additions — `UNKNOWN` is a reconcile outcome label, not a run state.

---

## 11. Checklist (implementation preview — owner: kernel+ERP-app lanes (Devin), review: founder §7.1)

| # | Item | Files (candidate) | DoD |
|---|---|---|---|
| 0 | This stage plan | `docs/program/plans/2026-10-09-A5b-governed-write.md` | PR open, founder-approved or amended |
| 1 | `EWCP Write` custom role + PO custom fields (`ewcp_idempotency_key` unique, `ewcp_payload_hash`, audit fields) as app fixtures; seed_dev grants the role | `erp_enterprise_app` fixtures/patches; `erp-platform-deploy/scripts/seed_dev.py` | G1′: scoped user can `create` PO but `submit`/`cancel` → 403; unique index present (`SHOW INDEX`) |
| 2 | `ProposedAction` schema + `payload_hash` + decision binding in kernel | `src/ewcp/kernel/` (context-stamped; decision association), `app.py` decisions path | mutated-payload reject proven by test (§8.1); expiry enforced (§8.8) |
| 3 | `external_write` allowlist unlock (§7) + `erp_write_po` spec + descriptor | `kernel/outcome.py`, `capability/descriptor.py`, `outcomes/erp_write_po/spec.py` | flag unset → register still denied; flag set → only allowlisted type registers |
| 4 | `ewcp_bridge.write.create_draft_po` whitelisted method | `erp_enterprise_app/integrations/ewcp_bridge/write.py` | §4 contract; returns read-back; `docstatus=0` asserted |
| 5 | Idempotency + UNKNOWN reconcile client logic in pack | `outcomes/erp_write_po/` | §8 rows 2–5, 9, 16 green |
| 6 | Red-test matrix full pass on G1′ + kernel | per §8 | every row green; honest FAILs recorded like A4a §5 |
| 7 | E2E GP-03 evidence doc | `docs/program/` evidence file | manifest carries §9 evidence set |

---

## 12. Open questions for founder (C05-shaped)

1. **Who may approve governed writes?** Any authenticated `user:` principal? A named approver allowlist/role? Must approver ≠ requester? Minimum quorum (1 vs 2)? — C05 verbatim; demo default is self-approval under the scoped identity.
2. **Expiry defaults:** `expires_at` default for a ProposedAction (proposal: 24h demo [giả định]) and whether expired proposals sweep to a visible dead state or just reject at execute.
3. **Is G1′-verified sufficient for the GP-03 gate?** Or does the gate require the prod-shaped G1 (VM/domain/TLS, decision C01)? A5b can prove contract+runtime on G1′; production-real RBAC/networking evidence waits on C01 — call it now so A5b's exit criteria are unambiguous.
4. **Write principal role shape:** new `EWCP Write` custom role (create+write+read only — recommended, matches draft-only) vs reuse stock `Purchase User` (adds submit/cancel/amend/delete/share — wider than the contract). Founder sign-off on the custom role.
5. **Scope of UPs for writes:** Company-only (current seed) or also `Supplier→allowlist`? A supplier-scoped UP would additionally bound which vendors the principal may PO for.
6. **Approving delegated-identity status for the demo:** is "trusted-channel assertion" (`X-Ewcp-Actor`) an accepted demo limitation (documented in §3.2), or must the delegated-identity work (per-user ERP tokens / signed user assertions) land before any governed write is demoed?
7. **Residual-risk acceptance — principal bypass:** the execution principal's API key could call generic write surfaces (`/api/resource`, `client.insert`) directly, creating POs without `ewcp_idempotency_key`. Mitigation proposed: audit sweep flags any PO lacking the key as anomalous (detection, not prevention). Accept for demo, or require a server-script/hook gate?
8. **`payload_hash` transport:** decimal fields as strings to keep canonical JSON stable (proposed) — acceptable wire detail, or use a canonical float rule?

---

## 13. Assumptions / not-yet-verified register

- **[giả định]** Canonical-JSON float handling: `qty`/`rate` transported as decimal strings to keep `payload_hash` stable across JSON parsers.
- **[giả định]** `EWCP_EXTERNAL_WRITE_ALLOWLIST` env-var mechanism — the *shape* is proposed; founder may prefer a site/tenant config row. The invariant (config gate, fail-closed default) is the contract, not the variable name.
- **[giả định]** Bridge `lookup(key)` convenience endpoint — plain `GET /api/resource/Purchase Order?filters=...` already works for read-back; a dedicated method is optional sugar.
- **[giả định]** Custom-field fixture delivery via `fixtures`/`custom_field` in `erp_enterprise_app` — standard Frappe app mechanism; not yet verified on this repo's hooks.py (currently a stub).
- **[giả định]** `UNKNOWN` representable in run-view as an outcome label — the invoke/`_run_view` surface has room (A5a echo pattern) but the exact field is impl-decided.
- **[suy luận]** PO `customer` link field (drop-ship) inherits the `Customer→A1` UP — a PO stamped with customer=B1 would fail UP; out of demo scope since payload schema has no `customer` field.
- **[suy luận]** Role flags are per-ptype in DocType `permissions` (verified in the `.json` shape) — a custom `EWCP Write` DocPerm row with create/write/read but no submit flag yields the deny; exact Custom-Role fixture shape is deploy-detail.
- **Verified absence:** `write.py` does not exist in `ewcp_bridge/` — the path is free; `permission_query_conditions` (hooks.py:10) is commented out and not needed for write (it is a read-scope hook).
- **Verified boundary:** the `erpnext` repo contains the ERPNext *app* only — all `frappe.*` framework claims cite the separate `frappe/frappe @ 6b450a1` clone (same pin as the A4a contract).
