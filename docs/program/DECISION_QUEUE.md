# DECISION_QUEUE — only actual founder decisions

Per master plan §5: ask only the single next critical decision, with 2–3
options, implications and a safe default. Answers get appended here, then
copied to `docs/strategy/DECISIONS_2026-10.md` with provenance.

Locked decisions (Batch 7–11) are NOT re-listed — see
`MASTER_EXECUTION_PLAN.md` §5 "Decisions ALREADY LOCKED".

## Founder direction (recorded — do not re-litigate)

| ID | Direction | Recorded |
|---|---|---|
| **V2** | **Thesis V2 (2026-10-13):** EWCP = Enterprise AI Workspace — user intent → enterprise context → genuinely useful completed work. Workspace = default lane; VerificationManifest is NOT the default product value prop/completion requirement for ordinary general-agent tasks. Governed verification, capability auth, tenant isolation, budgets, security controls **preserved unchanged**. Canonical: `docs/strategy/PRODUCT_THESIS_V2.md`; invariant-3 scope: `docs/adr/0008-verify-end-state-scope.md`; conflict-resolution table: PRODUCT_THESIS_V2 §5. | 2026-10-13 (WS0) |

## Currently blocking

| ID | Decision | Why now | Options + default |
|---|---|---|---|
| **C01** | ERP staging deployment target: VM/OS/resources, domain/TLS, secrets store, access for Devin/ERP dev | G1 is the critical-path blocker for A4a→A4b→A5b→Alpha | (a) Founder provisions VM+domain → default: none, G1 stays `BLOCKED_FOUNDER`; (b) local Docker-only G1′ for contract dev — unblocks bridge code + Frappe tests but not customer-real RBAC/networking; (c) paid managed Frappe host — needs budget approval. **Default: (b) in parallel while waiting for (a).** |

## Queued (ask when dependency becomes critical)

| ID | Decision | Gate | Safe fallback |
|---|---|---|---|
| C02 | Accounting policy/entity/CoA source + responsible accountant | G1/G2 pilot | synthetic accounting only, no compliance claims |
| C06 | Pilot design partner + data sharing consent | Pilot | internal/synthetic alpha |
| C07 | External provider/egress allowlist + telemetry retention | Alpha | `local_only` deny by default for sensitive data |
| C08 | ERP/Frappe app distribution license posture | Commercial | internal/staging only |
| C09 | Alpha/pilot SLO numeric targets + support staffing | Alpha/Pilot | measure baselines first; no GO without threshold |
| A7a-Q | Alpha hardening decisions — 9 items | Alpha | **ANSWERED 2026-10-10:** Q1 shared kernel tenant + product-side user isolation; Q2 explicit approver roster, self-approval OFF; Q3 benchmark Cloudflare Workers AI Free first (Gemini paid needs separate approval); Q4 F2 advisory integrity + honest disclosure; Q5 audit carve-out synthetic Alpha only; Q6 public `/verify` redacted, full tenant-scoped; Q7 CF Free Tunnel + Access, Tailscale fallback; Q8 `EWCP_AUTO_ACCEPT_VERIFIED=OFF`; Q9 1 operator + ≤4 alpha users (emails at deploy) |

## Answered this cycle

| C01 | G1 staging | **ANSWERED 2026-10-09:** option B — G1′ local Docker for contract/integration/demo work; prod-shaped staging mandatory only before real-user Alpha acceptance |
| C03 | GPU/local inference | **ANSWERED 2026-10-09:** defer purchase + no rented GPU; run ONE bounded Ollama spike (tool calling, correctness, tok/s, memory, egress); no production-ready claim until positive live test |
| C04 | FAC | **ANSWERED 2026-10-09:** SKIP — narrow audited REST/bridge surface only; revisit on concrete generic-DocType requirement |
| C05 | ERP write gate | **ANSWERED 2026-10-09:** A5b stays disabled for real ERP; only controlled draft-PO on G1′ synthetic; 8 proofs required pre-prod (auth req/approver binding, separate authority, payload-hash, perms, idempotency, UNKNOWN reconcile, no unrestricted write APIs, default-deny external_write); no submit/pay/cancel/posting; trust-boundary PRs hold for founder review |
| C10 | A5a §8 | **ANSWERED 2026-10-09:** legacy /tasks kept; contract_version=field; /outcomes extension; timeout_s unenforced for A5a only (external writes need bounded timeouts + UNKNOWN reconcile); X-Ewcp-Actor = trusted M2M assertion — NOT verified human identity; must prove product-session binding + block client impersonation before real ERP writes |
| A6-07 | workrun_status projection | **ANSWERED 2026-10-09:** APPROVED small list projection on GET /runs (no N+1); define freshness/reconciliation |
| A6-11 | nav naming | **ANSWERED 2026-10-09:** NO rename of whole Workspace to "Kiểm chứng"; use "Công việc"/"Không gian làm việc"; "Kiểm chứng" reserved for governed verification surfaces |
| A6-12 | i18n | **ANSWERED 2026-10-09:** Vietnamese-first pilot APPROVED; no large i18n project |
| INFRA | minimum-cost first | **ANSWERED 2026-10-09:** Cloudflare Free Tunnel+Access → existing Docker host; 1-5 alpha users; no paid purchases until measured need; evaluate Oracle Always Free ARM64 (no blind migration); CF Workers AI free for approved non-sensitive; Ollama for local-only; NO ERPNext/DeerFlow migration into Workers |
| P0/P1 | founder priority fixes | **RECORDED 2026-10-09:** P0 GP-01 secure exec (real isolated sandbox, no host bash for untrusted, artifact existence proof); P0 governed writes stay G1′-only; P1 oracle normalization; P1 recursion/429 (in flight); P1 cost controls (run + tenant/day/month); P1 A6 browser E2E |

_(none yet)_
