# RELEASE_EVIDENCE — SHA-pinned tested bundles

Every row = a bundle of repo SHAs **actually tested together**, with the
command/environment and the proof artifact. A SHA pair listed as pending is
not evidence. Do not advance a release manifest on untested combinations.

## Tested bundles

| # | Bundle | Test | Result | Evidence |
|---|---|---|---|---|
| E1 | product `50b0a7fc` × kernel `9d26e54` (pre-#107/#108/#109 kernel) | A3 live smoke: 6/6 scenarios (native lane, governed→seal→`/verify`, restart reconcile, interrupt/resume, egress deny, budget 402) | PASS (measured, live stack) | `ewcp-product/docs/vnext/A3_SMOKE.md` |
| E2 | kernel `d7dd11b` unit/integration suite | `.venv/bin/python -m pytest -q` on PR #109 head | PASS — CI: 842 passed, 12 skipped, 1 warning (local: 855) | PR #109 CI |
| E3 | product `e8f12bab` × kernel `154eb0e` | A3 re-smoke: governed→seal→`/verify`, CpAO count, delete_run retention, boot auto-accept reconcile | PASS — 4/4 measured live; wr-f429fdbaa7e6 manifest f5f743c0…, accepted via api + `policy-reconcile` | `ewcp-product/docs/vnext/A3_SMOKE_RERUN.md` (PR #39) |

## Pending re-proof

| # | Bundle | Required test | Status |
|---|---|---|---|
| P1 | product `e8f12bab` × kernel `154eb0e` | Re-run A3 smoke scenarios against current kernel (A2′ verified/accepted + budget admission + actor binding landed after E1) | **PASS — 4/4 scenarios** (governed→seal→verify; CpAO count; delete_run retention; boot reconcile `policy-reconcile`), measured live stack |

## Rule for future entries

- Record: `product_sha × kernel_sha × app_sha × deploy_sha`, exact command,
  environment, log/trace artifact link, PASS/FAIL.
- `MERGED_UNVERIFIED` is the correct label for merged-but-unproven pairs.
- Never list a scenario as live-verified from a mocked or stubbed run —
  label it `SYNTHETIC`.
