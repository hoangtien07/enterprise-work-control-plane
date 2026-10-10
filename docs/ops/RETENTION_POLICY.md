# Retention & deletion policy — kernel (WP-A7a-8)

Status: implemented 2026-10-10 (A7a). Owner doc for "what lives how
long, where, who can delete it, and what survives deletion". Verified
against `src/ewcp/kernel/persistence.py` (`delete_run`,
`sweepable_runs`) and `src/ewcp/api/app.py` (`_sweep_retention`,
`DELETE /workruns/{id}`).

## The one rule

**Run content expires; the audit spine does not.** A deleted run —
whether the TTL sweep took it or a tenant DELETE took it — keeps four
row classes forever:

| Survives deletion | Why it must outlive content |
|---|---|
| `manifests` | The sealed VerificationManifest is what `GET /verify/{manifest_hash}` resolves on. A seal that dies at the sweep TTL makes the permalink 404 while the governed outcome it proves (e.g. an ERP draft PO) still lives elsewhere — plan R6. |
| `decisions` | The approver record the seal's `human_approval` check `evidence_hash` commits to (`decision_id`, `decided_by`, `answer`, `decided_at`, `payload_hash` for write approvals). Deletes with the run → proof-of-approval unverifiable. |
| `ledger` | The tenant's $ record — WP-01: deleting it skews already-reported cost accounting (CpAO numerator). |
| `metric_events` | Outcome/intake telemetry — the acceptance denominator and resolution history, same WP-01 rationale. |

Deleted with the run: `workruns`, `attempts`, `bundles`,
`idempotency_keys`, `acceptance_contracts` rows, plus on-disk content —
`work_dir/{task_id}` (uploads, deliverables, summaries) and the thread
workspace dir `users/ewcp-{tenant}/threads/ewcp-{wid}`.

The surviving rows are small and content-light: hashes, principals, $,
question text, model names — no run payloads, no uploaded bytes. A
later retention cut can still anonymize them; they are never re-queried
by API reads (every decision/manifest read scopes through a live run
row — orphaned rows are reachable only via the public `/verify`
permalink, which is exactly the permanence contract).

## Deletion paths

| Path | Trigger | What goes |
|---|---|---|
| TTL sweep | `_sweep_retention` (`app.py`), `EWCP_RETENTION_DAYS` (default **30**), cadence `EWCP_RETENTION_SWEEP_S` (3600 s) | Dead runs only (`verified`/`failed`/`cancelled`/`interrupted` — `_SWEEPABLE_STATUSES`): artifacts first, rows second. A live run past TTL is never swept. Orphan thread dirs past TTL removed separately. |
| Tenant delete | `DELETE /workruns/{id}` — tenant-scoped (`_load_scoped`, cross-tenant → 404) | Same carve-out: content rows + artifacts go, the audit spine stays. A delete is a retention act, never an audit escape hatch. |

`idempotency_keys` also expire independently via
`sweep_idempotency_keys(EWCP_IDEMPOTENCY_TTL_S)`.

## What the rest of the stack does (recorded honestly)

- **Product DB** (ewcp-product `ewcp_execution_runs`, threads): no TTL
  today — rows accumulate until an ops policy exists. [gap, A7b
  candidate]
- **ERP draft POs**: business records — never auto-deleted; lifecycle
  is ERP-side (submit/cancel/amend) and out of kernel retention scope.
- **CF Access/Tunnel request logs**: retained at Cloudflare under the
  zone's plan — outside this policy.
- **Seal keys**: `EWCP_SEAL_KEY_PREVIOUS` keeps retired keys
  verify-usable; dropping a kid only stops *proving* old seals
  (`seal_ok` flips false), never deletes the manifests.
  See `docs/ops/SEAL_KEY_ROTATION.md`.

## Verified claims

- A sealed run deleted via `DELETE /workruns/{id}` still resolves on
  `GET /verify/{manifest_hash}` → 200 —
  `tests/test_api.py::test_delete_run_drops_content_keeps_audit_spine`.
- A sealed run swept at TTL keeps its manifest + decision rows while
  `workruns`/dirs are gone —
  `tests/test_retention_sweep.py::test_sweep_keeps_manifest_and_decisions`.

[suy luận] Manifests/decisions are small enough (tens of KB per
governed run) that never-swept is safe at Alpha scale — A7a plan §8 Q5.
