# ADR 0008: scope của "Verify end-state" — governed lanes vs workspace lane

- Status: proposed (draft pending founder review)
- Date: 2026-10-13
- Deciders: founder (+ session Devin)
- Base: WS0 thesis V2 (`docs/strategy/PRODUCT_THESIS_V2.md`)

## Context

Founder pivot 2026-10 (WS0): EWCP = Enterprise AI Workspace — "user
intent → enterprise context → genuinely useful completed work";
VerificationManifest **không** phải default product value prop/completion
requirement cho ordinary general-agent tasks; governed verification,
capability authorization, tenant isolation, budgets, security controls
giữ nguyên.

Invariant 3 (`AGENTS.md:33-35`) nói: "WorkRun đóng chỉ qua
VerificationManifest". Doc cũ (thesis v1 `REBUILD_THESIS_V1.md:11-14`,
DEVELOPMENT_STRATEGY §0, HANDOFF_2026-10-08) đặt verified-outcome ở vị
trí product-level. Tầng mới (MASTER_EXECUTION_PLAN §0/L31/L34 GP-01,
DECISIONS Batch 7 Q-W3.2, Batch 8 corrections 1+7, BELIEF-009) đã
encode workspace-default semantics. Cần một ADR ghi **scope** của
invariant 3 để (a) future session không rediscover pivot, (b) governed
lane không bị nới, (c) workspace lane không bị force ceremony.

## Decision

"Verify end-state, không tin self-report" **binds governed close**:

1. `GOVERNED_OUTCOME` TaskRequests và mọi WorkRun có elected
   AcceptanceContract đòi verification: đóng chỉ qua VerificationManifest
   — **không đổi**.
2. `GOVERNED_WORKFLOW`: contract-checks seal, không human-approval — giữ
   Q-W3.2 (`DECISIONS_2026-10.md:253-255`) — **không đổi**.
3. `EXPLORATORY` và native general-lane executions (DeerFlow run không
   tạo kernel WorkRun): **không bị force vào manifest** — closure =
   ExecutionReceipt/EvidenceBundle + acceptance signal. Không được nhãn
   VERIFIED, không gắn manifest rỗng (trap T9 evidence laundering).
4. Kernel `outcome_type="general"` WorkRun (spec 005/ADR 0004) thuộc
   governed lane **by contract election**: manifest requirement gắn vào
   contract đã duyệt (required_checks), không gắn vào tính "general" của
   task. Contract khai no-check close không manifest là câu hỏi schema —
   **out of scope ADR này**, flag trong PRODUCT_THESIS_V2 §7 mục 4.
5. Product level: VerificationManifest = trust primitive + completion
   proof của governed lane; value prop mặc định = genuinely useful
   completed work (`MASTER_EXECUTION_PLAN.md:13`).

Không đổi: ontology root, manifest schema, Capability Gateway contract,
ExecutionStrategy seam, chữ của 10 invariants. Đổi: scope binding của
invariant 3 — từ "mọi product completion" (V1 framing) về "mọi governed
close" (đã là implementation reality: EXPLORATORY `close()` raise,
spec 003).

## Alternatives considered

- **Supersede invariant 3** — loại: founder directive giữ verbatim; phá
  invariant cần lý do evidence, không có.
- **Force manifest cho general lane** — loại: mâu thuẫn GP-01
  (không force contract/seal lên normal query) và founder directive
  "NOT the default completion requirement".
- **Không ghi gì** — loại: trap T15 (quiet pivot) — session sau sẽ
  rediscover/re-litigate; đây chính là lý do WS0 tồn tại.

## Consequences

- Được: governed lane cứng (manifest vẫn bắt buộc khi elected); workspace
  lane tự do (không ceremony); single source cho scope = file này.
- Mất: invariant 3 đọc tuyệt đối trong AGENTS.md cần đọc kèm ADR này —
  mitigated bằng pointer comment trong AGENTS.md.
- Bet: contract-elected governance đủ strong để "governed when needed"
  không trượt thành "never governed" — routing election là chỗ phải đo
  (track WS-kế tiếp).

## Falsifier

Nếu ≥1 product decision trong 90 ngày tới cần manifest trên task
*không* elect governed (không contract, không pack) để hoàn thành
đúng — tức governed-lane gap thật, không phải policy quên — thì scope
này quá hẹp: re-open ADR. Quan sát: review pipeline decisions trong
DECISION_QUEUE; owner: founder.
