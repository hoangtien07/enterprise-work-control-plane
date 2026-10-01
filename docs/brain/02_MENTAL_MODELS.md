# 02 — Mental models: các mô hình nhân-quả cốt lõi

Mỗi model: phát biểu → cơ chế (tại sao đúng) → evidence → falsifier
(điều gì quan sát được sẽ chứng minh sai) / giới hạn áp dụng.
Khi falsifier kích hoạt: sửa model + ghi vào `beliefs.md`, không xóa
dấu vết.

## Nhóm A — Về agent và model

### M1. Agent loop đã hội tụ — đừng đầu tư vào loop
Mọi production agent (OpenAI SDK, Claude SDK, OpenHands, SWE-agent,
Codex, AutoGen, LangGraph) cùng một vòng lặp: observe → LLM → action
→ append result. Khác biệt chỉ 4 trục: action space (JSON calls /
code / constrained ACI), state model (mutable messages / event log),
subagent-as-tool, error taxonomy (format-error → observation, không
throw). Evidence: agent-loop-internals.md. Falsifier: một frontier
lab ship agent thành công với cấu trúc loop khác hẳn (vd. planner-
executor tách cứng ở kernel). Giới hạn: nói về *loop*, không nói
về substrate/harness quanh loop — phần đó vẫn khác biệt lớn.

### M2. Context engineering > model IQ
Chất lượng đầu ra bị giới hạn bởi chất lượng cái-nằm-trong-context
nhiều hơn là raw capability của model. Cơ chế: attention phân tán +
context rot — nhiễu tích lũy theo độ dài và độ lệch phân phối của
nội dung. Evidence: Chroma (prompt gọn 300-token thắng 113K context),
NoLiMa (11/13 models <50% @32K), context-memory-engineering.md.
Falsifier: model mới giữ ≥90% accuracy @1M context đa dạng task.
Áp dụng: context phải là tài nguyên được quản (budget, compaction,
scoping) — và đây là đầu vào thiết kế ExecutionCapsule của ta.

### M3. Compounding reliability: workflow trước, agent sau
N step độc lập xác suất p → thành công ≈ p^n. Với p=0.95, n=20 →
~36%. Muốn reliability cao: giảm n (deterministic steps), tăng p
(narrow scope per step), hoặc verify+retry từng step. Evidence:
design-rationale.md (quotes gốc của Anthropic/Temporal/Stripe),
failure-analysis.md. Falsifier: hệ chạy end-to-end free-agent đạt
>90% trên task nghiệp vụ ≥20 step không có per-step check.
Áp dụng: ExecutionStrategy mặc định DETERMINISTIC → LLM_STEP →
WORKFLOW → FOUNDATION_AGENT chỉ khi lower modes không đủ.

### M4. Multi-agent mua parallelism bằng token — chỉ trên task chia được
Sub-agents trả giá ~4–15× token để được parallel reasoning/context;
thắng lớn trên task decomposable (research fan-out), thua đậm trên
task sequential (multi-step coding). Cơ chế: coordination overhead +
shared-state không miễn phí; không có kiến trúc nào xóa nó.
Evidence: single-vs-multiagent.md (Google 180-config: +80.9→90.2%
parallel vs −39→−70% sequential). Falsifier: orchestration mới
giảm coordination cost ~0 mà vẫn parallel. Áp dụng: fan-out cho
research/discovery; writes giữ single-threaded hoặc
keyed-serialized per conflict-key — KHÔNG global mutex.

### M5. Performance đo được ≠ quyền được giao
pass^k sụt khi k tăng (τ-bench 69%→46%) chứng tỏ single-run success
không nói gì về độ ổn định. Quyền tự chủ phải đi qua
AutonomyRecommendation → policy/quyết định có audit, không phải
auto-grant theo metric. Cơ chế: variance giữa các run là signal
về fragility, và metric luôn có thể bị game/contaminate. Evidence:
benchmarks-completion-cost.md, approval-eval-mechanics.md.
Falsifier: benchmark cho thấy pass^k phẳng với k≥8 trên domain của
ta. Áp dụng: đây là nguyên tắc #5 trong thesis v1.

## Nhóm B — Về control, trust, verification

### M6. Prevention > proof
Chặn hành động xấu tại capability layer rẻ và chắc hơn chứng minh
sau khi nó xảy ra. Cơ chế: proof sau-hành-động phải tái cấu trúc
thế giới (audit mọi side-effect); prevention chỉ cần kiểm tra tại
cổng. Evidence: CaMeL (protocols-standards.md), Stripe ACP typed
contract fail-closed (approval-eval-mechanics.md). Falsifier:
proof-based system đạt cùng safety mà linh hoạt hơn prevention.
Áp dụng: Capability Gateway là đỉnh của 7-layer stack trong thesis
v1 — và là lý do "permission ở prompt" bị loại.

### M7. Verify end-state, không tin self-report
Agent tự báo "done" sai thường xuyên; chỉ tin state có thể đo lại
được (hash, diff, invariant). Cơ chế: LLM không truy cập được
ground-truth của hệ thống nó vừa tác động — nó đọc qua cùng kênh
có thể bị inject/lừa. Evidence: τ-bench hash-check
(approval-eval-mechanics.md), OpenHands stop-hook từ chối FINISHED
(agent-loop-internals.md). Falsifier: self-report đạt ≥99% khớp
ground-truth trên domain của ta. Áp dụng: evidence tiers
ExecutionReceipt → EvidenceBundle → VerificationManifest — verify
ở state, không ở trajectory hay lời nói.

