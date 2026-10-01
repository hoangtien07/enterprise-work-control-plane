# Council synthesis 2026-10 — hợp nhất 5 section

Nguồn: 4 section từ child sessions độc lập + 1 self-review (đã flag bias).
Khi ≥2 reviewer độc lập cùng tìm thấy một defect → confidence cao hơn;
bất đồng được ghi riêng thay vì ép đồng thuận.

## 1. Verdict chung

- **Ontology/thesis đúng** — không reviewer nào falsify được TaskRequest
  root, TaskMode dial, hay pull-based seam. Phần sai nằm ở *enforcement*:
  invariants được tuyên bố mạnh hơn mức code thực sự enforce.
- **Kernel M-0 bypass được.** 12/13 PoC bypass thành công trên public API
  (invariant-tester). Không phải thảm họa cho scaffold M-0 — nhưng phải sửa
  trước khi có outcome đầu tiên, vì suite hiện tại chủ yếu là happy-path.
- **Evidence base từng không audit được** — citation trail trỏ vào nhánh
  chưa-merge của lab repo. Đã sửa trong PR này (port governance docs +
  EVIDENCE_MAP); phần corpus digests vẫn cần founder quyết (Q1).
- **Roadmap rõ**: outcome đầu tiên = invoice-recon sub-scope (spec 001 đã
  chốt trước đó, không re-litigate), intake = FastAPI thin app, store =
  SQLite + FS CAS, LLM_STEP đứng sau 5 gates đo được.

## 2. Convergent defects — dedup theo severity

### Critical (≥2 reviewers độc lập, hoặc PoC-verified)

| ID | Defect | Found by | Fix (đã thống nhất) |
|---|---|---|---|
| C1 | Executor return value gán thẳng vào `run.status` → return `VERIFIED` bypass cả manifest | kernel D1; invariant-tester **B1 (PoC)** | Engine chỉ nhận terminal ∈ {CANDIDATE_COMPLETE→(giữ signal), FAILED, CANCELLED}; `VERIFIED` từ executor bị reject. Tốt hơn: `execute()` không return status. |
| C2 | `seal([])` + `close(run, [])` → VERIFIED với 0 state-check; `close()` không đọc `task.mode` | kernel D2; product D1; invariant **B2 (PoC)** | `seal()` reject empty; `close()` yêu cầu mode ∈ {GOVERNED_WORKFLOW, GOVERNED_OUTCOME}; checks đến từ outcome contract (L1), không phải list tự do. |
| C3 | `WorkRun.status` public mutable → forge `CANDIDATE_COMPLETE`/`VERIFIED` | invariant **B3/B12 (PoC)** | Encapsulate status + transition methods hợp lệ; hoặc ghi rõ trust-boundary in-process là known-unenforced. |
| C4 | Budget charge *sau* khi spend; missing `usage` → charge $0 (fail-open); over-cap spend không ghi ledger | kernel D8; product D6; invariant **B8/B9 (PoC)** | Pre-check `spent>=cap` trước client call; missing usage → deny hoặc charge worst-case; luôn record actual spend; ledger persisted keyed workrun_id. |
| C5 | Toàn bộ citation trail → file chỉ tồn tại trên nhánh chưa-merge của lab | epistemic P0; cold-start P0 | **Đã sửa trong PR này**: port governance docs + `docs/EVIDENCE_MAP.md`. Corpus digests vẫn chờ Q1. |

### Major (convergent hoặc PoC-verified)

