Đã xử lý trong 3m 27s

Tôi đã review main của hoangtien07/enterprise-work-control-plane ở trạng thái mới nhất tôi truy cập được, commit 5ee2e4b8bf12014bd007896f2943edc198ffa95a, đồng thời đối chiếu với research frontier-agent vừa làm.

Council verdict

KEEP control plane. REOPEN execution architecture.

Bạn không đi sai toàn bộ. Ngược lại, phần khó của enterprise governance đang đi khá đúng: TaskRequest → WorkRun → Attempt, candidate completion khác VERIFIED, Capability Gateway fail-closed, evidence/manifest, human decisions, persistence, tenant partition, idempotency, outcome pack contract, deterministic verification.

Nhưng có một sai lệch chiến lược lớn:

> EWCP hiện đang xây “governed outcome platform có vài automation pack”, trong khi README tuyên bố “Devin for business”.



Hai thứ đó không giống nhau.

Frontier architecture hiện nay tách tương đối rõ harness – environment – application/control plane. OpenAI hiện mô tả Agents API đúng theo ba lớp đó: harness chạy model/tool loop + session; environment cung cấp command/code/files; application server giữ logic sản phẩm.  Anthropic cũng cho thấy general-purpose agent cần context management, skills được discover động, long-running harness và sandbox/containment; không phải hàng trăm workflow dựng sẵn. 

EWCP đã xây khá nhiều application/control-plane, nhưng gần như chưa xây general-purpose harness + environment. Đó là chỗ cần sửa ngay.


---

Phần bạn đang làm đúng và nên giữ

Thành phần hiện tại	Verdict	Nhận xét

TaskRequest là universal root	KEEP	Đúng hơn việc lấy Outcome làm root. Một yêu cầu của user không nhất thiết biết trước workflow nào.
WorkRun tách khỏi Attempt	KEEP nhưng sửa sâu hơn	Hướng đúng cho retry/recovery/provenance.
CANDIDATE_COMPLETE != VERIFIED	STRONG KEEP	Đây là một trong những primitive tốt nhất của repo. Model/executor không được tự tuyên bố business completion.
VerificationManifest + deliverable hashes	KEEP	Đúng với nguyên tắc outcome-grounded verification. Anthropic cũng phân biệt transcript với actual environment outcome. 
Capability Gateway	STRONG KEEP	Chính xác: quyền không enforce bằng prompt. Anthropic hiện cũng dùng proxy/file/network containment bên ngoài model. 
Deterministic outcome packs	KEEP	Invoice recon / dossier / three-way match là executor + validator chuyên ngành rất có giá trị.
Outcome pack registration seam	KEEP	Pack mới không cần sửa router/kernel hàng loạt là tốt.
Ask-back + durable human decision	KEEP	Cực kỳ phù hợp enterprise.
SQLite persistence + idempotency + restart reconciliation	KEEP cho MVP	Đã tốt hơn demo-agent thông thường rất nhiều.
MCP server chỉ expose governed operations	KEEP	Là integration surface tốt. Nhưng đây chưa phải capability-discovery layer cho agent.
$ / verified outcome concept	KEEP	Đây là metric tốt hơn raw token cost.


Commit gần đây cũng cho thấy repo đã vượt mức paper architecture: pack thứ ba được thêm qua seam hiện có, direct-run governance parity được sửa, email/scheduler/MCP intake đã xuất hiện, và commit #70 báo cáo suite đạt 445 tests. Tôi coi đó là dấu hiệu kernel có substance, không phải architecture theatre.


---

Sai lớn nhất: Outcome Pack đang vô tình trở thành coverage boundary

Hiện architecture gần với:

free-form request
      ↓
route to known outcome
      ↓
known pipeline
      ↓
validators
      ↓
seal

Nếu không route được thì clarify hoặc không làm được.

Đây chính là lý do một hệ thống như Devin/Codex/Claude Code tạo cảm giác:

> “đưa task nào vào nó cũng có cách tiếp cận”



trong khi EWCP dễ tạo cảm giác:

> “nó làm invoice recon, dossier, three-way match, rồi còn gì nữa?”



Outcome pack không nên quyết định hệ thống có capability hay không.

Nó nên quyết định:

> “task này có một đường giải chuyên biệt, rẻ hơn, chắc hơn và verify tốt hơn hay không?”



Target nên là:

┌─ Specialized Pack ───────┐
User goal → Intake ────┤                          ├→ Verification
                       └─ General Agent Harness ──┘
                                   ↓
                         capability discovery
                                   ↓
                       workspace / shell / files
                         browser / MCP / skills
                                   ↓
                            observe / replan

Nếu không tìm được pack, fallback phải là general agent, không phải unsupported.

