# beliefs.md — registry niềm tin có falsifier (seed v1, 2026-09)

> Quy tắc vận hành: mỗi belief = statement + confidence + evidence + falsifier
> + decisions phụ thuộc. Mọi reading/spike/user evidence phải **update hoặc
> giết một dòng ở đây** — không ghi chú trôi nổi. Quyết định lớn chỉ đổi khi
> falsifier của belief nó phụ thuộc vào kích hoạt, không đổi vì nguồn mới nhất.
>
> Confidence: 0–1. "Decisions depending" = cái gì sẽ phải rà lại nếu belief
> này chết.

## Execution & runtime

### BELIEF-001
Agent runtime is a replaceable strategic dependency, NOT an undifferentiated commodity.
Confidence: 0.9
Evidence: FT1–FT9 — 5 adapters qua 1 port, 0 upstream patches (interfaces commodity hóa);
nhưng OpenHands vs CubePlex 98:0 discordant (behavioral quality chưa commodity).
Falsifier: hai substrate khác họ hàng cho cùng outcome score trên cùng workload corpus.
Decisions depending: FoundationPort seam, substrate scorecard, không nhúng OpenHands sớm.

### BELIEF-002
Agent runtime should not own business identity.
Confidence: 0.95
Evidence: FT1–FT9 + enterprise evidence (WorkRun ≠ thread/run của runtime); không
vendor nào model business identity xuyên retry (LAYERS §6.2).
Falsifier: một V1 use case thật nơi WorkRun identity riêng thêm complexity mà không
thêm governance/economic value.
Decisions depending: WorkRun model, FoundationPort boundary, artifact provenance.

### BELIEF-003
Agentic là dial — mọi task mặc định executor đơn giản nhất đủ tin; complexity earned.
Confidence: 0.9
Evidence: Anthropic "simplest solution"; OpenAI 3 criteria; 68% prod agents ≤10 steps
(Berkeley MAP); compounding p^n.
Falsifier: workload wedge thật đòi open-ended autonomy ngay từ đầu và deterministic
decomposition không làm được.
Decisions depending: TaskMode/ExecutionStrategy design, sequencing M-0→V1.

### BELIEF-004
Substrate selection phải pull-based — không có milestone "chọn base" trước validated workload.
Confidence: 0.85
Evidence: 3 outcome V1 (invoice-recon/voucher-draft/filing-pack) đều giải được bằng
DETERMINISTIC + LLM_STEP + workflow — chưa cần FOUNDATION_AGENT.
Falsifier: một validated workload yêu cầu autonomy xuất hiện sớm hơn M-1.
Decisions depending: gate graph G3/G4, roadmap.

## Governance & verification

### BELIEF-005
Verify end-state/state-hash, không verify trajectory hay self-report của agent.
Confidence: 0.95
Evidence: τ-bench sha256 end-state; SWE-bench F2P∧P2P + exit-code cross-check;
Replit incident (agent self-report sai).
Falsifier: domain outcome không thể assert bằng read-back/invariant nào, bắt buộc
trajectory review.
Decisions depending: ValidationResult design, Manifest schema, validator packs.

### BELIEF-006
LLM-judge không đủ làm money gate — chỉ advisory; deterministic hoặc human gate.
Confidence: 0.9
Evidence: MT-Bench ~85% agreement ceiling; self-preference causal; AgentDojo judge
injection.
Falsifier: judge ensemble đạt ≥99% trên domain corpus thật với cost chấp nhận được.
Decisions depending: verification_mode tiers, ActionPlane gates.

### BELIEF-007
Performance ≠ authority: metrics (pass^k) chỉ produce recommendation; authority
thay đổi qua policy/admin decision versioned.
Confidence: 0.95
Evidence: 99.99% correct vẫn cần human cho "chuyển 5 tỷ"; Stripe ACP fail-closed;
OpenAI tool-risk tiers.
Falsifier: (khó falsify — là governance principle; nếu customer thật đòi auto-promote
và chấp nhận liability thì rà lại)
Decisions depending: AutonomyRecommendation entity, AuthorityProfile versioning,
promote/demote asymmetry.

