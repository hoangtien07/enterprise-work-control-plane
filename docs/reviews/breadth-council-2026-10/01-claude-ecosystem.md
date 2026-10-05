# Council research — Claude agent ecosystem vs EWCP

**Câu hỏi gốc:** Claude đạt độ rộng năng lực bằng cấu trúc nào? Governance của họ ra sao? EWCP nên mượn gì và đang hơn ở đâu?

**Verdict một câu:** Claude không "build nhiều feature" — họ đạt độ rộng bằng *một format đóng gói mở* (Skills) + *cơ chế delegate* (subagents/teams) + *một lớp kết nối chuẩn* (MCP) + *một harness duy nhất tái dùng trên mọi surface* (Agent SDK). Governance của họ là **procedural** (kiểm soát agent được phép làm gì), không có lớp **evidentiary** (chứng minh kết quả đã đúng) — đó chính là chỗ EWCP hơn và nên giữ làm wedge. Vấn đề "workbench mỏng" của EWCP là bài toán packaging, không phải bài toán kernel.

---

## Claude capability model

### 1. Một harness, nhiều surface — không build lại per-feature

- **Claude Agent SDK** (đổi tên từ Claude Code SDK, 29/09/2025): expose nguyên bộ core của Claude Code — tools (file/bash/web/code execution), context management, permissions framework — cho bên ngoài build agent tùy ý. Anthropic nói thẳng: "the agent harness that powers Claude Code can power many other types of agents". [vendor claim: đã có agents cho financial compliance, cybersecurity, code debugging]
- Cùng một harness chạy dưới: Claude Code (CLI), Claude.ai, **Cowork** (agent general-purpose cho non-developer, launch 12/01/2026 — folder-permission model + VM isolation qua Apple Virtualization Framework; Anthropic khẳng định phần lớn Cowork được build bởi chính Claude Code trong ~1.5 tuần [vendor claim]), **Claude for Excel/PowerPoint/Word** (GA, Outlook beta — context xuyên suốt 4 app), **Claude in Chrome** (GA — đọc/click/fill form bằng login sẵn có của user).
- Insight: độ rộng đến từ việc *cùng một vòng lặp agent* gắn vào nhiều môi trường (filesystem, browser, Office, Salesforce), không phải viết từng nghiệp vụ.

### 2. Skills — format đóng gói năng lực, trái tim của độ rộng

- **Agent Skills** (announce 16/10/2025): một skill = thư mục chứa `SKILL.md` + scripts + resources tùy chọn. `SKILL.md` bắt đầu bằng YAML frontmatter với `name` và `description` bắt buộc.
- **Progressive disclosure 3 tầng** — cơ chế cho phép "1 agent cover nhiều việc" mà không phình context:
  1. *Discovery*: startup chỉ nạp `name`+`description` vào system prompt — đủ để biết khi nào nên dùng, chi phí context ~0.
  2. *Activation*: task khớp description → agent đọc full `SKILL.md` vào context.
  3. *Execution*: agent tự đi sâu vào file/scripts được reference trong SKILL.md chỉ khi cần.
- `description` phải nói cả *skill làm gì* lẫn *khi nào dùng* — đây là routing metadata, agent tự match không cần user chọn.
- Đã thành **open standard** (18/12/2025) tại agentskills.io, spec repo `agentskills/agentskills` (Apache-2.0, ~23.5k stars) — tức format này đang trở thành chuẩn ngành, EWCP adopt được luôn mà không lock-in Claude.
- Distribution: **plugins marketplace** — plugin bundle gồm skills + agents (subagents) + hooks + MCP servers; cài qua `/plugin marketplace add anthropics/skills`, có official + community marketplace có safety screening.
- **skill-creator**: một meta-skill hỏi user về workflow rồi tự generate folder + SKILL.md + resources — tức agent tự viết capability mới cho chính nó. Trên API cần Code Execution Tool (sandbox).

### 3. Delegation — subagents và agent teams