Đây là thay đổi quan trọng nhất.


---

G4 FOUNDATION_AGENT hiện đã bị trigger rồi

Trong DEVELOPMENT_STRATEGY.md / DECISION_ATLAS.md, bạn đang dùng logic:

> chỉ build FOUNDATION_AGENT khi có task thật mà WORKFLOW không đủ.



Logic này trước đây hợp lý để chống over-engineering.

Nhưng sau khi product thesis đã trở thành “Devin for business” và chính bạn đang yêu cầu coverage rộng, falsifier đã xuất hiện.

Bạn không thể đợi:

known workflow fails
→ therefore need agent

vì open-ended agent giải một class khác:

developer không biết trước workflow
→ model phải tự discover trajectory

Google ADK 2.0 hiện nói rất rõ hai cực đều sai: giao hết routing/scheduling/error handling cho LLM gây variance, nhưng hard-code tất cả edge case thành workflow cũng không khả thi; production architecture phải trộn deterministic flow với open-ended agentic steps. 

Vì vậy tôi sẽ đóng G4 cũ và thay bằng một gate mới:

> G4 = validated product promise requires tasks whose trajectory cannot be enumerated before execution.



Với EWCP hiện tại, gate này đã PASS.


---

Invariant #6 hiện tại là sai đối với mục tiêu general-purpose agent

AGENTS.md hiện ghi gần như:

> Model output là lựa chọn, không phải code. LLM output không bao giờ trở thành code/SQL/selector/path được execute.



Invariant này an toàn, nhưng nếu giữ nguyên thì gần như khóa khả năng tạo ra Devin-class breadth.

General-purpose coding/work agents tạo command, code, scripts, selectors, file paths và orchestration tại runtime. OpenAI Agents architecture thậm chí coi execution environment là nơi agent chạy command, execute code và làm việc với files.  Anthropic Skills cũng có instructions + scripts + resources được agent discover/load động. 

Đừng xóa safety invariant. Đổi boundary.

Tôi đề nghị sửa invariant thành:

> Model-originated code, commands, selectors và paths MAY execute only inside a constrained execution environment. They MUST NOT execute directly in the control plane or obtain authority by construction. Privileged side effects MUST cross typed Capability Gateway checks, scoped credentials, policy and approval gates.



Sự khác biệt rất lớn:

HIỆN TẠI

LLM
 ↓
code prohibited


NÊN LÀ

LLM
 ↓
generated code / shell
 ↓
SANDBOX
 ↓
Capability Gateway
 ↓
external side effect

Anthropic hiện cũng đi theo containment bên ngoài model: network/file policy được enforce qua proxies và tool-return inspection. 


---

EWCP đang thiếu 6 primitive để trở thành general-purpose agent

Không phải thêm 30 feature. Tôi thấy thiếu sáu primitive nền.

1. General-purpose agent harness

Hiện ExecutionStrategy.FOUNDATION_AGENT chủ yếu vẫn là một enum/unregistered seam.

Bạn cần implementation thật của:

observe
→ reason
→ discover/select capability
→ act
→ observe
→ update task state
→ replan
→ verify
→ continue/stop

Không cần tự viết model loop cầu kỳ. Frontier đang dần coi harness là infrastructure riêng; OpenAI Agents API hiện quản cả agent loop, context compaction, multi-agent orchestration và tool calling. 

EWCP nên own interface, nhưng reuse một runtime/harness phù hợp.


---

2. Workspace thật

Hiện pack có input/, out_dir, deliverables.

Đây chưa phải workspace.

General agent cần:

Workspace
 ├── files
 ├── working copy
 ├── task notes
 ├── downloaded resources
 ├── generated code/scripts
 ├── tool outputs
 ├── checkpoints
 └── final candidates

Và đặc biệt:

mutable Workspace
≠
immutable DeliverableVersion

Concept cũ của bạn về hai thứ này đúng hơn implementation hiện tại.


---

3. Sandbox / execution environment

Không có primitive này thì FOUNDATION_AGENT chỉ có “brain”, không có “hands”.

OpenAI phân biệt riêng Harness và Environment.  Google thậm chí đã đưa durable execution/resumption thành runtime primitive riêng trong Agent Executor. 

P0 environment chỉ cần:

filesystem
shell
code execution
network policy
resource limits
snapshot/restore

Browser/computer-use có thể thêm sau.


---

4. Capability discovery

MCP server hiện tại của bạn chủ yếu làm:

external agent → call EWCP

Đó là chiều inbound.

General-purpose EWCP còn cần chiều:

EWCP agent
   ↓
discover capabilities
   ↓
MCP servers
internal APIs
skills
business packs
shell/browser/files

Tức cần CapabilityCatalog/ToolRegistry, metadata-first và lazy load.

