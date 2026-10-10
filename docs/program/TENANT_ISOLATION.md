# Tenant isolation matrix — kernel API (WP-A7a-3)

**Status:** code-verified against `main` @ this branch (post-A7a-8
carve-out), `src/ewcp/api/app.py` 4.6k lines, every route walked by
hand. Verdicts cite the enforcing line; nothing here is assumed.
Scope: this is the **static enforcement matrix** — the substrate the
A7a-3 live red-matrix (`docs/program/evidence/A7A_ISOLATION_MATRIX.md`,
2 tenants × ≥2 users × 2 ERP Companies, measured request/response)
executes against. Cells marked ENFORCED here still need their live
PASS/FAIL row in that evidence doc before the Alpha gate.

**AuthN model.** `X-Api-Key` → tenant via `EWCP_TENANT_KEYS`
(`_tenant_keys_from_env` :415, `_auth_tenant` :930). Keyed deploy:
bad/missing key → 401; `EWCP_REQUIRE_AUTH` refuses a keyless boot
(:499). No keys = **dev mode** — the caller *claims* `tenant_id` and
nothing below is isolation: dev mode is a trust boundary of zero, by
design, and every ENFORCED row below means "in keyed mode". Email
intake is a second credential plane (`X-Ewcp-Email-Token` → tenant +
per-tenant sender allowlist, :3999-4017). `X-Ewcp-Actor` binds
`<actor>@tenant:<auth-tenant>` and is honored **only** alongside a
valid key (`_actor` :940) — it can never mint a principal inside
another tenant.

**Cross-tenant rule.** Any wid/schedule/admission id that resolves but
belongs to another tenant → **404**, hiding existence
(`_load_scoped` :983, `_load_schedule_scoped` :3307,
`_load_admission_scoped` :3473).

## The matrix