| ID | Defect | Found by |
|---|---|---|
| M-A | Không có L1 OutcomeRegistry; `outcome_type` là free string; lab invariants "core không import outcome / outcome qua registry" bị drop khi port | product D2; cold-start #11 |
| M-B | Executor throw → run bị discard, không FAILED/evidence (audit spine mất đúng run lỗi) | product D3a |
| M-C | Executor `complete()` rồi return FAILED → failure bị nuốt, vẫn close được | product D3b; invariant **E2 (PoC)** |
| M-D | `StateCheck` là caller-asserted; manifest hash không bind bằng chứng đo (validator_ref, artifact/state hashes) | product D4; invariant Q2 |
| M-E | `CapabilityGrant` tự mint được (public dataclass, không issuer/attenuation); `grant.workrun_id` là dead field | kernel D7; product D5a; invariant **B5 (PoC)** |
| M-F | Gateway opt-in per step (`requires=None` → không check); Executor protocol không nhận gateway — "mọi action qua gateway" là convention | kernel D3; invariant **B7 (PoC)**; product |
| M-G | Evidence tiers unwired: không producer của `ExecutionReceipt`/`EvidenceBundle`; `Deliverable` chưa dùng | kernel D5; product; invariant coverage |
| M-H | Không persistence → `AWAITING_APPROVAL` unreachable, durable wait (M8) bất khả thi | kernel D6; product §5 |
| M-I | `KeyedWriteLocks` advisory — không nơi nào gọi; `conflict_key()` = identity | kernel D4; invariant rec; epistemic minor |
| M-J | `fnmatch` `*` spans `/` và `..` → `invoice/*` match `invoice/../../etc/passwd`; `('*','*')` là root | invariant **B6/E1 (PoC)** |
| M-K | `VERIFIED` không terminal — `start_attempt()` re-open được | invariant (PoC) |
| M-L | `task.mode` không được execution path đọc — GOVERNED_OUTCOME chạy y như EXPLORATORY | product D1b |
| M-M | Brain vi phạm chính rules của nó (xem §4) | epistemic (toàn section) |

### Minor (chọn lọc — đầy đủ trong từng section)

- Flaky locking test phụ thuộc thread scheduling (invariant + product).
- `close()` không set `attempt.status` (product D8).
- EXPLORATORY vẫn mang `outcome_type` silently (invariant E4).
- Dead line `tests/test_evidence_run.py:31` (cold-start) — **đã xóa**.
- Không CI/lint config (cold-start) — **đã thêm CI pytest trong PR này**.
- Wildcard scope silent (kernel D13), grant expiry không phân biệt (D15),
  context mutable trong frozen dataclass (D11), không workflow_id (D10),
  không principal/audit identity (D14), parallel attempts cho phép (D9).

## 3. Bất đồng / debate còn lại

| Chủ đề | Vị trí các bên | Trạng thái |
|---|---|---|
| `StateCheck`: declaration hay executable validator | invariant-tester hỏi (Q2); product đề xuất `validator_ref` + artifact/state hashes bind vào canonical | **Tạm chốt**: M-0.5 = declaration *có bind* proof refs (validator_ref + input/output hashes); executable validators đi cùng outcome contract M-1. Câu hỏi nền (declared vs executed) giữ OPEN trong strategy. |
| Conformance harness khi nào port | atlas "thứ đầu tiên port" vs conformance/README "khi adapter đầu tiên (G4)" | **Đã reconcile**: port cùng adapter đầu tiên ở G4; `tests/` mang invariants tới đó. Atlas đã sửa trong PR này. |
| FROZEN table trộn evidence vs authority | epistemic yêu cầu tách FROZEN-E/FROZEN-A | **Đã áp** trong atlas PR này; layer stack + keyed-serialization gắn PROVISIONAL-until-M-0.5-end-to-end. |
| Ngưỡng pulled abstraction ≥1 hay ≥2 implementations | M9 (≥2) vs AGENTS.md #8 (≥1) | **Đã unify**: seam/interface được pull bởi implementation thật đầu tiên (≥1); harden/khái quát hóa sau ≥2. M9 đã revise. |

## 4. Epistemic fixes đã áp vào `docs/brain/` (PR này)

Theo verdict của epistemic-redteam (bảng claim→evidence 20 dòng trong
`epistemic-redteam.md`):

- Sửa số NoLiMa: "<50% **của baseline short-context**" (không phải <50%
  absolute). Tách provenance Google (180-config controlled) vs Anthropic
  (internal, [vendor claim]) trong multi-agent claim.
- Thu hẹp whitespace: "runtime acceptance + sealed evidence manifest"
  (không phải "lớp verify-outcome" nói chung); Anthropic
  `define_outcome`+grader ghi là adjacent.
