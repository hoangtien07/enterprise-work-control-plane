# Từ model-centric assistant đến general-purpose agent platform: agent harness nào đã biến model thành hệ thống giải quyết bài toán mở?

## Tóm tắt điều hành

**Kết luận trung tâm:** frontier AI không đi từ “chatbot” đến “agent” chỉ bằng cách làm model thông minh hơn. Sự chuyển đổi thực sự xảy ra khi **model**, **agent harness/scaffold**, **execution environment** và **product control plane** được tách thành các lớp có trách nhiệm khác nhau. Model dần trở thành **policy/reasoning engine** có khả năng tự chọn bước tiếp theo; harness biến các quyết định đó thành một vòng lặp có trạng thái, có công cụ, có khả năng phục hồi; còn platform/product cung cấp quyền truy cập, sandbox, state durability, governance, observability và tiêu chuẩn “done”. Anthropic hiện định nghĩa agent harness/scaffold là hệ thống cho phép model hành động như agent bằng cách xử lý input, điều phối tool call và trả kết quả; OpenAI mô tả harness tương tự như lớp chạy model/tool loop và duy trì session. citeturn10search4turn5search1

Điểm đột phá kiến trúc quan trọng nhất không phải “planning” hay “memory” riêng lẻ mà là việc chuyển **control-flow authority** từ code sang model. Trong workflow truyền thống, developer viết trước đường đi `A → B → C`; trong agent, developer định nghĩa **goal, affordances, constraints và success criteria**, còn model quyết định đường đi tại runtime. Anthropic gọi đúng ranh giới này: workflow dùng code path được định trước, còn agent tự động điều khiển process và tool usage. citeturn0search0 Đây là bản chất của **open-ended task solving**.

Lịch sử có thể được đọc như sáu lớp primitive tích lũy:

1. **Model-centric assistant:** text/context vào, answer ra; application phải giữ state và gọi công cụ.
2. **Reason–Act agent:** loop `reason → action → observation → reason`, mở ra replanning dựa trên feedback.
3. **Tool-augmented/stateful scaffold:** structured function calls, retrieval, code execution, persistent threads, agent-computer interfaces.
4. **Environment-native agent:** browser/computer use, sandbox và multimodal perception tạo ra một “universal interface” tới phần mềm chưa tích hợp API.
5. **General-purpose agent harness:** MCP/A2A, skills, dynamic tool discovery, code-as-orchestration, subagents, context engineering và verification.
6. **Long-horizon managed platform:** durable sessions, compaction, checkpoint/recovery, isolated sandboxes, tool search, multi-agent scheduling, identity/governance và externalized state cho các công việc kéo dài nhiều context window hoặc nhiều ngày. citeturn0academia7turn3search7turn3search4turn7search1turn1search0turn5search7turn9search1

Vì vậy, một cách viết ngắn gọn cho kiến trúc frontier hiện tại là:

> **Agent = frontier model + agent harness + discoverable capabilities + durable state + execution environment + verification + product governance.**

Không có thành phần nào trong số này, riêng lẻ, tạo ra general-purpose agent. METR cũng đánh giá agent bằng cách ghép model với một **scaffold** cung cấp tools và quản lý interaction loop; Anthropic nhấn mạnh rằng khi đánh giá “agent”, thứ được đánh giá là **model và harness cùng nhau**. citeturn10search0turn10search4

Một kết luận quan trọng khác từ frontier 2025–2026 là **ranh giới model/harness không cố định**. Anthropic ghi nhận một số workaround cần cho Sonnet 4.5 trở thành “dead weight” khi đổi sang Opus 4.5, từ đó lập luận rằng harness chứa các giả định về những gì model chưa làm được và những giả định ấy phải liên tục được xem xét lại. OpenAI cũng chuyển sang một “evolving Codex harness” được cập nhật cùng model thay vì buộc từng developer tự sửa scaffold sau mỗi thế hệ model. citeturn1search0turn5search7

**Kết luận council review:** lợi thế dài hạn không nằm ở một mega-workflow chứa mọi edge case, cũng không nằm ở việc giao toàn bộ control cho model. Kiến trúc đang hội tụ về một **hybrid control system**: model chịu phần không xác định trước được—semantic judgment, decomposition, exploration, adaptation—trong khi harness và product giữ những phần cần tính quyết định—execution, permissions, persistence, transaction boundaries, budgets, observability và acceptance tests. Google ADK 2.0 năm 2026 thậm chí diễn đạt trực tiếp bài học này: giao routing/scheduling/error handling hoàn toàn cho LLM gây variance và chi phí, nhưng hard-code mọi edge case bằng workflow cũng không khả thi; giải pháp là phối hợp deterministic workflow với agentic decision-making. citeturn9search4

## Phạm vi, thuật ngữ và cách phản biện

Báo cáo này xem **OpenAI, Anthropic và Google DeepMind/Google Cloud** là ba lineage frontier chính cần so sánh, đồng thời dùng ReAct, Toolformer, Voyager, Reflexion, SWE-agent, WebArena, GAIA và nghiên cứu METR như các mốc học thuật/độc lập để phân biệt tiến bộ do model với tiến bộ do scaffold. Mốc thời gian được cập nhật đến **ngày 6 tháng 10 năm 2026**. Phạm vi “general-purpose” ở đây chủ yếu là tác vụ số—web, knowledge work, coding, enterprise systems và computer use—không khẳng định generality tương đương robotics hoặc AGI.

