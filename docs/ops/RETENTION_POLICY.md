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

The surviving rows are small — no uploaded bytes, no run payloads —
but **not content-free**; `decisions` in particular can carry
sensitive business terms (see limitations below). They are never
re-queried by API reads (every decision/manifest read scopes through
a live run row — orphaned rows are reachable only via the public
`/verify` permalink, which is exactly the permanence contract).

## Data retention, redaction and access-control limitations

What the surviving rows actually contain, kept verbatim and forever:

| Row | Fields | Sensitivity |
|---|---|---|
| `manifests` | `workrun_id`, `checks_json` (every StateCheck incl. `human_approval` detail = `decided_by` principal + answer; check details may carry verdict data), `manifest_hash`, `seal`, `deliverables_json` (artifact names/kinds/sha256), `key_id` | Principals, artifact names, verdict details — public `GET /verify/{manifest_hash}` now returns a **redacted** projection (verdict + seal only, founder Q6); the full manifest needs `?full=1` + a valid tenant key. |
| `decisions` | `decision_id`, `workrun_id`, `prompt`, `options_json`, `decided_by`, `decider_label`, `answer`, `payload_hash` | `prompt`/`options_json` can carry business terms — write-approval prompts embed supplier/company/line totals; spec options can carry `follow_up_prompt`/`context_patch`. `decided_by`/`decider_label` are principal strings (may be emails/names). No API path returns these once the run row is gone — readable only via DB file access. |
| `ledger` | `workrun_id`, `tenant_id`, `model`, `tokens`, `usd`, `outcome`, `virtual_key` | Financial telemetry: model/$/tenant only — no prompts or business terms. |
| `metric_events` | event name, run/tenant ids, hashed values | Telemetry; ids are hashed at write. |

- **Who can read them.** (1) API: orphaned rows are unreachable
  through scoped reads; the single exception is the public `/verify`
  permalink, which post-Q6 exposes only the redacted projection to
  any hash holder — the full manifest requires `?full=1` + a valid
  tenant key (any tenant; no owner-scoping — `manifests` has no
  `tenant_id` column). (2) The SQLite file itself: all surviving
  rows are plaintext — anyone with read access to the DB file (host,
  backup, snapshot) sees everything above.
- **Scope of this policy — founder Q5, recorded 2026-10-10:** the
  audit-spine carve-out is the retention policy for the **synthetic
  Alpha only**. It is *not* a claim of privacy-compliant indefinite
  retention: principals, prompts and business terms persist verbatim
  with no expiry or redaction job, which a real deployment cannot
  simply keep. A compliant cut (TTL, anonymization, e.g. hash
  principals / blank `prompt`+`options_json` once the seal no longer
  needs live reads) is a separate founder decision — nothing of the
  sort exists today.
- **Founder decisions recorded** — Q5 (synthetic-Alpha-only spine)
  and Q6 (redacted public `/verify`, implemented in this PR): see
  "Founder decisions" in `docs/program/TENANT_ISOLATION.md`.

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
