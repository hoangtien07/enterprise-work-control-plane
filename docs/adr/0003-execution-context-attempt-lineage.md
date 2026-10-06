# ADR 0003: ExecutionContext identity, AttemptStatus, per-attempt lineage, INTERRUPTED, budget reservation

- Status: proposed
- Date: 2026-10-06
- Deciders: founder (+ session Devin, kernel-boundary fixer role)

## Context

`docs/reviews/exec-agent-council-2026-10/01-repo-review.md` §"Một số lỗi
cụ thể trong code hiện tại" found five boundary errors that block the
general-agent slice:

- `DeterministicExecutor` called the Capability Gateway with
  `workrun_id=task.task_id` — a grant bound to a *task* is reusable
  across every run of that task, so capability authority was attached to
  the wrong identity.
- `Attempt.status` reused `TaskStatus`, which includes `VERIFIED` — a
  type that let an attempt self-report verification (violates invariant
  3: attempts produce candidate completion only).
- `resume()` cleared `run.deliverables` and `run.receipt` was a single
  overwritten field — after N correction attempts only the last
  attempt's artifacts and receipt survived; the review's example (3
  corrections must tell the v1/v2/v3 story) was untellable.
- `reconcile_interrupted()` mapped restart-orphaned RUNNING attempts to
  terminal `FAILED` — right for the deterministic MVP pack, wrong for
  long-horizon agents that should resume.
- `LLMGateway.precheck()` only compared `spent >= cap`; an in-flight
  call could overspend before `charge()` noticed — the cap was not
  hard.

## Decision

1. **`ExecutionContext`** (`ewcp.kernel.strategy`): the engine hands each
   executor `{workrun_id, attempt_id, tenant_id, seq, grant,
   workspace}` per attempt. `Executor.execute(ctx, task, complete)`;
   optional `Executor.required_scopes(task)` lets the engine mint a
   per-attempt grant via `GrantIssuer`. `CapabilityGrant` binds
   `workrun_id + attempt_id + tenant_id`; `CapabilityGateway.check` /
   `write_guard` deny when a bound field is absent from the context.
   Grants are kernel-minted only (founder Q9, DECISIONS_2026-10).
2. **`AttemptStatus`** = {RUNNING, CANDIDATE_COMPLETE, FAILED, CRASHED} —
   no VERIFIED. Persisted as TEXT on `attempts.status` (stringly, same
   as before).
3. **Per-attempt lineage**: `Attempt` owns `deliverables`, `receipt`,
   `findings`. `WorkRun.deliverables` becomes a read property
   aggregating staged + every attempt's artifacts;
   `WorkRun.receipt`/`current_attempt` expose the live attempt;
   `resume()` starts a new attempt and deletes nothing. Persisted as
   `deliverables_json`/`receipt_json`/`findings_json` on `attempts`
   (ALTER TABLE); legacy workrun-row values fold onto the last attempt
   only when its own column is NULL.
4. **`TaskStatus.INTERRUPTED`**: non-terminal (not in
   TERMINAL_STATUSES). Reconcile marks the orphaned attempt `CRASHED`
   and the run follows `OutcomeSpec.on_crash` — `"fail"` (default;
   deterministic packs, per founder Q3's terminal+sticky rule) or
   `"interrupt"` → run `INTERRUPTED`, resumable later.
5. **Budget reservation**: `BudgetGuard` gains `reserved_usd` +
   `reserve()/release()`. `LLMGateway.complete(...,
   max_output_tokens=)` reserves the worst-case estimate
   (`est_prompt_tokens + max_output_tokens` at the model's unit price)
   before calling the provider and releases in `finally`; actual usage
   is charged on return. `cap - spent - reserved` must cover the
   estimate or the call is denied before any money moves (founder Q8:
   fail-closed before call).

## Alternatives considered

- **DeliverableVersion entity** for lineage — more faithful to the
  review's wording, but second-order: the deliverable rows already
  carry immutable ids/digests; versioning belongs to the artifact store
  layer, not this fix. Deferred, not rejected.
- **VERIFIED excluded from `TaskStatus` entirely** — rejected: run-level
  VERIFIED is the seal outcome and must remain; only the *attempt* must
  never reach it.
- **INTERRUPTED terminal** — rejected by founder Q3 (terminal set stays
  VERIFIED/FAILED/CANCELLED). INTERRUPTED is a pause, not an outcome.
- **Per-attempt rows in a new table vs ALTER on attempts** — ALTER
  chosen: attempts already exist; lineage fields are 1:1 per attempt.

## Consequences

- Executor protocol changed: every `execute()` signature takes `ctx`.
  DeterministicExecutor no longer accepts a caller-supplied `grant`;
  test doubles and `GrantIssuer` call sites were ported (contract
  change documented in the PR, not silent test edits).
- `run.receipt`/`run.deliverables` keep working as aggregates — API
  surface unchanged, but writes route to the current attempt.
- Worst-case budget estimate is conservative ([giả định] ~2 chars/token
  prompt estimate, `max_output_tokens` upper bound); over-reservation
  can deny calls that would have fit — acceptable per fail-closed.
- `INTERRUPTED` runs currently only re-dispatch via `resume()`; no
  checkpoint-restore of mid-attempt state yet — attempt restarts from
  its first step.

## Falsifier

Wrong if: (a) a correction loop legitimately needs artifacts of a
*previous* attempt deleted to stay consistent — no such case observed in
the 3 packs; (b) reserved-worst-case rejection turns out to block >5% of
calls that would have fit within cap in production telemetry (founder
reviews after the first long-horizon pack ships).