- **Subagents**: định nghĩa bằng markdown trong `.claude/agents/` (hoặc programmatic qua `agents` param trong SDK). Mỗi subagent = context window riêng, chạy song song, chỉ trả *kết quả cuối* về orchestrator — intermediate tool calls không lọt vào context cha. Claude tự delegate dựa vào field `description`. Giá trị kép: parallelization + context compression.
- **Multi-agent research system** (engineering post 13/06/2025): orchestrator-worker — lead agent lập plan, lưu vào Memory (chống mất khi >200k token), spawn subagents chuyên biệt chạy song song rồi tổng hợp. Internal eval: multi-agent > single-agent +90.2%; nhưng đốt ~15× token so với chat [vendor claim — internal eval].
- **Agent teams** (experimental, cần `CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS=1`): nhiều Claude Code *instance độc lập* share một task list, claim việc, message peer-to-peer, một lead điều phối — khác subagents (single-session, chỉ báo cáo về cha). Docs tự cảnh báo: overhead lớn, chỉ hợp việc parallelizable thật.

### 4. MCP — lớp kết nối mở

- **Model Context Protocol** (open-source 25/11/2024): chuẩn mở client-server nối agent với data/tools; thay fragmented integrations bằng một protocol. Claude không chiếm độ rộng bằng connector riêng mà bằng việc *làm chủ chuẩn kết nối*.

### 5. Enterprise pattern — Claudeforce (quan trọng cho EWCP)

- **Claudeforce** (Salesforce × Anthropic, announce 26/08/2026): plugin "Salesforce in Claude" gồm **37 skills** prebuilt cho seller, chạy trên harness AIforce của Salesforce — Claude reasoning đặt *trên* data/permissions/business rules sẵn có của doanh nghiệp. Tagline: "the UI is the AI" — software thành hệ thống cấp sức mạnh cho mọi interface.
- Hàm ý: chiến lược enterprise của Anthropic = **mang skills tới chỗ governance sẵn có**, không tự xây lớp govern. Điều này vừa xác nhận có một "governance/verification layer" riêng trong stack, vừa cho thấy Anthropic *mượn* layer đó chứ không build.

---

## Governance surface của Claude

Có thật, nhưng toàn bộ là **kiểm soát hành vi lúc chạy** — không có chứng cớ hậu kỳ về artifact.

| Cơ chế | Bản chất |
|---|---|
| Permission rules `deny → ask → allow` (theo thứ tự evaluate) | Enforced bởi *harness* Claude Code, không phải model — prompt/CLAUDE.md không override được |
| Permission modes: `default`, `acceptEdits`, `plan`, `auto`, `dontAsk`, `bypassPermissions` | `auto` = classifier background check từng action; `bypassPermissions` vẫn có circuit-breaker (`rm -rf /` vẫn hỏi); org có thể disable cả hai qua managed settings |
| **Hooks** (PreToolUse/PostToolUse/PermissionRequest/SubagentStop/TaskCreated…) | Deterministic code chạy tại điểm cố định trong loop — block/modify/log được; chạy cả trong subagents. Biến rule từ "Claude thường nghe" thành "Claude không thể bỏ qua" |
| **Checkpoints + `/rewind`** | Snapshot file tự động theo mỗi prompt, rewind code và/hoặc conversation, giữ 100 checkpoint, retention 30 ngày. Đây là *UX undo*, không phải attestation |
| Chrome/Computer-use safety classifier | Validate từng action trước khi thực thi + phòng prompt injection; Enterprise admin giới hạn domain |
| Cowork folder-permission + VM isolation | Scope vùng ghi theo thư mục — analogue thô của correction region |
| Enterprise managed settings + OpenTelemetry + audit log (compliance API) | Policy trung tâm, telemetry, audit event cho *settings changes* — observability nội bộ org |
| Skills trên API chạy trong Code Execution sandbox | Sandbox exec env |

