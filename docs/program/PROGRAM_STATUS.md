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
| `hoangtien07/enterprise-work-control-plane` | `main` | `5a79f8f` | merge of PR #121 (A4b evidence) |
| `hoangtien07/ewcp-product` | `product/vnext` | `0351f24f` | merge of PR #40 (governed-create) |
| `hoangtien07/erp-enterprise-app` | `main` | `697415c` | merge of PR #2 (A4a runtime evidence) |
| `hoangtien07/erp-platform-deploy` | `main` | `9f04be2` | merge of PR #1 (G1′ local site) |
| `hoangtien07/erpnext` | mirror | upstream v16 pin `7474d9e` | vendor mirror — verify compat in G1 |

## Work-package ledger

| ID | State | PR/commit | Test evidence | Next action | Blocker |
|---|---|---|---|---|---|
| WP-00 program sync | VERIFIED_DONE | #112 merged | canonical docs/program ledger on `main` | keep refreshing at checkpoints | — |
| WP-01 retention/cost (#110/#111) | VERIFIED_DONE | #113 + #115 merged | 867 passed local; CI green; 3 review bugs + 2 SEC attribution holes fixed; **live-proof**: re-smoke scenarios 3-4 PASS (delete_run keeps CpAO numerator; boot reconcile emits `via='policy-reconcile'` exactly once) | — | — |
| WP-02 local/residency | IN_PROGRESS (non-GPU done) | ewcp-product #37 merged | 193 ext tests; restricted-mode per-destination egress gap found+fixed (TDD) | positive local-model run still needs GPU host | `LIVE_LOCAL_QUALITY=BLOCKED_ENV` → C03 |
| WP-A4a ERP read contract + FAC verdict | BLOCKED_ENV | — | — | draft contract spec (no site needed) vs runtime tests | **G1 site absent** |
| WP-A4b GP-02 E2E | BLOCKED_ENV | — | — | after A4a + WP-02 | G1 |
| WP-A5a typed capability invoke | IN_PROGRESS | plan #114 merged → impl worker `c661aceb` | stage plan anchors verified on `154eb0e`; spec 006 + descriptor + invoke extensions landed; 14-row matrix green | worker PR → review → Wave 2 consumer | §8 defaults in use; C10 still open for Wave 2 |
| WP-A5b GP-03 draft PO | BLOCKED_ENV | — | — | after G1 + A4b + A5a | G1 |
| WP-A6 unified UX | IN_PROGRESS | ewcp-product #38 merged | `A6_UX_MAP.md`: 11 surfaces verified, 8 divergences, 14 ranked proposals ([implementation]/[decision-needed]/[blocked]) | triage proposals → impl slices | decision on top-3 gaps |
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
| GP-01 / GP-02 / GP-03 | NOT_STARTED | GP-02/03 blocked on G1 |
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
