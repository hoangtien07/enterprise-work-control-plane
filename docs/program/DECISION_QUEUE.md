# DECISION_QUEUE — only actual founder decisions

Per master plan §5: ask only the single next critical decision, with 2–3
options, implications and a safe default. Answers get appended here, then
copied to `docs/strategy/DECISIONS_2026-10.md` with provenance.

Locked decisions (Batch 7–11) are NOT re-listed — see
`MASTER_EXECUTION_PLAN.md` §5 "Decisions ALREADY LOCKED".

## Currently blocking

| ID | Decision | Why now | Options + default |
|---|---|---|---|
| **C01** | ERP staging deployment target: VM/OS/resources, domain/TLS, secrets store, access for Devin/ERP dev | G1 is the critical-path blocker for A4a→A4b→A5b→Alpha | (a) Founder provisions VM+domain → default: none, G1 stays `BLOCKED_FOUNDER`; (b) local Docker-only G1′ for contract dev — unblocks bridge code + Frappe tests but not customer-real RBAC/networking; (c) paid managed Frappe host — needs budget approval. **Default: (b) in parallel while waiting for (a).** |

## Queued (ask when dependency becomes critical)

| ID | Decision | Gate | Safe fallback |
|---|---|---|---|
| C02 | Accounting policy/entity/CoA source + responsible accountant | G1/G2 pilot | synthetic accounting only, no compliance claims |
| C03 | Local inference GPU + approved provider/model for residency | GP-02 real data | fail-closed sensitive data; synthetic only |
| C04 | FAC licensing + read transport REUSE/SKIP after runtime audit | A4a | whitelisted bridge reads only |
| C05 | Governed-write policy bundle — 8 questions in `docs/program/plans/2026-10-08-A5b-governed-write.md` open-questions (approver roles/quorum, expiry default+sweep, G1′-vs-G1 sufficiency, `EWCP Write` role vs stock, Supplier allowlist, trusted-channel actor vs delegated-identity, principal-key bypass residual risk, decimal canonicalization) | A5b | demo-only draft PO under scoped test identity |
| C06 | Pilot design partner + data sharing consent | Pilot | internal/synthetic alpha |
| C07 | External provider/egress allowlist + telemetry retention | Alpha | `local_only` deny by default for sensitive data |
| C08 | ERP/Frappe app distribution license posture | Commercial | internal/staging only |
| C09 | Alpha/pilot SLO numeric targets + support staffing | Alpha/Pilot | measure baselines first; no GO without threshold |
| C10 | A5a contract design choices — 5 questions in `docs/program/plans/2026-10-09-A5a-capability-contract.md` §8 (idem-conflict 409 on `/tasks`, contract_version field vs header, `GET /outcomes` extension vs `/capabilities`, `timeout_s` unenforced, `X-Ewcp-Actor` optional) | A5a impl start | worker defaults documented in plan §8 |

## Answered this cycle

_(none yet)_
