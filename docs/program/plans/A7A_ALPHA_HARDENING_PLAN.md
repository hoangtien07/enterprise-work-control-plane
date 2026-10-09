# Stage Plan — WP-A7a: Alpha hardening — identity, isolation, reliability gates

- **Package:** WP-A7a (`docs/program/MASTER_EXECUTION_PLAN.md` §3 — "Identity, isolation and reliability Alpha gates"). This is the **planning phase** — docs only, no implementation.
- **Status:** draft, review-gated per master plan §7.1 (stage plan precedes implementation across trust boundaries).
- **Base:** `main` @ `347a824` (post-#133). All `file:line` anchors verified against this HEAD.
- **Owner of this plan:** scoped worker session; implementation owner per WP = product/kernel/erp-app/deploy lanes (Devin); review = founder.
- **Sibling docs:** master plan §3/§6/§7; `DECISION_QUEUE.md` (C01-B, C05, C10, INFRA, P0/P1 answers); `PROGRAM_STATUS.md`; `RELEASE_EVIDENCE.md`; sibling stage plans `plans/2026-10-09-A5a-capability-contract.md`, `plans/2026-10-09-A5b-governed-write.md`; `erp-platform-deploy/docs/INFRA_EVAL.md` (PoC spec §7); product `docs/vnext/{GP01_REEVAL,A6_BROWSER_E2E,F2_FABRICATION_GUARD}.md`; #127's `docs/A5B_E2E_EVIDENCE.md` (on its branch).
- **A7b is a separate WP** (release manifest, bootstrap, backup/restore, runbooks, GO sign-off). This plan ends at the Alpha **hardening** gate; it produces the checklist A7b then executes against.

## 0. Goal & scope

A7a turns the current operator-driven stack into one that **real users (1–5) can sit in front of** for Alpha, without inventing scope. Master plan §3 WP-A7a sets the exit: a reproducible **Alpha Checklist** where a failing security gate = NO-GO. The plan covers the eight unreconciled threads the program ledger names:

| Thread | Covered by WP |
|---|---|
| (a) real-user auth/session model (dev-mode kernel auth; `EWCP_WRITE_APPROVERS` unset) | A7a-1, A7a-2 |
| (b) tenant isolation beyond UP scoping | A7a-3 |
| (c) audit trail for governed writes | A7a-4, A7a-8 |
| (d) data retention/deletion policy on the local stack | A7a-8 |
| (e) Cloudflare Tunnel+Access PoC → INFRA gate | A7a-7 |
| (f) F2 provenance gap (fabricated content an existence guard can't catch) | A7a-5 (bounded) + §8 Q4 |
| (g) model-provider policy for Alpha (Gemini free-tier fragility; codex-pool; Workers AI; Ollama) | A7a-6 |
| (h) the 8 C05 pre-prod proofs as an acceptance checklist for real ERP writes | A7a-4 + §3 |

Explicitly **not** in scope: A7b release mechanics, enabling real ERP writes (C05 keeps them disabled until all 8 proofs + founder GO), VN compliance (B-G2/G3 = pilot gate), per-user ERP identity (service-account principal stays for Alpha), and any new agent/pack features.

---

## 1. Verified current-state surface (anchors on `main` @ `347a824`)

### 1.1 AuthN / actor binding (kernel)

| Mechanism | Anchor | Behavior today |
|---|---|---|
| Tenant key auth | `app.py:930-938` (`_auth_tenant`), `:416-427` (`_tenant_keys_from_env`) | `X-Ewcp-Api-Key` → tenant; no keys → dev mode (caller claims `tenant_id`); bad key → 401 |
| require_auth | `app.py:496-505` | refuses boot when `EWCP_REQUIRE_AUTH` set but no tenant keys |
| Seal key mandate | `app.py:585-588` | `REQUIRE_AUTH` without `EWCP_SEAL_KEY` refuses boot |
| Actor assertion | `app.py:940-979` (`_actor`), `_ACTOR_HEADER` regex `:412` | `X-Ewcp-Actor` honored **only** alongside a valid tenant key → `<actor>@tenant:<tenant>`; malformed → tenant principal fallback; dev mode → `declared`/`dev:anonymous` (pinned by #129 tests) |
| Approver policy | `app.py:441-448` (`_write_approvers_from_env`); `proposed_action.py:444-477` (`check_approval_allowed`) | `EWCP_WRITE_APPROVERS` unset = **any authenticated principal may approve**; approver ≠ requester enforced by default (`EWCP_WRITE_ALLOW_SELF_APPROVAL` opts out, `app.py:518-523`) |
| Execute-time binding | `proposed_action.py:487+` (`verify_executable`); `app.py:3150-3226` (execute endpoint) | 4 gates: approved status + decision row exists/DECIDED + `H′==decision.payload_hash` + unexpired; drift → terminal `FAILED`, never parked |
| Decision payload binding | `HumanDecision.payload_hash` (`app.py:3172` lookup) | decision row carries the H the approver signed (W1 merged) |

### 1.2 Isolation (kernel + ERP)

| Mechanism | Anchor | Behavior today |
|---|---|---|
| Cross-tenant run reads | `app.py:983-994` (`_load_scoped`) | 404 — existence hidden, not 403 |
| Thread/work dirs | `_sweep_retention` `app.py:2087-2105`, `_thread_dir` | per-tenant/per-thread artifact roots |
| Budget tenant check | `app.py:2605-2612` precedent (A5a plan §1.3) | body `tenant_id` ≠ auth tenant → 403 |
| Public verify | `app.py:4375-4398` | `GET /verify/{manifest_hash}` is **public and cross-tenant by design** — hash-as-capability; byte-integrity needs `POST /verify` (`:4400+`) |
| ERP side | A4a contract + erp-app #4 (held) | UP scoping via `insert()`'s own perm check; `NotFoundOrDenied` normalizes existence disclosure on the bridge; raw `/api/resource/*` remains an oracle (can't fix without Frappe patch — documented residual) |

### 1.3 Governed-write evidence chain (today)

`ProposedAction` (ctx-reserved, `payload_hash` sha256 over canonical fields) → `HumanDecision` bound to `payload_hash` → `verify_executable` → `execute_governed_write` → bridge `create_draft_po` → PO stamps (`ewcp_idempotency_key` unique, `ewcp_payload_hash`, `ewcp_requester`, `ewcp_approved_by`) → read-back → manifest (HMAC seal, `key_id`). Correlation: `X-Frappe-Request-Id` per call (A4a runtime rule — raw `wr-` ids get dropped by ERP's monitor regex). ERP `owner`/`modified_by` = service account, never the humans — human identity lives only in stamped fields + kernel evidence (A5b §3.1).

### 1.4 Retention / deletion (kernel)

| Mechanism | Anchor | Behavior |
|---|---|---|
| Content TTL | `app.py:525-526` | `EWCP_RETENTION_DAYS` default **30** |
| Sweep | `app.py:2087-2105` (`_sweep_retention`, cadence `EWCP_RETENTION_SWEEP_S` 3600) | artifacts dir → `store.delete_run`; only `_SWEEPABLE_STATUSES` = verified/failed/cancelled/interrupted (`persistence.py:~2078`) — live runs never swept |
| `delete_run` | `persistence.py:2040-2060` | deletes workruns/attempts/bundles/**manifests**/decisions/idempotency/acceptance rows; `metric_events` + `ledger` deliberately survive (WP-01 rationale) |
| **Audit gap** | same | a sealed governed-write manifest is destroyed at TTL → `/verify/{hash}` 404s — see §A7a-8 |

### 1.5 Durability

- Boot reconcile: lifespan `reconcile_interrupted` (RUNNING→FAILED at restart; `policy-reconcile` auto-accept replay proven idempotent, WP-01/#113+#115).
- Honest limit (MEP A7a): background service-identity recovery is unsolved by design — process SIGKILL mid-run reconciles to `failed`; must be declared, not hidden.
- Product side: `RunRecovery._reconcile` + `RunLauncher.refresh` seams (product #54 wires integrity assessment there).

### 1.6 Model / cost

| Fact | Source |
|---|---|
| Gemini free tier ≈ 20 req/day; `gemini-3.1-pro` limit=0 | `RISKS_BLOCKERS.md` B2 |
| 429s natural under 2 parallel runs; bounded retry merged (F3 FIXED, `max_attempts:4`, provider-hint honored ≤300 s) | `GP01_REEVAL.md` |
| Per-run cost measured: 7–35 LLM calls, $0.36–$2.88/run at list price | same |
| Tenant day/month caps + run-cap floor merged (#130); pending reserves count toward caps | `docs/ops/ENV_VARS.md` |
| Pane lanes apply caps best-effort — a failed spend read logs and proceeds | same (stated limitation) |
| `codex-pool` ChatGPT accounts exist for LLM-judgment work — not proven as product model | `RISKS_BLOCKERS.md` B2, memory |
| Workers AI free: `llama-3.3-70b-instruct-fp8-fast` tool-calling, 10k neurons/day, non-sensitive only | `INFRA_EVAL.md` §4 |
| Ollama local-only: C03 bounded spike in flight; no positive local inference yet | `DECISION_QUEUE` C03 |

### 1.7 Infra / access

- `INFRA_EVAL.md` §7 = **ready PoC spec**: cloudflared compose service (remotely-managed token), `app.<domain>` → product nginx :2026, `erp.<domain>` → ERPNext :8081 (remap off kernel's :8080), `SITE_NAME=erp.<domain>`, Access OTP for 1–5 emails, verification checklist incl. GET-SSE `joinRunStream` measurement (community-reported buffering on GET SSE — the PoC's one must-measure item).
- Residency honesty already recorded: CF edge decrypts L7 plaintext — "data-at-rest on-prem" holds; "data never leaves our infra" does not (`INFRA_EVAL` §1).
- Product auth exists upstream: `AuthMiddleware` — `access_token` session JWT + PAT, public-path allowlist, junk-cookie and PAT-precedence hardening (`auth_middleware.py`); every current recipe boots `DEER_FLOW_AUTH_DISABLED=1` — **Alpha is the first auth-on deployment**.

---

## 2. Work packages

Each WP lists: items → acceptance criteria → evidence artifact. "Live" = measured on the stated target, not mocked.

### A7a-1 — Held-PR disposition + re-baseline (everything depends)

- Founder reviews the 7 held trust-boundary PRs (§5); merge or explicitly reject each; land any amendments.
- Re-pin the tested bundle: product `vnext` tip × kernel `main` tip × G1′ × erp-app tip → re-run the A3/A4b/A5b smoke set → new `RELEASE_EVIDENCE.md` row.
- **DoD:** zero held PRs open; `RELEASE_EVIDENCE` gains E6 (or records a FAIL); `PROGRAM_STATUS` reconciled.

### A7a-2 — Real-user session & actor model (thread a)

- DeerFlow auth **on** for the Alpha deployment (no `DEER_FLOW_AUTH_DISABLED`); 1–5 user accounts provisioned; CF Access OTP is the outer door (A7a-7), product session is the inner door.
- Session uid → `X-Ewcp-Actor` minted server-side at both intake lanes (product #46); client-supplied header dropped at the boundary (pinned tests).
- Kernel tenant shape for Alpha [§8 Q1]: recommended = **one shared tenant** + per-user actor principals (kernel tenant = deployment boundary; user scoping lives at the product session layer).
- `EWCP_WRITE_APPROVERS` populated with the founder's approver roster [§8 Q2] — no roster, no write approvals, by construction.
- **DoD:** two real users via Access → product login → runs; forged `X-Ewcp-Actor: user:admin` on the wire is replaced by the session uid (test evidence exists on #46); approvals record distinct real principals; user B cannot list/read user A's threads/runs (product authz matrix); no-auth→with-auth orphan-thread migration exercised once on a copy of real data.

### A7a-3 — Tenant & data isolation matrix (thread b; MEP A7a row 1)

Execute the MEP matrix, **measured not assumed**: 2 kernel tenants × ≥2 users each × 2 ERP Companies (G1′ second-Company fixture); roles: read/delegated service, reviewer, revoked user.

- Surfaces: read/list/detail/export of runs, deliverable download, `POST /verify`, evidence zip, decisions, budget views, model context (no cross-tenant prompt leakage), write path.
- ERP: cross-Company read + write denials are `NotFoundOrDenied`-uniform (erp-app #4); document the raw-REST oracle residual honestly.
- Kernel: cross-tenant run/file/decision access → 404; `_load_scoped` pins exist — extend the matrix to every `_run_view`-emitting route and the upload/thread dirs.
- **DoD:** red-matrix results doc `docs/program/evidence/A7A_ISOLATION_MATRIX.md` — every cell PASS/FAIL with the exact request/response; zero existence leaks on governed surfaces.

### A7a-4 — Governed-write gate: 8 C05 proofs + audit surface (threads c, h)

- Re-run the write threat matrix (A5b §8, 17 rows) on the **Alpha-pinned stack** — same SHAs the checklist will name.
- Close the two missing live rows: **committed-then-timeout** (fault injection mid-commit, today unit-only per #127) and **two-worker live race** on G1′ (unique index under real concurrency, today design-verified only).
- Implement the missing detection control (§3 row 7): periodic/audit query flagging POs lacking `ewcp_idempotency_key` — principal-bypass detection, documented as detection not prevention.
- Audit surface doc: `docs/ops/GOVERNED_WRITE_AUDIT.md` — the join query that reconstructs `requester → approver → payload_hash → PO name → manifest_hash → X-Frappe-Request-Id`, plus what ERP sees (service-account owner + stamped fields).
- **DoD:** §3 table all 8 rows = evidence-linked; audit doc answers "who approved what, producing which PO, proven by which manifest" without touching code.

### A7a-5 — Execution durability + honesty surface (MEP A7a row 4, F4; thread f)

- Crash/restart/reconnect matrix on the Alpha stack: gateway SIGKILL mid-run → reconcile `failed` (A3 precedent); kernel restart mid-attempt → boot reconcile; pending interrupt → resume only via authorized path; repeated start idempotent; auth revoke mid-run.
- SSE reconnect over the tunnel (with A7a-7) — `joinRunStream` behavior measured end-to-end.
- F2 bounded item [§8 Q4]: **provenance spot-check** — claimed `present_files` artifacts joinable to tool-write events in the run trace (not a verification engine — a join that flags "no producing tool call observed" cases the existence flag can't see). Scope strictly bounded; if the join needs trace data the run record doesn't keep, STOP and record rather than build a framework.
- **DoD:** durability matrix doc + honest-limit declaration text (foreground-only recovery, unsolved background service-identity) written into the Alpha checklist verbatim.

### A7a-6 — Model provider & cost policy for Alpha (thread g)

- Decide the Alpha provider matrix [§8 Q3] and wire it: which model serves the general lane, governed lanes, and intent routing — under residency classes (sensitive → local/approved only).
- Depends on product #55 (without it `approved_cloud` fail-closes every genai call — measured F1) — the egress fix is a precondition, not optional.
- Measure provider capacity under ≥2 concurrent user runs on the real host (calls/run known: 7–35; free Gemini ≈20 req/day is already measured-insufficient — the decision is which replacement, not whether).
- Cost caps under concurrency: two tenants × parallel runs approaching `EWCP_TENANT_DAILY_CAP_USD`/`RUN_CAP` → 402s are truthful, reservations don't leak (post-#133), UI shows actionable deny.
- **DoD:** `docs/ops/ALPHA_MODEL_POLICY.md` — provider per lane per sensitivity class, capacity measured, deny-behavior verified live; zero fabricated "model unavailable silently works" paths.

### A7a-7 — Infra PoC: Cloudflare Tunnel + Access (thread e; the INFRA gate)

- Execute `INFRA_EVAL.md` §7 verbatim: cloudflared compose service; `app.<domain>` → :2026; `erp.<domain>` → :8081 (`HTTP_PORT=8081`, `SITE_NAME=erp.<domain>`); Access OTP policy for the founder's 1–5 emails [§8 Q7/Q9].
- Measure the one flagged risk: GET-SSE `joinRunStream` event-first-byte vs direct (target <500 ms delta); if buffered → apply the documented mitigation ladder (nginx `X-Accel-Buffering: no` + `proxy_buffering off` → POST endpoint → WS fallback → Tailscale plan-B).
- Record `docker stats` baseline + Access login success rate.
- **DoD:** PoC checklist §7e all-pass recorded in `INFRA_EVAL.md` (or FAILs + decision); residency-honesty sentence (edge decrypts plaintext) copied into the Alpha checklist so the claim can't drift.

### A7a-8 — Audit + retention/deletion policy (threads c, d)

- Write the Alpha retention policy and fix the verified gap: `delete_run` drops `manifests` (`persistence.py:2040-2060`) — at the 30-day default, every sealed manifest dies and `/verify/{hash}` 404s. Governed-write seals are the audit trail; they must outlive content.
- Policy proposal [§8 Q5]: **manifests + decisions + ledger never swept** (small, content-free-ish: hashes/principals/$ — same rationale as ledger survival, WP-01); run content/artifacts keep the TTL. Implement as a carve-out in `delete_run`/`sweepable_runs` or an export-on-seal job — pick the cheaper correct one.
- Extend policy to the whole stack honestly: product DB (`ewcp_execution_runs`, threads — no TTL today), ERP draft POs (never auto-delete — business records), CF Access/request logs (retention at Cloudflare).
- **DoD:** `docs/ops/RETENTION_POLICY.md` (what lives how long, where, who can delete, what survives user-deletion); code change with tests; a sealed manifest verified still verifiable after a simulated TTL expiry.

### A7a-9 — Alpha Checklist assembly (exit)

- Consolidate every WP's evidence into `docs/program/ALPHA_CHECKLIST.md`: each row = gate, evidence link, G1′ vs G1 provenance label, pass/fail. Any security-gate FAIL → NO-GO (MEP §6 verbatim).
- Include the honesty declarations: foreground-only recovery; advisory-tier M2M authz while `X-Ewcp-Actor` stays assertion-based; `X-Frappe-Request-Id` correlation; CF-edge plaintext residency caveat; pane-lane best-effort caps.
- **DoD:** a fresh session can re-run the checklist from docs alone; founder signs GO / CONDITIONAL GO / NO-GO with named disclosures.

---

## 3. The 8 C05 pre-prod proofs → concrete evidence artifacts

C05 (answered 2026-10-09): "8 proofs required pre-prod" for enabling real ERP writes. Status column reflects merged-vs-held evidence **today**; A7a-4 turns it into the acceptance checklist.

| # | Proof (C05 wording) | Mechanism | Evidence artifact | Status today |
|---|---|---|---|---|
| 1 | auth required + approver binding | `REQUIRE_AUTH` + tenant keys; `_actor`; `check_approval_allowed` + `EWCP_WRITE_APPROVERS` roster | kernel tests (401/403 matrix); live trace: decision row + PO `ewcp_approved_by` show the authenticated principal | machinery merged (W1 #125); **roster unset** — §8 Q2 |
| 2 | separate authority | approver ≠ requester default; `EWCP_WRITE_ALLOW_SELF_APPROVAL` opt-out only | test `approver_is_requester`→403; #127 E2E approved as `user:op` ≠ requester | proven on G1′ |
| 3 | payload-hash binding | `verify_executable` recompute + decision `payload_hash` | kernel tests; #127 live: mutated payload same key → `mismatch`, run FAILED, zero second PO | proven on G1′ |
| 4 | perms (ERP principal) | `EWCP Write` role (create/write/read, no submit/cancel/amend); UP Company scope enforced by `insert()`; `NotFoundOrDenied` normalization | `bench run-tests` 22/22 on G1′ (erp-app #3+#4); `SHOW INDEX` unique key; submit-probe 403 | proven on G1′; #4 held |
| 5 | idempotency | `ewcp_idempotency_key` unique field; replay→`replayed:true`; mismatch→409 | `test_erp_writes.py` (26); #127 live replay one-PO | proven single-caller; **two-worker live race pending** (A7a-4) |
| 6 | UNKNOWN reconcile | timeout → lookup-by-key → bounded retry/UNKNOWN, never blind create | #127 live: backend-down mid-dispatch → `unknown`/`reconcile_unreachable` → AWAITING_INPUT → nothing landed | proven for never-landed; **committed-then-timeout live fault injection pending** (A7a-4) |
| 7 | no unrestricted write APIs | generic surfaces (`/api/resource`, `client.insert/save/submit`, `savedocs`) denied by role for the principal + **audit sweep flags keyless POs** | role-deny tests on G1′ | deny proven; **detection sweep not yet built** (A7a-4) |
| 8 | default-deny `external_write` | `EWCP_EXTERNAL_WRITE_ALLOWLIST` — unset = capability 404s, app boots; kill-switch on env revoke | kernel tests (flag unset/set) | proven kernel-level; re-verify on Alpha host (A7a-7/9) |

---

## 4. Pre-Alpha checklist — what MUST be live-verified on prod-shaped G1 vs what G1′ suffices

C01-B: G1′ suffices until Alpha; prod-shaped staging mandatory before real-user acceptance. Applied concretely:

| Check | G1′ suffices | MUST be prod-shaped (G1 / real host) |
|---|---|---|
| Contract mechanics: schema, payload-hash, idempotency, UNKNOWN reconcile, role-deny, hash-mismatch fail | ✅ (already mostly proven; re-run on pinned stack) | — |
| Write-negative matrix + audit join | ✅ | — |
| Tenant isolation matrix (kernel/ERP mechanics) | ✅ | browser multi-user flows → prod-shaped |
| Real-user auth: Access OTP → product session → actor mint | — | ✅ (needs tunnel + domain + real sessions; cannot exist on localhost) |
| SSE-over-tunnel `joinRunStream` | — | ✅ (the measurement is the gate) |
| Model provider routing + capacity under concurrency | kernel-level ✅ | provider keys + real host measurement ✅ |
| Cost caps math (ledger/reservations) | ✅ | — |
| Retention/manifest survival | ✅ (code-level) | host env-var pin ✅ |
| ERP multi-Company RBAC on real site | G1′ synthetic Companies ✅ | before **real ERP writes** → G1 (post-Alpha anyway) |
| Backup/restore, release manifest | — | **A7b**, not this stage |
| Residency: egress modes + CF-edge disclosure | kernel/product tests ✅ | disclosure text on real deploy ✅ |

---

## 5. Sequencing vs held PRs

| Held PR | Repo | A7a dependency |
|---|---|---|
| #127 erp_writes + GP-03 E2E | kernel | A7a-4 machinery (execute path, ErpWriteClient); its evidence feeds §3 rows 2/3/5/6 |
| #129 ADR-0007 actor contract | kernel | docs contract A7a-2 cites; pins dev-mode/forged-header behavior |
| #46 X-Ewcp-Actor minted server-side | product | **hard dep of A7a-2** — the anti-impersonation boundary |
| #54 F2 integrity flag | product | feeds §8 Q4 (advisory flag vs provenance join) |
| #55 F1 egress genai + tenant stamping | product | **hard dep of A7a-6** — `approved_cloud` is broken without it; also fixes forged `ewcp_egress_mode`/`kernel` ctx keys |
| #57 composer-uploads resolve | product | real-user file flows (A7a-3 UX cells) |
| erp-app #4 oracle normalize | erp-enterprise-app | A7a-3 isolation cells (uniform `NotFoundOrDenied`) |

Order: (0) founder dispositions all 7 → A7a-1 re-baseline → then A7a-2/3/4 in parallel (different repos), A7a-5/6/7 in parallel, A7a-8 anytime, A7a-9 last. No new PR may weaken a held PR's boundary property to land faster.

---

## 6. Honest risk table — what breaks when real users replace the operator

| # | Risk | Evidence basis | Impact if it fires | Plan coverage |
|---|---|---|---|---|
| R1 | **Model quota collapse** — Gemini free ≈20 req/day; measured runs cost 7–35 calls each; 2 concurrent runs already 429 | RISKS B2 + GP01_REEVAL F3 | Alpha unusable day-1 | A7a-6 + §8 Q3 — the biggest Alpha blocker |
| R2 | **Session/auth first enablement** — every recipe today is `DEER_FLOW_AUTH_DISABLED=1`; auth-on is untested with `ewcp_core`; orphan-thread migration unexercised on our data | product `auth_middleware.py` + all dev recipes | users can't log in, or worse, wrong-user sessions | A7a-2 (live on prod-shaped only) |
| R3 | **Actor spoofing until #46 merges** — today any client can send `X-Ewcp-Actor: user:admin`; kernel records it (advisory-tier M2M authz) | #129 ADR text | forged approvals/requesters in audit chain | A7a-2 gates on #46 |
| R4 | **Approver vacuum** — `EWCP_WRITE_APPROVERS` unset ⇒ any authenticated principal approves governed writes | `app.py:441-448` docstring | unauthorized draft POs | §8 Q2 roster decision |
| R5 | **F2 fabricated content** — existence flag verified on a fabricated GeoJSON run (reproduced); chip can't catch content provenance | #54 branch `F2_FABRICATION_GUARD.md` re-probe | users trust a "verified" deliverable that's fabricated | §8 Q4 + A7a-5 bounded join |
| R6 | **Retention kills the audit chain** — `delete_run` drops `manifests`; at 30 d default, `/verify` links for governed-write seals 404 | `persistence.py:2040-2060` | proof-of-approval gone while the PO lives in ERP | A7a-8 carve-out |
| R7 | **GET-SSE over tunnel** — community-reported buffering; a "frozen" 30 s run reads as broken | INFRA_EVAL §1 + cloudflared #1449/#1496/#199 [community report] | broken UX at best, abandoned Alpha at worst | A7a-7 must-measure + mitigation ladder |
| R8 | **Single-process concurrency** — one uvicorn + SQLite `_lock`; runs in threadpool; `run_rate_limit` 30/min | `create_app` defaults; `SqliteStore` lock model | serialized runs under 5 users — probably survivable, unmeasured | A7a-5/6 concurrency probe |
| R9 | **Cap bypass under kernel-unreachable** — pane lanes apply spend best-effort: a failed read logs and proceeds | `docs/ops/ENV_VARS.md` stated limitation | metering drift ≠ enforcement | A7a-6 records the honest bound; no silent fail-open claimed |
| R10 | **`/verify` public-by-design** — hash = capability; manifests carry verdicts/artifact names | `app.py:4375-4398` | a leaked hash discloses run existence | §8 Q6 — accept-and-document or gate |
| R11 | **Sandbox resource growth** — one sandbox+netproxy container pair per (user,thread); 3 pairs observed in a single eval | GP01_REEVAL | docker-host RAM/disk pressure with 5 users × threads | A7a-7 `docker stats` baseline + measurement |
| R12 | **ERP-side principal is a single identity** — all writes `owner=ewcp-agent@…`; a tenant-key holder could call the bridge directly with a fabricated approval block | A5b §3.2/Q7 | unauthorized draft POs with valid-looking stamps | §3 row 7 detection sweep + stamped-field audit join |
| R13 | **Config drift** — `config.yaml` gitignored; Alpha host config is manual | product blueprint notes | unrepeatable deploy → unreproducible checklist | A7a-9 captures exact config as an evidence artifact |
| R14 | **CF-edge plaintext residency** — Access/Tunnel decrypts at edge; "data never leaves our infra" would be false | INFRA_EVAL §1 | a residency misclaim to users | A7a-7 copies the disclosure into the checklist |
| R15 | **Auto-accept misconfiguration** — `EWCP_AUTO_ACCEPT_VERIFIED=1` on a keyed deploy silently inflates the accepted denominator | `app.py:507-517` | dishonest metrics at the gate | A7a-9 pins the env (recommended OFF, §8 Q8) |

---

## 7. Non-goals

- A7b release mechanics: pinned images, bootstrap, backup/restore rehearsal, runbooks, GO sign-off.
- Enabling real ERP writes — C05 holds them disabled until all 8 §3 proofs + explicit founder GO; A7a produces the checklist, not the enablement.
- Per-user ERP identity — service-account principal stays for Alpha; delegated identity is post-Alpha.
- F2 as a solved problem — bounded provenance spot-check only; content-verification machinery is a research problem, honestly deferred unless §8 Q4 says otherwise.
- Multi-tenant GA / scale-out — Alpha is 1–5 users on one docker host; multi-process serving and production DB choice are named for A7b.
- VN compliance / e-invoice — B-G2/G3, a pilot gate.
- New packs, new agent features, `/capabilities` registry — none.

---

## 8. Open questions for founder [decision]

1. **Alpha tenant shape:** one shared kernel tenant for all users (per-user `user:` actors; scoping at product session layer) vs per-user tenant keys. *Recommend shared tenant* — simpler, matches "kernel tenant = deployment"; user isolation is a product-auth property. [decision]
2. **Approver roster + self-approval:** concrete `EWCP_WRITE_APPROVERS` principals for Alpha, and whether `EWCP_WRITE_ALLOW_SELF_APPROVAL` stays unset when real ERP writes eventually enable. *Recommend: roster = founder + one named delegate; self-approval OFF for real writes.* [decision]
3. **Alpha model provider:** (a) paid Gemini key — cheapest reliable, needs spend approval; (b) codex-pool ChatGPT as product model — accounts exist, but quota/ToS as a product backend unverified; (c) Workers AI `llama-3.3-70b` non-sensitive + existing key for sensitive — free but adds routing complexity; (d) Ollama — pending C03 spike verdict. *Recommend measuring (b) capacity first, else (a) — this is the Alpha-blocking decision.* [decision]
4. **F2 depth for Alpha:** ship the advisory integrity chip + honest disclosure, or also land the bounded provenance spot-check (claimed artifact ↔ producing tool call). *Recommend advisory + disclosure for Alpha; the join only if it lands inside A7a-5's bound.* [decision]
5. **Manifest/audit retention:** keep `manifests` + `decisions` unswept (like ledger/metric_events — small, content-light) vs export-on-seal vs longer TTL. *Recommend never-swept manifests/decisions; run content stays 30 d.* [decision]
6. **`/verify` permalink scoping:** stays public-by-design (hash-as-capability, shareable customer proof) vs tenant-gated. *Recommend keep public + document.* [decision]
7. **CF domain + account:** the PoC's hard gate — founder supplies one domain on a Cloudflare Free zone + Zero Trust access. Tailscale free as plan-B if SSE mitigation fails? [decision]
8. **`EWCP_AUTO_ACCEPT_VERIFIED` for Alpha:** recommended OFF (keyed deploy default is already off — pin it so the accepted denominator stays honest). [decision]
9. **Alpha user list:** the 1–5 emails for the Access policy, and who is the operator/admin vs plain users. [decision]

---

## 9. Assumptions / not-yet-verified register

- **[giả định]** DeerFlow auth-on + `ewcp_core` extension coexist cleanly — the session-uid path (`get_effective_user_id`) is what #46 binds; untested combination until A7a-2 runs live.
- **[giả định]** Product authz already scopes thread/run listings per user (upstream `authz`); A7a-3 measures rather than assumes.
- **[giả định]** A second Company + second tenant can be seeded on G1′ without touching the deployed bridge contract (fixture-level change in `erp-platform-deploy/scripts/seed_dev.py`).
- **[giả định]** The provenance spot-check can read enough run-trace data (tool-call log vs `present_files`) to make the join without a framework; if not, A7a-5 records the gap instead of building one.
- **[suy luận]** Manifests/decisions are small enough that never-swept is safe for Alpha scale (tens of KB per governed run); a later retention cut can still anonymize.
- **[suy luận]** codex-pool as a product model backend is a usage-policy question, not a technical one — no assumption made about ToS.
- **Verified:** held-PR list is current as of 2026-10-09 17:5x UTC (`gh pr list` on all four repos); kernel `main` HEAD `347a824`; product open PRs #46/#54/#55/#57; erp-app #4; kernel #127/#129.
- **Verified:** `manifests` are deleted by `delete_run` (`persistence.py:2040-2060`) — the retention/audit gap in R6 is a code fact, not a hypothesis.
- **Verified:** `/verify/{manifest_hash}` is deliberately public (`app.py:4375-4398` docstring).
- **Verified:** `EWCP_WRITE_APPROVERS` unset ⇒ any authenticated principal approves (`app.py:441-448` docstring).
- **Not verified:** committed-then-timeout write window (unit-covered only, per #127); two-worker live race on G1′; SSE buffering on a *named* tunnel (community reports are Quick-Tunnel/proxy); aio-sandbox on arm64.
