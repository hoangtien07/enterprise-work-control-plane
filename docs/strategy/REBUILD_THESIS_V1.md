# REBUILD_THESIS_V1 — thesis chốt sau council + rebuttal (2026-09)

> Trạng thái: **strategy frozen v1** — chỉ đổi khi một belief trong
> `beliefs.md` bị falsify qua gate, không đổi vì nguồn mới nhất.
> Supersedes: `COUNCIL-REBUILD-2026-09.md` (đã qua rebuttal). Lab
> `agent-runtime-lab` từ đây là **evidence archive + qualification harness**,
> không còn là product-in-progress.

## Thesis một câu

**Xây work control plane cho enterprise VN: task tự do → route vào executor
đơn giản nhất đủ tin (deterministic → LLM_STEP → workflow → agent) → governed
writes qua capability gateway → verified outcome có bằng chứng — substrate
agent runtime chỉ được chọn khi một workload thật kéo nó ra.**

## Ontology root (sửa lỗi lớn nhất của council)

```
TaskRequest (universal root — mọi intake, free-form hay structured)
  └─ RoutingDecision (audited, versioned)
       ├─ EXPLORATORY      → Execution → Result/Artifact? → ExecutionReceipt
       │                     (read + draft only; UNVERIFIED vĩnh viễn)
       ├─ GOVERNED_WORKFLOW → WorkRun → decisions/actions → EvidenceBundle
       └─ GOVERNED_OUTCOME  → WorkRun → DeliverableVersion → ValidationResult
                             → HumanDecision → VerificationManifest
```

`TaskRequest` universal — `VerificationManifest` **không** universal; nó là
capability của GOVERNED_OUTCOME. Evidence tiers: `ExecutionReceipt`
(lightweight, universal) → `EvidenceBundle` (material work) →
`VerificationManifest` (signed, governed outcome).

## Kiến trúc (7 lớp — FoundationPort KHÔNG nằm trên mọi execution path)

```
L0 Task Intake:      TaskRequest · IntentCandidate · RoutingDecision · risk/ambiguity
L1 Task Registry:    GovernedOutcomeDefinition · WorkflowDefinition · ExploratoryPolicy
L2 Work Control Kernel: WorkRun · ExecutionAttempt · Artifact/Deliverable
                     ValidationResult · HumanDecision · Evidence/Receipt
L2a Governed Outcome Ext: acceptance · VerificationManifest · Attestation
L2b Action Plane:    ActionProposal → approval → execution → reconciliation
L3 Capability Gateway: CapabilityLease · identity · per-call authz · credential broker
                     — primitive quan trọng nhất; prevention > proof; vào core + spike sớm
L4 Execution Strategy: DETERMINISTIC | LLM_STEP | WORKFLOW | FOUNDATION_AGENT
                     — interface thống nhất execute(spec)→events/status cho mọi executor
L5 FoundationPort:   contract — chỉ instantiate khi strategy = FOUNDATION_AGENT
L6 Substrate:        agent runtime bên thứ 3 (replaceable strategic dependency)
```

## Nguyên tắc chốt (delta so với council, đã qua rebuttal)

1. **Own governance objects, delegate execution.** OCP sở hữu business
   semantics; loop/tool-dispatch/compaction là của executor thay thế được.
2. **Runtime = replaceable strategic dependency, NOT undifferentiated
   commodity.** Interface commodity hóa; behavioral quality chưa (FT 98:0).
3. **Task universal, outcome là một TaskMode.** VerificationManifest chỉ
   sinh cho GOVERNED_OUTCOME.
4. **Prevention > proof.** Capability gateway (per-call lease, secret-broker
   at egress, deny-first) là primitive trung tâm — trước manifest signing.
5. **Verify end-state, không tin self-report.** Deterministic gate; LLM-judge
   chỉ advisory (~85% ceiling); verifier không share context với executor.
6. **Performance ≠ authority.** pass^k → `AutonomyRecommendation` → policy/
   admin quyết → `AuthorityProfile` version change. Demotion được phép auto;
   promotion không bao giờ silent.
7. **Keyed serialization, không global mutex.** Writes serialized per
   conflict key (aggregate/idempotency scope); reads được fan out.
8. **Context boundary**: Product owns "thông tin nào authoritative/allowed"
   (source selection, pinning, permission filtering); Foundation owns "nó fit
   vào model context thế nào" (packing/compaction/memory).
9. **Agentic là dial.** Mọi work request mặc định executor đơn giản nhất;
   complexity phải *earned* bởi workload evidence.
10. **Abstraction kéo từ implementations.** FoundationPort spec nhẹ tồn tại
    ngay (giữ seam); implementation chỉ khi workload ép.
11. **Moat thật**: VN domain validators + correction/evidence data +
    enterprise integrations + approval UX + $/verified-outcome economics —
    KHÔNG phải "không ai làm lớp này".
12. **Học JIT**: read→predict→build→compare per problem; canon là tài liệu
    tra theo nhu cầu, không phải syllabus prerequisite.

## Không build (explicit non-goals)

- Agent runtime riêng; conversation engine; multi-agent orchestration.
- LLM-judge làm sole gate ở money path.
- No-code outcome builder / Studio trước V1.
- Shared `ocp-core` package trước khi có 2 active consumers.
- Substrate adapter mới khi chưa có workload kéo.

## Gate graph (không calendar)

```
G0  Founder Constraint Sheet (runway, giờ/tuần, kênh, risk appetite)
    ↓
G1  Mental-model minimum: beliefs.md ≥15 beliefs có falsifier
    + ≥1 meaningful spike + ≥1 ADR + interviews đã bắt đầu
    ↓  [trượt → kill curriculum, build thẳng MVP-0]
M0  Deterministic wedge: invoice-recon end-to-end trên kernel mới
    (KHÔNG cần FoundationPort — đây là falsifier rẻ nhất của thesis)
    ↓
G2  Real user signal?  NO → fix/pivot outcome · YES →
    ↓
Spikes theo thứ tự: governed-write(S5) → durability(S3) → economics(S6)
    → injection threat-model(S4)  [S2 loop-đồ-chơi: educational, song song]
    ↓
G3  Workload kế tiếp cần intelligence gì?
    deterministic | LLM_STEP | workflow | FOUNDATION_AGENT
                                          ↓ chỉ tại đây
                              G4 substrate evaluation (scorecard +
                                 hard-gates + workload eval; tái dùng
                                 FT1–FT9 lessons, không rerun tournament)
```

Mỗi gate là falsifiable contract — xem `GATE_CONTRACT_G0_G1.md` cho G0/G1.

## Kill conditions (venture-level)

- M-0 không tạo value với design partner → thesis sai ở gốc, dừng/pivot.
- 8 tuần sau repo mới mà chưa có user thật chạm artifact → ship thứ mỏng hơn.
- Foundation chưa được chọn sau N tuần vì không workload nào cần → **đây là
  kết quả tốt**, không phải thiếu sót (deterministic + verification đang trả
  tiền).
- Vendor/incumbent ship verdict-per-execution + sealed evidence được adopt →
  pivot best-implementation, không chết moat (moat không đặt ở whitespace).

## Artifacts sống

- `beliefs.md` — registry niềm tin có falsifier (mọi đọc/spike update hoặc
  giết một dòng).
- `docs/adr/` — quyết định kèm "điều gì chứng minh mình sai".
- `docs/strategy/GATE_CONTRACT_G0_G1.md` — hợp đồng gate hiện tại.
