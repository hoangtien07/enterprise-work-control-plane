# 05 — Glossary: từ vựng dùng chuẩn

Dùng đúng nghĩa trong mọi doc/spec/PR. Thuật ngữ có định nghĩa trong
thesis v1 thì thesis là nguồn chuẩn.

## Ontology của dự án

| Từ | Nghĩa | Không nhầm với |
|---|---|---|
| **TaskRequest** | Root entity: yêu cầu công việc của người dùng, bất kể mode | Outcome (chỉ là 1 TaskMode) |
| **TaskMode** | EXPLORATORY / GOVERNED_WORKFLOW / GOVERNED_OUTCOME — mức governance của task | loại domain (invoice, customs…) |
| **WorkRun** | Một thể hiện thực thi của TaskRequest trong kernel | Attempt (1 lần thử trong run) |
| **Attempt** | Một lần thực thi cụ thể trong WorkRun; retry = attempt mới | WorkRun (vòng đời tổng) |
| **ExecutionReceipt** | Bằng chứng mức thấp nhất: đã chạy, gì xảy ra (log, IO) | EvidenceBundle |
| **EvidenceBundle** | Receipt + artifacts + traces đủ để audit | VerificationManifest |
| **VerificationManifest** | Bằng chứng mức cao nhất: state-check/validators kết luận outcome đạt/không | self-report của agent |
| **Capability Gateway** | L3: cổng duy nhất action đi qua, enforce scope/permission tại data-flow | guardrail prompt |
| **ExecutionStrategy** | DETERMINISTIC / LLM_STEP / WORKFLOW / FOUNDATION_AGENT — cách task được thực thi | Foundation (1 trong 4 strategy) |
| **FoundationPort** | Interface chỉ tồn tại khi cần FOUNDATION_AGENT — seam tới agent runtime ngoài | "port" nói chung |
| **AutonomyRecommendation** | Gợi ý mức tự chủ từ measured performance → vào policy, không tự cấp quyền | auto-promotion |
| **Conflict key** | Khóa partition cho keyed-serialized writes | global mutex |
| **Agentic-ness** | Độ tự chủ là một dial (TaskMode × policy), không phải binary có/không | "agentic feature" |

## Thuật ngữ ngành (dùng theo nghĩa corpus)

| Từ | Nghĩa |
|---|---|
| **Agent loop** | observe → LLM → action → append → lặp; 4 trục khác biệt: action space, state model, subagent-as-tool, error taxonomy |
| **Action space** | JSON tool calls / code-as-action / constrained ACI (tool đặc thù như str_replace_editor) |
| **Context rot** | Suy giảm chất lượng theo độ dài/nhiễu context; đo bằng accuracy@length |
| **pass@k vs pass^k** | pass@k: ≥1 trong k lần thử độc lập đúng (optimism); pass^k: tất cả k lần đều đúng (consistency) |
| **Durable execution** | Workflow state survive crash/replay: event-sourcing + deterministic replay + durable timers (Temporal-style) |
| **Durable wait / signal** | Chờ external event (approval) bền qua restart, không mất khi process chết |
| **Fail-closed** | Timeout/lỗi → trạng thái an toàn mặc định (vd. decline approval) |
| **End-state verification** | Chấm bằng state cuối đo được (hash, invariant, diff), không theo trajectory |
| **CaMeL-style capability** | Capability token gắn vào data-flow, kiểm tra tại chỗ tiêu thụ — prompt injection không leo thang |
| **Contamination** | Benchmark lọt vào training data → điểm không phản ánh capability thật (SWE-bench Verified bị OpenAI bỏ) |
| **Keyed serialization** | Serialize writes theo conflict-key của resource, parallel giữa các key |
| **Correction data** | Dữ liệu người dùng sửa output của agent — nguồn moat, feed validators/fine-tune |
| **$/verified-outcome** | Cost trung bình cho 1 outcome pass verification (gồm retry + failed runs + approval) |
| **Evidence tier** | Bậc bằng chứng tăng dần: Receipt < Bundle < Manifest |
| **Pull-based decision** | Quyết định được kéo ra khi trigger/evidence đến, không push theo lịch |

## Viết tắt hay gặp

OCP = Outcome Control Plane (tên cũ — product mới không nhất thiết
giữ tên). EWCP = Enterprise Work Control Plane (repo này). DE =
durable execution. ACI = agent-computer interface.
ACP = Agentic Commerce Protocol (Stripe). ASOR = Agent System of
Record (Workday — registry/governance); ASU = agent identity
(principal) của Workday, tách khỏi authorization. GDT = Tổng cục Thuế.

## Thuật ngữ process của dự án

| Từ | Nghĩa |
|---|---|
| **gate (G0–G4)** | Checkpoint trong gate graph — pass/fail bằng artifact đo được, không bằng ngày. G0 constraint sheet (WAIVED 2026-10-01), G1 nền tảng, G2 capability schema, G3 substrate, G4 foundation agent |
| **spike (S2–S7)** | Experiment ≤1 tuần có hypothesis ghi trước + artifact bắt buộc + falsifier đo — dùng để kéo DEFERRED ra |
| **wedge** | Outcome/sub-scope nhỏ nhất demo được chuỗi giá trị đầy đủ |
| **council** | Review đa chiều bởi nhiều expert sessions độc lập, có falsification |
| **FT** | Finding-thử-nghiệm của dự án v1 (agent-runtime-lab), đánh số FT1… |
| **registry (L1)** | OutcomeRegistry: key → contract (validators, deliverable roles, required checks); outcome_type validate qua nó |
| **M-n** | Milestone M-0 scaffold → M-0.5 hardening+first outcome → M-1 intake → M-2 LLM_STEP |
