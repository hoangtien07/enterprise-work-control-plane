# PROGRAM_STATUS — EWCP × ERPNext

Live task/gate ledger for `docs/program/MASTER_EXECUTION_PLAN.md`. Update via
docs-only PR at every checkpoint; one row per work package/gate. States:
`NOT_STARTED | IN_PROGRESS | PR_OPEN | REVIEW_REQUIRED | BLOCKED_ENV |
BLOCKED_FOUNDER | BLOCKED_QUOTA | FAILED_VERIFICATION | MERGED_UNVERIFIED |
VERIFIED_DONE | DEFERRED`. **Merged ≠ verified.**

_Last reconciled: 2026-10-09 (UTC) against live branch tips/PRs/CI._

## Repository heads (fetched)

| Repo | Base branch | HEAD | Evidence |
|---|---|---|---|
| `hoangtien07/enterprise-work-control-plane` | `main` | `fe135b9` | merge of PR #125 (A5b kernel W1) |
| `hoangtien07/ewcp-product` | `product/vnext` | `7f2895f4` | merge of PR #44 (A6 slice 3 invoke card) |
| `hoangtien07/erp-enterprise-app` | `main` | `60ceede` | merge of PR #3 (A5b bridge W1) |
| `hoangtien07/erp-platform-deploy` | `main` | `9f04be2` | merge of PR #1 (G1′ local site) |
| `hoangtien07/erpnext` | mirror | upstream v16 pin `7474d9e` | vendor mirror — verify compat in G1 |

## Work-package ledger

| ID | State | PR/commit | Test evidence | Next action | Blocker |
|---|---|---|---|---|---|
| WP-00 program sync | VERIFIED_DONE | #112 merged | canonical docs/program ledger on `main` | keep refreshing at checkpoints | — |
| WP-01 retention/cost (#110/#111) | VERIFIED_DONE | #113 + #115 merged | 867 passed local; CI green; 3 review bugs + 2 SEC attribution holes fixed; **live-proof**: re-smoke scenarios 3-4 PASS (delete_run keeps CpAO numerator; boot reconcile emits `via='policy-reconcile'` exactly once) | — | — |
| WP-02 local/residency | IN_PROGRESS (non-GPU done) | ewcp-product #37 merged | 193 ext tests; restricted-mode per-destination egress gap found+fixed (TDD) | positive local-model run still needs GPU host | `LIVE_LOCAL_QUALITY=BLOCKED_ENV` → C03 |
| WP-A4a ERP read contract + FAC verdict | VERIFIED_DONE | erp-app #1+#2, kernel #118+#119 merged | read contract verified on G1′ (R1-R8 + FAC F1-F10); erp_reads pack live 11/11; governed invoke E2E 10/10 | — | — |
| WP-A4b GP-02 E2E | IN_PROGRESS | kernel #120+#121 | partial proof on G1′: product lane → ewcp_invoke → real workrun → seal → /verify 5/5 (docs/A4B_HYBRID_EVIDENCE.md) | full GP-02 chat-answer gate needs real G1 | G1 (prod-shaped) |
| WP-A5a typed capability invoke | VERIFIED_DONE | kernel #117+#120, product #40+#41 | descriptor + Idempotency-Key + contract_version + correlation; 14-row matrix; fingerprint correlation fix; ewcp_invoke/ewcp_capabilities tools consumer live (A4b proof) | — | C10 §8 still open (defaults recorded) |
| WP-A5b GP-03 draft PO | IN_PROGRESS | plan #123; kernel W1 #125 (ProposedAction + external_write allowlist + ADR 0007); bridge W1 erp-app #3 (create_draft_po + EWCP Write + unique key, 19/19 live tests) | bridge verified on G1′ HTTP (replayed/409/403/docstatus-0) | W2 worker `7cda33cb`: ErpWriteClient + erp_writes pack + GP-03 E2E on G1′ | C05 policy questions (defaults in code) |
| WP-A6 unified UX | IN_PROGRESS | #38 map; #40 governed-create+cross-link+SSE; #42 status vocab+dedup+/verify; #44 invoke card+map binding | slices 1-3 merged; map items #1,#3,#4,#8,#9,#10,#13 done | remaining: #7 (decision: workrun_status projection), #11 nav, #12 i18n, #14 (passes through free with A5b) | founder UX calls |
| WP-A7a/b Alpha hardening + release | NOT_STARTED | — | — | after A4b+A5b+A6 | — |
| B-G1′ local ERPNext site | VERIFIED_DONE | erp-platform-deploy #1 merged | ERPNext v16.50.0 + app installed; scoped-UP filtering proven live; seed fixtures | serves all contract work until real G1 | — |
| B-G1 ERPNext staging site | **BLOCKED_FOUNDER** | — | — | needs VM/domain/TLS/credentials (decision C01) | founder infra |
| B-G2..G9 | NOT_STARTED | — | — | after G1 | accountant for CoA decisions |

## Gate status

| Gate | State | Note |
|---|---|---|
| A3 Product Core port | VERIFIED_DONE | 8/8 tasks merged; **re-proved on `kernel@154eb0e × vnext@e8f12bab`** — 4/4 scenarios incl. WP-01 retention + reconcile (ewcp-product #39) |
| A2′ CpAO semantics | VERIFIED_DONE | PR #109 merged; issue #105 closed; trust-level caveats documented |
| Issue #110 retention-stable cost | CLOSED | #113+#115 merged; live-proven in re-smoke |
| Issue #111 auto-accept recovery | CLOSED | #113+#115 merged; `policy-reconcile` replay proven idempotent on re-boot |
| GP-01 | GAP (measured) | ewcp-product #43 GP01_EVAL: functionally pass after 2 config interventions; anti-goal verified (11 runs, governed tables empty); fixes in flight (F1 recursion_limit, F3 429 backoff) worker `08197d36` |
| GP-02 / GP-03 | NOT_STARTED | partial proofs landed on G1′ (A4b hybrid, A5b bridge); full gate needs G1 |
| Alpha release | NOT_STARTED | all predecessors open |

## Open PRs needing disposition

| PR | Repo | State | Action |
|---|---|---|---|
| #22 `pane-inputs-review-fixes` | ewcp-product | **closed 2026-10-09** | superseded: `inputsFor` is dead code on `product/vnext`, `task-thread.tsx` absent — disposition documented on PR |
| #112 docs/program ledger | kernel | **merged** | canonical docs/program on `main` |
| #113 WP-01 retention+reconcile | kernel | **merged** `154eb0e` | closes #110/#111 |
| #114 A5a stage plan | kernel | **merged** | impl spawned from it |
| #115 WP-01 review+SEC fixes | kernel | **merged** `794c2a9` | reconcile skip, intent/admission tenant recovery, colon-tenant + ambiguous-exec SEC fixes |
| #37 WP-02 non-GPU | ewcp-product | **merged** `e8f12bab` | per-destination restricted egress fix + `docs/vnext/A4_RESIDENCY.md` |
| #38 A6 UX map | ewcp-product | **merged** `4af5f155` | fixture-phase map + ranked proposals |
| #39 A3 re-smoke rerun | ewcp-product | **merged** `300da46c` | P1 evidence row — 4/4 PASS on current heads |