- `01` claim "mọi production system" → "tool-calling agent loop đã hội tụ".
- Open-weights-parity claim scope lại: benchmark-specific, fast-moving.
- "84–90% vs 55–65%" → gắn [unverifiable] phần không trace được.
- M8 falsifier viết lại đo được; M11/M13 demote (post-mortem observation /
  operating norm); M9 revise + unify ngưỡng; M10 gắn [founder hypothesis]
  + proxy đo; M14 gắn [suy luận] cho "3 lần/2 năm".
- Atlas: FROZEN-E/FROZEN-A split, sequencing hậu-G0, conformance row,
  posture L1 Registry (scheduled M-0.5).
- `04_TRAPS`: thêm T17–T23 (citation-theater, falsifier-laundering,
  frozen-by-authority, distillation drift, self-referential evidence,
  brain-as-inventory v2, checklist-compliance theater); sửa "3 thứ"→"4
  thứ".
- `brain/README`: `02_MENTAL_MODELS` thành required reading (v1 thất bại
  vì thiếu mental models — để nó optional là tái tạo đúng lỗi).

## 5. Câu hỏi chỉ founder quyết (dedup, đã lọc)

> **RESOLVED 2026-10-01** — toàn bộ 11 câu (Q1–Q10 + Q11 data) đã được
> founder quyết trong phiên grill; xem `docs/strategy/DECISIONS_2026-10.md`.
> Bảng dưới giữ nguyên làm lịch sử + lý do câu hỏi tồn tại.

| # | Câu hỏi | Hậu quả nếu trì hoãn |
|---|---|---|
| Q1 | Merge 6 PR đang mở của lab (#46–51) vào `dev`, hay vendor digests sang repo này? | Corpus citation trong brain vẫn unverifiable từ merge-state (EVIDENCE_MAP là workaround). |
| Q2 | Domain order: invoice-recon là outcome đầu (spec 001 đã chốt) vs Odoo-first theo direction mới nhất? Roadmap giả định invoice-recon + S5-Odoo là spike song song. | Thứ tự spike/product ở M-1 đổi. |
| Q3 | `VERIFIED` terminal/monotonic không? Retry sau verify có được không? | Semantics close() ở M-0.5. |
| Q4 | Tenancy: `TaskRequest` thêm field tenant/project, hay tenancy nằm trong context? | Multi-tenant intake M-1. |
| Q5 | Deployment unit: single-binary ship tới máy khách, hay founder-hosted per tenant? | Packaging M-1. |
| Q6 | HumanDecision channel (Slack/email/web/in-app), per-tenant hay global? | Durable-wait design M-2. |
| Q7 | RISKY_SUPPLIER: nguồn TCT public chưa verify — ship M-1 không nó (ghi nợ) hay founder kiếm feed thật? | Scope M-1. |
| Q8 | Budget boundary semantics: `spent==cap` allow hay deny? Missing usage → deny hay charge estimate trần? | Hardening C4 M-0.5 (default đề xuất: deny tại cap, deny missing-usage — fail-closed). |
| Q9 | Grant policy: wildcard `*` và `expires_at=inf` có bao giờ hợp lệ? Ai là issuer của CapabilityGrant? | C5/hardening M-0.5. |
| Q10 | Brain có cần falsifier-cho-chính-nó (meta-metric: số falsifier kích hoạt, số mâu thuẫn bị bắt mỗi quý)? | T22 — brain-as-inventory v2. |

Đã tự quyết (đủ precedent, không đáng hỏi): ADR format tái dùng lab
(`docs/adr/` + template trong PR này); audience brain = agent sessions
(vẫn đọc được bởi founder); pure-step default không cần declare ở M-0
(ghi trong HOWTO, kèm lưu ý cho LLM_STEP sau).

## 6. Roadmap đã thống nhất

→ `docs/strategy/DEVELOPMENT_STRATEGY.md` (chi tiết + acceptance criteria)
→ `docs/NEXT.md` (work queue theo thứ tự)

Tóm tắt: **M-0.5** kernel hardening (C1–C4, M-A..M-F subset) +
OutcomeRegistry + SQLite/FS-CAS persistence + invoice-recon sub-scope +
CLI → **M-1** spec 001 đầy đủ + FastAPI intake + correction capture →
**M-2** LLM_STEP suggest (5 gate conditions) + manifest v2 + backtest +
$/verified-outcome.
