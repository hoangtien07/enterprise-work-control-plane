# ADR 0006: invoke fingerprint excludes correlation ids

- Status: accepted
- Date: 2026-10-09
- Deciders: founder (+ session Devin)

## Context

`POST /outcomes/{type}/run` binds `Idempotency-Key` to a payload
fingerprint: `sha256(capability_id ‖ canonical(form fields + file
sha256s))` (spec 006). The canonicalization hashed **every** non-file
form field — including `invocation_id` and `execution_run_id`, which are
per-attempt correlation metadata: the kernel stamps them on the run and
already strips them from run context via `_INVOKE_CTX_STRIP`
("kernel-stamped, never caller-bound").

Consequence observed live on WP-A4b (product lane): any client that
mints a fresh `invocation_id` per attempt — the standard retry shape,
and what the product `ewcp_invoke` tool does on every call — can never
replay. A second call with the same `Idempotency-Key` and identical
semantic context produced a different fingerprint → `409
idempotency_payload_mismatch`, whose own hint ("resend the ORIGINAL
payload") is unsatisfiable by a client that does not control the
correlation fields it sends.

## Decision

`_request_fingerprint` excludes `invocation_id` and `execution_run_id`
(`_FINGERPRINT_EXCLUDED_FIELDS`). The dedup binding is: same key + same
capability + same semantic context fields + same file members → replay;
any semantic difference → `409`. Correlation ids remain echo fields on
the run view — a replay returns the stored run's ORIGINAL
`invocation_id`/`execution_run_id`, preserving attempt lineage
(ADRs 0003/0004 direction: lineage lives on the run, not in dedup).

## Consequences

- Product lane `ewcp_invoke` retries with a reused `idempotency_key`
  replay correctly (`Idempotent-Replay: true`, same `workrun_id`).
- A caller reusing a key while changing ONLY correlation ids now gets a
  replay rather than a conflict — that is the intended idempotency
  semantic (the attempt is the same request, decorated differently).
- Semantic payload binding is unchanged: context fields, capability,
  and per-member file sha256s still fingerprint; changing any of them
  under a used key still yields `409 idempotency_payload_mismatch`.
- Spec 006 §Idempotency updated; regression test:
  `test_app_invoke_http.py::test_idem_replay_ignores_correlation_ids`.
