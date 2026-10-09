> **CANONICAL PROGRAM PLAN** — imported verbatim from the founder-approved `/goal` document dated 2026-10-09 (Devin session attachment `EWCP_MASTER_EXECUTION_PLAN_2026-10-09.md`). Edits to this file follow the docs-only PR process; execution status lives in `PROGRAM_STATUS.md`, not here.

# EWCP × ERPNext — Master Execution Plan (Devin `/goal`)

> **For agentic workers:** REQUIRED SUB-SKILL: use `superpowers:writing-plans` to turn each bounded work package into an executable, test-first plan; use `superpowers:subagent-driven-development` or `superpowers:executing-plans` task-by-task; use `superpowers:verification-before-completion` before every DONE claim. All tasks have explicit checkboxes, review gates and evidence requirements.
>
> **Document status:** proposed **PROGRAM MASTER PLAN** for founder review; execution stages must follow the repo's approved decisions and existing merge safeguards. This is not authorization for production writes, irreversible actions or unattended production deployment.
>
> **As-of:** 2026-10-09, Asia/Ho_Chi_Minh. **Plan owner:** EWCP Product Architecture. **Execution agent:** Devin AI `/goal`. **Scope:** Track A (AI Product + Kernel), Track B (ERPNext implementation), Track C (founder/business gates), cross-repo Alpha → pilot → repeatable commercial deployment.
>
> **Plan home after founder approval:** `hoangtien07/enterprise-work-control-plane/docs/program/MASTER_EXECUTION_PLAN.md` (private kernel repo as documentation hub). Do not create a fifth active repository or duplicate the canonical plan into every repo.

**Goal:** Deliver a self-hostable, cost-controlled, Claude-like enterprise AI workspace that solves genuinely new general tasks, calls typed governed ERPNext capabilities when useful, produces inspectable outputs and safely proposes/executes authorized business actions; then validate it with a real pilot and a repeatable deployment package.

**Architecture:** `ewcp-product` (DeerFlow native agent + UI) → optional `enterprise-work-control-plane` governed HTTP/M2M capability path → `erp-enterprise-app` Frappe bridge → ERPNext v16. General tasks may execute directly in DeerFlow. `erp-platform-deploy` owns release/build/ops. Neither the kernel nor the ERP is a general-agent replacement.

**Tech stack:** DeerFlow fork (LangGraph, Python/FastAPI gateway, Next.js/React UI, extensions, sandbox), EWCP Kernel (Python/FastAPI, SQLite development persistence and provider gateway), Frappe + ERPNext v16 (MariaDB/Redis/queues), Docker/Compose and later production-appropriate deployment, model APIs and optionally Ollama/vLLM after measured qualification.

**Spec and authority (read in order):**
1. `enterprise-work-control-plane/docs/strategy/DECISIONS_2026-10.md` (latest founder decisions, including Batch 7–11).
2. `enterprise-work-control-plane/docs/architecture/REPOSITORY_MAP.md` (branch and source ownership).
3. `enterprise-work-control-plane/docs/strategy/EXECUTION_STRATEGY_VNEXT.md` (Track A–C updates; replaces stale council sequencing).
4. `enterprise-work-control-plane/docs/reviews/erpnext-council-2026-10/{README.md,W2-erpnext-capability-audit.md,W4-redteam-roadmap.md,FAC-audit.md}` (background; **older statuses can be stale**).
5. `ewcp-product/docs/vnext/{MIGRATION_AUDIT.md,PHASE1_BASELINE.md,A3_DURABILITY.md,A3_SMOKE.md,A3_SURFACE.md,A3_BUDGET_ADMISSION.md}`.
6. Current code, GitHub PRs, CI, runtime proof. **Code/test evidence outranks a roadmap status claim.**

---

## 0. What success looks like (business + engineering)

**Product promise:** A user opens **one EWCP Workspace** and states an outcome in natural language. For unconstrained work the agent plans/uses native tools/files/code/research, observes results, iterates and returns a usable deliverable; for enterprise actions the same agent uses typed permissioned capabilities, shows sources/proposals and obtains required approval. **Kernel verification is optional for exploratory tasks, mandatory only when a selected governed contract requires it.**

**Alpha acceptance scenarios (hard requirements):**
- **GP-01 — general-purpose breadth:** Given heterogeneous Excel/CSV/docs and an unfamiliar request (not a pre-coded outcome pack), the agent uses native tools, diagnoses input issues, creates a correct workbook/report, responds to one correction and makes final files retrievable. Measure completion, intervention, time, spend. Do not force a pack, acceptance contract, approval or seal on a normal exploratory query.
- **GP-02 — governed ERP intelligence:** "Công nợ khách hàng X ở Công ty Y, khoản nào quá hạn, nguồn dữ liệu là gì?" Agent reads ERPNext through authorized user/Company scope; reconciles from a second trusted ERP view or defined source checks; responds with provenance and fails closed on unauthorized Company/customer. No unauthorized cloud egress.
- **GP-03 — hybrid with approved ERP write:** From a purchase request, agent reads vendor/inventory/requirements, prepares a comparison/report and draft PO proposal, checks typed capability/policy, obtains authorized approval **bound to canonical payload hash**, writes through whitelisted Frappe bridge, read-backs the PO, handles duplicate/retry/timeout `UNKNOWN`, and emits an audit/verification trail. **GP-03 remains within Alpha** per founder Batch 7.
- **General Work & Enterprise governed capability co-exist:** Same chat/workspace and the same user-level WorkRun/ExecutionRun correlation; capabilities enrich agent breadth rather than constrain it.

**Success metrics (instrument, no fabricated numeric performance targets):** first-pass verified result rate; independently accepted outcomes; first correction success; unauthorized writes (must be 0 in test); duplicate external writes (0 in replay tests); tenant/Company leak (0 in negative tests); live completion rate, time-to-accepted-work, LLM calls/tokens, retries, budget-deny events, tool/sandbox cost coverage, **Governed CpAO** separately from any future platform-wide metric. Capture baselines, define numeric pilot targets with the customer **before** declaring GO.

**Non-goals unless founder opens a new gate:** rebuild ERP/accounting; rewrite agent loop, LangGraph, memory or sandbox; automatic multi-agent for every task; separate ERP chatbot; workflow builder; custom office engine; marketplace/registry service; Odoo adapter now; third Product Core microservice; proprietary Frappe licensing decision without review; DSSE/asymmetric seal now; default paid sandbox SaaS for residency customers; giant Solver Lab tournament (explicitly cancelled); blanket mandatory governance on every chat message.

### Canonical systems / ownership

| Repository | Base branch for feature PRs | Owns | Must NOT own |
|---|---|---|---|
| `hoangtien07/ewcp-product` | **`product/vnext`** | DeerFlow agent, gateway integration, auth surface, chat/workspace, ExecutionRun **projection**, browser UX | ERP rules, kernel truth, ERP writes, duplicate harness |
| `hoangtien07/enterprise-work-control-plane` | `main` | Governed WorkRun, packs, validation/seal/verify, action policy/approval, spend ledger, M2M capability server, program docs | User-facing general agent runtime, ERPNext ORM implementation |
| `hoangtien07/erp-enterprise-app` | `main` | In-ERP Frappe app and `integrations/ewcp_bridge` reads/writes/permission/idempotency, VN customizations | A separate `erp-ewcp-bridge` repo or external general-agent loop |
| `hoangtien07/erp-platform-deploy` | `main` | Docker/release pins, site lifecycle, backup/restore, operating runbooks | Business code, credentials in Git |
| `hoangtien07/erpnext` | upstream v16 mirror | ERPNext source of record (vendor pin) | Custom feature PRs; keep mirror clean |