Thuật ngữ chưa hoàn toàn chuẩn hóa. Anthropic năm 2026 dùng cụm **“agent harness (or scaffold)”** khá gần nghĩa: hệ thống xử lý input, orchestrate tool calls và trả output; METR gọi scaffold là thứ ghép model với tools và interaction loop; OpenAI dùng *harness* hẹp hơn cho Codex runtime chạy model/tool loop và giữ session. citeturn10search4turn10search0turn5search1 Trong báo cáo này:

| Thuật ngữ | Nghĩa sử dụng |
|---|---|
| **Model** | Neural policy/reasoning engine: hiểu goal, suy luận, chọn action/tool, diễn giải observation và tạo nội dung/code. |
| **Agent scaffold** | Lớp định hình hành vi nhìn thấy bởi model: system instructions, tool descriptions, context layout, skills, memory exposure, response/action format. |
| **Agent harness** | Lớp execution/control chạy loop: gọi model, execute tool, feed observation trở lại, quản lý state/context/retry/stop/delegation. |
| **Agent platform** | Harness cộng durable runtime, sandboxes, tool/agent registry, identity, permissions, tracing/evals, governance và product APIs. |
| **Open-ended task solving** | Giải task mà trajectory cụ thể không được developer hard-code trước; model chọn/decompose/revise trajectory trong một space hành động được platform giới hạn. |
| **Long-horizon agent** | Agent phải duy trì goal/state/coherence qua nhiều bước, nhiều context window hoặc những khoảng thời gian execution dài; không đồng nghĩa đơn thuần với “chạy lâu”. METR lưu ý time horizon đo độ khó theo thời gian con người cần làm task, không phải wall-clock runtime của agent. citeturn10search0 |

“Council-reviewed” trong báo cáo này **không có nghĩa một hội đồng người độc lập đã peer-review tài liệu**. Để tránh tạo ấn tượng sai, phần kết luận được kiểm tra chéo dưới bốn lăng kính: **model capability, harness/systems engineering, platform/product architecture, safety/evaluation**, và chỉ giữ những kết luận tương thích với nhiều lineage nguồn độc lập. Điểm đồng thuận mạnh nhất giữa các lăng kính là: **agentic capability là thuộc tính của system, không phải model artifact đơn lẻ**. Điều này phù hợp với cách Anthropic và METR định nghĩa unit of evaluation, cũng như việc OpenAI hiện cung cấp ba tầng abstraction—Responses API, Agents SDK và managed Agents API—tùy developer muốn sở hữu bao nhiêu phần agent loop. citeturn10search4turn5search3

## Dòng tiến hóa của agent qua các generation

Điều quan trọng là xem các generation dưới đây như **lớp tích lũy**, không phải replacement tuyệt đối. Một agent năm 2026 vẫn có loop ReAct ở lõi; primitive mới chủ yếu giúp loop đó có nhiều affordance hơn, ít context pollution hơn, tồn tại lâu hơn và có thể được kiểm soát ở quy mô production. METR năm 2026 vẫn mô tả ReAct scaffold là một loop đơn giản “action → result → repeat”, trong khi Codex và Claude Code thêm editing interface, prompt/scaffold và subagent machinery lên lõi tương tự. citeturn10search1

