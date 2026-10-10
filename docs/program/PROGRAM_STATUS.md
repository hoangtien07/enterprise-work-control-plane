# PROGRAM_STATUS — EWCP × ERPNext

Live task/gate ledger for `docs/program/MASTER_EXECUTION_PLAN.md`. Update via
docs-only PR at every checkpoint; one row per work package/gate. States:
`NOT_STARTED | IN_PROGRESS | PR_OPEN | REVIEW_REQUIRED | BLOCKED_ENV |
BLOCKED_FOUNDER | BLOCKED_QUOTA | FAILED_VERIFICATION | MERGED_UNVERIFIED |
VERIFIED_DONE | DEFERRED`. **Merged ≠ verified.**

_Last reconciled: 2026-10-09 ~16:05 UTC — post founder decision batch (#128) + P0/P1 fix wave._

## Repository heads (fetched)

| Repo | Base branch | HEAD | Evidence |
|---|---|---|---|
| `hoangtien07/enterprise-work-control-plane` | `main` | `49f53e1` | merge of PR #131 (A6-07 workrun_status projection) |
| `hoangtien07/ewcp-product` | `product/vnext` | `dcd4d0e6` | merge of PR #50 (A6-11 vi nav naming) |
| `hoangtien07/erp-enterprise-app` | `main` | `60ceede` | merge of PR #3 (A5b bridge W1); **#4 held** (oracle normalization) |
| `hoangtien07/erp-platform-deploy` | `main` | post-#2 | seed EWCP Write role + Supplier fixture merged |
| `hoangtien07/erpnext` | mirror | upstream v16 pin `7474d9e` | compat verified on G1′ |

## Work-package ledger

| ID | State | PR/commit | Test evidence | Next action | Blocker |
|---|---|---|---|---|---|
| WP-00 program sync | VERIFIED_DONE | #112 merged | canonical docs/program ledger on `main` | keep refreshing at checkpoints | — |
| WP-01 retention/cost (#110/#111) | VERIFIED_DONE | #113 + #115 merged | 867 passed local; CI green; 3 review bugs + 2 SEC attribution holes fixed; **live-proof**: re-smoke scenarios 3-4 PASS (delete_run keeps CpAO numerator; boot reconcile emits `via='policy-reconcile'` exactly once) | — | — |
| WP-02 local/residency | IN_PROGRESS (non-GPU done) | ewcp-product #37 merged | 193 ext tests; per-destination egress fix | C03 Ollama spike in flight (bounded, `67a953e1`) — GPU deferred per founder | — |
| WP-A4a ERP read contract + FAC verdict | VERIFIED_DONE | erp-app #1+#2, kernel #118+#119 merged | read contract verified on G1′ (R1-R8 + FAC F1-F10); erp_reads pack live 11/11; governed invoke E2E 10/10 | — | — |
| WP-A4b GP-02 E2E | PARTIAL on G1′ | kernel #120+#121 | hybrid invoke→kernel→G1′→seal live-proven 5/5 | prod-shaped staging only pre-Alpha acceptance | C01=B resolved |
| WP-A5a typed capability invoke | VERIFIED_DONE | kernel #117+#120, product #40+#41 | descriptor + Idempotency-Key + contract_version + correlation; 14-row matrix; fingerprint correlation fix; ewcp_invoke/ewcp_capabilities tools live | — | C10 answered 2026-10-09 |
| WP-A5b GP-03 draft PO | **REVIEW_REQUIRED (founder)** | kernel W1 #125 + #127 merged; **W3 PR HELD** (`ewcp_workrun_id` stamp: kernel injects `source_refs.workrun_id` at invoke → ERP row field → seal join; GP-03 re-verify PASS on G1′ — observed `ewcp_workrun_id` == stamped wid, manifest + ERP doc carry it; 1028 tests); erp-app #3 merged | founder review W3 PR → W4+ | C05: disabled-for-real-ERP; 8 pre-prod proofs in DECISION_QUEUE |
| WP-A6 unified UX | VERIFIED_DONE (slices 1-3 + #7 + #11) | #38/#40/#42/#44/#48/#50 product; kernel #131 | unified lifecycleStatus vi labels; invoke card; governed-create; workrun_status projection (1 batched query, freshness semantics); nav naming 'Công việc'/'Kiểm chứng' | browser E2E in flight (`47361dfc`); #12 i18n = vi-only pilot per founder | — |
| WP-A7a/b Alpha hardening + release | NOT_STARTED | — | — | after A4b+A5b+A6 | — |
| B-G1′ local ERPNext site | VERIFIED_DONE | erp-platform-deploy #1+#2 | v16.50.0 + scoped-UP live + EWCP Write seeded | canonical contract site (C01-B ratified) | — |
| B-G1 prod-shaped staging | DEFERRED (C01-B) | — | — | mandatory only before real-user Alpha acceptance | founder infra when needed |
| P0 sandbox isolation | VERIFIED_DONE (evidence) | product #47 | AioSandbox docker isolated; host bash OFF; escape probes denied; artifacts sha256-verified | — | — |
| P1 founder fix batch | IN_PROGRESS | kernel #130 merged (tenant/day/month + run caps, 959 tests); product #45 (F1/F3), #48, #50; held: kernel #129, product #46, erp-app #4 | F1/F3 re-eval FIXED measured; F2 PARTIAL → guard worker `e8631eb0`; browser E2E `47361dfc` | remaining PRs land → founder review | — |
| B-G2..G9 | NOT_STARTED | — | — | after G1 | accountant for CoA decisions |

## Gate status

| Gate | State | Note |
|---|---|---|
| A3 Product Core port | VERIFIED_DONE | 8/8 tasks merged; **re-proved on `kernel@154eb0e × vnext@e8f12bab`** — 4/4 scenarios incl. WP-01 retention + reconcile (ewcp-product #39) |
| A2′ CpAO semantics | VERIFIED_DONE | PR #109 merged; issue #105 closed; trust-level caveats documented |
| Issue #110 retention-stable cost | CLOSED | #113+#115 merged; live-proven in re-smoke |
| Issue #111 auto-accept recovery | CLOSED | #113+#115 merged; `policy-reconcile` replay proven idempotent on re-boot |
| GP-01 general-purpose breadth | PARTIAL (measured) | #43 eval GAP → #49 re-eval: F1 FIXED (193-453 super-steps vs 100 ceiling), F3 FIXED (bounded provider-honoring retries), F2 PARTIAL (real sandbox artifacts but model fabricates under impossibility → guard in flight), anti-goal PASS |
| GP-02 governed ERP intelligence | PARTIAL on G1′ | hybrid invoke→kernel→G1′→seal live-proven; prod-shaped staging pre-Alpha |
| GP-03 approved ERP write | PROVEN on G1′ (PR held) | #127 draft PO E2E PASS; disabled-for-real-ERP per C05; 8 pre-prod proofs queued |
| Alpha release | NOT_STARTED | all predecessors open |

## Open PRs needing disposition

**HELD for founder review — trust-boundary carve-out (2026-10-09 rule):**

| PR | Repo | Covers | Action |
|---|---|---|---|
| #127 A5b W2 — ErpWriteClient + erp_write_po + GP-03 E2E | kernel | external-write dispatch to G1′; GP-03 evidence | founder review → then W3 |
| #129 ADR 0007 addendum — X-Ewcp-Actor contract | kernel | trusted-M2M assertion contract + pins | founder review |
| #46 X-Ewcp-Actor minted server-side | ewcp-product | impersonation guard at product boundary | founder review |
| #4 ERP existence-oracle normalization | erp-enterprise-app | deny-identical for exists-vs-nonexistent | founder review |

All other in-flight work is docs/tests/UX (non-boundary), merged per standing
authorization. Held PRs are open, CI green, with measured evidence in each body.
