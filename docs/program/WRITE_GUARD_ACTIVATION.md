# Write-guard activation prep (S5 lane) — kernel mint wired behind flag

Status: **S5 prep, enforcement stays DISABLED.** Activation sequence is
unchanged from `ERP_WRITE_GUARD_DESIGN.md` §5 (S1 inert mint → S2 bridge
schema → S3 audit hook → S4 matrix → S5 enforce → S6 evidence). This note
records only the kernel-side flag contract that now exists; nothing here
turns the guard on.

## Flag contract

- `EWCP_WRITE_GUARD_ENABLED` (default OFF). OFF →
  `write_guard_from_env` returns `None` and `execute_governed_write` is
  byte-identical to the pre-guard contract. ON → the execute endpoint
  builds a `WriteGuardContext` and the dispatch mints one v1 write
  token per dispatch (reused on the bounded attempt-2, §3.4), sent as
  `payload["write_token"]` + `payload["write_claims"]`.
- `EWCP_WRITE_TOKEN_KEYS` — JSON `{key_id: hex-secret}` keyring,
  **synthetic/dev-test only**. `EWCP_ERP_WRITE_TOKEN_SECRET` +
  `EWCP_ERP_WRITE_TOKEN_KEY_ID` is the single-key deploy shape (§3.5).
  Real key material comes from the secret store at activation — never
  commit keys, never log them (evidence carries `token_id` =
  `sha256(token)` + `key_id` only).
- `EWCP_ERP_SITE_ID`, `EWCP_WRITE_TOKEN_TTL_S` (default 300 s),
  `EWCP_ERP_WRITE_TOKEN_KEY_ID` (required on multi-key keyrings).
- Flag ON + any missing/malformed input →
  `ewcp_write_guard_unconfigured` (422, fail-closed before the attempt
  starts). No silent degradation to unguarded writes.

## Approval gate at the mint seam

`mint_for_dispatch` (`src/ewcp/kernel/write_token.py`) re-runs
`verify_executable` against the real `HumanDecision` row — the embedded
`pa.decision` subtree is never trusted alone — then asserts
`pa.source_refs.workrun_id == run.workrun_id` (§3.7.1). Claims bind
`idempotency_key` (the workrun's dedupe key) + `workrun_id`, so a
replayed dispatch presents an already-consumed token → deny.

## Contract note (§3.7.3)

`conversion_rate` is now an admitted optional §2.1 field (decimal
string, approval-hash-bound when supplied). Flag ON requires it plus
item `uom`/`warehouse` — a missing field fails
`ewcp_write_projection_invalid` at mint (the §1.2 explicit rule). The
REQUIRED-bump + `CONTRACT_VERSION` change remains a founder decision.

## What remains for the founder to activate

1. S2 ERP side: bridge schema admits `write_token`/`write_claims`,
   `ewcp_write_token_id` stamp field + `EWCP Write Guard Token`
   registry DocType (design §3.7 items 2/4/5).
2. Provision real keyring via secret store + set
   `EWCP_WRITE_GUARD_ENABLED` when the §5 stage calls for it —
   **not now**.
3. §11 founder checklist: contract-version bump, key ceremony, the
   audit → enforce sequence unchanged.