**Strict branch rules:** `ewcp-product/main` = upstream mirror (never business-feature target); `ewcp-product/ewcp/main` = frozen legacy reference; active development = `product/vnext`. One PR per meaningful concern, cross-repo PRs linked by integration ID. Never use generic instructions “branch from main” for all repos. No blind auto-merge of kernel `main`, irreversible deployment or security changes; respect existing repo/founder merge guards.

### System boundary sketch

```mermaid
flowchart TD
  U[Enterprise user] --> UI[EWCP Workspace / DeerFlow Product]
  UI --> G[DeerFlow native general agent and sandbox]
  UI --> P[ExecutionRun projection / authenticated gateway]
  G -- typed governed capability --> K[EWCP Kernel HTTP / M2M]
  P -- governed work / review --> K
  K --> B[ERP Bridge inside erp-enterprise-app]
  B --> ERP[ERPNext v16 system of record]
  D[erp-platform-deploy] -. releases and observability .-> UI
  D -. releases and observability .-> K
  D -. releases and observability .-> ERP
```

**Trust boundaries:** Native general tools allowed for normal work but never to bypass governed ERP write authority; all ERP data access passes an enforceable identity/company authorization boundary; egress policy applies to model, tools and sandbox network as appropriate. Mode controls verification/acceptance; **action policy controls write permission** independently.

---

## 1. Verified implementation baseline — do not redo completed stages

**Evidence frozen at plan creation (2026-10-09):**