| Generation | Khoảng thời gian | Primitive được thêm vào | Hệ thống/công ty tiêu biểu | Paper/post then chốt | Tác động lên open-ended solving |
|---|---:|---|---|---|---|
| **Model-centric assistant** | ~2020–2022 | Instruction/chat context; app-managed history; external RAG/application logic | GPT-style chat/completion systems | OpenAI sau này mô tả Chat Completions là stateless, developer phải tự quản conversation state, tool definitions, retrieval và code execution. citeturn3search5 | Model có semantic flexibility nhưng **không tự duy trì execution loop**; coverage bị giới hạn bởi workflow của application. |
| **Reason–Act agent** | 2022–2023 | Interleaved reasoning/action/observation; model-selected API calls; reflection; episodic memory | ReAct, Toolformer, Reflexion, Voyager | ReAct cho reasoning trace cập nhật plan từ observations; Toolformer học khi nào/API nào cần gọi; Reflexion lưu linguistic feedback; Voyager thêm curriculum, skill library và self-verification. citeturn0academia7turn3academia8turn4academia3turn3academia9 | **Trajectory trở thành dynamic**. Failure không nhất thiết kết thúc run: observation/error có thể thay đổi next action. Đây là hình thái agent LLM đầu tiên theo nghĩa kiến trúc hiện đại. |
| **Stateful tool-augmented scaffold** | 2023–2024 | Function schema; persistent threads; retrieval; code interpreter; purpose-built ACI; richer tool APIs | OpenAI Function Calling/Assistants API; Anthropic Tool Use; SWE-agent | OpenAI function calling cho model chọn structured function arguments; Assistants thêm persistent state, Retrieval và Code Interpreter; Anthropic tool use cho Claude tự chọn tools; SWE-agent chứng minh interface thiết kế riêng có thể cải thiện agent performance. citeturn3search0turn3search7turn3search3turn4academia4 | Agent không chỉ “nói ra action”, mà có **stateful workspace + executable affordances**. Harness bắt đầu trở thành sản phẩm hệ thống riêng. |
| **Environment-native / agentic reasoning** | cuối 2024–2025 | RL-trained reasoning; multimodal GUI control; browser/computer; sandbox; adaptive browsing; standardized context connectivity | OpenAI o1, Operator/CUA, Deep Research; Claude computer use; Gemini 2.0/Mariner; MCP | o1 dùng RL để cải thiện reasoning strategies; CUA và Claude computer use thao tác GUI; Deep Research được train end-to-end trên browser/Python trajectories; MCP chuẩn hóa tools/resources/prompts. citeturn6search2turn8search9turn3search6turn8search0turn1search5 | Tool surface mở rộng từ APIs developer tích hợp trước sang **phần mềm vốn thiết kế cho con người**. Coverage tăng mạnh vì GUI trở thành fallback universal interface. |
| **General-purpose agent harness** | 2025 | Dynamic tool discovery; skills; code-as-orchestration; subagents; context engineering; tracing/guardrails; unified virtual computer | OpenAI Responses/Agents SDK, ChatGPT agent, Codex; Claude Code/Agent SDK/Research; Google ADK/Gemini CLI | OpenAI Agents SDK thêm handoffs, guardrails, tracing; ChatGPT agent kết hợp browser, terminal, connectors; Anthropic Skills dùng progressive disclosure; advanced tool use thêm tool search + programmatic calls; Google ADK cung cấp full-stack multi-agent framework. citeturn0search2turn8search8turn7search1turn6search0turn2search0 | Agent bắt đầu có thể **discover capability thay vì phải nhét toàn bộ tool schema vào prompt**, và có thể tạo control flow bằng code/subagents theo task shape. |
| **Managed long-horizon agent platform** | 2026–nay | Durable event log/session; context compaction; checkpoint/rehydration; managed sandbox; multi-agent scheduling; tool/skill registry; identity; observability/evals | Anthropic Managed Agents; OpenAI Agents API; Google Agent Executor/Gemini Enterprise Agent Platform | Anthropic tách brain/harness, hands/sandbox và durable session; OpenAI Agents API quản session/orchestration/compaction/recovery; Google Agent Executor dùng event log + snapshotting và Agent Platform thêm runtime, memory, identity, registry, observability/evaluation. citeturn1search0turn5search0turn9search1turn9search2turn9search5 | Open-ended solving chuyển từ “loop thông minh” thành **durable operating system for model-driven work**, chịu được context reset, process failure, long waits, nhiều tools và nhiều agents. |

Sơ đồ dưới đây là tổng hợp kiến trúc từ các mốc trên, đặc biệt ReAct, OpenAI Assistants/Agents API, Anthropic Managed Agents và Google Agent Runtime. citeturn0academia7turn3search7turn1search0turn5search7turn9search1

```mermaid
timeline
    title Tiến hóa từ assistant sang general-purpose agent platform
    2020-2022 : Model-centric assistant
              : Prompt / chat / app-owned state
    2022-2023 : Reason–Act loop
              : Action → observation → replan
              : Reflection / episodic memory
    2023-2024 : Stateful tool agent
              : Function calling
              : Retrieval + code execution
              : Persistent threads / ACI
    2024-2025 : Environment-native agent
              : Reasoning RL
              : Browser / computer use
              : Sandboxes
              : MCP
    2025 : General-purpose harness
         : Tool search / skills
         : Programmatic orchestration
         : Subagents
         : Context engineering
    2026 : Long-horizon managed platform
         : Durable sessions
         : Compaction + recovery
         : Managed sandboxes
         : Identity / governance / evals
```

Hai observation lịch sử đáng chú ý xuất hiện ở đây.

Thứ nhất, **computer use không chỉ là một tool nữa**. Anthropic mô tả mục tiêu của computer use là đảo chiều integration problem: thay vì tạo software/tool đặc biệt cho model, train model để dùng phần mềm hiện hữu của con người. OpenAI mô tả CUA tương tự như một universal interface không cần API riêng cho từng website/OS. citeturn3search6turn8search9 Đây là primitive quan trọng đối với coverage: tool catalog hữu hạn không còn là giới hạn cứng.

Thứ hai, sau khi tool surface mở rộng, bottleneck đổi từ **“agent có tool không?”** sang **“agent có tìm đúng tool, giữ đúng state và biết khi nào xong không?”**. Vì thế cuối 2025–2026, cả Anthropic và OpenAI đều thêm dynamic tool search và programmatic tool calling; Anthropic Skills và OpenAI Skills đều chỉ expose metadata trước rồi tải instruction chi tiết khi cần, một dạng **progressive disclosure** nhằm chống context bloat. citeturn6search0turn5search5turn7search1turn5search6

## Model và harness thực sự chia việc như thế nào?

Một sai lầm kiến trúc phổ biến là coi mọi primitive là “khả năng của model”. Trên thực tế, phần lớn agent system là sự phối hợp ba nơi: **in-model**, **in-harness/runtime**, và **product/control plane**.

