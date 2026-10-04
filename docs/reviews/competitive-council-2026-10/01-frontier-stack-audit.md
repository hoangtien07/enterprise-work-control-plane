# Frontier Agent Stack Benchmark — EWCP có over-engineer không?

**Ngày:** 2026-10-03 · **Phạm vi:** OpenAI (Codex cloud, ChatGPT agent, Atlas), Anthropic (Claude Code, Claude Agent SDK, Research multi-agent), Devin/Cognition, Genspark Super Agent, Manus, Cognosys, Sierra, Decagon · **Nguồn:** docs, eng blogs, talks của từng vendor — gắn nhãn `[vendor claim]` / `[suy luận]` khi internals không công khai.

## 0. Phán quyết nhanh

**Không, EWCP không over-engineer ở tầng ý tưởng — nhưng đang over-layer ở hình thức triển khai so với frontier.**

- Mọi frontier product đều hội tụ về **một canonical stack ~5 thành phần vật lý**: (1) single agent loop, (2) isolated execution env per task, (3) state = files + append-only transcript, (4) policy enforced tại action boundary, (5) domain knowledge = files load vào context. EWCP có cùng các *chức năng* này — vấn đề là 7 layer L0–L6 + grant/lease/manifest machinery đang nặng hơn cách frontiers đóng gói chúng.
- **Một thứ frontiers không ai build: outcome attestation/verification layer.** Đúng như dự đoán của mình — đây là moat của EWCP (bán "chứng minh đã làm đúng", không bán "đã làm xong"). Giữ, nhưng giữ nó là *artifact do kernel phát ra*, không phải service riêng.
- Các lớp EWCP đáng ngờ nhất theo frontier benchmark: **separate manifest service** (không frontier nào có), **sidecar graft cho LLM calls** (frontiers route in-harness), **capability lease minting** (frontiers dùng OS sandbox + thin credential proxy, không phải mint service).
- Các lớp EWCP hoàn toàn hợp frontier practice: Capability Gateway ở mức *khái niệm* (prevention>proof), OutcomeRegistry ở mức *registry-as-config*, HITL/approval wired vào action path, domain packs, substrate pulled-by-need.

---

## 1. Audit từng product — 6 trục

### 1.1 OpenAI Codex (cloud agent + CLI)