Không nên inject 200 tool schemas vào prompt. Skills và tool search hiện đều đi theo progressive disclosure. 


---

5. Externalized long-horizon task state

WorkRun hiện tại chưa đủ.

Long-running agents không thể dựa vào message history.

Anthropic cho thấy context compaction đơn thuần chưa đủ; họ dùng progress artifacts và incremental state để vượt nhiều context windows.  Google Agent Executor dùng event log + snapshots để resume execution. 

Bạn cần ít nhất:

Goal
Plan/Task graph
Known facts
Open questions
Completed milestones
Current blockers
Artifact references
Capability usage
Verification state
Checkpoint pointer

Model đọc một projection của state này. Model không phải source of truth của state.


---

6. Generic verification contract

Hiện EXPLORATORY không được close() thành VERIFIED.

Đúng nếu “exploratory = untrusted chat”.

Sai nếu muốn một arbitrary task có thể dần trở thành trusted work.

Ví dụ:

> “Đọc 30 file trong thư mục này, tìm mismatch, sửa workbook rồi tạo báo cáo.”



Ban đầu đây có thể là open-ended trajectory. Nhưng cuối cùng hoàn toàn có thể verify bằng:

all files processed
workbook opens
formula checks pass
required sheets exist
totals reconcile
report generated
human approval

Không cần có invoice_recon pack từ trước.

Tôi sẽ thêm:

AcceptanceContract

độc lập với OutcomeSpec.

OutcomeSpec chỉ là prebuilt AcceptanceContract + specialized executor.

Đây là thay đổi ontology rất đáng làm.


---

Một số lỗi cụ thể trong code hiện tại

Có vài điểm không chỉ là thiếu feature mà là boundary đang sai.

Vấn đề	Hiện trạng tôi thấy	Nên sửa

Capability authority gắn sai identity	DeterministicExecutor gọi gateway với workrun_id=task.task_id	Executor phải nhận ExecutionContext(workrun_id, attempt_id, tenant, workspace...); grant bind WorkRun, không bind TaskRequest
Attempt dùng chung TaskStatus	Attempt.status: TaskStatus nên về type vẫn có thể VERIFIED	Tạo AttemptStatus riêng; attempt không bao giờ VERIFIED
Resume phá lineage	resume() gọi run.deliverables.clear()	Không xóa artifact cũ; deliverables thuộc Attempt/DeliverableVersion
Receipt bị overwrite	run.receipt chỉ giữ receipt hiện tại	Attempt phải own ExecutionReceipt; WorkRun giữ toàn bộ attempts
Restart = terminal FAILED	reconcile_interrupted() biến RUNNING → FAILED	Đúng cho deterministic MVP, sai cho long-horizon; thêm INTERRUPTED/PAUSED + checkpoint resume
Verifier vẫn còn honor-system ở kernel API	close(run, checks) nhận StateCheck đã được caller dựng	Kernel gọi trusted ValidatorRegistry trực tiếp; caller không được tự đưa PASS
Approval identity chưa trustworthy	API nhận DecisionIn.decided_by từ request body	Actor phải derive từ authenticated principal; body không được tự khai danh tính
Budget hard cap chưa thật sự hard	precheck() chỉ kiểm spent >= cap; call có thể phát sinh cost rồi charge() mới phát hiện vượt cap	Reserve worst-case estimated cost trước call; reconcile actual cost sau
Multi-provider vẫn chỉ là seam	LLMGateway có một ModelClient + một price scalar	Cần Provider/Model catalog, input/output/cache pricing, capability/health routing
HMAC seal khó verify độc lập	server-secret HMAC	Sau MVP chuyển sang key-id + asymmetric signature/DSSE nếu evidence cần portable
Data residency chưa đủ contract	storage on-prem nhưng tương lai agent phải gửi context/files tới model API	Thêm explicit DataEgressPolicy per tenant/provider/data classification
HumanDecision vẫn stringly typed	kind, action là strings	Typed enums / schema versioning, policy-check theo decision type


Điểm resume() là một vấn đề tôi đặc biệt muốn bạn sửa sớm. Với một WorkRun có 3 lần correction, hệ thống đáng ra phải kể được:

attempt 1
 └─ artifact v1
 └─ verification findings

attempt 2
 └─ artifact v2
 └─ verification findings

attempt 3
 └─ artifact v3
 └─ approved + sealed

Không nên chỉ còn artifact của attempt cuối.


---

Router hiện tại cũng cần đổi triết lý

Không nên là:

intent
→ identify outcome pack
→ if none: clarify

Mà nên là:

intent
    │
    ├─ confidence cao có specialized executor
    │      → use pack
    │
    └─ otherwise
           → General Agent
                ↓
          inspect workspace
          discover tools/skills/packs
          form plan
          execute