| Primitive | In-model chịu trách nhiệm gì? | Harness/runtime chịu trách nhiệm gì? | Product/platform vẫn phải quyết định gì? |
|---|---|---|---|
| **Planning** | Hiểu goal, decomposition, semantic prioritization, chọn next action; reasoning models được train để sửa chiến lược khi approach thất bại. citeturn6search2 | Expose loop, plan mode/task state, budgets, parallelism, subagent primitives và checkpoint. citeturn5search2turn7search8 | Goal hierarchy, business constraints, deadline/cost limits, những bước phải approval. |
| **Memory / context** | Quyết định thông tin nào hiện tại có relevance; có thể tạo summaries/notes. | Session log, compaction, trimming, retrieval, persistent files, snapshots; Anthropic tách durable session khỏi context window, OpenAI Agents API tự compact session dài. citeturn1search0turn1search3turn5search7 | Retention policy, source of truth, tenant isolation, data governance và memories nào được phép lưu. |
| **Tool interface** | Chọn tool, tạo arguments, interpret output; Toolformer và function-calling lineages đưa một phần selection competence vào model. citeturn3academia8turn3search0 | Parse/execute calls, schema validation, retries, approval, tool result routing. | Tool implementation, side-effect semantics, auth scopes, idempotency và transaction rules. |
| **Tool discovery** | Search/select relevant capability từ metadata. | `tools/list`, tool search, namespace loading, skill loading, Agent Cards/registry. MCP định nghĩa `tools/list`; OpenAI và Anthropic hỗ trợ lazy tool loading. citeturn1search5turn5search5turn6search0 | Catalog nào agent được thấy, tenancy, entitlements, trust level và tool versions. |
| **Grounding** | Đánh giá evidence và kết hợp observations vào reasoning. | Web/file/database/browser APIs, citations, filesystem, computer screenshots và provenance metadata. | Nguồn nào authoritative, access policy, freshness/SLA, compliance. |
| **Orchestration** | Quyết định khi nào cần delegate hoặc đổi strategy; frontier Claude có thể chủ động chọn subagents. citeturn7search6 | Spawn/join/cancel subagents, context isolation, concurrency, handoffs, deterministic subflows. OpenAI managed harness cấp sẵn subagent operations. citeturn5search2 | Concurrency limits, model routing, cost controls và organizational ownership. |
| **Recovery / replanning** | Interpret failure, hypothesize cause, chọn retry/alternative path/escalation. | Return structured errors, preserve checkpoints, rebuild sandbox, resume sessions, retry policies. Anthropic Managed Agents có thể biến container failure thành tool error rồi reprovision environment. citeturn1search0 | Retry budgets, compensating transactions, human escalation và irreversible-action policy. |
| **Verification** | Sinh tests/checks, interpret results, critique output. | Execute tests/browser checks/evaluators, compare task state, require evidence before stop. Codex có thể chạy tests lặp lại; Anthropic cho thấy browser E2E giúp tránh false completion. citeturn8search7turn1search4 | Acceptance criteria cuối cùng và quyền tuyên bố business transaction “complete”. |
| **Monitoring** | Model không nên là source of truth cho operational telemetry. | Trace every turn/tool call, token/cost/timing, event log. OpenAI Agents SDK có tracing; Google Agent Platform cung cấp observability và production evaluation. citeturn0search2turn9search5 | SLO, alerting, audit policy, incident response và business KPI. |
| **Safety** | Refusal behavior, policy reasoning, prompt-injection resilience từ training/classifiers. | Sandbox, permission gates, tool filtering, egress controls, probes/classifiers. Anthropic nhấn mạnh probabilistic model defenses không thể thay thế hard containment. citeturn7search2turn7search4 | Risk appetite, credentials, RBAC, legal/compliance, high-impact approval points. |
| **RL / fine-tuning hooks** | Training có thể internalize reasoning, GUI use, tool-selection hoặc domain trajectories: o1 dùng RL reasoning; Deep Research được RL trên browser/Python tasks; Codex được RL trên real-world coding environments. citeturn6search2turn8search0turn8search3 | Harness thu traces/evals, inject examples/skills/prompts và cung cấp stable environment cho training/evaluation. | Dataset governance, reward/eval definition và release gates. |
| **Modularization** | General model có thể dynamically compose learned/general capabilities. | Skills, MCP namespaces, subagents, capability directories, separate sandboxes. citeturn7search1turn5search6turn2search10 | Domain modules, versioning, ownership, permission boundary và lifecycle. |

Đây là flow cơ bản của một modern agent harness. Điểm cần chú ý là **model không trực tiếp “làm” hành động có side effect**: model đề xuất action; execution plane thực thi sau policy/permission checks; observation quay lại loop. Kiến trúc này phù hợp với OpenAI Agents API, Anthropic Managed Agents và Gemini CLI/Agent Runtime, dù implementation khác nhau. citeturn5search1turn1search0turn2search8turn9search7

```mermaid
flowchart TD
    U[User goal] --> P[Product policy + identity + context]
    P --> H[Agent harness]

    H --> M[Frontier model]
    M --> D{Next decision}

    D -->|Need capability| X[Discover tools / skills / agents]
    X --> M

    D -->|Take action| G[Policy / permission gate]
    G -->|Approved| E[Execution environment / sandbox]
    E --> O[Observation / artifact / error]
    O --> H
    H --> M

    D -->|Delegate| S[Subagent harnesses]
    S --> O

    D -->|Candidate complete| V[Verification / evaluator]
    V -->|Fail or incomplete| H
    V -->|Pass| C[Product completion gate]

    C -->|Accepted| R[Result / committed side effect]
    C -->|Needs approval| U

    H <--> DS[(Durable session / memory / event log)]
    E <--> WS[(Workspace / files / checkpoints)]
    H --> T[(Tracing / evals / monitoring)]
```