| Surface | Route | Cross-tenant vector | Enforcement | Verdict |
|---|---|---|---|---|
| Capability registry | `GET /outcomes` :2112, `GET /outcomes/{t}` :2159 | read | `_auth_tenant` required (401); returns spec metadata only — no tenant rows | **ENFORCED** |
| Governed invoke | `POST /outcomes/{t}/run` :2177 | create run in victim tenant | auth→tenant; declared `tenant_id` ≠ key → **403 `tenant_mismatch`** (:2224-2234) | **ENFORCED** |
| Intake | `POST /tasks` :3660 | create run in victim tenant | tenant = `_auth_tenant` ‖ declared `tenant_id` (:3673) — keyed mode **silently ignores** a mismatched claim (no 403 parity) | **ENFORCED** (bind is safe; see P-3) |
| Ask-back upload | `POST /tasks/{wid}/inputs` :3877 | push files into victim run | `_load_scoped` → 404 | **ENFORCED** |
| Thread projection | `GET /tasks/{thread_id}` :3964 | list victim's thread | `list_runs_by_thread(tenant,…)` — query itself tenant-filtered; cross → 404 | **ENFORCED** |
| Run list | `GET /workruns` :2464 | enumerate victim runs | tenant = auth ‖ param; `WHERE tenant_id=?` (`list_run_statuses`); `?workrun_ids=` still inside the filter | **ENFORCED** |
| Run read | `GET /workruns/{id}` :2492 | read victim run | `_load_scoped` → 404 | **ENFORCED** |
| Deliverable download | `GET /workruns/{id}/deliverables/{did}` :2790 | fetch victim artifact | `_load_scoped` + path containment to own `work_dir/{task_id}` (→403 escape) | **ENFORCED** |
| Decision write | `POST /workruns/{id}/decisions` :2811 | answer/approve on victim run | `_load_scoped` → 404; `decision.workrun_id` match required (:2824) | **ENFORCED** |
| Governed-write approve | same route, `payload_hash` decisions | forge approval on victim write | `_load_scoped` + `_actor` principal + `check_approval_allowed` (roster, approver≠requester) | **ENFORCED**; approver roster `EWCP_WRITE_APPROVERS` unset until founder sets it (plan R4) |
| Execute dispatch | `POST /workruns/{id}/execute` :3145 | dispatch victim's approved write | `_load_scoped` → 404 (4 re-verify gates beyond) | **ENFORCED** |
| Outcome accept | `POST /workruns/{id}/accept` :3220 | accept victim outcome | `_load_scoped` → 404; actor derived, never body's claim | **ENFORCED** |
| Manifest read | `GET /workruns/{id}/manifest` :3258 | read victim seal | `_load_scoped` → 404 | **ENFORCED** |
| Outcome detail | `GET /workruns/{id}/outcome` :4246 | read victim result JSON | `_load_scoped` + declared-deliverable containment | **ENFORCED** |
| Evidence export | `GET /workruns/{id}/evidence` :4311, `/evidence.zip` :4321 | export victim evidence | `_load_scoped` + per-file containment (→403 escape) | **ENFORCED** |
| Run delete | `DELETE /workruns/{id}` :3267 | destroy victim run | `_load_scoped` → 404; audit spine (manifest+decisions) survives **by policy** post-A7a-8 | **ENFORCED** |
| Metrics | `GET /metrics/summary` :2496 | read victim telemetry | tenant = auth ‖ param; every query tenant-keyed | **ENFORCED** |
| Cost (CpAO) | `GET /metrics/cost-per-accepted-outcome` :2654 | read victim $ | same — `spend_since`/`list_metric_events` tenant-keyed; ledger carries denormalized `tenant_id` | **ENFORCED** |
| Budget admit | `POST /budget/admissions` :3380 | reserve under victim tenant | auth ‖ body tenant; mismatch → **403** (:3390-3397); `(tenant,admission_key)` unique | **ENFORCED** |
| Budget settle/release | `POST /budget/admissions/{id}/settle` :3484, `/release` :3513 | charge/close victim reservation | `_load_admission_scoped` → 404 | **ENFORCED** |
| Budget view | `GET /budget/accounts/{erid}` :3528 | read victim account | keyed tenant required (dev → 422); `budget_account_view(tenant,…)` → 404 cross | **ENFORCED** |
| Schedules | `POST/GET /schedules` :3552/:3635, `GET/DELETE /schedules/{id}` :3644/:3650 | victim's recurring intakes | create: auth ‖ body (same silent-bind as /tasks); list: `WHERE tenant_id=?`; get/delete: `_load_schedule_scoped` → 404 | **ENFORCED** |
| Email intake | `POST /intake/email` :3979 | inject mail into victim tenant | separate token→tenant map + per-tenant sender allowlist; both fail closed; 404 when unconfigured | **ENFORCED** |
| Idempotency | `Idempotency-Key` on POST surfaces | replay/collide victim's key | keys are `(tenant_id, key)` PK — cross-tenant lookup resolves nothing | **ENFORCED** |
| Seal permalink | `GET /verify/{manifest_hash}` :4377 | existence + content of victim manifest | **public = redacted by founder decision (Q6)**: hash, workrun_id, seal/key_id, `seal_ok`, per-check name+result only — no `detail` (principals/verdict data), no `deliverables`; `?full=1` requires any valid tenant key | **PARTIAL** (P-1: full view is not owner-scoped) |
| Verify upload | `POST /verify` :4402 | — | public; recomputes caller-supplied bytes against the uploaded manifest — serves nothing the caller didn't supply | **ENFORCED (by design)** |
| Demo fixtures | `GET /demo/fixtures/{name}` :4640 | — | public; allowlisted repo-bundled files only, zero tenant data | **N/A** |
| Static UI | `GET /` :924 | — | public `index.html`; carries no tenant data (API calls still need the key) | **N/A** |
| Model context | LLM calls inside runs | cross-tenant prompt leakage | each call is per-run; no shared context across tenants; demand/intent aggregates stay tenant-keyed | **ENFORCED** (trivially — nothing shared) |
| Filesystem | `work_dir/{task_id}`, `users/ewcp-{tenant}/threads/…` | on-disk reach | no route serves raw paths; downloads bound through `_load_scoped` + containment | **ENFORCED** at API |

## PARTIAL / ABSENT rows + minimal patches

- **P-1 — `GET /verify/{hash}` redacted-public (PARTIAL — decided
  Q6).** Founder picked the redacted public view, implemented in this
  PR: a leaked manifest hash now discloses only existence + verdict
  (`workrun_id`, per-check name+result, `seal`/`key_id`, `seal_ok`) —
  never `detail` (approver principals, verdict data) or
  `deliverables` names. `?full=1` returns the stored manifest but
  requires **any** valid tenant key — not owner-scoped, because
  `manifests` carries no `tenant_id` column: an authenticated
  partner tenant can read any manifest in full. *Patch for
  owner-scoping (if ever required):* denormalize `tenant_id` onto
  `manifests` and compare against `_auth_tenant` — ~10 lines +
  migration, documented, not implemented.