### BELIEF-008
Capability gateway (single choke point, per-call lease, secret-broker at egress)
là primitive quan trọng nhất — prevention beats proof.
Confidence: 0.9
Evidence: Stripe ACP hook 4s fail-closed; OpenHands S-04 (secrets trong env agent
đọc được); SPT bounded credential; mọi enterprise vendor enforce ở data layer.
Falsifier: threat model wedge cho thấy egress trust không cần thiết cho T0/T1 outcomes.
Decisions depending: L3 placement, spike S4/S5 ordering, M-1 scope.

## Product & wedge

### BELIEF-009
TaskRequest universal; VerificationManifest chỉ thuộc GOVERNED_OUTCOME —
governance không được thành ceremony trên exploratory work.
Confidence: 0.9
Evidence: correction của chủ dự án; EXPLORATORY universalize manifest = ceremony;
phù hợp evidence tiers của ngành (receipts vs attestations).
Falsifier: customer/audit đòi sealed evidence ngay cả exploratory (compliance use case).
Decisions depending: ontology root, evidence tiers, UI phân biệt verified/proposed.

### BELIEF-010
Accounting/invoice-recon là wedge đúng để học và bán — nhưng không phải identity lâu dài.
Confidence: 0.7
Evidence: GDT read khả thi, đối soát theo kỳ = high-frequency, verify deterministic,
B2B2B multiplier qua công ty DVKT; correction flywheel → eval data moat.
Falsifier: <3 design partners dùng 2 kỳ liên tiếp sau MVP-0 (kill signal R2).
Decisions depending: M-0 scope, outcome registry đầu tiên, GTM interviews.

### BELIEF-011
Moat = domain validators + correction data + integrations + approval UX +
$/outcome economics — không phải whitespace "không ai làm lớp này".
Confidence: 0.8
Evidence: vendor incumbents (Salesforce EOL, Odoo 19 AI) đang tiến vào orchestration;
correction data + VN domain không copy được bằng GPU.
Falsifier: một vendor ship verdict-per-execution + sealed evidence + VN localization
và được adopt → pivot best-implementation (R4/R5).
Decisions depending: positioning, what-to-build-deep list.

### BELIEF-012
"Voucher-draft / filing-pack / governed Odoo writes" khả thi ở T1 (draft-first)
mà không cần regulated write.
Confidence: 0.7
Evidence: Odoo draft/posted states tách sẵn; T-VAN/VNACCS là boundary regulated
ngoài V1; vendor precedent draft-first.
Falsifier: design partners cho thấy draft-only không đủ giá trị trả tiền.
Decisions depending: trust ladder T0–T3, scope non-goals.

## Knowledge & process

### BELIEF-013
Inventory of facts ≠ expertise: chỉ predict→build→compare tạo judgment.
Confidence: 0.9
Evidence: 835 nguồn không ngăn được lật quyết định; retrieval vs storage strength
(Bjork & Bjork 2020 desirable difficulties).
Falsifier: founder tạo được quyết định đúng ổn định từ đọc mà không cần spike.
Decisions depending: toàn bộ lộ trình học, gate G1.

### BELIEF-014
Canon là just-in-time curriculum — đọc theo problem hiện tại, không syllabus prerequisite.
Confidence: 0.8
Evidence: correction chủ dự án #12; Anthropic "hiểu primitives trước framework complexity".
Falsifier: JIT đọc thiếu coverage dẫn tới blind spot chết (spike sai vì không biết).
Decisions depending: cách dùng canon 15 items, G1 criteria.

### BELIEF-015
Không research wave mới cho tới khi dossier liệt kê câu hỏi canon+spike không trả lời.
Confidence: 0.85
Evidence: research đã là cơ chế hoãn quyết định; 3 waves đủ để act.
Falsifier: một câu hỏi quyết định cụ thể không trả lời được nội bộ → cho phép
targeted research (không phải fan-out wave).
Decisions depending: cadence, khi nào spawn agents.