Có một nguyên tắc thiết kế sâu hơn phía sau flow này: **semantic control nên ở model; mechanical control nên ở code**. OpenAI Programmatic Tool Calling cho model viết JavaScript khi một giai đoạn có loops/conditions/data transformation có control flow dự đoán được, nhưng khuyến nghị direct model tool calls khi mỗi observation cần semantic judgment hoặc action cần approval. Google ADK 2.0 cũng chuyển deterministic transitions trở lại code để tránh context bloat và execution variance. citeturn5search4turn9search4 Đây có thể xem là kiến trúc “agentic outside, deterministic inside”: model chọn *what/why*, code thực hiện những đoạn *how* đã biết rõ.

## Open-ended solving: discovery, replanning và verification hoạt động ra sao?

**Open-ended task solving không có nghĩa agent không có structure.** Nó nghĩa structure không encode trước toàn bộ trajectory. Một task như “điều tra nguyên nhân 5xx tăng và đề xuất mitigation” có thể chưa có workflow cố định cho nguyên nhân cụ thể; harness chỉ cần cung cấp environment, observability tools, filesystem/code execution, permissions và stop/verification rules. Model quan sát, tạo hypotheses, search/delegate, test rồi thay đổi plan theo evidence. OpenAI Agents API thậm chí dùng incident investigation làm một ví dụ cho managed agents với subagents và workspace outputs. citeturn5search0

**Primitive đầu tiên là an adaptive action-observation loop.** ReAct chứng minh reasoning trace có thể theo dõi/cập nhật action plan và xử lý exception trong khi actions lấy thêm information từ environment. OpenAI Deep Research sau đó được train end-to-end để lập và thực hiện multi-step browsing trajectories, backtrack và pivot khi thông tin gặp được yêu cầu hướng khác. citeturn0academia7turn8search0 Vì vậy planner hiện đại không nhất thiết là một “Planner service” riêng; phần lớn planning là một capability model chạy liên tục bên trong loop.

**Discovery tiến hóa qua bốn tầng.** Ban đầu application nhét toàn bộ function schema vào context. Sau đó MCP đưa ra protocol mà client có thể gọi `tools/list` để discover tools với schema/metadata; A2A dùng Agent Cards để remote agents công bố name, skills và I/O formats; cuối 2025 OpenAI và Anthropic thêm tool search để chỉ nạp definition khi cần; Skills tiếp tục progressive disclosure bằng cách cho model nhìn name/description trước và tự đọc instruction/resources chi tiết khi relevant. citeturn1search5turn2search2turn5search5turn6search0turn7search1

Ta có thể hình dung discovery hierarchy như sau:

```text
Goal
 └─ “Tôi cần capability gì?”
     ├─ Tool namespace / MCP server metadata
     │    └─ discover exact tool + schema
     ├─ Skill metadata
     │    └─ load workflow/instructions/scripts
     ├─ Agent Card / subagent description
     │    └─ delegate bounded subtask
     └─ Generic environment
          ├─ filesystem / shell / code
          └─ browser / GUI computer use
```

Tầng cuối đặc biệt quan trọng. Khi không có semantic API/tool phù hợp, browser/computer-use cho phép agent **discover environment bằng perception và interaction**, thay vì phải biết trước API. Claude computer use được huấn luyện từ một số phần mềm đơn giản nhưng generalize sang GUI khác; Operator/CUA cũng dùng screenshot + mouse/keyboard actions thay vì website-specific API. Tuy nhiên các nguồn gốc đều thừa nhận GUI computer use chậm và error-prone hơn interfaces có cấu trúc, nên nó nên được xem là **coverage fallback**, không phải replacement mặc định cho APIs. citeturn3search6turn8search1

**Recovery cũng chuyển từ “retry một API call” sang “recover task state”.** Một long-horizon agent có ít nhất ba loại failure khác nhau: action failure, environment/runtime failure và cognitive/context failure. Với action failure, tool error trở thành observation để model sửa arguments hoặc chọn path khác. Với runtime failure, Anthropic Managed Agents giữ session bên ngoài harness/sandbox nên cả harness hoặc container đều có thể chết và được dựng lại; Google Agent Executor dùng event log và snapshotting cho execution/resumption; OpenAI Agents API quản lý recovery và resume ở managed harness. citeturn1search0turn9search1turn5search0

Cognitive failure khó hơn. Anthropic quan sát các long-running coding agents có xu hướng một là cố one-shot quá nhiều việc, hai là nhìn thấy project đã có tiến triển rồi tuyên bố hoàn thành quá sớm. Họ cải thiện bằng initializer session, feature list, progress files, git history, incremental clean-state commits và explicit end-to-end tests. Compaction giúp kéo dài context nhưng không đủ để đảm bảo task coherence. citeturn1search4 Đây là bằng chứng quan trọng rằng **memory không đồng nghĩa task state**.

