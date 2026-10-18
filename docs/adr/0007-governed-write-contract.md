# ADR 0007: governed-write contract — kernel semantics vs A5b stage plan

- Status: accepted (draft pending founder review)
- Date: 2026-10-09
- Deciders: founder (+ session Devin)
- Base: implementation wave 1 of `docs/program/plans/2026-10-09-A5b-governed-write.md`

## Context

WP-A5b wave 1 lands the kernel-side governed-write contract: a
`ProposedAction` is validated + hashed at propose, parked
`AWAITING_APPROVAL` behind a payload-bound decision, and dispatched by
a separate `POST /workruns/{id}/execute` that re-verifies the binding.
Where the implementation could not literally match the stage plan —
or the plan left a marked `[giả định]` / open question — this ADR
records the shipped semantics.

## Decisions (spec deltas)

1. **Expired proposals reject at intake, not just at execute.**
   `validate_proposed_action` returns 409 `proposal_expired` when
   `expires_at <= now` — a stale proposal never gets a run (§2.1
   implies this; the plan only specified execute-time enforcement).
   A proposal that expires *after* proposing dies visibly via a lazy
   sweep (`_sweep_expired_proposals`, run on invoke + execute): run →
   CANCELLED, pending write-approval → EXPIRED (plan §12 Q2 "die
   visibly").

2. **Approver policy default.** Task instruction overrides plan §12
   Q1's "demo default allows self-approval": **approver ≠ requester is
   enforced by default** at the policy layer
   (`check_approval_allowed`). `EWCP_WRITE_ALLOW_SELF_APPROVAL=1` is
   the demo-lane opt-out; `EWCP_WRITE_APPROVERS` (or the `create_app`
   `write_approvers` param) is an optional principal allowlist —
   unset = any authenticated non-requester principal may approve.
   Founder sign-off on the role shape is still open (§12 Q1/Q4).

3. **`UNKNOWN` representation.** Per §6/§10 no new TaskStatus: the
   reconcile outcome is a label on `proposed_action.write.state`
   (`created|replayed|mismatch|rejected|defect|unknown|
   precondition_conflict`). Run mapping: a deterministic reject, hash
   mismatch, readback contract violation (`defect`) or a declared
   source precondition that conflicts (`precondition_conflict`, R5-04)
   → FAILED (a definitive negative verdict IS the end-state);
   `created`/`replayed` → CANDIDATE_COMPLETE (the write self-reports
   done — seal/acceptance is the pack wave's manifest job);
   `unknown` → the run parks AWAITING_INPUT — an operator reconcile is
   the missing input, the attempt evidence (times, key, per-call
   `request_id`) rides the view.

   R5-04 amendment: when `source_refs` carries `source_revision`
   (requires `source_namespace` + `source_doc_ids`), the dispatch
   calls the bridge's `source_state` oracle before EVERY create
   attempt; a drifted revision or a `missing` bound doc is a
   deterministic `precondition_conflict` (zero effect), an
   indeterminate read is `unknown`. The read→create pair is NOT
   atomic — the precondition narrows the stale-approval window to the
   dispatch gap; it is not a lock on the source (TOCTOU noted).

4. **Per-attempt `request_id`.** §6 requires `X-Frappe-Request-Id` in
   `[0-9a-f]{8,64}` per bridge call; the kernel mints a uuid4-hex id
   per `create` attempt, passes it to the `WriteClient`, and records
   it in the write evidence events.

5. **Dispatch seam.** `OutcomeSpec.write_client_factory` —
   `callable(spec) -> WriteClient` — is the thin bridge boundary the
   pack supplies (stub in tests, Frappe bridge in the deployment). A
   spec without it may propose but `execute` → 422. The kernel calls
   it only after `verify_executable` passes.

6. **`payload_hash` scope.** Hash covers exactly the §2.1 PAYLOAD_FIELDS
   (15 fields); `decision`, `payload_hash` itself, and bookkeeping keys
   (`status`, `proposed_at`, `write`, `last_error`) are not hashed —
   mutating `decision` cannot forge a bound approval because the
   decision ROW is cross-checked (`approval_invalid`).

7. **Fingerprint binding.** `proposed_action` joins
   `_INVOKE_CTX_STRIP` (kernel-minted, caller-stripped) and the invoke
   fingerprint binds the field's CANONICAL payload — a semantically
   identical re-encode replays, any semantic mutation →
   `idempotency_payload_mismatch` (ADR 0006 convention).

8. **Incidental fix:** `decide()` now maps `InvalidTransition` to 422 —
   replaying an already-DECIDED decision previously crashed with 500
   (pre-existing bug surfaced by the approval-replay red test).

## Invariants preserved

- `SIDE_EFFECT_DENIED` check is NOT deleted — `external_write`
  registration is gated behind the deployment allowlist
  (`EWCP_EXTERNAL_WRITE_ALLOWLIST`, empty = deny-all, revocable at
  next boot).
- The `erp_reads` pack stays `read_only`; no `erp_write_po` pack is
  registered — only the test spec.
- Prevention > proof: no bound approval → the bridge client is never
  constructed, let alone called (test `test_execute_without_approval`
  asserts the stub's call log stays empty).

## Consequences

- Follow-ups (kernel lane): sweeps run lazily on invoke/execute — a
  proposal that expires while NO request arrives stays parked until
  the next request touches the app (visible on the next run view).
- Bridge lane owns: real `WriteClient` over the whitelisted
  `create_draft_po` method + `lookup` via resource GET; manifest
  evidence joining `decision_id`/po_name/request_ids.

## Addendum 2026-10-09 (C10): `X-Ewcp-Actor` binding contract

Founder decision: `X-Ewcp-Actor` is a **trusted M2M assertion** over the
product boundary, not independently verified human identity. The binding
contract:

- The product gateway/extension mints the header from the AUTHENTICATED
  session (`user:<id>`), server-side, on every kernel call that
  creates or mutates (`/tasks`, `/outcomes/{type}/run`, `/decisions`).
  A client-supplied `X-Ewcp-Actor` can never reach the kernel — the
  extension's `KernelClient` builds request headers itself and drops
  inbound request headers at its own route boundary.
- The kernel reads it ONLY under tenant-key auth (`_actor`, app.py):
  a well-formed `kind:name` value becomes the audit/identity principal
  `<actor>@tenant:<tenant>` on invokes, decisions, accepts, and
  `ProposedAction.requester`; malformed falls back to `tenant:<tenant>`
  + warn. A request with the header but no valid `X-Api-Key` is 401 —
  the header authenticates nothing by itself.
- Dev mode (no tenant keys) has no trusted peer: the header is ignored
  and principals stay `declared`/`dev:anonymous`. The format class is
  trusted (`user:*`), not the identity — it is a convenience label
  a hostile peer can mint, so it is only accepted where a
  tenant credential already authenticates the caller.

**Authorization surface — flagged, kept.** The asserted principal is
not purely cosmetic: `validate_proposed_action` requires
`proposed_action.requester == _actor(request)` (`requester_mismatch`)
and `check_approval_allowed` enforces approver ≠ requester plus the
optional `EWCP_WRITE_APPROVERS` allowlist against the same principal.
That is *advisory-tier M2M authorization*: it binds a product-asserted
identity to the approval chain, but it does NOT verify the human. The
deployment still trusts the tenant key holder entirely — a compromised
product service can mint any `user:*`. Before real ERP writes enable
(C05), delegated end-user identity must be verified independently
(signed token / user credential), not merely asserted. Pins:
`tests/test_api.py::test_actor_header_ignored_in_dev_mode`,
`test_actor_header_without_tenant_key_is_401`.