### M8. Human approval = typed contract, fail-closed, durable wait
Approval không phải "agent hỏi, người trả lời trong prompt" mà là
contract có schema, timeout mặc định từ chối, và chờ bền qua
restart. Cơ chế: nếu approve mặc định hoặc chờ trong-memory, một
timeout/restart/crash biến "chưa duyệt" thành "đã duyệt" hoặc mất
luôn task. Evidence: Stripe ACP 4s decline-on-timeout,
durable-execution.md. Falsifier: [giả định — chưa thấy phản ví dụ
thành công của approval in-memory ở production]. Áp dụng: spec
HumanDecision của repo mới.

### M9. Abstraction phải được KÉO ra từ implementations, không ĐẨY xuống
Interface đúng chỉ lộ ra sau khi có ≥2 implementations thật khác
nhau; viết port trước → đoán sai seam. Cơ chế: mỗi implementation
đặt giả định khác nhau vào seam; không có cái thứ hai đối chiếu
thì seam = giả định của cái thứ nhất. Evidence: framework
"80% → start over" (design-rationale.md); chính FoundationPort v1
của ta phải vẽ lại 3 lần (FT9→v3.3). Falsifier: [đã phần nào
falsified bởi chính ta — cố gắng định nghĩa port trước adapter
thứ 2 đã lệch]. Áp dụng: ExecutionStrategy seam nhẹ ngày-1 (enum +
dispatch), interface nặng chờ adapter thật kéo ra.

### M10. Moat = dữ liệu + validators + UX, không phải kiến trúc
Lớp control-plane architecture mọi người hội tụ giống nhau (4-7
layers). Cái không copy được: domain validators đã calibrate trên
lỗi thật, correction/interaction data (ai sửa gì, tại sao), approval
UX được tin, và $/verified-outcome đo được. Cơ chế: kiến trúc đọc
blog là viết được; correction data chỉ tích lũy khi có khách thật.
Evidence: council synthesis + founder rebuttal §16. Falsifier:
competitor copy kiến trúc và đạt parity không cần data flywheel.
Áp dụng: định hướng đầu tư sau M-0 — mỗi outcome type ship kèm
validator + correction capture.

## Nhóm C — Về cách làm việc / học / quyết định

### M11. Research tạo inventory; chỉ build + falsification tạo judgment
Đọc 835 nguồn cho ta bản đồ; không cho ta cảm giác "cái này sẽ gãy
ở đâu". Cơ chế: judgment = prior về failure modes, chỉ có được khi
tự gây gãy hoặc thấy gãy gần. Evidence: chính v1 của project
(council + founder đều chẩn đoán giống nhau). Falsifier: [n/a —
đây là meta-claim đã được v1 chứng minh]. Áp dụng: spike ≤1 tuần
+ artifact bắt buộc, không research wave mới khi chưa cần.

### M12. JIT learning: đọc theo câu hỏi quyết định, không theo giáo trình
Canon chỉ nên đọc khi nó trả lời cho một decision đang chờ.
Cơ chế: retention + transfer tệ khi đọc không có câu hỏi; ngân
sách thời gian của founder/agent là binding constraint.
Evidence: founder correction #17/#19. Falsifier: thấy một quyết
định quan trọng đòi breadth mà JIT miss. Áp dụng: mỗi belief trong
beliefs.md ghi "decisions-depending" — đó là trigger đọc/spike.

### M13. Constraint của founder là input đầu tiên của architecture
Runway, giờ/tuần, kênh phân phối, risk appetite quyết định scope
hợp lệ TRƯỚC khi bàn technical elegance. Cơ chế: hệ đẹp nhất không
ship được trong runway cũng bằng không. Evidence: council
enterprise-product + founder gate G0. Falsifier: n/a. Áp dụng:
G0 sheet trong GATE_CONTRACT — không có G0, không chọn scope.

### M14. Runtime/substrate = replaceable strategic dependency
Chọn substrate là quyết định chiến lược nhưng phải được kéo ra
bởi evidence tại gate (G3/G4), không chọn trước theo sở thích —
và phải giữ được khả năng thay thế (FT 98:0 lesson: bám vào 1
vendor đã đúng khi đó nhưng vẫn phải có đường thoát). Cơ chế:
layer này di chuyển nhanh nhất ngành; locking = mất quyền đàm phán
và khả năng consume cải tiến. Evidence: founder correction §4,
ms-google-suites.md (lịch sử MS đổi agent stack 3 lần/2 năm).
Falsifier: switching cost thực tế ~0 và feature-parity giữa các
substrate. Áp dụng: FoundationPort chỉ tồn tại khi có ≥1
FOUNDATION_AGENT strategy — và giữ conformance harness như
regression khi đổi.

### M15. Termination là design decision 2 tầng, không phải mặc định
Model-decided stop (FINISHED/action) vs harness-decided stop
(budget, steps, wall-time, stop-hook) phải tách rõ; harness phải
có quyền từ chối FINISHED của model. Cơ chế: M7 — self-report
không tin được. Evidence: OpenHands stop-hook
(agent-loop-internals.md). Áp dụng: WorkRun lifecycle của repo
mới — attempt tự kết thúc chỉ tạo *candidate completion*, kernel
quyết định qua verification.

### M16. $/verified-outcome là metric gốc, không phải token hay accuracy
Giá trị = cost để có 1 outcome pass verification, gồm retry,
approval time, và failed runs. Cơ chế: mọi metric khác (accuracy,
pass@1, $/task) đều game được hoặc bỏ qua phần verify. Evidence:
benchmarks-completion-cost.md (Terminal-Bench $7–29/task chưa gồm
verify). Falsifier: spike S6 đo ra verified-outcome cost không
khác $/raw-task đáng kể. Áp dụng: instrument từ M-0, không phải
tính sau.
