# ERP Write-Bypass Threat Model — G1′ audit (P0)

Audit: EWCP Overnight V2 W2/N07 · session devin-d1467c8685844e06b691709463e34baa · 2026-10-10
Environment: `erp-platform-deploy` G1′ dev stack (docker compose, site `ewcp-dev.localhost`
on `http://localhost:8080`, `erp-enterprise-app@ebc4140`, principal
`ewcp-agent@ewcp.dev`, roles `['Accounts User','EWCP Write']`,
`apply_strict_user_permissions=1`, UPs Company→A / Customer→A1, synthetic api
key/secret only). Read-only audit; no code changes; **P0 — trust-boundary
decision is founder's. Do not implement any fix from this doc.**

## Verdict: P0 HOLD — real generic-write gap confirmed

The governed lane (bridge) is **advisory, not enforced**: the agent principal can
create and mutate Purchase Orders via generic Frappe REST and `frappe.client` RPC
with no approval decision, no workrun binding, and no idempotency anchor —
bypassing every control the bridge exists to provide.

## Why the lane is open

1. `EWCP Write` is implemented as a Custom DocPerm on Purchase Order granting
   `create+write+read+report` (`vendor/erp-enterprise-app/
   erp_enterprise_app/integrations/ewcp_bridge/fixtures.py:80-96`). Those are
   exactly the permissions generic REST/RPC consume — `doc.insert()` inside
   `POST /api/resource/Purchase Order` checks `has_permission("create")` and
   passes for this principal.
2. `erp_enterprise_app/hooks.py` defines **no `doc_events`** (line 20, commented
   out): nothing at the document layer requires the `ewcp_idempotency_key` /
   `ewcp_workrun_id` / `ewcp_approved_by` stamps. Enforcement lives only inside
   the bridge endpoint — which the principal is not obliged to call.
3. `api_key:api_secret` token authentication is **unscoped**: it authenticates AS
   the user. Every permission the principal holds is reachable over both
   `/api/resource/*` and `/api/method/frappe.*` surfaces. ERPNext has no notion
   of "bridge-only" writes.

## Evidence matrix (measured, sanitized — no real creds)

| # | Request | Result | Classification |
|---|---|---|---|
| N1 | `POST /api/resource/Purchase Order` (valid draft) | **200 — `PUR-ORD-2026-00001` created**, owner=agent, docstatus=0, all ewcp_* fields empty | **GAP — ungoverned write lands** |
| N2 | `PUT /api/resource/Purchase Order/PUR-ORD-2026-00001` | **200** — `transaction_date` mutated | **GAP — ungoverned update** |
| N3 | `POST /api/method/frappe.client.set_value` on that doc | **200** — field mutated | **GAP — RPC write path** |
| N4 | `POST /api/method/frappe.client.insert` (ToDo) | **200 — `ep96skh4av`** | **GAP — arbitrary doctype** |
| N5 | `{}` probes: Sales Invoice, Purchase Invoice, Journal Entry, Payment Entry, Address, Account | 417/500 **validation** errors (not 403): `MandatoryError`, `TypeError`, `StockAccountInvalidTransaction` | **LANES OPEN** — create perm exists; only data was invalid |
| N6 | `frappe.client.set_value` on nonexistent Journal Entry | 404 `DoesNotExistError` (not 403) | write path reaches doc lookup → lane open |
| P1 | `POST …/ewcp_bridge.write.create_draft_po` (valid payload) | 200 — `PUR-ORD-2026-00002`, docstatus=0, `ewcp_idempotency_key` bound, requester/approver stamped | bridge binds approval+workrun ✓ |
| P2 | replay same `idempotency_key` | 200 `replayed:true`, same PO | idempotency anchor ✓ |
| P3 | payload without `decision` | 400 `schema_invalid: decision object is required` | approval binding enforced ✓ |
| P4 | wrong `action_type` (`erp.draft_si`) | 400 `schema_invalid` | contract allowlist ✓ |
| D1 | `PUT docstatus:1` on the bypassed PO | **403 PermissionError** | PREVENTION holds (submit=0) |
| D2 | `frappe.client.submit` + `frappe.desk.form.save.savedocs` Submit | **403** both | PREVENTION holds |
| D3 | `frappe.client.delete` + `DELETE /api/resource/PO/<n>` | **403** both | PREVENTION holds (delete=0) |
| D4 | probes: Supplier, Item, User, Comment, Company, GL Entry, Role, User Permission | **403** all | denied doctypes correctly denied |
| D5 | no-auth create | 403 (Guest) | auth boundary ✓ |
| D6 | api-key-only (missing secret half) | 401 `AuthenticationError` | token pair required ✓ |
| V1 | `GET /api/resource/Version?ref_doctype=Purchase Order` | **403** — the agent cannot read the audit trail | detection blind to the principal |

## Prevention vs detection

- **Prevention is the broken layer.** The denied set (D1–D6) proves the perm
  boundary holds for submit/delete/meta-doctypes — but create/update on the
  governed doctype itself is wide open because the bridge needs those same
  perms internally and never distinguishes "called through bridge" from
  "called directly".
- **Detection exists but is not principal-visible.** Frappe `track_changes`
  likely records the N1/N2 writes as `Version` rows, yet the agent gets 403
  reading them (V1) — a privileged reader is required, and nothing on the
  document itself marks it ungoverned (ewcp_* fields are simply empty).

## Wider surface (Accounts User)

`seed_dev.py` grants `Accounts User` for read-path needs, but stock Accounts
User carries create lanes on **Sales Invoice, Purchase Invoice, Journal Entry,
Payment Entry** (N5 lanes open — perm passed, only validation failed). Accounts
User's stock submit rights on e.g. Journal Entry mean a valid JE could post GL
directly — strictly worse than draft-PO scope. [suy luận on the submit lane:
create confirmed open; JE submit by Accounts User is stock ERPNext role-map
behavior, not re-verified live this audit.]

## Fix direction (record only — NOT implemented, founder decides)

Prevention must move to the document layer, e.g. a `doc_events`
`before_insert`/`validate` hook on Purchase Order that 403s any insert by a
principal holding `EWCP Write` whose ewcp_* stamp fields are empty (the bridge
stamps before insert, so its own path still passes). Separately: decide whether
`Accounts User` should be replaced by a read-only role for the agent identity,
or the wider create-lane accepted as documented risk. Alternatives that do NOT
close the gap: REST-surface filters (RPC remains), narrower DocPerm (bridge
itself needs create/write), prompt-level instruction (invariant 2: permission
is never enforced at prompt).

## Held assumptions / unverified

- Whether `Version` rows exist for N1–N4 writes (agent gets 403; admin read not run).
- Whether Accounts User can live-submit JE/SI/PI (create-lane confirmed; submit
  lane denied only on PO via its custom row).
- Custom DocPerm wholesale-replaces standard perms on PO for ALL roles — stock
  Accounts User PO perms are inert; only the EWCP Write row applies. Confirmed
  from code shape; not re-verified per role.
- Synthetic artifacts left in place: `PUR-ORD-2026-00001` (bypass, ungoverned)
  and `PUR-ORD-2026-00002` (bridge, stamped) remain on the disposable dev site
  as evidence.