Nghiên cứu LongHorizon-Harness tháng 8/2026 đẩy luận điểm này xa hơn: thay vì để execution history, state và completion assessment cùng trôi trong một context ngày càng lớn, hệ thống duy trì **explicit task state bên ngoài executor**, chỉ cập nhật từ facts được auditor kiểm chứng; loop tách thành Manage–Execute–Audit. Đây chưa phải chuẩn chung của frontier platforms, nhưng nó cung cấp một validation độc lập cho xu hướng mà Anthropic/OpenAI/Google đang đi tới: externalize durable state và tách execution khỏi acceptance. citeturn10academia8

**Verification là primitive quyết định agent có thật sự trở thành worker hay chỉ là “assistant biết hành động”.** Self-report của model không đủ. Anthropic thấy agent có xu hướng đánh giá quá tích cực chính work của mình và nhận thấy việc tách generator khỏi evaluator là một lever mạnh; trong coding, browser-based end-to-end tests giúp phát hiện lỗi mà đọc code hay unit tests không thấy. citeturn1search2turn1search4 OpenAI Codex được train để chạy tests lặp lại tới khi đạt kết quả passing và cung cấp evidence qua terminal/file citations để user kiểm tra. citeturn8search3turn8search7

Do đó một completion predicate production-grade nên gần với:

\[
\text{DONE} =
\text{Goal coverage}
\land
\text{Environment evidence}
\land
\text{Constraint compliance}
\land
\text{No unresolved blocking state}
\land
\text{Required approvals}
\]

chứ không phải:

\[
\text{DONE} = \text{Model says “finished”}
\]

Đây là suy luận kiến trúc từ các pattern verification nói trên. Trong các task khách quan, evidence có thể là tests, query results, final filesystem state hoặc API read-back. Với output chủ quan, evaluator độc lập/rubric/human approval trở nên quan trọng hơn. Google Agent Platform năm 2026 phản ánh pattern này ở platform level khi cung cấp production evaluation bên cạnh observability, với prebuilt/custom/LLM-judge metrics. citeturn9search5

## Trả lời trực tiếp tám câu hỏi

| Câu hỏi | Kết luận |
|---|---|
| **Agent bắt đầu từ dạng nào?** | Nếu tính precursor, agent bắt đầu từ **stateless model-centric assistant** mà application phải tự giữ state và orchestration. Nếu dùng định nghĩa agent chặt hơn, điểm chuyển pha là **ReAct-style loop**: model xen kẽ reasoning với actions, nhận observation rồi quyết định tiếp. citeturn3search5turn0academia7 |
| **Mỗi generation thêm primitive gì?** | Chuỗi tích lũy chính là **loop → structured tools → persistent state/code execution → environment/GUI use → discovery/protocols → skills/subagents/context engineering → durable runtime/recovery/governance**. Đây là lý do một “agent platform” hiện đại trông gần operating system/runtime hơn là một model API. citeturn3search7turn3search4turn6search0turn1search0turn5search7 |
| **Model chịu trách nhiệm gì, harness chịu trách nhiệm gì?** | **Model:** semantic interpretation, decomposition, tool/action selection, hypothesis formation, interpreting feedback và adaptive replanning. **Harness:** chạy loop, thực thi tools, context/state management, sandbox, retries, subagent scheduling, stop conditions, permissions, tracing và recovery. Ranh giới dịch chuyển theo model generation. citeturn10search4turn1search0turn5search1 |
| **Làm sao agent xử lý task chưa có workflow?** | Product cung cấp **goal + affordances + constraints + success criteria**, không cung cấp toàn trajectory. Model tạo và sửa plan tại runtime từ observations; harness giữ loop và environment. Khi một đoạn control flow trở nên predictable, có thể chuyển nó sang deterministic code/programmatic tool calling thay vì bắt LLM “suy nghĩ” từng operation. citeturn0search0turn5search4 |
| **Làm sao nó discover tools/environment?** | Từ static tool descriptions tiến tới **MCP `tools/list`**, tool search/lazy loading, Skills progressive disclosure, A2A Agent Cards và platform registries; đối với software không có semantic integration, browser/GUI hoặc shell/filesystem đóng vai trò universal environment interface. citeturn1search5turn5search5turn7search1turn2search2turn3search6 |
| **Làm sao nó recover/replan?** | Model dùng error/new evidence để đổi strategy; harness giữ durable event/session state, retry/checkpoint/resume/reprovision. Long tasks tốt hơn khi externalize progress/task state thay vì dựa hoàn toàn vào context summary. citeturn8search0turn1search0turn9search1turn1search4 |
| **Làm sao nó verify completion?** | Bằng **environment-grounded evidence**: test, browser E2E, read-back, assertions, required artifacts, evaluator/rubric và user approval. Frontier evidence chỉ ra self-evaluation của chính generator không đáng tin cậy đủ để làm completion gate. citeturn1search2turn1search4turn8search7 |
| **Platform layer nào vẫn phải do product sở hữu?** | Product phải sở hữu **intent semantics, identity/authorization, tool permissions và side-effect contracts, business state/transactions, source-of-truth data, acceptance criteria, safety/compliance policy, UX approvals/escalations, evaluation/SLO/audit và cost policy**. Vendor có thể host harness/sandbox/state infrastructure, nhưng không thể biết business action nào hợp lệ hoặc “done” nghĩa là gì trong domain của bạn. Kiến trúc OpenAI, Google và Anthropic đều giữ những ranh giới này qua app-owned tools/approvals, identity/gateway hoặc containment boundaries. citeturn5search0turn5search3turn9search2turn7search2 |

