# ADR 0004: FOUNDATION_AGENT executor registration + the general lane's execution contract

- Status: proposed
- Date: 2026-10-06
- Deciders: founder (+ session Devin, spec 005 implementer)

## Context

Spec 005 (`docs/specs/005-foundation-agent-slice.md`) assigns an unmapped
intent to a governed general-agent lane — packs are the fast path, the
general lane is the fallback so intake never ends in clarify. Founder
defaults Q37–Q41: human approves every contract run;
max_attempts=8 / turn=600s / run=3600s; subagents OFF; DBOS closed.
The `ExecutionStrategy.FOUNDATION_AGENT` enum member already existed
(unregistered — dispatch raises `UnregisteredStrategy`), so registering
an executor against it is a seam change, which requires this ADR
(AGENTS.md invariant 10).

## Decision

1. `ExecutionStrategy.FOUNDATION_AGENT` dispatches to
   `FoundationAgentExecutor` (`ewcp.foundation.executor`), constructed
   app-side at `create_app(foundation_port=…)` and registered per
   request (same rule as packs: no shared mutable registry). The
   executor talks to the agent runtime only through `FoundationPort`
   (`turn`/`upload_files`/`abort`) — the port is the seam the product
   repo implements (`DeerFlowPortImpl` is fork-side work, not this
   repo's).
2. `outcome_type="general"` is kernel-reserved:
   `OutcomeRegistry.register` rejects `"general"` and any `"__"`
   prefix. `WorkRunEngine._require_outcome` resolves it through
   `build_general_spec(store, workrun_id)`, which rebuilds per call so
   the *latest approved* acceptance contract governs `required_checks`.
3. The executor drives phases from persisted state, not run status:
   `store.load_approved_contract` absent → PLAN (contract proposal),
   present → EXECUTE. One attempt = one `port.turn()`. Signals travel
   only as outbox envelopes (`propose_contract`, `ask_human`,
   `invoke_capability`, `declare_done`) — file protocol per spec §3.
4. Contracts are human-approved: `propose_contract` → schema-validated
   `AcceptanceContract` → `HumanDecision(kind="contract_approval")`.
   `decide()` gains the option action `"approve_contract"` — a
   deliberate extension of `DecisionOption.action`'s closed vocabulary
   (record / await_input / set_context / exclude_rerun). A turn with no
   valid proposal yields a `kernel-fallback` auto-draft (file_exists on
   declared outputs + human_approval) so a human always sees something
   approvable; execution never starts without an approved contract.
5. Grants: the spec sketched an app-side `_grant_general`; we instead
   use the stronger kernel mechanism already in place — the executor
   declares `required_scopes()` (the fixed §10.4 set) and the engine
   mints the grant bound to (workrun, attempt, tenant) at dispatch.
   Same intent, tighter binding (attempt-scoped).
6. Limits fail closed: `ctx.seq > max_attempts` or elapsed >
   `run_budget_s` raises KernelError → run FAILED. Token usage is
   written to the spend ledger per turn (`usd=0` when
   `token_usd_per_mtok` unconfigured) — enforcement is time/attempt
   caps, not a $ cap; that is a recorded gap vs invariant 7.

## Alternatives considered

- Clarify dead-end for unmapped intents — rejected: it is the status
  quo the slice exists to replace, and the founder locked the fallback
  contract (Q33–Q36).
- DBOS/durable orchestration for the attempt loop — rejected by
  founder (Q41): the kernel's own attempt/resume machinery carries the
  loop; a second orchestrator would split authority.
- App-side `_grant_general` mint — rejected: identical scope set but
  bound only to the workrun, not the attempt; the kernel's
  `required_scopes` path already binds (workrun, attempt, tenant).

## Consequences

- A new executor kind exists that can run for hours of attempts; turn
  and run budgets bound the cost of a hung or looping agent.
- `DecisionOption.action` vocabulary is now recorded + one deliberate
  extension — the next new action needs its own ADR note, not silent
  growth.
- Soft-mode sandbox (probe fails) is env-proxy based and bypassable —
  runs are flagged `sandbox_net="soft"` in the run view rather than
  claiming containment (spec §4.3 residual note; the sandbox is not a
  security boundary).
- AC9's 5-minute demo bound depends on the harness turn latency, not
  kernel code — [giả định] until the fork port lands.

## Falsifier

The design fails observably if (a) a `contract_approval` decision is
approved and `load_approved_contract` does not return the approved
version on the next attempt (binding broken — the executor would stay
in PLAN), or (b) `close()` seals a run whose required contract check
evaluated FAIL (verify end-state violated — the manifest factory must
reject). Both are pinned by `tests/test_app_general.py` /
`test_executor_general.py`; a third-party reader can falsify by running
the test suite on this branch.