Và pack có thể xuất hiện bên trong run:

General Agent:
"Tôi cần reconcile invoices."

discover:
- invoice_recon skill
- spreadsheet tools
- accounting connector

→ invoke invoice_recon
→ inspect exceptions
→ generate management report
→ run additional checks

Lúc đó 3 pack hiện tại không bị vứt đi.

Ngược lại, giá trị của chúng tăng lên vì chúng trở thành high-quality capabilities cho general agent.


---

Target architecture tôi khuyên chuyển sang

┌──────────────── PRODUCT / CONTROL PLANE ────────────────┐
│ Identity / Tenant / RBAC                                │
│ Task / WorkRun / Approval                               │
│ Policy / Budget / Audit                                 │
│ Acceptance Contracts / Verification                     │
│ Artifact provenance / Publish                           │
└─────────────────────────┬────────────────────────────────┘
                          │
                    TaskRequest
                          │
                 Execution Router
                  /               \
                 /                 \
     Specialized Pack         General Agent Harness
     deterministic            plan / act / observe
     workflow                     / replan
                 \                 /
                  \               /
             Capability Gateway
                     │
       ┌─────────────┼─────────────┐
       │             │             │
    Skills        MCP/API       Environment
    Packs         Tools         Sandbox
                                 │
                           files / shell
                           code / browser
                                 │
                              Workspace
                                 │
                       Candidate Deliverables
                                 │
                         Verification Engine
                                 │
                      Human/Policy Acceptance
                                 │
                    Immutable DeliverableVersion

Đây gần như là kết quả hội tụ của frontier hiện tại: model giữ semantic reasoning/adaptation; deterministic code giữ routing bắt buộc, policy, execution mechanics và verification. Google ADK 2.0 gọi trực tiếp đây là sự kết hợp deterministic workflows với open-ended agentic steps. 


---

Tôi sẽ đổi roadmap hiện tại như sau

1. Không thêm outcome pack thứ 4 ngay. Freeze pack expansion tạm thời; ba pack đã đủ chứng minh pack seam.


2. Implement FOUNDATION_AGENT vertical slice ngay. Chỉ cần một task free-form, một workspace, filesystem/shell, 3–5 capabilities và action-observation loop. Không cần browser/multi-agent trước.


3. Refactor WorkRun lineage trước khi agent chạy dài. Attempt sở hữu receipt + outputs + checkpoint; WorkRun sở hữu aggregate state; không clear lịch sử correction.


4. Thêm generic Workspace + Sandbox + CapabilityCatalog. Outcome packs được register đồng thời như high-level capabilities/skills.


5. Đổi routing thành specialized-fast-path + general-agent-fallback. Đây là thay đổi trực tiếp giải quyết vấn đề coverage.


6. Sau đó mới thêm long-horizon primitives: durable event journal, checkpoint/resume, context compaction, structured task state, lazy skill/tool discovery; rồi benchmark single-agent trước khi thêm subagents. Anthropic cho thấy stateful agents có error compounding, nên resume/checkpoint là systems primitive chứ không phải prompt trick. 




---

Những thứ tôi không khuyên build lúc này

Đừng build planner service riêng, vector-memory platform lớn, multi-agent swarm, A2A đầy đủ, Temporal cluster, policy DSL phức tạp hay 20 outcome packs.

Planning nên để model làm trong agent loop. Memory ban đầu nên là workspace + durable task state + context selection. Multi-agent chỉ thêm khi evaluation chứng minh single-agent không đủ.

Điều bạn thiếu hiện giờ không phải “enterprise feature”.

Bạn thiếu the execution primitive that makes arbitrary work possible.


---

Kết luận

Nếu mục tiêu của EWCP chỉ là:

> “nền tảng automation nghiệp vụ có kiểm soát, bắt đầu từ accounting/import-export”



thì hướng hiện tại rất tốt và tôi gần như chỉ harden tiếp.

Nhưng nếu mục tiêu thật là README hiện nay:

> “Execution agent cho công việc doanh nghiệp — Devin for business”



thì hiện tại bạn mới xây rất tốt nửa bên phải của bài toán: control/governance/verification, còn nửa tạo ra breadth — general-purpose harness + workspace + execution environment + capability discovery + replanning — đang bị defer quá lâu.

Vì vậy tôi không đề xuất rebuild lại repo.

Tôi đề xuất một correction chiến lược:

> EWCP Control Plane ở trên. General-purpose agent runtime ở dưới. Outcome packs trở thành optimized capabilities + verification contracts, không còn là coverage boundary.



Đây là thay đổi có thể giữ lại phần lớn giá trị bạn đã xây nhưng mở trần coverage lên rất nhiều.