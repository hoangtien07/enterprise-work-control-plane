# Governed workrun late-update freshness (N05)

**Status:** measured against `main` @ `f720e02` plus the N05 guard
patch on this branch. Every verdict cites the enforcing line or the
pinning test (`tests/test_workrun_freshness.py`); nothing is assumed.

**Spec question answered.** A governed workrun's stored truth *could*
go stale post-seal: the kernel's transition guard lived only on
`WorkRun._transition` (`models.py:192-201`), while the persistence
layer — the funnel every write crosses — had no seal-awareness. Two
surfaces could silently disagree with the sealed manifest:

- `manifests` row: `INSERT OR REPLACE` keyed on workrun_id
  (`persistence.py:1095`) — a second manifest for the same run
  overwrote the sealed row; the original `manifest_hash` permalink
  died (404) and `/workruns/{id}/manifest` moved to the new truth.
- `workruns`/`attempts` rows: plain UPSERT
  (`persistence.py:760` → `ON CONFLICT DO UPDATE` :772) — a post-seal
  `save_run` persisted status flips, deliverable drift, lineage
  growth, and tenant/task re-keying, all without breaking `seal_ok`.

**Patch (this branch, IMPL): post-seal manifested-state immutability at
`SqliteStore`** — one guard at the funnel, fail-closed:

- `_sealed_guard_run` (`persistence.py:679`, invoked from
  `_save_run_rows` :763): when the stored row is `verified`, the
  incoming write must preserve the verdict (`status=verified`),
  `tenant_id`/`task_id` (manifest ownership resolves through this row
  via `tenant_of_workrun` :1151 → `/verify?full=1`), the declared
  deliverables union, and the attempt lineage (same seqs; per-attempt
  id/status/deliverables/findings — findings are the sealed checks).
  Legacy pre-lineage rows (attempt `deliverables_json` NULL) are
  covered by the run-level union comparison. Unmanifested bookkeeping
  — task context patches (`decide` set_context :2965,
  `mark_invalid` :3257), receipts, `updated_at` — stays writable.
- `_save_manifest_row` (:1073): the manifests row holds one sealed
  manifest record forever — FULL-record immutability. A rewrite must
  be byte-identical on every manifested column (checks_json,
  manifest_hash, seal, deliverables_json, key_id): that is the seal
  commit's documented idempotent replay (`save_run_accepted` :562)
  and stays allowed. A same-hash rewrite carrying ANY drift is a
  tamper attempt → KernelError; a different hash is a re-seal →
  KernelError. (Council W10 gap closed: the guard used to compare
  only `manifest_hash`, a caller-supplied field, so a same-hash
  rewrite with mutated checks/seal/deliverable-name/key_id passed as
  'idempotent replay' while silently mutating the record.)
- Rejection inside the caller's `with self._conn` tx rolls the whole
  staged write back atomically — no half-mutated sealed row.

## Verdict matrix

| Transition | Mechanism | Verdict |
|---|---|---|
| Engine re-seal of a VERIFIED run | `engine.close` requires `CANDIDATE_COMPLETE` (`run.py:232-236`); `VERIFIED` is terminal (`models.py:44-47,168-170`) | **FRESH** — kernel seal path cannot write a second manifest |
| Manifest row replaced post-seal | was `INSERT OR REPLACE` → now `_save_manifest_row` full-record guard | **STALE-SILENT → FRESH** (patched) |
| Same-hash manifest rewrite w/ mutated payload | was accepted as 'idempotent replay' (hash-only compare) → now full-row byte-compare | **STALE-SILENT → FRESH** (patched, council W10) |
| Run row status flip post-seal | was plain UPSERT → now `_sealed_guard_run` | **STALE-SILENT → FRESH** (patched) |
| Deliverable drift post-seal (run view vs sealed digests) | was plain UPSERT → now `_sealed_guard_run` | **STALE-SILENT → FRESH** (patched) |
| Attempt lineage grows/shrinks post-seal | same guard (seq set + per-attempt fields) | **STALE-SILENT → FRESH** (patched) |
| Task re-key (tenant_id/task_id) post-seal | same guard — `?full=1` ownership cannot be re-homed | **STALE-SILENT → FRESH** (patched) |
| Unmanifested fields post-seal (context, receipt, updated_at) | deliberately mutable — not bound by `manifest_hash` (`evidence.py:114-123`: hash covers workrun_id + checks + deliverable id/kind/sha256 only) | **STALE-SAFE** — seal still verifies; drift cannot contradict the manifest |
| Late decision appended post-seal | `save_decision` (:1689) never gated on run status — audit spine appends | **STALE-SAFE** — sealed `human_approval` binds the seal-time decision via `evidence_hash` (`app.py:386 _approval_check`); the run view's `decision` shows the *latest* decided row (`_run_view` :1377-1390), so consumers must join on `evidence_hash`, not "latest" |
| Freshness signal on reads | list projection `last_event_at` (`list_run_statuses` :911, wire :2509) exists; single-run `_run_view` (:1262) has **no** version/updated_at field | **STALE-SILENT residual** — a consumer polling one run cannot detect an unmanifested mutation without a body diff; workaround: poll the list projection |
| Purged run → public `/verify/{hash}` | `delete_run` audit carve-out keeps manifests (:2151 docstring, A7a-8); `verify_permalink` :4458 resolves by hash | **FRESH** — permalink survives by design |
| Purged run → `/verify/{hash}?full=1` | owner resolved via `tenant_of_workrun` → `None` → **403** (:4494-4501) | **STALE-SAFE** — honest deny, measured + pinned |
| Purged run → `GET /workruns/{id}` | `load_run` raises → 404 identical to never-existed (`_load_scoped` :1011) | **STALE-SAFE** — honest absence; a 'purged' marker is derivable (surviving manifest names the wid) but not surfaced — documented, not patched |

## What was deliberately NOT patched

- **Single-run freshness field** (`version`/`updated_at` on
  `_run_view`): bounded and useful, but a second change on top of the
  one-patch rule; the list projection already carries the signal.
- **Decision-view latest-vs-sealed join**: the view is honest (latest
  decided row); the sealed attestation is recoverable via the check's
  `evidence_hash`. A stronger wire (echo the sealed decision) is an
  API-shape decision, not a kernel fix.
- **'purged' marker on run reads**: derivable state; adding it is an
  API-shape decision. 404-as-absent does not lie.

## Test evidence

`tests/test_workrun_freshness.py` — 21 pins (10 written RED against
`main` @ `f720e02` pinning the pre-patch behavior; 3 flipped to the
guarded contract + 3 added for lineage/replay; +5 for the council
W10 rework: 4 RED same-hash mutated-payload rejections — checks,
seal, deliverable `name`, key_id — +1 load→save byte-identical
round-trip pin). Full suite: 1047 passed locally
(`.venv/bin/python -m pytest -q`).

Three pre-existing tests that simulated stored-declaration tampering
*through the store API* (`test_outcome_requires_declared_deliverable`,
`test_outcome_uri_outside_own_task_rejected`,
`test_error_responses_carry_detail`) now tamper below the API via raw
SQL — the only way that state can exist post-guard; their endpoint
assertions (403/404) are unchanged.

## Residual risks

- Below-API writes (raw sqlite, disk tampering) bypass the guard —
  that is exactly what `/verify`'s seal + byte-digest checks exist
  for; the guard closes the *kernel-API* hole, not the filesystem.
- `updated_at` bumps on every `save_run`, including identical
  re-saves — `last_event_at` is an upper bound on mutation, not a
  clean version counter.