**Gap không tìm thấy trong docs public** [suy luận từ phủ sóng docs trên]: không có tương đương "sealed evidence" — không có manifest hash-sealed của deliverable, không có endpoint verify-public cho bên thứ ba, không có correction region ở độ mịn cell/field với ràng buộc transactional. Audit của họ = log cho admin xem lại, không phải chứng chỉ kết quả ai cũng verify được. Checkpoints cũng chỉ là snapshot local, không ký/hash công khai.

---

## Bảng so sánh nhanh

| Chiều | Claude stack | EWCP |
|---|---|---|
| Độ rộng năng lực | Skills (open format) + plugins marketplace — vô hạn, community-built | 2 nghiệp vụ hardcode |
| Routing task | `description` metadata auto-match, progressive disclosure | TaskRequest → mode, catalog mỏng |
| Context discipline | Subagent isolated context, chỉ trả summary | Chưa có cơ chế tương đương [cần check kernel] |
| Kiểm soát lúc chạy | Permission rules + hooks + classifier — mạnh, deterministic ở tầng tool-call | Capability Gateway fail-closed ở tầng data-flow — sâu hơn (chặn ở capability, không chỉ tool) |
| Phạm vi ghi | Folder-level (Cowork), tool-level (permissions) | Correction Region cell-level + deliverable versioning |
| Bằng chứng kết quả | Checkpoints (undo UX) + audit log nội bộ | **VerificationManifest sealed SHA-256** — attestation độc lập |
| Verify bên ngoài | Không (audit chỉ trong org qua compliance API) | /verify public — bên thứ ba tự kiểm chứng |
| Transactional intake | Không có khái niệm | Idempotency-Key, supersede-stale decision, approval 409 guard |
| Budget quản trị | Không surface per-run | Virtual LLM key + budget per WorkRun |
| Khả năng mở rộng nghiệp vụ | skill-creator: agent tự tạo skill | Chưa có — mỗi nghiệp vụ = code mới |

---

## Cái EWCP nên mượn

Xếp theo ROI cho vấn đề "workbench mỏng":

1. **Work-pack format theo mẫu SKILL.md** (ưu tiên số 1). Đóng gói mỗi nghiệp vụ thành thư mục: manifest (`name`, `description` = routing metadata ghi cả *khi nào dùng* — map thẳng vào TaskRequest intake) + instructions + validator script + fixtures/golden. Vì Agent Skills đã là open standard (Apache-2.0), EWCP có thể adopt nguyên format — nghiệp vụ từ "code path trong kernel" thành "pack trong catalog". Đây là cách rẻ nhất biến 2 nghiệp vụ thành 20 mà không đụng kernel.
2. **Progressive disclosure ở 2 tầng**: (a) intake agent chỉ nạp name+description của mọi pack → chọn pack rồi mới load full spec; (b) workbench UI hiển thị catalog theo description, user thấy "nhiều lựa chọn" ngay cả khi mỗi pack mỏng.
3. **skill-creator pattern**: một nghiệp vụ meta "pack-builder" — agent phỏng vấn founder/operator về quy trình rồi generate pack mới (manifest + validator stub + fixture mẫu). Đây là cách Claude scale catalog không cần engineer; EWCP cần nó hơn cả vì nghiệp vụ VN còn phải capture từ domain knowledge.
4. **Subagent isolation + description-based delegation** cho execution bên trong WorkRun — giữ context sạch, chuẩn bị cho multi-step packs.
5. **Checkpoint/rewind UX** trên DeliverableVersion đã có — trình bày lại thành "rewind to verified version" trong workbench, rẻ vì primitive đã tồn tại.
6. **Plugins = bundle** (skills+agents+hooks+MCP): khi EWCP đóng gói nghiệp vụ, bundle luôn cả validator + hooks + fixture thành một unit install được — copy cấu trúc marketplace.
7. **MCP server cho EWCP** (chiến lược): Claudeforce chứng minh pattern "agent mạnh + harness govern riêng". Nếu EWCP expose TaskRequest intake + /verify qua MCP, Claude/Cowork của khách hàng có thể submit việc vào EWCP thay vì EWCP phải thắng cuộc chiến "độ rộng" — EWCP làm *governed backend* cho mọi agent.