### BELIEF-016
Abstraction kéo từ implementations — không push xuống từ architecture.
Confidence: 0.9
Evidence: H-2 contract frozen bị kéo dãn; 12-factor journey (framework→80%→start over);
Anthropic workflow-first.
Falsifier: seam thiếu sớm khiến retrofit FoundationAgent đau hơn spec-first (đo ở G3).
Decisions depending: FoundationPort spec-first, ExecutionStrategy seam tồn tại ngay.

## Risk & meta

### BELIEF-017
M-0 deterministic invoice-recon là falsifier rẻ nhất của venture: nếu không tạo
value, mọi câu hỏi substrate/base là irrelevant.
Confidence: 0.8
Evidence: không cần FoundationPort/OpenHands/Temporal; test thuần OCP thesis.
Falsifier: MVP-0 pass nhưng value chỉ đến từ phần LLM/agent (thì thesis vẫn đúng
nhưng wedge cần re-scope).
Decisions depending: roadmap, thứ tự gates.

### BELIEF-018
Founder bottleneck là rủi ro nền lớn nhất — 4 tuần không artifact = plan học là
consumption cải trang.
Confidence: 0.8
Evidence: lịch sử dự án (tournament 9 chặng trước product signal).
Falsifier: —
Decisions depending: kill signals R1/R8, việc thuê/agent-hóa bounded work.

### BELIEF-019
Frontier sẽ làm substrate tốt hơn mình bất kể mình học không — ủy quyền runtime/
model internals; tự sâu domain VN + verification + governance UX + cost economics.
Confidence: 0.85
Evidence: open-weights ~frontier @1/10 giá; framework convergence về governance.
Falsifier: frontier ngừng tiến bộ substrate (không ai kịp thay) → phải tự sâu hơn.
Decisions depending: ủy quyền-vs-học table, what-not-to-learn list.

### BELIEF-020
Correction flywheel (mỗi HumanDecision/ValidationResult = labeled example) là
moat dữ liệu khó copy nhất của venture.
Confidence: 0.75
Evidence: STRATEGY moat; UiPath add-to-eval-set, LangSmith failing-trace→dataset;
SWE-rebench fresh-corpus lesson.
Falsifier: corrections không giảm error rate theo kỳ (flywheel không quay).
Decisions depending: eval pipeline design, data retention policy, metric edit-distance.

---
**Đếm**: 20 beliefs. Gate G1 yêu cầu ≥15 có falsifier — đạt seed; founder rà
và xóa/thêm theo constraint sheet (G0).

---

## Update log — council 2026-10 (EWCP)

- **BELIEF-021** (mới): "Moat = dữ liệu + validators + UX" là
  **[founder hypothesis]**, chưa có evidence ngoài project
  (self-referential — trap T21). Confidence: 0.5. Falsifier: competitor
  đạt parity outcome tương tự không cần data flywheel; proxy đo:
  validator accuracy lift theo correction data tích lũy. Decisions
  depending: moat narrative, M-1 correction-capture scope.
- BELIEF-* (layer stack 7 lớp, keyed serialization): confidence hạ —
  **PROVISIONAL** tới outcome đầu chạy end-to-end M-0.5 (design bets,
  không có implementation evidence). Xem `docs/brain/03` FROZEN-A.
- Brain audit note: falsifier "n/a"/"chưa thấy phản ví dụ" không hợp
  lệ (trap T18) — mọi belief mới phải nêu observable + threshold +
  ai quan sát.

- **Thesis V2 scope (2026-10-13, WS0):** BELIEF-005/009 giữ nguyên cho
  governed lane. Các belief gắn "verified-outcome = product value"
  (BELIEF-010 wedge, BELIEF-011 moat, BELIEF-016/017 wedge-falsifier,
  BELIEF-021 moat-hypothesis) được **scope-restrict**: đúng cho governed
  lane; product default = workspace — genuinely useful completed work.
  Canonical: `docs/strategy/PRODUCT_THESIS_V2.md` §5 (C10–C15); founder
  direction ghi ở `docs/program/DECISION_QUEUE.md`.
