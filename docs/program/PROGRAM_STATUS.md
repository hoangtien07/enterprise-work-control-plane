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
| `hoangtien07/enterprise-work-control-plane` | `main` | `d7dd11b` | merge of PR #109 |
| `hoangtien07/ewcp-product` | `product/vnext` | `50b0a7fc` | merge of PR #36 (A3 T8) |
| `hoangtien07/erp-enterprise-app` | `main` | `963ba13` | skeleton; `authorization.py`/`idempotency.py` TBD stubs |
| `hoangtien07/erp-platform-deploy` | `main` | `871c826` | seed only; `bootstrap.yaml` has `TBD` refs |
| `hoangtien07/erpnext` | mirror | upstream v16 pin `7474d9e` | vendor mirror — verify compat in G1 |

## Work-package ledger

| ID | State | PR/commit | Test evidence | Next action | Blocker |
|---|---|---|---|---|---|
| WP-00 program sync | IN_PROGRESS | this PR | branch/PR/issue reconcile 2026-10-09 | A3 re-smoke on `product@50b0a7fc × kernel@d7dd11b` | model quota |
| WP-01 retention/cost (#110/#111) | PR_OPEN | #113 | 861 passed local; CI green; red→green retention + crash-reconcile tests | merge → close #110/#111 | merge approval |
| WP-02 local/residency | IN_PROGRESS (non-GPU done) | ewcp-product #37 merged | 193 ext tests; restricted-mode per-destination egress gap found+fixed (TDD) | positive local-model run still needs GPU host | `LIVE_LOCAL_QUALITY=BLOCKED_ENV` → C03 |
| WP-A4a ERP read contract + FAC verdict | BLOCKED_ENV | — | — | draft contract spec (no site needed) vs runtime tests | **G1 site absent** |
| WP-A4b GP-02 E2E | BLOCKED_ENV | — | — | after A4a + WP-02 | G1 |
| WP-A5a typed capability invoke | REVIEW_REQUIRED | stage plan #114 | docs-only PR, anchors verified on `d7dd11b` | founder reviews plan §8 questions → impl workers | plan approval |
| WP-A5b GP-03 draft PO | BLOCKED_ENV | — | — | after G1 + A4b + A5a | G1 |
| WP-A6 unified UX | NOT_STARTED | — | — | UX map on fixtures may start concurrent | none (fixture phase) |
| WP-A7a/b Alpha hardening + release | NOT_STARTED | — | — | after A4b+A5b+A6 | — |
| B-G1 ERPNext site | **BLOCKED_FOUNDER** | — | — | needs VM/domain/TLS/credentials (decision C01) | founder infra |
| B-G2..G9 | NOT_STARTED | — | — | after G1 | accountant for CoA decisions |

## Gate status

| Gate | State | Note |
|---|---|---|
| A3 Product Core port | VERIFIED_DONE | 8/8 tasks merged; live proof on kernel `9d26e54` — re-proof on `d7dd11b` pending (quota) |
| A2′ CpAO semantics | VERIFIED_DONE | PR #109 merged; issue #105 closed; trust-level caveats documented |
| Issue #110 retention-stable cost | PR_OPEN | fix in #113 — close on merge |
| Issue #111 auto-accept recovery | PR_OPEN | fix in #113 — close on merge |
| GP-01 / GP-02 / GP-03 | NOT_STARTED | GP-02/03 blocked on G1 |
| Alpha release | NOT_STARTED | all predecessors open |

## Open PRs needing disposition

| PR | Repo | State | Action |
|---|---|---|---|
| #22 `pane-inputs-review-fixes` | ewcp-product | **closed 2026-10-09** | superseded: `inputsFor` is dead code on `product/vnext`, `task-thread.tsx` absent — disposition documented on PR |
| #112 docs/program ledger | kernel | open, CI green | this file — merge to make canonical |
| #113 WP-01 retention+reconcile | kernel | open, CI green | closes #110/#111 on merge |
| #114 A5a stage plan | kernel | open, CI green | docs-only, review-gated §7.1 |
| #37 WP-02 non-GPU | ewcp-product | **merged** `e8f12bab` | per-destination restricted egress fix + `docs/vnext/A4_RESIDENCY.md` |
