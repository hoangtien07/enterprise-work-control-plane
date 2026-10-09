# Cost Attribution Plan — DeerFlow lane + kernel lanes

Part of A2′ metric semantic fix (audit amendment 4, issue #105). Decides how
every execution lane reports cost into the kernel ledger so CpAO
(`cost-per-accepted-outcome`) measures the whole product, not just governed
packs.

## Current state (verified 2026-10-08)

- Kernel lanes emit `ledger` entries keyed by `workrun_id` with
  `virtual_key` set → CpAO attributes cost per tenant via the keyed ledger.
- `cost_coverage: ["llm_gateway"]` is recorded on the verified event — only
  LLM-gateway spend is measured today; sandbox/API side-effects are not.
- Native DeerFlow executions (ewcp-product) do **not** reach the kernel
  ledger: no workrun exists, no virtual key, cost stays inside the DeerFlow
  runtime.
- **Today's metric is GOVERNED CpAO, not Platform CpAO**: native DeerFlow
  runs contribute neither numerator spend nor denominator acceptances —
  `accepted_outcomes` counts governed-lane acceptance events only
  (and across all trust levels — tenant-key M2M, trusted-peer user
  assertion, and policy/dev auto-accept; it is not a
  verified-human-acceptance count). Platform-wide CpAO (native + governed)
  is deferred to A3/A6; DeerFlow attribution itself lands with the
  contract below, not in the A2′ semantic fix.

## Attribution contract (target)

1. **Every execution carries an `execution_run_id`.** Governed path: the
   kernel `workrun_id` IS the execution_run_id. DeerFlow lane: the product
   runtime mints one per agent run and passes it to the kernel over the A3
   Task 5 budget-admission call.
2. **Virtual key per execution_run_id** minted by the LLM gateway
   (`BudgetGuard`), same mechanism as governed runs. No second accounting
   path.
3. **Ledger write at execution close.** DeerFlow lane POSTs a cost summary
   to the kernel (`/costs` or the Task-5 admission response loop) tagged
   `source="deerflow"`, with the same `calls`/`tokens`/`usd` shape the
   ledger already stores.
4. **CpAO scope stays governed-only.** DeerFlow cost enters the ledger for
   per-tenant cost reporting, but CpAO's denominator remains *accepted
   governed outcomes* — open-lane runs have no acceptance event by design.
   A separate `cost-per-execution` view (any lane) can be added when a
   consumer asks for it; do not build it speculatively.

## What this does NOT do

- No outcome/verification semantic for open-lane tasks (invariant 1:
  exploratory tasks need no outcome type).
- No retroactive attribution for runs already closed without a
  virtual key — they are unattributed spend, listed separately.

## P1 cost caps are attribution caps, not billing

`EWCP_TENANT_DAILY_CAP_USD` / `EWCP_TENANT_MONTHLY_CAP_USD` /
`EWCP_RUN_CAP_USD` (P1, `docs/ops/ENV_VARS.md`) enforce spend ceilings
over this same ledger attribution: `tenant_spend` sums the ledger's
denormalized `tenant_id` rows inside rolling windows plus pending
unexpired admissions. They cap **list-priced kernel-attributed spend** —
the same numerator CpAO reports — not billing, not provider-invoiced
truth:

- Ledger `usd` is `tokens * EWCP_LLM_PRICE_PER_1K` (or the lane's
  mtok price): a misconfigured price list skews what the cap measures.
- Spend outside the ledger is invisible to the caps: unattributed rows
  (`tenant_id IS NULL`, e.g. legacy spend the #115 backfill could not
  scope), sandbox/API side-effects (`cost_coverage` is `llm_gateway`
  only), and provider-side costs a failed call may still incur before
  metering.
- The caps are a control-plane guardrail (deny-before-call), not an
  invoice: reconciliation against the provider's bill is a separate,
  unbuilt surface.