- **P-2 — `X-Ewcp-Actor` is assertion-based (PARTIAL).** A tenant-key
  holder may assert any `user:<u>` **within its own tenant** — forged
  approvals/requesters in the audit chain (advisory-tier M2M authz,
  plan R3). The boundary fix is server-side minting at the product
  intake (ewcp-product #46 — hard dep of A7a-2); kernel-side it is
  unfixable by construction: the tenant credential IS the trusted
  peer. *Kernel patch:* none — record as advisory tier in the Alpha
  checklist until #46 lands.
- **P-3 — declared `tenant_id` silently ignored in keyed mode
  (PARTIAL, cosmetic).** `POST /tasks`, `POST /schedules` bind to the
  auth tenant but do not 403 a mismatched claim (unlike
  `/outcomes/{t}/run` and `/budget/admissions`). A caller sending
  `tenant_id=victim` is re-scoped to its own tenant — no leak, but a
  silently-wrong request looks honored. *Patch (optional parity, not
  Alpha-required):* ~6 lines adding the same mismatch-403 check to
  both handlers.
- **P-4 — per-USER isolation (ABSENT — by design).** The kernel has no
  user dimension: every principal under one tenant key reads/writes
  all of that tenant's rows. Alpha's recommended shape (plan §8 Q1)
  is one shared tenant + per-user actors, with user isolation
  enforced at the **product session layer** — so this is not a kernel
  patch for Alpha. *If Alpha picks per-user kernel tenants instead:*
  issue per-user `EWCP_TENANT_KEYS`; zero code change needed — every
  row above is already tenant-partitioned.
- **P-5 — store-layer tenant enforcement (ABSENT — defense in
  depth).** `SqliteStore.delete_run`/`load_run`/`load_decision` take
  no tenant argument ("tenant scoping is the caller's job"). Any
  future route that forgets `_load_scoped` leaks. *Patch (GA
  hardening, not Alpha):* add `tenant_id=` parameters to store reads
  and have the API pass the auth tenant — mechanical but wide.
- **P-6 — dev mode (ABSENT — by design).** With no `EWCP_TENANT_KEYS`
  every row above degenerates to caller-claimed identity. Mitigation
  already exists: `EWCP_REQUIRE_AUTH` refuses a keyless boot and
  `REQUIRE_AUTH` without `EWCP_SEAL_KEY` also refuses. *Patch:* none —
  pin the env in the Alpha deploy.
- **P-7 — cross-tenant attempt telemetry (ABSENT — detection, not
  prevention).** 404-hides are silent: a tenant probing another's ids
  leaves no metric. *Patch (optional):* one `metric_events` row on
  `_load_scoped` denials (~5 lines); useful signal for A7b ops, not
  required for Alpha.

## Founder decisions — plan §8 Q5/Q6 (recorded 2026-10-10)

- **Q5 — audit-spine retention → decided: never-swept spine, but
  scoped to the synthetic Alpha.** `manifests` + `decisions` (and
  ledger/metric_events) are never swept — `/verify` permanence +
  proof-of-approval preserved. The decision carries no claim of
  privacy-compliant indefinite retention: sensitive fields persist
  verbatim with no redaction/TTL job; a compliant cut for real
  deployments is a separate decision (see
  `docs/ops/RETENTION_POLICY.md` limitations).
- **Q6 — `GET /verify/{manifest_hash}` scoping → decided: redacted
  public view, implemented in this PR.** Public response = hash,
  `workrun_id`, `seal`/`key_id`, `seal_ok`, per-check name+result —
  no `detail`/`evidence_hash`/`validator_ref`, no `deliverables`.
  `?full=1` + any valid tenant key → full manifest (not
  owner-scoped — `manifests` has no `tenant_id`; denormalize if ever
  required). Tradeoff kept: hash-capability existence+verdict proof
  for external parties; tradeoff accepted: a public verifier can no
  longer recompute the seal over the full stored bytes (byte-level
  verification stays on the `POST /verify` upload path, where the
  caller already holds the evidence). Rejected: tenant-keyed-only
  verify (kills external verifiability) and full public manifest
  (leaks principals/business fields on hash leak).

## Honest summary

On a keyed deploy every cross-tenant vector on the HTTP surface is
ENFORCED — the `/verify` permalink is now redacted-public by founder
decision (full manifest requires a tenant key, though any tenant's —
owner-scoping is the documented gap) — plus two documented partials
(assertion-based actor, cosmetic tenant-bind parity) and three
absences that are either by-design (per-user, dev mode) or
defense-in-depth (store layer, probe telemetry). **No ABSENT row requires a kernel patch for Alpha**
under the recommended shared-tenant shape — the required work lives at
the product auth boundary (product #46) and founder config (approver
roster, seal key, REQUIRE_AUTH pins).