- **(a) Layers intent→execution:** User intent → agent loop trong "harness" → tool calls vào sandbox. OpenAI gọi tên 2 phần cực rõ: *"The harness is the control plane around the model: it owns the agent loop, model calls, tool routing, handoffs, approvals, tracing, recovery, and run state. Compute is the sandbox execution plane."* — chỉ 2 lớp vật lý + config. Không có orchestrator hay DAG riêng. [https://developers.openai.com/api/docs/guides/agents/sandboxes]
- **(b) State:** run state nằm trong harness; Codex cloud có **two-phase runtime** — setup phase (có network, có secrets, cài deps) rồi *secrets bị remove trước* agent phase (offline mặc định). Sessions/history = 4 chiến lược trong SDK: `result.history` (app-side), `session` (user storage), `conversationId`/`previousResponseId` (server-managed). [https://developers.openai.com/codex/agent-approvals-security.md, https://developers.openai.com/api/docs/guides/agents/running-agents]
- **(c) HITL:** approval policy (`never`/`on-request`/`on-failure`/`untrusted` đã retire) + sandbox mode (`read-only`/`workspace-write`/network off default). Approval là *knob trong harness*, không phải layer riêng. [https://developers.openai.com/codex/agent-approvals-security.md]
- **(d) Domain knowledge:** **AGENTS.md files** — layered global (~/.codex) → project root → cwd, concat vào prompt, cap 32KiB. Pure file-based, zero service. [https://developers.openai.com/codex/guides/agents-md]
- **(e) Deliberately flat:** không plan layer, không separate orchestrator, không registry service — "environment" chỉ là saved config (repos + tools + network allowlist + secrets).
- **(f) Tenancy:** cloud = isolated OpenAI-managed containers per task; environment publishable per repo; secrets scoped per environment. [https://help.openai.com/en/articles/20001545-using-codex-cloud]

### 1.2 OpenAI ChatGPT agent (agent mode)

- **(a) Layers:** **Một model unified** — merge Operator (GUI browser) + deep research vào một agentic system duy nhất, không phải orchestrator điều phối 2 agents. Model tự chọn tool: visual browser / text browser / terminal / API connectors. [https://openai.com/index/introducing-chatgpt-agent]
- **(b) State:** "virtual computer" giữ context trong suốt task kể cả khi đổi tool; pause/resume giữ tiến độ. Per-session VM, không cross-session (scheduled tasks = trigger lại agent). [ibid.]
- **(c) HITL:** permission trước "actions of consequence"; user interrupt/steer mid-task; takeover browser cho login; watch/interrupt/stop bất kỳ lúc nào. Tất cả wired vào agent loop, không có approval service. [ibid.]
- **(d) Domain knowledge:** custom instructions cho agent mode + connectors config — config, không phải pack service. [https://help.openai.com/en/articles/12628199]
- **(e) Flat:** điểm nhấn là *hợp nhất* — OpenAI cố ý gộp 2 product thành 1 loop thay vì xây orchestrator trên chúng.
- **(f) Tenancy:** per-user virtual computer per task; connectors per-user OAuth.

### 1.3 OpenAI Atlas (browser agent)

- **(a) Layers:** agent mode = cùng ChatGPT agent loop, drive browser qua OWL (OpenAI Web Layer — tách Chromium ra process riêng). Layer mới duy nhất là *process boundary* cho UI/perf, không phải agent-layer. [https://openai.com/index/building-chatgpt-atlas/]
- **(c) HITL:** logged-in mode dùng session user đang đăng nhập + custom instructions có thể chứa "approval checkpoints". [https://help.openai.com/en/articles/12628199]
- **(b/d/f):** browser memories opt-in; agent internals dùng chung ChatGPT agent — không thêm layer. `[suy luận: Atlas agent = same harness, khác execution surface]`

### 1.4 Anthropic Claude Code + Claude Agent SDK

- **(a) Layers:** một agent loop: *gather context → take action → verify → repeat*. SDK = cùng harness của Claude Code export ra. Không có orchestrator — subagents tồn tại chỉ để (i) parallelize, (ii) context isolation ("only send relevant information back to the orchestrator"). [https://claude.com/blog/building-agents-with-the-claude-agent-sdk]
- **(b) State:** **file system as context/memory** — folder structure của agent là context engineering ("the folder and file structure of an agent becomes a form of context engineering"); compaction auto-summarize khi gần hết context; MEMORY.md auto-memory file. Agentic search (grep/tail) được khuyến nghị *trước* semantic search/RAG. [ibid.; https://code.claude.com/docs/en/claude-directory]
- **(c) HITL:** permission modes (read-only default, asks before writes) + sandboxed bash tool (OS-level: bubblewrap/seatbelt) — **filesystem isolation + network isolation qua proxy**; sandbox giảm 84% permission prompts. Web sessions: git credentials **không bao giờ vào sandbox** — scoped credential + proxy server validate branch/repo rồi attach token thật. → *Đây là credential-broker pattern, hiện thực bằng thin proxy.* [https://www.anthropic.com/engineering/claude-code-sandboxing]
- **(d) Domain knowledge:** CLAUDE.md (project+global), `agents/*.md` subagent defs, `skills/*/SKILL.md`, hooks, settings.json — **toàn bộ là files trong repo/home dir**, commit được, không service. [https://code.claude.com/docs/en/claude-directory]
- **(e) Flat:** Anthropic docs chủ động khuyên "simplest solution possible"; workflows vs agents; orchestrator-workers chỉ khi không predict được steps. [https://www.anthropic.com/engineering/building-effective-agents]
- **(f) Tenancy:** cloud sessions = isolated sandbox trên Anthropic infra; env network levels (None/Trusted/Custom/Full); MCP connector traffic đi qua Anthropic servers riêng. [https://code.claude.com/docs/en/cloud-environments]

### 1.5 Anthropic Research (multi-agent case đối chứng)

- Orchestrator-worker: lead agent plan → spawn subagents song song (mỗi cái own context) → compress về lead. +90.2% trên breadth-first evals nhưng **~15× tokens**. Kết luận của họ: chỉ dùng khi task thực sự parallel + value vượt cost. → Frontier có multi-agent nhưng chỉ cho *context compression*, không phải orchestration phức tạp. [https://www.anthropic.com/engineering/multi-agent-research-system]

### 1.6 Devin (Cognition)

- **(a) Layers:** 1 session = 1 agent + 1 VM (shell/editor/browser). Không có orchestrator công khai; "Don't Build Multi-Agents" gốc; update 2026-04: multi-agent chỉ ở dạng *read-only subagents* (DeepWiki = codebase context fetcher — "mostly resemble tool calls") và **review loop với clean context** (Devin Review không share context với coding agent — clean context = context-rot avoidance = intelligence gain). Writes stay single-threaded. [https://cognition.com/blog/multi-agents-working]
- **(b) State:** snapshot (frozen bootable image per org) → session boots fresh copy; session timeline/artifacts persist lại; sleep/wake. Model: **snapshot→session = two-phase** giống Codex env setup→agent. [https://docs.devin.ai/onboard-devin/environment]
- **(c) HITL:** chat-driven steering bất kỳ lúc nào; org secrets provisioned per session; approvals cho actions nhạy cảm qua MCP/net policy. [suy luận một phần về internal wiring]
- **(d) Domain knowledge:** Knowledge (org memory), Playbooks (versioned markdown, macro `!name`), `.devin.md` files — config artifacts, không service. [https://docs.devin.ai/product-guides/creating-playbooks]
- **(e) Flat:** không plan service; plan = in-context; không DAG.
- **(f) Tenancy:** org-level snapshot+secrets+playbooks; per-user sessions; billing tags per session. [docs.devin.ai]

### 1.7 Genspark Super Agent

- **(a) Layers:** triết lý tự gọi **"Less Control, More Tools"** — "we've discarded all hardwired workflow infrastructure and fully embraced the agentic engine." Agent = LLM-in-while-loop + **model orchestration** (9 LLMs mixture-of-agents: task routing OpenAI/Claude/Gemini) + 80+ tools + improvement loop (LLM judges → per-step rewards → RL). [https://www.genspark.ai/blog/genspark-less-control-more-tools] `[vendor claim]`
- **(b) State:** AI Drive (artifact store), session-internal state; chi tiết internals không public. `[suy luận]`
- **(c) HITL:** hầu như không nhấn — consumer auto. `[suy luận: không có approval layer công khai]`
- **(d) Domain knowledge:** in-house tools/datasets + prompt playbooks học từ RL — knowledge nằm ở toolset+model routing, không phải domain packs.
- **(e) Flat:** chống workflow chủ động — nhưng **lưu ý:** họ vẫn khuyên enterprise giữ workflows cho 80% case, route 20% hard cases cho agents. → ngay cả flat-maximalist cũng thừa nhận workflow layer cho known-good flows.
- **(f) Tenancy:** per-user workspace; không public internals.

### 1.8 Manus

- **(a) Layers:** **single agent loop** trên dedicated VM per session; framework đã **rebuild 4 lần** — mỗi lần *đơn giản hơn* về context shaping. Điểm architecture duy nhất ngoài loop: context-aware state machine để **logit-mask tools** (không remove tool defs — giữ KV-cache). Đó là thin control layer trong decoding, không phải orchestrator. [https://manus.im/en/blog/Context-Engineering-for-AI-Agents-Lessons-from-Building-Manus]
- **(b) State:** **"file system as the ultimate context"** — unlimited, persistent, agent tự đọc/ghi; compression luôn restorable (URL/path giữ lại). Plan = **todo.md recitation** (file trong context, đọc lại mỗi step để manipulate attention). Không có state service.
- **(c) HITL:** không nhấn trong blog; VM takeover tồn tại ở product. `[suy luận]`
- **(d) Domain knowledge:** system prompt + tool design; không có pack service công khai.
- **(e) Flat:** đối lập hoàn toàn với DAG: "avoid dynamically adding or removing tools" (RAG-tool loading *backfires*), append-only context, KV-cache hit rate = metric #1.
- **Wide Research** (multi-agent của họ): fan-out N subagents mỗi cái **own VM + fresh context**, xử lý 1 item, main agent synthesize. Không roles, không hierarchy — "fundamentally different from predefined-role multi-agent". → frontier multi-agent = *parallel workers with isolated context*, không phải orchestrated pipeline. [https://manus.im/blog/introducing-wide-research]

### 1.9 Cognosys

- Public docs mỏng. Product: agent task decomposition (agent tự tạo subtasks), scheduled/trigger workflows, app integrations (Notion/Gmail), persistent memory + monitoring của agent "thoughts". Không thấy orchestrator layer công khai nào ngoài task-decomposition loop. `[vendor claim + suy luận từ thin docs]` [https://www.cognosys.ai/; https://www.latestly.ai/p/how-cognosys-is-building-the-operating-system-for-autonomous-ai-agents]

### 1.10 Sierra (Agent OS)

- **(a) Layers:** **modular task abstraction** — agent composed từ tasks (retrieval/classification/tools/policies/tone); platform auto-orchestrates routing giữa 15+ models; **supervisors** enforce guardrails/policy/quality cho tasks có "agency" cao. → Sierra là đối chứng có structure nhất, nhưng structure là *task decomposition in-platform*, không phải DAG engine bán ra. [https://sierra.ai/blog/constellation-of-models]
- **(b) State:** per-customer agent; releases = **immutable agent snapshots** (infra-as-code packaging prompt+skills+deps atomically). [https://sierra.ai/blog/agent-development-life-cycle]
- **(c) HITL:** deterministic guardrails **"the agent cannot cross"** (vd: chỉ return trong 30 ngày) — enforced trong code, chạy *trong* action path; Experience Manager = human QA annotating conversations → annotation trở thành **regression tests**.
- **(d) Domain knowledge:** declarative skills trong Agent SDK — composable skills = procedural knowledge, declared tách khỏi LLM cụ thể.
- **(e) Flat?** Không — Sierra *deliberately structured* vì customer = CX teams cần guardrails cứng. Nhưng chú ý: dù structured, vẫn không có "plan service" hay "manifest service" — structure ở task/skill/QA level.
- **(f) Tenancy:** per-brand agent deploys, enterprise SaaS; mỗi release snapshot per customer. `[suy luận một phần]`

### 1.11 Decagon

- **(a) Layers:** **AOPs (Agent Operating Procedures)** — natural-language SOPs **compile thành validated workflows**; "break agent behavior into modular steps… agent receives instructions iteratively rather than all at once". → có procedure layer, nhưng nó *inject instructions vào 1 loop*, không phải graph engine. [https://decagon.ai/blog/why-we-built-aop; https://decagon.ai/blog/decagon-trace-view]
- **(b) State:** conversation/session state + Trace View = full per-turn reasoning trace (observability-first).
- **(c) HITL:** guardrails = validation steps **executed in code** cho sensitive actions (refund, identity); escalate-to-human là AOP concept first-class.
- **(d) Domain knowledge:** AOPs viết bởi business users (natural language) + engineers control integrations — **domain knowledge = versioned natural-language procedures**, gần nhất với EWCP "domain packs".
- **(e) Flat?** Anti-flat nhất trong nhóm (cùng Sierra) — nhưng flatness của họ ở *độ ngầm*: instructions tới iteratively, không monolithic prompt, cũng không DAG cứng.
- **(f) Tenancy:** per-brand; Simulations = mock-persona conversation tests pre/post deploy.

---

## 2. Canonical frontier stack — mẫu hội tụ

Từ 10 product audit, stack "tối thiểu đủ" mà frontier thực sự build:

| # | Thành phần | Hiện thực phổ biến | Ai điển hình |
|---|---|---|---|
| F1 | **Single agent loop** (model + tools + context) | LLM-in-while-loop; subagents chỉ là context-isolating tool calls | Tất cả |
| F2 | **Isolated execution env per task** | VM/container/sandbox per session; two-phase (setup có secrets → run sạch/offline) | Codex, Claude web, Manus, Devin |
| F3 | **State = files + append-only transcript** | filesystem-as-context; transcript persist = observability + replay; restorable compression | Manus, Claude, Devin, Decagon |
| F4 | **Policy enforced tại action boundary** | OS sandbox (fs+net) + approval modes + thin credential proxy; guardrails in-code | Codex, Claude, Sierra, Decagon |
| F5 | **Domain knowledge = context files/config** | AGENTS.md, CLAUDE.md, skills/, playbooks, AOPs — versioned, không service | Tất cả |
| F6 | (optional) **Model routing + subagent fan-out** | thin router in-harness; fan-out cho parallel-context/verify, writes single-threaded | Genspark, Sierra, Anthropic Research, Manus WR |
| F7 | (optional, CX-style) **Procedure/skill layer** | natural-language procedures compiled → iterative instruction injection vào F1 | Sierra, Decagon |

**Điều quan trọng: không ai trong số này là "service".** F4 là middleware/proxy; F5 là files; F6 là router module; F7 là compiler→instructions. Frontiers tối ưu số service boundary tối thiểu vì mỗi boundary là deployment+debugging cost — đúng tinh thần "shared `ocp-core` chỉ khi có 2 consumers" của EWCP.

## 3. Cái frontiers cố ý KHÔNG build (the "flat list")

. **Không plan layer/service.** Plan = file trong context (Manus `todo.md` recitation, Claude plan mode, Devin plan in-context). Planning là content, không phải subsystem.
. **Không DAG/workflow engine ở intent layer.** Workflow tồn tại dưới 2 dạng duy nhất: (a) compiled → instructions nhét vào loop (Decagon AOP, Sierra skills); (b) deterministic pipeline tách riêng cho known-good flows (Genspark khuyên giữ 80% workflow của enterprise).
. **Không separate state/attestation service.** State = transcript + files; observability = replay transcript (Devin timeline, Decagon Trace View, Sierra Experience Manager).
. **Không capability-lease minting service.** Enforcement = OS sandbox + approval middleware + **thin credential proxy ở boundary** (Claude Code git proxy: token thật không vào sandbox, proxy validate branch/repo rồi attach token). Cùng chức năng EWCP CapabilityGateway nhưng form nhẹ hơn nhiều.
. **Không outcome/task registry service.** "Registry" tồn tại dưới dạng config/files (`agents/*.md`, skills dir, playbook store) — không ai dựng service có API riêng cho nó.
. **Không orchestrator cho writes.** Cognition: writes single-threaded; parallel agents = read/search/review. Anthropic Research: subagents = compression. Manus WR: per-item isolation.
. **Không dynamic tool loading.** Manus chứng minh ngược: tool defs stable + logit masking > RAG-tool-selection (KV-cache + model confusion).
. **Không semantic-search-first memory.** Anthropic khuyên agentic search (grep/tail/filesystem) trước, semantic search chỉ khi cần tốc độ.

## 4. EWCP layers → frontier practice (verdict map)

| EWCP | Frontier analog | Verdict |
|---|---|---|
| L0 Task Intake / TaskRequest | API/intake thin layer (all) | ✅ Aligned, giữ thin |
| L1 OutcomeRegistry | skills/AOP/playbook registry — **as config/files** | ⚠️ Concept aligned; **đừng build thành service** — registry = bảng/file validate tại boundary là đủ |
| L2 Kernel (WorkRun/Attempt/Deliverable) | run state trong harness + persisted transcript | ✅ Aligned; frontiers gọi đây là "run state", EWCP nặng hơn vì outcome là product — chấp nhận được |
| L2a VerificationManifest | **không có frontier analog** | 🔶 Frontier-skip nhưng đây là moat EWCP; keep as **sealed artifact kernel phát ra**, không phải ManifestService riêng |
| L2b Action Plane (proposal→approval→exec) | approval modes + deterministic guardrails in action path (Codex, Claude, Sierra, Decagon) | ✅ Aligned — mọi frontier wire approval vào đúng chỗ này |
| L3 CapabilityGateway | OS sandbox + approval middleware + credential proxy (Claude git proxy) | ✅ Concept là frontier practice; ⚠️ form: frontiers dùng thin proxy, không lease-mint machinery — giữ lease/grant nội bộ, đừng nâng thành subsystem lớn trước khi có ≥2 credential consumers |
| L4 ExecutionStrategy | agency dial per task (Sierra), workflow-vs-agent split (Genspark 80/20) | ✅ Aligned — TaskMode = same idea |
| L5 FoundationPort | adapter seam (Agent SDK client, MCP) | ✅ Aligned, pulled-by-need đúng chuẩn |
| L6 Substrate | runtime pulled khi cần | ✅ Aligned |
| **LLMGateway (seam hiện tại)** | in-harness model routing + failover (Sierra constellation, Genspark MoA); usage metering (Devin ACU) | ⚠️ Aligned nếu giữ **in-process thin client** (như `llm_gateway.py` hiện tại); không ai chạy LiteLLM *sidecar* — chỉ graft sidecar khi multi-provider thật sự vào prod `[suy luận]` |
| **domain packs (docs/brain, outcome packages)** | AGENTS.md/CLAUDE.md/skills/AOPs/playbooks | ✅✅ Strongest alignment — đây là *the* pattern chung nhất; giữ nguyên |
| **sidecar graft** | không phổ biến; gần nhất = Anthropic *credential proxy* (thin, 1 purpose) | 🔶 Extra-weight candidate; chỉ biện minh được nếu cần audit+credential isolation cho multi-provider mà kernel không tự làm được `[suy luận]` |
| **separate manifest service** | **không ai có** | 🔴 Biggest divergence — frontiers emit trace/artifact, không dựng service. EWCP cần manifest (moat) nhưng nên là data object + CAS blob, không phải service boundary. Đúng với quyết định hiện tại (manifest = sealed record trong kernel) — giữ nó ở đó |

## 5. Minimal sufficient stack cho một execution agent (benchmark)

Theo frontier evidence, EWCP chỉ cần vật lý ~4-5 thứ:

```
intake (thin) → agent loop (LLM + tools + context files)
                     │  policy middleware tại mỗi action (sandbox+approval+budget)
                     ▼
        per-task isolated env (VM/dir sandbox) + filesystem-as-state
                     │
        persisted transcript + artifact CAS → manifest sealed ở close (artifact, không service)
                     │
        domain packs = files trong repo/outcome dir, load vào context
```

Quy tắc chuyển đổi từ 7-layer thesis: **mọi layer chỉ được tách thành module riêng khi có ≥2 consumers thật; chỉ thành *service* khi có deployment-boundary thật** (khác trust zone, khác machine). Nếu không → nó là file/class trong kernel.

## 6. Caveats / evidence quality

- Sierra, Decagon, Genspark, Cognosys internals chỉ có ở mức marketing/eng blog — phần "[suy luận]" đã gắn nhãn; không verify được chi tiết state model.
- OpenAI/Anthropic/Cognition public docs/engineering blogs khá đầy đủ và trustworthy nhất trong nhóm.
- "Vendor claim" áp cho mọi số liệu tự báo cáo (Genspark MoA quality, Sierra 15+ models, Cognition "2 bugs/PR").
- Không có nguồn public nào cho thấy frontier nào build attestation/outcome-verification layer → "EWCP is unique here" là kết luận *absence-of-evidence*, có thể tồn tại internal mà không public.

## 7. Nguồn chính

- Manus: https://manus.im/en/blog/Context-Engineering-for-AI-Agents-Lessons-from-Building-Manus · https://manus.im/blog/introducing-wide-research
- Cognition: https://cognition.com/blog/multi-agents-working · https://docs.devin.ai/onboard-devin/environment · https://docs.devin.ai/product-guides/creating-playbooks
- Anthropic: https://www.anthropic.com/engineering/building-effective-agents · https://www.anthropic.com/engineering/multi-agent-research-system · https://www.anthropic.com/engineering/claude-code-sandboxing · https://claude.com/blog/building-agents-with-the-claude-agent-sdk · https://code.claude.com/docs/en/sub-agents · https://code.claude.com/docs/en/claude-directory · https://code.claude.com/docs/en/cloud-environments
- OpenAI: https://openai.com/index/introducing-chatgpt-agent · https://openai.com/index/building-chatgpt-atlas/ · https://developers.openai.com/api/docs/guides/agents/sandboxes · https://developers.openai.com/api/docs/guides/agents/running-agents · https://developers.openai.com/codex/agent-approvals-security.md · https://developers.openai.com/codex/guides/agents-md · https://help.openai.com/en/articles/20001545-using-codex-cloud · https://help.openai.com/en/articles/12628199
- Genspark: https://www.genspark.ai/blog/genspark-less-control-more-tools · https://www.genspark.ai/blog/genspark-mixture-of-agents
- Sierra: https://sierra.ai/blog/agent-development-life-cycle · https://sierra.ai/blog/constellation-of-models
- Decagon: https://decagon.ai/blog/why-we-built-aop · https://decagon.ai/blog/decagon-trace-view · https://decagon.ai/blog/decagon-simulations · https://decagon.ai/blog/from-sops-to-agent-operating-procedures
- Cognosys: https://www.cognosys.ai/ · https://www.latestly.ai/p/how-cognosys-is-building-the-operating-system-for-autonomous-ai-agents