Có hai nuance quan trọng đối với câu cuối.

Một là **“product must own” không đồng nghĩa “product phải tự implement”**. Google có thể cung cấp Agent Identity/Gateway, OpenAI có thể host Codex harness và sandbox, Anthropic có thể host Managed Agents; nhưng product vẫn phải cấu hình ai được quyền gì, data/tool nào được expose, side effect nào cần approval và output nào đạt acceptance. Infrastructure ownership có thể outsource; **semantic accountability** thì không. citeturn9search2turn5search7turn1search0

Hai là product không nên cố sở hữu quá nhiều generic harness logic. OpenAI Agents API được xây chính vì long-running context management, tool efficiency và subagent orchestration là generic infrastructure có thể được provider tối ưu cùng model; Anthropic Managed Agents tương tự cố định stable interfaces quanh session/harness/sandbox để implementation phía dưới có thể thay đổi. citeturn5search7turn1search0 Phần tạo khác biệt cho product nên là **domain semantics và control plane**, không phải một bản fork vĩnh viễn của generic ReAct loop.

## Những primitive thật sự mở khóa general-purpose và long-horizon agents

Nếu phải xếp các primitive theo **mức đóng góp vào coverage**, thay vì theo độ nổi tiếng của feature, thứ tự quan trọng có phần khác với danh sách marketing.

| Primitive | Nó giải quyết bottleneck nào? | Vì sao quan trọng với generality? |
|---|---|---|
| **Adaptive agent loop** | Không biết trước next step | Cho phép trajectory hình thành từ observations thay vì code path cố định. ReAct là archetype. citeturn0academia7 |
| **Grounded executable environment** | Model chỉ có thể phát text | Shell/code/browser/files/API biến reasoning thành state changes có thể quan sát và test. citeturn3search7turn8search8 |
| **Tool/environment discovery** | Tool universe lớn hơn context | MCP/tool search/skills/registry cho agent tìm capability on demand. citeturn1search5turn6search0turn5search5 |
| **Universal fallback interface** | Không phải hệ thống nào cũng có agent API | GUI/computer use mở coverage tới legacy/human-designed software, dù reliability thấp hơn structured tools. citeturn3search6turn8search9 |
| **Externalized task state** | Context window không phải durable state | Session log, workspace, progress artifacts và checkpoint cho phép resume/recovery qua context/process boundaries. citeturn1search0turn9search1 |
| **Context engineering** | Long history làm attention xuống cấp | Compaction, trimming, selective retrieval và isolated subagent contexts giữ working set nhỏ. citeturn1search3turn7search7 |
| **Subagent modularization** | Một context không đủ breadth/parallelism | Phân exploration ra clean contexts; Anthropic Research đo được lợi ích đáng kể trên breadth-first research, dù multi-agent không mặc nhiên tốt cho mọi task. citeturn7search0 |
| **Programmatic orchestration** | LLM dùng inference cho loops/data plumbing không cần semantic judgment | Cho agent sinh/execute deterministic mini-programs, giảm model turns và context pollution. citeturn5search4turn6search0 |
| **Verification / evaluator separation** | False-positive “done” | Chuyển completion từ subjective self-report sang measurable environment state. citeturn1search2turn1search4 |
| **Durable execution/recovery** | Process/container/network failure làm mất work | Event logs, snapshots, rehydration và resumable sessions làm hours/days-long work khả thi. citeturn1search0turn9search1turn5search0 |
| **Containment + permission architecture** | Coverage tăng kéo theo blast radius tăng | Sandbox, egress boundaries, scoped tools và approval gates biến autonomy từ demo thành deployable system. citeturn7search2 |

**Memory**, do đó, thường bị diễn giải quá mức. Vector memory hay conversation history tự nó không tạo long-horizon competence. Anthropic cho thấy compaction vẫn không ngăn được one-shot behavior hay premature completion; durable progress artifacts, explicit requirements và testing mới làm task trajectory ổn định hơn. citeturn1search4 Google năm 2026 cũng tách Sessions, State và Memory thành các khái niệm khác nhau: session là chronological events của interaction, state là temporary conversational data, memory là thông tin dùng xuyên sessions. citeturn9search11

Tương tự, **planning** không nên được hiểu là “model viết một TODO list ở đầu run”. Planning có giá trị khi nó là **closed-loop planning**: plan → act → observe → update. Deep Research được train để backtrack/pivot theo web evidence; Operator có thể self-correct khi interaction thất bại; Anthropic Research lead agent liên tục phân chia exploration cho subagents. citeturn8search0turn8search1turn7search0 Static plan chỉ là artifact; adaptive plan mới là primitive agentic.

Cuối cùng, **RL/fine-tuning và harness engineering là complements, không substitutes**. Toolformer minh họa khả năng internalize tool-use policy vào weights; OpenAI o1/deep research/Codex/CUA internalize reasoning, browser/computer hoặc coding trajectories qua training/RL; nhưng execution, credentials, context persistence và validation vẫn nằm ngoài weights. citeturn3academia8turn6search2turn8search0turn8search3turn8search9 Một model có thể ngày càng cần ít scaffolding hơn, nhưng không thể internalize một database transaction thực tế, current user permissions hay durable production audit log.

