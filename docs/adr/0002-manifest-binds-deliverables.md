# ADR 0002: manifest_hash covers declared deliverable digests

- Status: accepted
- Date: 2026-10-04
- Deciders: founder (+ session Devin)

## Context

Devin Review (PR #24, SEC-1): an evidence export has two parts — the
sealed manifest and a loose top-level `deliverables` array carrying the
declared sha256s. The seal covered only `manifest_hash`, which covered
only checks. Anyone could replace a declared digest (or the file) in the
export and still produce PASS — the seal verified the manifest, not
what the run shipped.

## Decision

`VerificationManifest` gains `deliverables: tuple[dict, ...]` —
`{deliverable_id, kind, sha256}` per produced artifact, captured at
seal time (`create()` reads `run.deliverables`) and folded into the
manifest_hash canonical form. `/verify` now reads declared digests from
`manifest.deliverables` — the sealed record — not the export's loose
array; substituting a file or a declared digest breaks the hash and the
seal together. Persisted as `deliverables_json` (ALTER TABLE, same
pattern as `seal`).

Also renamed the `seal()` factory to `create()`: a dataclass field
named `seal` and a classmethod named `seal` collide in the class
namespace — the decorator recorded the method as the field default, so
directly constructed manifests got a bound method instead of None and
could not persist (BUG-1 of the same review).

## Alternatives considered

- **Seal the loose array** (HMAC over manifest_hash + evidence
  deliverables) — binds them without a schema change, but the manifest
  still wouldn't say what it sealed; a manifest that doesn't declare
  its run's outputs isn't a manifest. Rejected for design, not effort.
- **DeliverableIntegrity check row only** — the old design; checks
  are statements, not bindings. Verify needs the digests *in* the
  hashed record.

## Consequences

Được: substituted artifacts/digest tampering fail closed on /verify;
manifest self-describes run outputs for offline inspection. Mất:
manifests sealed before this change verify FAIL (empty deliverables →
no artifacts) — acceptable, demo phase; evidence export consumers must
look under `manifest.deliverables` for the authoritative list.

## Falsifier

Sai khi: deliverables grow beyond "files produced by the attempt" (e.g.
streams, partial outputs needing per-chunk digests) — then the record
model needs content-addressed chunk manifests, not flat tuples. Quan
sát: outcome pack demanding incremental artifact binding. Người quan
sát: founder.