## Cái EWCP hơn (và nên giữ làm wedge)

1. **Evidentiary governance**: VerificationManifest sealed SHA-256 + /verify public = chứng cớ bên thứ ba kiểm chứng được. Claude chỉ có procedural governance (điều khiển hành vi) + audit nội bộ. Đây là khác biệt *loại* chứ không phải *mức độ*.
2. **Fail-closed ở tầng data-flow**: Capability Gateway chặn ở capability lease; Claude chặn ở tool-call qua permissions/hooks — vẫn có `bypassPermissions`. "Prevention > proof" của EWCP ngồi sâu hơn một tầng.
3. **Correction Region cell-level** + bounded write — mịn hơn folder-permission của Cowork.
4. **Transactional semantics**: Idempotency-Key intake, supersede-stale, approval guard — Claude product surface không có khái niệm run-as-transaction.
5. **Budget-scoped virtual key per WorkRun** — cost governance theo đơn vị công việc.

**Kết luận chiến lược:** Claude chứng minh độ rộng không đến từ việc build nghiệp vụ mà từ *format đóng gói + phân phối*. EWCP không cần đua breadth — cần (a) adopt pack format để catalog mập nhanh, (b) double-down verify-public/sealed-manifest làm thứ Claude stack không có, (c) định vị "governed execution layer mà mọi agent (kể cả Claude qua MCP) gọi vào" — đúng slot mà Anthropic đang mượn Salesforce lấp vào.

---

## Sources

Capability model:
- Agent SDK rename + features: https://www.anthropic.com/news/enabling-claude-code-to-work-more-autonomously ; https://claude.com/blog/building-agents-with-the-claude-agent-sdk
- Subagents (SDK + .claude/agents): https://code.claude.com/docs/en/agent-sdk/subagents
- Skills + progressive disclosure: https://www.anthropic.com/engineering/equipping-agents-for-the-real-world-with-agent-skills ; https://claude.com/blog/skills ; https://docs.anthropic.com/en/docs/agents-and-tools/agent-skills/overview
- Skills open standard: https://agentskills.io/home ; https://github.com/agentskills/agentskills
- Plugins marketplace: https://code.claude.com/docs/en/discover-plugins ; https://github.com/anthropics/skills
- Multi-agent research (orchestrator-worker, +90.2%, 15× tokens): https://www.anthropic.com/engineering/multi-agent-research-system
- Agent teams (experimental): https://code.claude.com/docs/en/agent-teams
- MCP: https://www.anthropic.com/research/model-context-protocol
- Cowork: https://claude.com/product/cowork ; https://www.infoq.com/news/2026/01/claude-cowork/
- Office/Chrome: https://claude.com/blog/collaborate-with-claude-across-excel-powerpoint-word-and-outlook ; https://claude.com/blog/claude-in-chrome-generally-available
- Claudeforce (37 skills, AIforce): https://www.salesforce.com/uk/news/press-releases/2026/08/26/salesforce-and-anthropic-announce-claudeforce/ ; https://www.salesforce.com/claudeforce/

Governance:
- Permissions (deny→ask→allow, modes, bypass circuit-breaker): https://code.claude.com/docs/en/permissions ; https://code.claude.com/docs/en/auto-mode-config
- Hooks: https://code.claude.com/docs/en/hooks ; https://code.claude.com/docs/en/agent-sdk/hooks
- Checkpoints/rewind: https://code.claude.com/docs/en/checkpointing
- Managed settings + OTel + audit: https://code.claude.com/docs/en/server-managed-settings ; https://code.claude.com/docs/en/monitoring-usage ; https://code.claude.com/docs/en/admin-setup.md