| Item | State | Evidence/source | Follow-up |
|---|---|---|---|
| A1 vanilla/deer-flow baseline | DONE in prior plan | `ewcp-product` baseline docs + product branch history | Re-run on release candidates; not an implementation backlog |
| A3 T1–T8 Product Core port | **MERGED** | Product `product/vnext` tip `50b0a7fc1ac8224e86b879fbf07c0aaed25e044d` (PR #36) | New multi-repo pinned smoke required |
| A3 6/6 live measured proof | REPORTED + documented | `ewcp-product/docs/vnext/A3_SMOKE.md` (real stack; older Kernel SHA `9d26e54`) | Re-test with current Kernel `d7dd11b` and secure auth; not proof of ERP integration |
| A2′ CpAO semantic correction | **MERGED** | Kernel PR #109, kernel `main` `d7dd11b63af5c55f6958bf5ba4819c5b927f3ce4` | Close issue #105 only after verify; retain trust-level/coverage caveats |
| A3 budget admission, actor binding | MERGED | Kernel PR #107/#108 and Product A3 code | Validate real protected mode and $ accounting before customer use |
| FAC | static audit PARTIAL | `FAC-audit.md` | Runtime test later on G1 site; do not treat as production transport yet |
| ERPNext v16 mirror | EXISTS | `hoangtien07/erpnext`; vendor pin `7474d9e` in seed deploy manifest | Verify Frappe/ERPNext compatible tag and image in G1 |
| ERP Frappe app | SKELETON | `erp-enterprise-app/main` `963ba13b228067a9a7e72ceb240874276110c832` | `authorization.py`, `idempotency.py` are TBD stubs, not ERP integration |
| Deployment repo | SEED ONLY | `erp-platform-deploy/main` `871c826d56adbddbffa969e0fb155c1802d021cb` | `releases/bootstrap.yaml` includes `TBD` refs; not a deploy |
| Issue #110 cost retention | OPEN | Kernel issues | Pre-Alpha production gate |
| Issue #111 auto-accept recovery | OPEN | Kernel issues | Recovery milestone / pre-customer gate |
| ERPNext site G1 | **NOT VERIFIED** | No deployment evidence in checked repos | Environment gate blocks A4 runtime proof |

**Known documented A3 limitations (must not be hidden):** Foreground-only recovery; no service/cron background AgentRuns identity; a gateway process SIGKILL during a run was reconciled to `failed` in A3 E2E; `local_only` negative policy denial tested but positive local inference was **not** tested; A3 governed ExecutionRun currently creates a small DeerFlow bookkeeping run/model call; public verify permalink is not yet a signed-share flow; egress/cost UI denial handling is basic. `A3_SMOKE.md` is evidence of what it measured, not proof of general long-running durability, secure multi-tenancy or positive local model quality.

**Freshness rule for Devin:** Before every stage, fetch branch tips and PR status again. Update a **state matrix** with `CODE_MERGED`, `DOC_ONLY`, `CI_PASS`, `LIVE_PROOF`, `BLOCKED` independently. A previous screenshot or this baseline is not permission to assume work is still incomplete or complete.

---

## 2. Execution operating system for `/goal` (mandatory)

### 2.1 One canonical program ledger

Maintain in Kernel docs hub **after the first approved docs-only PR**:

```
docs/program/
  MASTER_EXECUTION_PLAN.md              # this document; source of truth
  PROGRAM_STATUS.md                     # live task/gate table, compact
  DECISION_QUEUE.md                     # only actual founder decisions
  RISKS_BLOCKERS.md                     # reproducible blockers, owners, expiry
  RELEASE_EVIDENCE.md                   # SHA-pinned tested bundles
  plans/YYYY-MM-DD-<stage>-<slice>.md    # Superpowers task plans
  evidence/<stage>/<integration-id>.md   # test/CI/runtime evidence links
```

Prefer these files to creating an issue/tracker service. Other repos only link to the canonical plan and track their PRs; do not clone or fork the master document across repos.

Every task has the following ledger fields:

`ID | owner/repo | branch/base | dependency | state | next_action | PR/commit | test_evidence | risk | decision_needed | resumed_at`.

States: `NOT_STARTED`, `IN_PROGRESS`, `PR_OPEN`, `REVIEW_REQUIRED`, `BLOCKED_ENV`, `BLOCKED_FOUNDER`, `BLOCKED_QUOTA`, `FAILED_VERIFICATION`, `MERGED_UNVERIFIED`, `VERIFIED_DONE`, `DEFERRED`. **Merged is not the same as verified.** Do not mark `VERIFIED_DONE` without a complete supporting command/run and required E2E artifacts.

### 2.2 Session loop (repeat for each task, even after context reset)

1. `SYNC`: Fetch latest `DECISIONS`, master plan, `PROGRAM_STATUS`, repo heads and open PRs. Resolve contradictions by explicit priority: new founder decision > prior founder decision > approved architecture/spec > stage plan > worker assumption. Record inconsistencies before writing code.
2. `SELECT`: Choose the highest-priority **unblocked** task on the dependency critical path. Do not open several PRs modifying the same files simultaneously. If primary path is environment-blocked, choose the next independent parallel task (e.g., licensing analysis, test harness or deterministic read fixture), not speculative feature work.
3. `DESIGN`: For new stage: short design or spike as appropriate; `superpowers:writing-plans` produces a per-stage or per-slice plan with exact code paths verified on current HEAD, interfaces, tests and DoD. Obtain founder review for changes to architecture, authority, migration policy or external write semantics. Routine execution inside approved boundaries may proceed per existing founder merge rules.
4. `EXECUTE`: Isolated feature branch / worktree, TDD red→green; one bounded concern per PR; rerun suite. For cross-repo contracts, define producer contract and contract-test fixtures first; then implement consumer on pinned producer SHA.
5. `REVIEW`: Inspect diff, run appropriate unit/integration/negative tests, confirm host/production seam (not mocks only), enumerate limitations, request independent review for high-risk changes. No fake “all green” from a subset.
6. `MERGE`: Use correct base branch and authorized controls; preserve provenance (`integration_id`, corresponding PRs, tested SHAs). Never bypass a founder-required guard even when a PR says ready.
7. `CHECKPOINT`: Commit status row with exact `PR`, `SHA`, proof log, blockers, and `NEXT` (one executable next action). Update release manifest only with SHAs **tested together**. If test fails, mark failure and keep task open.
8. `REPEAT`: Continue until hard founder gate, real external dependency, true quota exhaustion or agreed Alpha/pilot gate. A blocked task does not block unrelated ready work.

### 2.3 Stop/escalation rules — no silent policy changes

**STOP and ask founder** for: production write to ERP/customer data, destructive DB/infra changes, exposure of sensitive ERP data outside approved boundary, enabling externally accessible app with weak auth, security controls weakened, license/distribution commitment, non-reversible upgrades, paid infrastructure/API spend beyond assigned budget, change to approved 3+1 topology, scope expansion > one phase, and GP-03 removal from Alpha.

**Continue autonomously** for: docs/status updates, unit tests, mock/synthetic fixtures, implementation of approved endpoints, compatible non-destructive refactoring required by tasks, narrow bugfixes and PR preparation. No repeated preference interviews on already settled Batch 7–11 decisions.

**Blocked quota:** avoid switching authentication or billable provider without approval. Use fixtures/contract tests, deterministic work, offline static review; record actual remaining provider constraints; do not treat a fake model result as a live-proof result.

**No environment:** Use contract tests and fixtures to make progress, but keep E2E environment gate BLOCKED. No “site deployed” claim until boot, versions, RBAC, sample transactions, test log and URL evidence exist.

### 2.4 Budget & autonomy guardrails

- Budget admission is Kernel-authoritative for model calls; bounded reservations and physical-call retries; pre-call deny on cap. Do not use locally estimated spend as an enforcing authority when the Kernel is unavailable.
- No subagent swarm by default; allow parallel agents only on independent task/repo/file boundaries with separate tests and reviews. Do not compete with quota-constrained long `/goal` session.
- Log provider model, input/output tokens (when available), calls, reserves/settles, tool/sandbox costs and coverage. Model usage claims backed by telemetry.
- No generic SaaS fallback in `local_only` deployments. If a model is not qualified locally, mark capability unavailable with an actionable reason.

### 2.5 Master dependency graph

```mermaid
flowchart LR
  S0[SYNC0: merged baseline + decision lock] --> S1[OPS1: site G1 environment]
  S0 --> S2[SEC1: local/residency positive feasibility]
  S0 --> S3[ACC1: CpAO/retention issue gates]
  S1 --> S4[ERP-R: scoped reads + FAC runtime verdict]
  S4 --> S5[CAP: typed invoke capability]
  S5 --> S6[ERP-W: approved draft PO + UNKNOWN]
  S2 --> S4
  S3 --> S7[UX: unified experience + cost]
  S6 --> S7
  S7 --> S8[ALPHA: GP01/02/03 + security + ops]
  S8 --> S9[PILOT: real users and VN compliance]
  S9 --> S10[PRODUCTIZE: install/upgrade/support/commercial]
  S1 --> G2[ERP B-G2/G3: VN localization + e-invoice]
  G2 --> S9
```

**Parallel critical path:** B-G1 provisioning + local-model positive proof + identity/cost hardening may proceed concurrently, provided no two workers edit the same repo paths or deploy to the same staging site without coordination. **Minimal A5 draft-PO contract need not await full B-G5** (founder-approved amendment).

---

## 3. Track A: EWCP Product + Kernel — executable work packages

### WP-00 — Program synchronization & A3 release verification (0.5–1 work block)

**Repos:** Kernel docs hub, Product and Deployment (read-only until docs PR). **Depends:** none. **Status:** READY. **Owner:** orchestrator.

**Files:** create canonical `docs/program/{MASTER_EXECUTION_PLAN,PROGRAM_STATUS,DECISION_QUEUE,RISKS_BLOCKERS,RELEASE_EVIDENCE}.md` in kernel; document links to current Product `docs/vnext/A3_SMOKE.md`, etc. Avoid duplicating source specs.

**Interfaces:** Input GitHub branch/PR/CI status; output `ProgramStatus v1` + initial `tested_shas` (provisional until new integrated test).

- [ ] Check all 4 branches; verify PR #109 `merged_at`, PR #36 and current CI. Update exact HEADs.
- [ ] Inventory current real Product extension endpoints and Kernel authentication route contract; do not assume roadmap endpoints exist.
- [ ] Inventory open issues #105/#110/#111; close #105 only when PR #109 merged and semantic tests observed.
- [ ] Check `config.yaml` local untracked plugin config for stale `ewcp_packs` reference. Prepare a narrowly scoped and reversible fix **only with approval required by current Devin UI**; do not commit credentials or local secrets.
- [ ] Re-run A3 smoke against **current pinned Product+Kernel pair**, not just historical Product A3 smoke against older Kernel.
- [ ] Record PASS/FAIL, environment, log/trace and tested SHA pair. Seed `PROGRAM_STATUS` with A3 DONE, G1 NOT VERIFIED, App/Deploy SKELETON.
- [ ] Commit docs/status-only PR to kernel `main`; check repository governance.

**Exit:** No duplicate A3 work; accurate state ledger; Kernel↔Product smoke passes or documented blocker. **Kill/ruling:** if new Kernel API incompatibility found, open narrow compatibility fix PR before A4.

### WP-01 — Cost ledger correctness + retention (issues #110/#111; A7 prerequisite)

**Repo:** Kernel `main`. **Depends:** WP-00. **Status:** READY, bounded; #110 required before Alpha production, #111 reliability follow-up.

**Existing paths:** `src/ewcp/kernel/persistence.py`, `src/ewcp/api/app.py`, `src/ewcp/kernel/run.py`, `tests/test_cost_per_accepted_outcome.py`. Verify current line ranges before editing.

**Interfaces:** existing `/metrics/cost-per-accepted-outcome`, `/workruns/{id}/accept`, outcome events `verified` vs `accepted`; no new semantic shortcut.

- [ ] Pin invariants in tests: VERIFIED+manifest+verified event atomic; no `accepted` on seal; acceptance requires eligible verified run; idempotent under 2 independent DB connections.
- [ ] Design **retention-stable accounting** preserving tenant-scoped spend denominator/numerator after run content and artifacts are legitimately deleted; separate financial telemetry retention from PII/artifact retention, with an explicit time-window policy.
- [ ] Red test: run accepts, incurred costs, then `delete_run`/cleanup; 30-day CpAO must not silently lose cost while retaining acceptance event. Include failed-run spend in numerator.
- [ ] Minimal schema/aggregation fix (no new telemetry service); migration on copy of representative DB, repeated migration is idempotent, no cross-tenant joins.
- [ ] #111: red test crash after verified commit but before auto-accept event; define safe reconciliation idempotent on restart without forging human acceptance. Distinguish policy, tenant-level service and authenticated user actor.
- [ ] Run targeted tests and full `python -m pytest -q`; update issue #110/#111 evidence and close only after proof.

**Exit:** stable numerator/denominator after retention; no duplicate events on recovery. **Non-goal:** full Platform CpAO or human identity federation in this task.

### WP-02 — Local inference and residency qualification (must precede sensitive GP-02)

**Repos:** Product (policy/agent), Deployment (model test manifests). **Depends:** WP-00. **Status:** READY IN PARALLEL; founder has specified customer no-egress requirement.

**Existing proof:** A3 local-only **negative** denial; no positive Ollama/vLLM tool-use E2E. Native config and `ewcp_core/egress_policy.py`, `model_policy.py` are available.

- [ ] Inventory real model endpoints and sandbox network capabilities for Product deployment. Explicitly classify prompt payload, ERP data, tool results, artifacts, logs and exports.
- [ ] Prepare one **positive local-only** inference test (Ollama or vLLM, compatible model selected from actual available hardware), showing model/tool completion with network egress disabled. It is a feasibility spike; not blanket endorsement of small models.
- [ ] Negative red test: local_only + attempt to invoke external model, generic outbound HTTP in sandbox/tool, unauthorized MCP destination, and artifact export → all denied with no external call. Re-check `intercepting=True` host seam regression.
- [ ] Verify single native task with tool calling, structured result, multi-step correction and actual local model. Record completion quality, tokens/time, memory requirements and cost assumptions.
- [ ] If no available GPU/hardware, run API-interface tests with a stub but leave **LIVE_LOCAL_QUALITY = BLOCKED_ENV**, not PASS. Present minimal infrastructure options and require founder budget decision before provisioning.
- [ ] Record allowed `local_only`, `approved_cloud`, `restricted` mode matrix by data classification, with fail-closed behavior on missing enforcement.

**Exit:** no-egress policy negative tests PASS; positive local-model scenario measured or explicit customer blocker. **Kill:** cannot satisfy confidentiality with currently selected sandbox/provider → disable ERP general-lane data use, continue synthetic ERP tests.

### WP-A4a — ERP read contract and FAC runtime decision (GP-02 preparation)

**Repos:** ERP App (read auth module), Kernel (capability integration), Deployment (G1 env). **Depends:** G1 site ready + WP-02 egress gate. **Status:** ENV BLOCKED until G1. Can draft contract before site.

**Existing paths:** `erp-enterprise-app/erp_enterprise_app/integrations/ewcp_bridge/authorization.py` stub; `erp_enterprise_app/hooks.py`; Kernel `src/ewcp/kernel/gateway.py`, outcome/contract modules (verify actual registry APIs). **Candidate create paths:** `.../ewcp_bridge/read.py`, `.../ewcp_bridge/source_evidence.py`, `.../ewcp_bridge/tests/test_read_scope.py` (follow actual Frappe test conventions).

- [ ] Create **contract-first** minimal read surface for 1–2 seeded ERPNext DocTypes in Sales/Receivables. Specify typed inputs (`company`, `customer`, `as_of_date`, bounded paging), output (`rows`, totals, source_doc_ids, company, principal, ERP snapshot time), error semantics and schema version.
- [ ] Provision two Companies and two different principals (scoped service account and delegated user path), with deterministic sample receivables across both. No shared administrator credentials.
- [ ] Run FAC candidate with read-only allowlist: disable raw SQL, python, `analyze_business_data`, write, email/browser/generate tools and unsafe Query Reports; verify FAC permission correctness and licensing implications. Compare with direct bridge reads on measured security/ops cost.
- [ ] Perform **negative tests**: Company A requester cannot read B; forbidden customer/document/field returns deny; `frappe.get_all` bypass prevented in bridge; report path does not circumvent permissions; no authority from untrusted requester header.
- [ ] Founder/architecture reviewer records **FAC REUSE or SKIP**, with actual logs and maintenance reasons. If REUSE, keep facade narrow and still enforce kernel grants; if SKIP, use whitelist bridge methods.
- [ ] Commit branch-specific PR with read schema + tests; do not gate implementation indefinitely on FAC generic-read ambition when two whitelisted endpoints suffice.

**Exit:** FAC verdict from real site; read path with tenant/user/Company isolation proven. **No-approval human gate:** required if proposal adds a new high-permission generic ERP tool.

### WP-A4b — GP-02 end-to-end ERP intelligence

**Repos:** Product + Kernel + ERP App; one PR per repo, common integration ID `A4-GP02`. **Depends:** A4a, WP-02, G1.

- [ ] Bind authorized typed ERP-read tool to general DeerFlow agent through Kernel capability grant. No direct generic Doc API via shell and no service-admin shortcuts.
- [ ] Implement source reconciliation check: totals of receivable query vs named trusted ERP view/report and source links; handle mismatches as explicit `UNVERIFIED_SOURCE` finding, not invented numbers.
- [ ] Agent completes GP-02 chat answer with date/company/currency, traceable references; model only receives authorized data in allowed processing region.
- [ ] Re-run 2-user/2-Company negative matrix at product, kernel and Frappe boundaries; revocation between read/list must deny.
- [ ] Capture real E2E proof: request, tool trace (redacted), ERP SQL/source evidence, response, cross-tenant denies, latency and model/tool costs.

**Exit:** GP-02 accepted on real ERPNext site; no permission bypass, source mismatch is reported. **Kill:** Egress/permission proof fails → only synthetic/deterministic mode allowed; no real ERP data pilot.

### WP-A5a — Typed capability invoke contract (general agent → Kernel)

**Repos:** Kernel producer, Product consumer. **Depends:** WP-A4a (first real capability), A3. **Status:** PARTIALLY READY; design/contract tests can start with synthetic provider.

- [ ] Examine actual Kernel HTTP endpoints; distinguish `GET /outcomes` (pack catalog) from missing/available generic typed capabilities. Do not invent `/capabilities` without a producer PR.
- [ ] Define minimal versioned `CapabilityDescriptor`: id/version, typed input/output schema, grant requirements, execution timeout, idempotency behavior, side effect class, evidence/source metadata. Keep it in existing Kernel capability plumbing, not a new registry service.
- [ ] Expose a **single governed invocation path** with tenant-bound M2M auth, `ExecutionRun`↔`WorkRun`↔`invocation_id` correlation, typed validation and structured error mapping. For initial packs, reuse their existing run APIs if they satisfy contract rather than duplicating implementation.
- [ ] Product general lane recognizes tool availability selectively using DeerFlow's extension/MCP mechanisms; forbid tool bypass; no pack selection step for user and no per-function agent.
- [ ] Red tests: forged grant, revoked grant, wrong Company, schema-invalid arguments, duplicate idempotency, unsupported version, prompt-injected unauthorized side-effect requests.
- [ ] E2E synthetic scenario: native general agent + deterministic invoice/three-way-match capability + generated artifact in one conversation/ExecutionRun.

**Exit:** one working typed invocation with traceable contract and enforcement, independent of ERP writes. **Kill:** integration forces broad DeerFlow core fork → design one isolated adapter instead, escalate if > approved extension budget.

### WP-A5b — Minimal governed write: draft Purchase Order (GP-03)

**Repos:** ERP App (authority for write), Kernel (proposal/approval), Product (agent/tool+UI). **Depends:** G1 + A4b + A5a; **does not require full Track B G5**.

**Candidate ERP paths:** `erp_enterprise_app/integrations/ewcp_bridge/{write.py,idempotency.py,authorization.py}` and Frappe patch/DocType for unique idempotency key. Verify field, controller and transaction behavior on pinned ERPNext v16 first.

- [ ] Freeze `ProposedAction` canonical payload schema and hash: tenant/company, target method (`create_draft_po` only), source references, supplier/items/qty/pricing, requester, permission policy, expiry, `idempotency_key`, human decision binding. An approval for hash H must be invalid for altered payload H′.
- [ ] Add explicit trusted user authorization via Product/Kernal actor-binding contract. Distinguish requesting user, reviewer/approver, and ERP execution principal. Check Company/DocType limits independently of user-declared text.
- [ ] Build **one** whitelisted Frappe server method for **draft** PO only; validate inputs and transaction-scope permissions, never `submit()` or pay money by default. A single request/transaction; no manual internal `frappe.db.commit()` before completing atomic steps.
- [ ] Persist unique idempotency key using an ERP-anchored unique field/record plus duplicate-catch/read-back. Protect same-key/different-payload mismatch; retry after timeout cannot create second PO.
- [ ] Define `UNKNOWN` state: after transport timeout do **not** blindly retry create; reconcile by stable key/read-back; surface ambiguous result for operator when read-back also fails. All external side effects have exact record ID and audit trail.
- [ ] Threat/regression tests: payload mutated after approval; replay from 2 workers; timeout before and after ERP commit; duplicate response lost; wrong Company; missing/revoked approver; injection from read document into write tool; business rule error rolls back whole transaction.
- [ ] E2E GP-03: new user request → plan + ERP scoped reads → deterministic comparison → report → `propose` → authenticated `approve` → Frappe draft PO → read-back → sealed evidence. All external writes tracked as draft only.

**Exit:** zero unauthorized/duplicate PO writes across tests; audit and evidence prove actor, action, payload, ERP record and outcome. **Hard STOP:** real/customer data write always requires founder/operator approval for first execution; never auto-push to production.

### WP-A6 — One unified user experience (Product Experience)

**Repo:** Product `product/vnext`, Kernel only if minimal approved API change. **Depends:** A5 capability contract (UI may be developed on fixtures concurrently); A4/5 E2E for final release.

- [ ] Create UX map in existing DeerFlow thread/workspace: chat intake, plan/progress/tool observation, run detail, workspace files and result revisions, governed proposals, validation findings, approval, share/verify link, cost view. A user should not need to navigate to a separate ERP chatbot.
- [ ] Reuse current `frontend/src/ewcp` components and `/workspace/ewcp-runs` as staging. Embed coherent result/decision cards into the mainstream chat/Workspace. Do not prematurely delete a working surface until parity test.
- [ ] Implement domain presentation for GP-01/02/03: editable/spreadsheet preview if upstream supports it, receivables recon grid, exception inspector, proposed PO diff, decision form, version/source trace; keep custom UI thin, no office editor engine.
- [ ] Surface distinct `agent_finished`, `verified`, `accepted`, `approved_to_act`, `external_executed`, `UNKNOWN`; handle network refresh, pending interrupt, revoke, budget/egress deny with clear human messages.
- [ ] Admin: model/residency policy per tenant, connection health, redacted usage/spend, **Governed CpAO** labeled truthfully (`cost_coverage` shown); do not present it as Platform CpAO until actual full attribution.
- [ ] Cross-browser E2E: GP-01/02/03, upload large/invalid file, disconnect/reconnect, missing source, human approval and denial, accessibility keyboard/contrast, responsive layout, no secret in browser/network traces.

**Exit:** one end-to-end user journey with no technical “pack picker” requirement; UX parity proof; upstream UI unaffected for normal chat.

### WP-A7a — Identity, isolation and reliability Alpha gates

**Repos:** Product, Kernel, ERP App, Deployment. **Depends:** A4b + A5b + A6.

- [ ] Matrix: two tenants; two Companies per ERP site or equivalent isolated test sites; two different users; delegated/read service; reviewer; revoked user. Cover read/list/detail/export, source evidence, model context and write.
- [ ] Model/tool/sandbox egress: positive local inference under no-egress policy (or explicitly unsupported configuration, **not** a passing residency claim); deny cloud and all alternate routes; prove no secret leak.
- [ ] Approval/write tests: wrong actor, wrong hash, expired approval, revoked grant, mismatched ERP read-back, 409 concurrency, timeouts/UNKNOWN, duplicate post-crash, no raw ERP document API write bypass.
- [ ] Execution durability: disconnect and reconnect; process crash, restart and recovery behavior; pending interrupt; repeated start; auth revoke. **Honest limit:** background service restart/reconcile remains unsolved unless an authenticated service-identity contract is intentionally built and tested.
- [ ] Kernel issues #110/#111 resolved or explicitly escalated if product/cost gate affected; acceptance proof stays distinct from verified; monetary telemetry stable for chosen retention interval.
- [ ] Validate deterministic packs (invoice_recon, dossier_check, congno_doi_chieu, three_way_match; synthetic bank recon as regression only), plus GP-01 general task not covered by a preset pack.

**Exit:** reproducible **Alpha Checklist** with failing security gate causing NO-GO; issue links + CI artifacts + live traces.

### WP-A7b — Alpha release and handoff

**Repo:** Deployment + cross-repo release evidence. **Depends:** A7a + B-G1.

- [ ] Build exact-version images and release manifest pinning Product/Kernel/ERP app/ERPNext/Frappe/DB image versions tested together. Replace bootstrap `TBD` refs; avoid mutable latest.
- [ ] Bootstrap fresh staging from documented command; run migrations, seed synthetic UAT, all health checks and GP-01/02/03 smoke end-to-end.
- [ ] Backup and restore rehearsal with measured actual RPO/RTO; test DB/schema upgrade forward (and realistic rollback/restore) without assuming backward-compatible DB downgrade.
- [ ] Deliver runbooks for provisioning, secrets rotation, model failover policy, budget incidents, audit exports, error triage, capacity/resource limits, backup/DR and incident rollback.
- [ ] Security + dependency/license inventory; explicit sign-off for SaaS/local model data boundary and all included ERP/Frappe third-party components.
- [ ] Founder reviews Alpha release evidence, signs **GO / NO-GO / CONDITIONAL GO**. No customer rollout before this gate.

**Exit:** reproducible installation, tested restore and all three golden paths; decision signed and constraints recorded.

---

## 4. Track B: ERPNext 24-week foundation — waves, gates, operator responsibilities

> **Calendar estimates are blueprint planning windows, not proof of elapsed work.** Base scope: ERPNext v16 core mirror clean; custom VN and bridge behavior in `erp-enterprise-app`; deployment in `erp-platform-deploy`. A lead accountant/BA must approve financial domain decisions. ERP localization content is not something Devin should invent from LLM memory.

### B-G0 — Vendor pin + custom-app skeleton — baseline

- [x] Repository `erpnext` mirror exists; app skeleton repository exists; deployment seed exists. **GitHub repository existence is not a working site.**
- [ ] Verify whether pinned ERPNext `7474d9e` and Frappe version match actual site target, supported Python/Node/DB versions; update release manifest with exact tested SHAs. Do not trust a stale council matrix alone.

### B-G1 — ERPNext reference site, basic business setup and RBAC (critical path; blueprint wk 3–6)

**Owner:** ERP developer + deployment worker; founder provides VM/domain, credentials, decisions; accountant provides chart of accounts mapping. **Blocks:** A4 real integration.

- [ ] B1.1 Confirm deployment target (VM/OS/resources/domain/TLS), secrets manager, staging vs production and data classification. No public site with default passwords or anonymous admin.
- [ ] B1.2 Implement image/build/Compose or Frappe Bench deployment in `erp-platform-deploy`, with pinned ERPNext/Frappe/custom-app versions, persistent MariaDB+Redis, volumes and health probes. Prove clean-site repeatability; maintain no secrets in git.
- [ ] B1.3 Create ERPNext v16 site, install custom Frappe app, verify versions via application UI/CLI/API, working queues/scheduler and health. Record actual boot logs and Frappe/migration status.
- [ ] B1.4 Configure at least 2 test Companies, sample Customer/Supplier/Item/Warehouse, Sales Invoice, Purchase Request/PO, accounts receivable ledgers; use synthetic fixtures only.
- [ ] B1.5 Chart of Accounts Vietnam baseline: choose actual adopted regulatory/accounting basis with accountant, document field mapping and test postings; flag unverified TT99/TT133 decisions, no invented compliance stamp.
- [ ] B1.6 Roles, User Permissions for Company, service users and delegated test users; enable strict permission settings where required. Write negative tests proving two users cannot cross Company.
- [ ] B1.7 Run ≥10 ERP business UAT cases (purchase, sale, receivable, permission errors, role revoke, stock and accounting basics) with accountant/BA sign-off.
- [ ] B1.8 Publish sanitized site URL/API endpoint contract, seeded test principal references (not secrets), reproducible fixture, release SHAs and site readiness checklist.

**G1 PASS:** site boot+ops healthy, trusted TLS/auth, Company RBAC tests, UAT signoff and source data verified. **G1 FAIL:** A4 remains `BLOCKED_ENV`; continue A5 synthetic adapter/UX and independent policy work only.

### B-G2/G3 — Vietnam compliance and accountant validation (blueprint wk 7–12)

- [ ] G2.1 Compile official current applicable VN tax/accounting requirements for actual customer entity, fiscal period and ERP feature scope (CoA, TT99/TT133 decision, invoices, VAT, currency, rounding, numbering). Obtain accountant/legal validation; no unverified blanket compliance claim.
- [ ] G2.2 Document gap matrix ERPNext stock vs custom app vs external provider for local finance and tax rules. Rank must-have/next-stage.
- [ ] G2.3 Implement approved VN localization minimally in `erp-enterprise-app`, not by modifying ERPNext mirror. Tests for entries, totals, dates, currency, credit notes, tax rounding.
- [ ] G3.1 E-invoice sandbox integration with a chosen permitted VN provider once commercial/API access exists; inbound/outbound error/retry/ack semantics and evidence. Do not send live tax documents without explicit approval.
- [ ] G3.2 UAT with accountant, record reconciliation mismatches and remediation; compliance sign-off is a **pilot gate**, not necessary to block isolated synthetic GP-03 engineering.

### B-G4/G6 — Multi-site ops, performance and internal business pilot (blueprint wk 13–16)

- [ ] Provision second staging site/tenant; test isolation (site→site, Company→Company), backups and restore independently.
- [ ] Benchmark representative volumes and worst-case read/write requests; check MariaDB indexes, queue delays, snapshot and worker capacity.
- [ ] Integrate logs/traces with run/invocation IDs, redact credentials/customer data. Upgrade test, rollback documentation and failure drill.
- [ ] Internal users execute observed acceptance flows and raise real issues; do not equate synthetic test PASS with production suitability.

### B-G5 — Broader ERP contracts & operational hardening (blueprint wk 17–20; **not a full blocker for A5**)

- [ ] Generalize proven draft-PO bridge contract to requested next actions only after observed demand; extend typed fields, permission tests and canonical payload evidence.
- [ ] Implement multi-company production policies, delegated identity handling, audit of material business writes and long-running approval expiry.
- [ ] Stabilize integration contract/versioning, schema migrations and backward-compatible Product/Kernel consumer behavior. No direct raw ERP mutations through agent.

### B-G7/G8/G9 — Install template, disaster recovery and customer handover (blueprint wk 21–24)

- [ ] Customer deployment config as code (excluding secrets), release pins and operator runbooks; company CoA/locale templates reviewed by accountant.
- [ ] Backup restore drill and disaster recovery test; tenant-specific data residency/secrets and deployment access segregation.
- [ ] Install/handover package: architecture, API contract, license notices, security test evidence, support escalation, upgrade plan and acceptance UAT.
- [ ] Pilot/business sign-off; if unsupported localization remains, explicitly scope out affected business workflows, rather than declaring all ERPNext compliant.

**Cross-track gating:** A4 requires minimal G1. A5 draft-PO can start after G1 + minimal contract. A7 Alpha requires GP-03, not necessarily all ERPNext 24-week rollout. External **customer pilot** requires relevant VN compliance and customer-specific policy sign-offs.

---

## 5. Track C: founder decisions, market validation and release gates

**Decisions ALREADY LOCKED — don't re-interview:** ERPNext not Odoo; Option A+ (DeerFlow Product + Kernel HTTP + in-ERP bridge); 4 active repos + 1 vendor mirror; Product development branch `product/vnext`; Kernel `main`; GP-03 included in Alpha; no Solver Lab; hybrid identity; ERP writes only whitelisted bridge; residency requirement/local-only capability; DSSE deferred; no reimplementing agent loop; no fifth `erp-ewcp-bridge` repo.

**Only open questions requiring founder input when their dependency becomes critical:**

| ID | Decision needed | Default / safe fallback | Gate |
|---|---|---|---|
| C01 | ERP staging deployment target, available VM/domain/TLS, hosting budget and access | Keep G1 BLOCKED; do contract-only tests | B-G1/A4 |
| C02 | Accounting policy/customer/entity/CoA source and responsible accountant | Synthetic accounting only, no compliance claims | G1/G2 pilot |
| C03 | Local inference GPU and acceptable provider/model(s) for residency tenant | Fail-closed sensitive data; synthetic tests only | GP-02 customer data |
| C04 | FAC licensing + read transport REUSE/SKIP after runtime audit | Direct whitelisted bridge reads for narrow scope | A4a |
| C05 | Who may approve governed ERP writes (roles/delegation/expiry), production safety | Demo-only draft PO under scoped test identity; no real writes | A5b |
| C06 | Pilot design partner, concrete workflows, data sharing consent and evidence | Internal/synthetic alpha only | Pilot |
| C07 | Allowlist of external providers/egress and telemetry retention | `local_only`/restricted deny by default for sensitive data | Alpha |
| C08 | ERP/Frappe app distribution and license posture | Keep internal/staging, no proprietary customer distribution claim | Commercial |
| C09 | Alpha/pilot SLO, numeric completion/latency/cost targets and support staffing | Measure baselines first; no GO without explicit threshold | Alpha/Pilot |

**Founder question discipline:** only ask the single next critical decision and provide 2–3 options, implications and a safe default. Every answer is appended to `DECISION_QUEUE` then copied to canonical `DECISIONS_2026-10.md` with provenance (docs-only PR), never stored solely in Devin session context.

### Pilot validation (after Alpha)

- [ ] Recruit at least one authentic design partner (VBSE if permitted; otherwise an enterprise with testable finance/procurement tasks); obtain authorized dataset and privacy agreement.
- [ ] Run a constrained GP-01/02/03 acceptance session; collect correction loops, verified/accepted distinction, audit evidence, business decision usefulness and operational incidents.
- [ ] Measure per-capability true customer value, autonomy risk and cost. Keep separate General (native) and Governed (Kernel) denominators until whole-platform acceptance taxonomy is stable.
- [ ] Decide minimum viable commercial offering and support SLA based on observed workflow rather than number of packs or model benchmark scores.

### Commercial product packaging (only after validated pilot)

**EWCP Standalone:** Claude-like AI Workspace using native tools, files, code, research and governed capabilities as optional extensions, sold as deployment/maintenance + compute/model BYOK or managed with transparent caps.

**EWCP + ERPNext:** ERPNext implementation/services plus governed receivables/procurement capabilities. ERPNext remains source of record; EWCP is not an alternative bookkeeping database. No unnecessary per-seat ERP vendor fees should be introduced by proprietary addon choices without TCO review.

- [ ] Price cost drivers: hosting, storage, inference/API, GPU capacity, backups, logs, sandbox compute, licensing, support hours, upgrades, compliance/audit reviews; allocate to per-tenant/run usage and true accepted outcomes.
- [ ] Build two deploy profiles: single-tenant on-prem/residency and controlled hosted/multi-tenant if proven secure. Do not promise air-gap operation when cloud model/tools are necessary.
- [ ] Create standardized provisioning and migration services; license review (ERPNext GPLv3, Frappe and optional FAC/third-party license), provider/customer data agreements.
- [ ] Define product roadmap from actual first 20+ pilot work executions: which capability packs to improve vs defer; no speculative agent-per-function proliferation.

---

## 6. Detailed QA, failure modes and release matrices

### Review focus: five user-impacting failure classes (each mapped to owning WP)

| Test ID | Input/failure mode | Correct behavior | Owning WP |
|---|---|---|---|
| F1 | ERP Company B record requested by Company A user | Deny without revealing record existence, no model context leak | A4a/A4b/A7a |
| F2 | ERP write timeout after commit, retry or duplicate key | `UNKNOWN`→lookup/read-back; exactly one draft PO; never blind second create | A5b/A7a |
| F3 | Model/budget/egress unavailable during sensitive task | Deny before external provider/tool; no fail-open; truthful UI error | WP-02/A6/A7a |
| F4 | Gateway restart/foreground recovered run with pending interrupt | No lost owner/run lineage, no fabricated success/approval, authorized resume only | WP-00/A7a |
| F5 | Run accepted then content deleted by retention | CpAO cost and accepted count stay consistent for declared reporting period | WP-01/A7a |

### Test matrix by technical boundary

| Layer | Required tests | Required evidence |
|---|---|---|
| Product Agent | generic new-task solved; correction after feedback; tool selection; upload/path escapes | screenshot/output artifacts + run traces + native model usage |
| Product Gateway/Extension | session/CSRF; owner-scope; branch/mount; SSE/reconnect; deny-policy middleware; API secrets absent in browser | integration tests and live request captures |
| Kernel | contract schema, grant auth, acceptance levels, verification seal, HMAC tamper, idempotency, spend reservation + retention | full pytest, DB transaction/restart/concurrency tests |
| ERP Bridge | Company/user scoped DocType/read/list; delegated credentials; whitelist-only draft PO; SQL/report bypass negatives | Frappe tests on actual pinned site + audit logs |
| Network/Model | local positive qualification; cloud negative no-egress; sandbox and tool outbound policy; API cap deny | network trace + policy/logs + cost records |
| Deployment | pinned versions, health, migrations, TLS/secrets, backup/restore, upgrade/rollback | clean bootstrap + restore timings + exact release SHAs |
| Business UAT | source reconciliation, exception review, PO proposal approved/rejected, accounting/CoA and e-invoice when in scope | customer/accountant signed scenarios |

### Alpha release decision

**NO-GO (always):** unauthorized ERP read/write; cross-tenant/Company leak; raw ERP write bypass; incomplete approval payload binding; duplicate external effect; insecure public default auth; sensitive ERP data sent to unapproved cloud; recovery falsely reports success; cannot restore persistent business data; unsupported licensing posture for distribution.

**CONDITIONAL GO with explicit disclosure (founder/customer-controlled):** general-agent background recovery not yet implemented; positive local LLM quality below target but affected workflows disabled; non-critical UI/telemetry gaps, accurate labeling; VN compliance features not needed in pilot scope and contractually excluded.

**GO:** Alpha GP-01/02/03 pass on a pinned integrated release, full test matrix completed, release manifest + backup/restore proof, owner authorization and cost ledger coverage documented, human founder signs the risk statement.

---

## 7. Sequencing and checkpoints for autonomous long-running execution

### Priority queue at initialization

| Order | Work package | Why now | If blocked, switch to |
|---|---|---|---|
| 0 | WP-00 sync/refresh, fix stale local config with current approval, integrated A3 smoke | Prevent incorrect status; prove merged baseline on new kernel | WP-01 |
| 1a | B-G1 environment bootstrap | Primary blocker to ERP value | WP-02 / WP-01 / A5a contract synthetic |
| 1b | WP-02 local/residency feasibility | Hard customer privacy gate | WP-01 / A5a synthetic |
| 1c | WP-01 retention/cost issues #110/#111 | Alpha accounting/recovery gate | A5a synthetic |
| 2 | WP-A4a FAC runtime verdict + secure bridge read | Need real G1 site | WP-A5a synthetic descriptor/invoke contract |
| 3 | WP-A4b GP-02 proof | Product + ERP integration | WP-A6 UI on mocks, not mark LIVE |
| 4 | WP-A5a typed capability interface | Hybrid invocation foundation | B-G2/G3 compliance |
| 5 | WP-A5b GP-03 draft PO governed write | Founder Alpha scope critical | WP-A6 partial UI |
| 6 | WP-A6 unified Product UX | Claude-like experience | B-G2/G3, A7 test hardening |
| 7 | WP-A7a/b Alpha security/ops/release | Final release gate | — |
| 8 | Pilot + B-G2..G9 completion + commercial package | Post-Alpha | — |

### Every 1–2 Devin work blocks deliver this checkpoint

```yaml
checkpoint:
  observed_at: "ISO-8601 with timezone"
  stage: "WP-A4a"
  state: "IN_PROGRESS | REVIEW_REQUIRED | BLOCKED_ENV | VERIFIED_DONE"
  target_repositories:
    - "hoangtien07/erp-enterprise-app@main"
  integration_id: "A4-GP02"
  merged_shas: []
  open_prs: []
  tests:
    - command: "<real command run in repo>"
      observed: "<exit code + pass/fail + CI URL>"
  live_proof:
    environment: "<site/version/sanitized logs or NOT_RUN>"
    result: "PASS | FAIL | NOT_RUN"
  blocker:
    category: "NONE | FOUNDER | ENV | QUOTA | SECURITY | EXTERNAL"
    next_action: "<one concrete action>"
  next_unblocked_task: "<task ID>"
```

**Checkpoint acceptance:** a human/new Devin session can recover what is done and what remains from Git + canonical docs without asking the founder to retell the plan. Every status row must link to tests/PRs and exact SHAs.

### Merge, review and worktree policy

1. Stage plan PR (review-gated) first when work changes trust boundary or cross-repo API. Feature PR(s) only after plan scope approved; avoid creating a new giant speculative plan PR every day.
2. Use independent worktrees per repo/task; never checkout a PR onto upstream mirror `ewcp-product/main`. High-risk gate gets independent reviewer (security/data policies, financial action writes, migration/retention, deploy).
3. Separate producer and consumer contract PRs; pin producer SHA in integration job; after both merge, rerun integrated smoke and update release manifest.
4. Rebase/merge conflict resolution only after checking intervening changes; no rewriting previously merged history.
5. If no tests could run due to missing environment, label `MERGED_UNVERIFIED` or `BLOCKED_ENV`, **not** `VERIFIED_DONE`.

---

## 8. Explicit estimated phase schedule (not calendar promises)

| Period / wave | Track A deliverable | Track B deliverable | Gate |
|---|---|---|---|
| Wave 0 — immediate | WP-00 proof + WP-01 reliability + WP-02 model residency | Begin G1 site deployment | Baseline and resources confirmed |
| Wave 1 | A4a scope and real FAC test, A5a typed contract design | G1 sites/CoA/RBAC/UAT | G1 ready, least-privilege evidence |
| Wave 2 | A4b real GP-02, A5a integrated typed invocation | G2/G3 accounting/regulatory mapping begins | GP-02 data security + source check |
| Wave 3 | A5b governed GP-03 draft PO, A6 UX surfaces | G5 minimal bridge contracts plus VN localization | Approval + idempotent transaction proof |
| Wave 4 | A6 experience finish + A7 Alpha hardening/release | Backup/restore and internal UAT | GP-01/02/03 + security + release GO |
| Wave 5 | Pilot instrument, correction loops and support load | G2–G9 within actual business scope | Design partner acceptance |
| Wave 6 | Commercial repeatability and capability pack prioritization | Customer deployment templates + compliance evidence | Customer GO and unit economics |

**Do not convert this table into fictional “week 1–2 = done” statuses.** ERP blueprint 24-week plan is a resource model. Actual duration depends on founder access, accountant data, site provisioning, local GPU, approvals and provider quotas. Parallelize non-conflicting work rather than assuming each item takes a fixed number of Devin sessions.

---

## 9. Immediate `/goal` handoff contract (copy-paste with this file)

**Objective:** Own the EWCP × ERPNext multi-repo program through Alpha (GP-01 + GP-02 + GP-03) and pilot-readiness by executing approved bounded tasks, not merely drafting more roadmaps.

**Startup:** Read this Markdown file and ALL prioritized authoritative docs in §0; inspect four repos and their current branches, PRs/CI and pending decisions, and create/update canonical `PROGRAM_STATUS`. **Do not implement/reopen A3** or PR #109 as they are already merged unless fresh integration verification finds a real regression. Do not use the old W4 roadmap as current status if Batch 7–11 amended it.

**Autonomous mode:** Work through the unblocked prioritized dependency queue in §7. For each bounded stage, use Superpowers writing-plans → TDD → independent code review → verification → correctly targeted PR → checkpoint. If a task is blocked, switch to the next ready independent task; never invent environment proof or secretly bypass security/approval. Keep session resumable from committed plan/status files. Respect `/goal` session, repo and user authorization boundaries.

**Founder interaction:** Ask only for a blocking founder decision listed in Track C, with recommended default and exact reason. Merge is subject to existing guardrails; you cannot self-authorize production deployment, write customer ERP records or spend money. Do not treat conversation sign-in/quota changes as automatic permission to authenticate to a paid provider.

**Reporting:** At each checkpoint show in Vietnamese `DONE (proof) / IN PROGRESS / BLOCKED / NEXT / DECISION NEEDED`, links to GitHub PR/SHA/CI and live test evidence. A design plan, merged PR and real E2E proof are separate columns. Continue until Alpha GO gate or a real founder/external gate prevents further independent work.

**Do not silently change product direction:** preserve Claude-like general breadth, independently governed enterprise action capabilities, Cost per Accepted Outcome semantics, 4+1 repo boundaries and ERPNext as source of record.

---

## 10. Master self-review (Superpowers planning QA)

- [x] **Coverage mapping:** General outcome breadth = GP-01/A6/A7; secure ERP reads = G1/A4; governed writes = A5; VN compliance = G2/G3; cost = WP-01/A6; residency = WP-02; ops = G1/A7/G7–9; commercial = Track C.
- [x] **Dependency consistency:** G1 and residency before sensitive GP-02; GP-02 and typed capability before GP-03; GP-03 before Alpha; VN regulatory scope before any customer pilot claiming financial compliance.
- [x] **Ownership:** no fifth active repo; ERP bridge in custom Frappe app; Product branch correctly pinned; Kernel owns policy/verification; Deploy owns releases.
- [x] **Spec conflict handled:** older blueprint/W4 text says Solver Lab and defers GP-03, but Batch 7/latest execution strategy explicitly cancel lab and include GP-03. This plan follows founder decisions.
- [x] **Honest gap coverage:** A3 negative policy E2E ≠ local inference positive qualification; foreground recovery ≠ scheduler background recovery; Kernel verified ≠ business accepted; repo skeleton ≠ deployed G1 site; FAC static audit ≠ runtime safe.
- [x] **No fabricated interfaces:** newly proposed candidate bridge modules and typed contracts require producer API verification and stage plan before code; only existing observed paths are presented as actual.
- [ ] **Human founder design review:** verify scope, no-go conditions, and which production risks are acceptable. After approval, Devin may import this file as canonical plan and execute under existing repo merge/deploy permissions.

**End of master plan.**