## Kết luận kiến trúc và hàm ý cho platform

Câu hỏi đúng không còn là **“agent platform có bao nhiêu feature?”** mà là:

> **Hệ thống đã externalize những gì cần bền vững và kiểm chứng được, trong khi để model tự quyết định những gì không thể biết trước?**

Đó là đường phân chia kiến trúc quan trọng nhất.

Ở phía **model**, frontier đang hấp thụ ngày càng nhiều cognitive primitives: reasoning sâu hơn, adaptive planning, tool-selection policy, GUI perception/action, parallelism awareness và delegation judgment. OpenAI, Anthropic và Google đều đang làm model chủ động hơn trong tool orchestration và multi-step task solving. citeturn6search2turn7search6turn6search4

Ở phía **harness**, frontier đang externalize ngày càng nhiều systems primitives: durable sessions, compaction, task/workspace state, tool search, skill loading, code orchestration, subagent lifecycle, recovery, verification hooks và controlled execution environments. Các launch 2026 của Anthropic Managed Agents, OpenAI Agents API và Google Agent Executor là bằng chứng rõ nhất rằng harness đã trở thành một **first-class infrastructure layer**, không còn là vài chục dòng glue code quanh API. citeturn1search0turn5search7turn9search1

Ở phía **ecosystem**, MCP, A2A, Skills và registries tách capability khỏi một agent implementation cụ thể. MCP cho model/client discover tools; A2A cho agent discover agent khác qua capability cards; Skills đóng gói procedural knowledge; registries thêm governance vào discovery. citeturn1search5turn2search2turn7search1turn9search12 Đây là bước chuyển từ “app có N integrations” sang một **capability substrate có thể mở rộng sau deployment**.

Ở phía **product**, vẫn phải giữ control plane. Một agent general-purpose càng mạnh thì blast radius càng lớn; Anthropic vì vậy lập luận rằng probabilistic model defenses phải được bổ sung bằng hard environmental boundaries như sandbox, VM, filesystem và egress restrictions. citeturn7search2 Product phải là nơi định nghĩa identity, entitlements, trust boundaries, irreversible actions, human approvals, source-of-truth state và completion semantics.

Và ở phía **verification**, xu hướng frontier cho thấy một nguyên tắc gần như bắt buộc cho long-horizon work:

> **Model có thể đề xuất rằng task đã hoàn thành; environment/evaluator/product phải chứng minh hoặc chấp nhận rằng nó đã hoàn thành.**

Anthropic thấy self-evaluation của generator thiên về tự khen và cải thiện khi tách evaluator; Codex dùng tests và terminal/file evidence; Google đưa evaluation và observability thành managed platform capabilities. citeturn1search2turn8search7turn9search5

Điều này giải thích tại sao **long-horizon agent** không đơn giản là context window lớn hơn. Long context giúp, nhưng task dài thất bại vì goal drift, state loss, false completion, cascading errors, context pollution, environment failure và unsafe side effects. Anthropic phải thêm progress artifacts/context-reset patterns; OpenAI phải thêm compaction/recovery; Google phải thêm event logs/snapshots/durable memory; nghiên cứu LongHorizon-Harness phải tách manager–executor–auditor. citeturn1search4turn5search0turn9search1turn10academia8

METR cung cấp một sanity check độc lập đáng chú ý: frontier agent time horizons đã tăng nhanh, nhưng benchmark vẫn phải chỉ rõ **model + scaffold** nào được dùng, và một scaffold sản phẩm phức tạp hơn không mặc nhiên vượt scaffold đơn giản trên mọi suite. citeturn10search0turn10search1 Điều này cảnh báo chống lại một kết luận quá đơn giản rằng “thêm orchestration luôn tốt hơn”. Primitive có giá trị khi nó loại bỏ một failure mode thực tế; orchestration dư thừa cũng có thể trở thành noise.

Vì vậy, architecture target hợp lý cho một product muốn đạt **coverage rộng** không phải là hàng trăm prebuilt workflows. Nó là một **thin but powerful general-purpose harness** với:

**dynamic reasoning → capability discovery → grounded execution → persistent task state → adaptive replanning → evidence-based verification**, bao quanh bởi **identity, permissions, containment, observability và product-specific success criteria**. Pattern này hiện xuất hiện, với tên gọi khác nhau, trong OpenAI Agents API/Codex harness, Claude Agent SDK/Managed Agents và Google ADK/Agent Runtime. citeturn5search0turn1search0turn9search10

Đó cũng là câu trả lời trực tiếp cho framing ban đầu: **frontier đã biến model thành problem-solving system có coverage rộng bằng cách không cố nhét toàn bộ problem-solving vào model**. Họ đưa cognition có tính mở vào model, nhưng đưa continuity, tools, execution, recovery, verification và governance vào **agent harness/platform**. Khi hai nửa đó được ghép đúng, “assistant” không còn chỉ trả lời câu hỏi; nó trở thành một hệ thống có thể **khám phá cách làm, thực hiện, quan sát hậu quả, sửa chiến lược và chứng minh rằng công việc đã hoàn thành** trên những task mà workflow cụ thể chưa tồn tại trước khi user đưa ra yêu cầu. citeturn0search0turn1search0turn5search7turn9search1