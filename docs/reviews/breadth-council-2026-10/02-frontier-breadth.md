# Frontier agents tạo cảm giác "đủ rộng" như thế nào — research cho EWCP council

> Câu hỏi của founder: product chỉ có vài tính năng để chọn → "chưa đủ để dùng". Nghiên cứu này bóc cơ chế breadth của Devin, Genspark, Manus, ChatGPT agent, Gemini, Copilot — và map sang EWCP (2 packs: invoice_recon, dossier_check; deer-flow shell).

## Breadth mechanisms từng product

### 1. Devin — một hộp chat, bề mặt là integrations + VM thật

Devin không có "menu tính năng". Một session = một prompt free-form + một VM thật (shell, browser, editor). Cảm giác rộng đến từ 4 lớp:

- **Surface breadth, không phải feature breadth**: cùng một agent được gọi từ web app, Slack (`@Devin` + bang commands `!ask`, `!deep`, `!fast`, `!ultra`), Linear/Jira tickets, API, schedules. User cảm thấy "Devin ở khắp nơi" dù capability lõi không đổi. [Source: docs.devin.ai/integrations/overview, /integrations/slack]
- **Playbooks**: thủ tục tái dùng được — nhưng quan trọng là chúng được *distill từ session thành công*, không phải catalog viết sẵn. Docs nói thẳng: "share session links and describe the playbook you want — Devin analyzes the sessions and produces a structured playbook". Breadth tự mọc từ work thật. [docs.devin.ai/work-with-devin/advanced-capabilities]
- **Orchestration**: một session fan-out thành managed child sessions, mỗi cái một VM riêng. Một prompt → đội agent.
- **MCP + Secrets**: mỗi MCP server/connect thêm nguồn dữ liệu thật → capability nhân lên mà không cần build feature mới.
- "Explore Advanced Capabilities" page = prompt templates, tức discovery qua ví dụ chạy được, không qua mô tả tính năng.

**Cơ chế cốt lõi**: free-form intent là entry duy nhất; độ rộng = (số bề mặt gọi được) × (tools/data thật trong VM) × (playbook distill từ run thật).

### 2. Genspark — "Less Control, More Tools" + combinatorial breadth

Genspark là case rõ nhất về breadth-as-architecture. CTO Kay Zhu phát biểu tại VentureBeat Transform 2025 (blog genspark.ai/blog/genspark-less-control-more-tools):

- **Bỏ hết hardwired workflow**: "we've discarded all hardwired workflow infrastructure and fully embraced the agentic engine". Lý do: workflow gãy ở edge case, lỗi cộng dồn; agent recover được.
- **80+ specialized tools + 10+ premium datasets + 9-model mixture-of-agents**. Quote quan trọng: *"each new tool doesn't just add one capability — it creates exponential combinations with every existing tool. With 80 tools, you're not looking at 80 capabilities, you're looking at tens of thousands of potential combinations."* — Cảm giác rộng = **số tổ hợp**, không phải số item trong menu.
- **"Features as tools, not destinations"** (blog genspark-multiagent-orchestration): mỗi feature mới (AI Slides, AI Sheets, Call for Me, Download Agent...) không phải product riêng user phải học — nó thành tool mà Super Agent tự chọn. Lead agent còn instantiate ephemeral sub-agent bằng YAML config on-the-fly.
- **Skills**: "teach once → save as skill → run anytime, share with team" + official skills library. Lại là distillation loop.
- **Enterprise framing của Kay (rất liên quan EWCP)**: giữ rigid workflows cho 80% việc chúng làm tốt, route 20% edge case sang agent — "watch as that 20% grows steadily larger". Tức bounded và free-form không loại trừ nhau mà phân tầng theo độ khó.
- Launch strategy: 8 "products" trong 10 tuần nhưng tất cả là tool của một agent → PR rầm rộ, architecture thống nhất.

### 3. Manus — proof gallery là breadth engine

- **Use-case gallery với replay thật**: manus.im/usecase-official-collection + community gallery awesome.manus.space (278 use cases), mỗi cái là *step-by-step replay* của một run thật, share được (manus.im/share/...). Đây là cơ chế breadth mạnh nhất của Manus: user không đọc feature list — user *xem agent làm việc*. Một replay = bằng chứng capability, không phải claim.
- **Projects**: persistent workspace với master instruction + knowledge base → recurring workflow không cần setup lại.
- **Agent Skills**: nói "package this workflow as a skill" → Manus tự sinh SKILL.md + scripts, trigger bằng /SKILL_NAME. Chuẩn distillation.
- **Wide Research**: feature fan-out một câu hỏi thành nhiều sub-agent research song song (250 researchers, 100 sneaker models...) — breadth theo chiều scale, có docs với replay link từng example.
- **Sandbox VM thật** (Ubuntu filesystem, browser, shell) — "we read SKILL.md, execute Python/Bash" — giống Devin: rộng vì môi trường general, không vì menu.
- Solutions pages theo role (Product, Marketing...) — packaging theo persona, không theo feature.

### 4. ChatGPT agent / OpenAI — free-form + connectors + thời gian

- **Agent mode** = một composer free-form, toolset: visual browser + code interpreter + terminal + apps/connectors. User nhận xác nhận trước các action nhạy cảm (governance ở tầng action, không ở tầng intent). [help.openai.com/articles/11752874]
- **Scheduled + event-triggered tasks**: task lặp daily/weekly/monthly hoặc trigger từ Gmail/Slack/GitHub events, quản lý ở chatgpt.com/schedules. Breadth theo **chiều thời gian** — agent làm việc khi user vắng mặt, cảm giác năng lực lớn hơn feature list nhiều. [learn.chatgpt.com/docs/automations]
- **Connectors/apps directory + Skills**: mỗi connector = một tập intent mới khả thi. Skills + scheduled tasks kết hợp được ("combine scheduled tasks with skills").
- **Prompt library làm onboarding**: Academy/learn.chatgpt.com có "Try it" prompts mở thẳng vào product — teaching breadth bằng ví dụ runnable, không phải tour UI.
- GPTs store (trước đây) và giờ là apps = marketplace layer khi cần scale cộng đồng.

### 5. Google Gemini — Gems + surface vào Workspace

- **Gems**: pre-made Gems + custom Gems (saved instructions + files đính kèm). Bản chất = scoped persona/playbook do user hoặc Google tạo. "Gems from Google Labs" (Opal) đi xa hơn: mini-app có UI riêng, orchestrate nhiều model (image/video/music/text), remix được, share được — template → app thật. [gemini.google/sl/overview/gems, support.google.com/gemini/answer/16802014]
- **Deep Research** là một mode riêng với plan tạo trước (user edit plan được) + chọn sources (Search/Gmail/Drive) — governance nhẹ ở plan level.
- **Surface breadth**: Gemini sống trong Docs/Sheets/Gmail/Meet — mỗi app là một entry point với suggested prompts riêng. Cùng một engine, N ngữ cảnh.

### 6. Microsoft Copilot — catalog thật nhất, nhưng catalog = template cài được

- **Agent Store**: hub curated — agents từ Microsoft + partners + org nội bộ, install thẳng trong M365 Copilot/Teams/Outlook/Word/Excel. [learn.microsoft.com/microsoft-365/copilot/copilot-agent-store]
- **Agent Library (Copilot Agent Kit)**: catalog prebuilt agent templates — Status Update Agent, SME Finder, Project Delta Digest... — *install vào environment rồi customize* topics/knowledge/actions. Khác với catalog giả: mỗi template là artifact chạy được, có setup instructions. [learn.microsoft.com/microsoft-copilot-studio/guidance/kit-agent-library]
- **Declarative agents**: scope agent theo business scenario nhưng chạy trên cùng orchestrator/model của M365 Copilot + enterprise data (SharePoint/OneDrive/connectors); có conversation starters sẵn. SharePoint site tự động có "ready-made agent" scoped theo content site.
- **Agent Builder**: tạo agent bằng natural language → distillation loop lại xuất hiện.
- **Prompt gallery/recommended prompts**: docs prompt theo scenario per app (Outlook/Teams/Word/Excel/PPT) — teaching breadth như ChatGPT.

## Pattern chung

**Entry point: 100% free-form.** Cả 6 product đều dùng một hộp chat/composer nhận intent tự do. Không cái nào lead bằng menu tính năng. Bounded artifacts (packs, templates, agents) là *output của hệ thống*, không phải entry của user.

**Tỉ lệ free-form vs governed pack**: ~90/10 ở entry, nhưng governance xuất hiện ở 3 tầng khác chứ không ở tầng intent:

1. **Approval tầng action** (ChatGPT agent pause-for-confirmation, Devin secrets/permissions) — user giữ control mà intent vẫn free.
2. **Scope tầng agent** (Copilot declarative agents, Gems) — bounded persona/knowledge cho business scenario lặp lại.
3. **Distill tầng workflow** (Devin playbooks, Genspark/Manus skills, Copilot templates) — sau khi free-form run thành công, đóng gói thành bounded, repeatable. Bounded = kết quả của quan sát, không phải điểm khởi đầu.

Genspark's Kay nói rõ tỉ lệ vận hành: workflows cho 80% việc đã tốt, agent cho 20% edge case — và 20% đó lớn dần theo expectation. [vendor claim, nhưng consistent với cấu trúc quan sát được]

**5 cấu trúc breadth thật (không phải catalog giả)** xuất hiện lặp lại:

| Cơ chế | Ai dùng | Bản chất |
|---|---|---|
| Combinatorial tools | Genspark (80+ tools), Devin (VM+MCP) | Mỗi tool compose được → breadth = số tổ hợp, message là combos không phải count |
| Proof gallery / replay | Manus (278 replays), Genspark demo culture | Artifact+trace thật là bằng chứng; 5 replay thật > 50 card giả |
| Runnable prompt starters | ChatGPT "Try it", Copilot conversation starters, Genspark help examples | Discovery qua ví dụ chạy được — cheap, honest, teachable |
| Connectors/integrations | Tất cả | Mỗi connector nhân tập intent khả thi mà không build feature |
| Distillation loop | Devin playbooks, Genspark/Manus skills, Copilot Agent Builder, Gems | Run thật → artifact tái dùng được; product tự rộng ra theo usage |
| Time/surface dimension | ChatGPT schedules+triggers, Devin Slack/schedules | Agent làm khi user vắng mặt + callable từ nhiều nơi = rộng theo trục khác hẳn feature |

**Trả lời câu hỏi trọng tâm — khi capability thật còn ít, frontier làm gì để không mỏng?**

1. **Không show catalog — show proof.** Manus có 278 replay, nhưng cơ chế work kể cả với 5. EWCP có manifest seal → replay của pack run là *audit-grade proof*, mạnh hơn replay của Manus về mặt evidence. Đây là tài sản breadth riêng mà consumer agents không có.
2. **Đếm tổ hợp, không đếm item.** Genspark không nói "80 tools" cho user — họ demo chuỗi compose (research → slides → call). Với 2 packs, EWCP phải show pack × data source × output format × trigger combos (invoice_recon × email-intake × Excel out × weekly schedule = một "việc" rõ cho user).
3. **Connectors là breadth thật rẻ nhất.** Mỗi nguồn intake (email, Drive, Zalo webhook, folder watch) nhân số task khả thi mà kernel không đổi.
4. **Để product tự mọc: distillation loop.** "Save this run as a pack" — founder/early user tạo pack mới từ run thành công. Thin day-1 là honest nếu day-30 user thấy gallery tự lớn lên từ work của mình.
5. **Breadth theo trục thời gian và bề mặt.** Scheduled pack runs + Slack/Zalo/email trigger làm 2 packs cảm giác "đang làm việc khắp nơi" thay vì 2 nút bấm.
6. **Free-form lane giải quyết "chỉ có vài thứ để chọn".** Menu mỏng chỉ đau khi nó là entry duy nhất. Frontier giải bằng cách làm intent box là entry chính; packs là accelerator được suggest, không phải lựa chọn bắt buộc.

## Map vào EWCP

EWCP hiện: kernel (decide, manifest seal), 2 packs, deer-flow shell. Theo pattern trên:

1. **Entry = free-form TaskRequest, không phải pack picker.** Pack picker là secondary ("gợi ý pack phù hợp"). Giống Devin: một intent box → kernel route sang pack (bounded, audited) hoặc general lane. "Chỉ có vài tính năng để chọn" là triệu chứng của menu-first UI — chữa bằng intent-first, không bằng thêm card.
2. **Manifest seal = replay engine bản địa.** Manus replay chỉ là video/log; EWCP WorkRun có sealed attestation. Build "proof gallery": mỗi pack run render thành card có input → findings → verdict → sealed manifest, share được link. Đây là breadth mechanism duy nhất mà EWCP mạnh hơn cả frontier (vì proof có chữ ký, không phải recording).
3. **Distillation: TaskRun → draft pack.** Sau run thành công, kernel (hoặc founder) đóng gói: name, input contract, verification manifest, sample fixture. Copilot Agent Builder + Manus "package as skill" đều làm đúng điều này. Pack gallery mọc từ run thật → không catalog giả.
4. **Breadth = combos, công khai cấu trúc.** Publish capability matrix: pack × intake channel × output × schedule. 2 packs × 4 intake × 3 output × schedule = vài chục "việc cụ thể" nói được bằng tiếng Việt ("mỗi thứ 2, gom hoá đơn từ email vào Excel đối chiếu") — đó là catalog thật vì mỗi cell chạy được.
5. **Connectors/intake trước, packs sau.** Đường nhanh nhất tới cảm giác rộng cho doanh nghiệp VN: email (hoá đơn đỏ về qua email), folder watch, Zalo/webhook. Mỗi intake là breadth thật, kernel không cần pack mới.
6. **Surface: scheduler + chat channels.** Pack chạy định kỳ + trigger từ email/chat (ChatGPT scheduled tasks + Devin Slack pattern) — pack trở thành "nhân viên làm việc lúc bạn ngủ", không phải nút trên dashboard.
7. **Tỉ lệ khuyến nghị**: governed packs cho flows chạm tiền/cần audit (đúng moat của EWCP — 80% enterprise value theo framing của Kay nằm ở chỗ bounded + verified), general lane free-form cho phần còn lại nhưng *vẫn có manifest*. Điểm khác biệt chiến lược: frontier chỉ govern ở approval layer; EWCP govern ở outcome verification → pack chạy được chứng minh, không chỉ chạy xong.

**Rủi ro cần nói thẳng** [suy luận]: frontier kéo được combinatorial breadth vì tool execution không cần verify — Genspark slide xấu vẫn "xong". EWCP packs có verification manifest nên mỗi pack mới tốn chi phí spec + oracle; mọc gallery sẽ chậm hơn Manus. Chấp nhận điều đó: breadth của EWCP nông hơn nhưng mỗi item sâu hơn (proof), và chiến lược combo + intake + schedule vẫn cho perceived breadth mà không cần nhiều pack.

## Sources

- https://www.genspark.ai/blog/genspark-less-control-more-tools — keynote CTO: "Less Control More Tools", 80+ tools, 9 models, 80/20 enterprise framing, tools network effects
- https://www.genspark.ai/blog/genspark-multiagent-orchestration — "features as tools, not destinations", ephemeral YAML agents
- https://www.genspark.ai/helpcenter/super-agent — skills library, parallel tasks, sandbox, example prompts
- https://www.genspark.ai/blog/genspark-super-agent — mixture-of-agents launch post
- https://manus.im/usecase-official-collection — official replay gallery
- https://awesome.manus.space — community use-case gallery (278 use cases)
- https://www.manus.im/docs/features/projects — Projects: persistent workspace + master instruction
- https://manus.im/features/agent-skills — "package this workflow as a skill", SKILL.md execution
- https://www.manus.im/docs/features/wide-research — fan-out research + per-example replay links
- https://www.manus.im/tools — "delivers work" positioning, sandbox
- https://help.openai.com/en/articles/11752874-chatgpt-agen — ChatGPT agent toolset (browser/code interpreter/terminal/apps)
- https://learn.chatgpt.com/docs/automations — scheduled + event-triggered tasks, skills combination
- https://learn.chatgpt.com/training/walkthroughs/getting-started — Chat vs Work, "Try it" runnable prompts
- https://docs.devin.ai/integrations/overview — integrations/MCP/secrets surfaces
- https://docs.devin.ai/integrations/slack — @Devin, bang commands, !ask/!deep modes
- https://docs.devin.ai/work-with-devin/advanced-capabilities — playbooks distilled from sessions, child orchestration, schedules
- https://learn.microsoft.com/en-us/microsoft-365/copilot/copilot-agent-store — Agent Store curated ecosystem
- https://learn.microsoft.com/en-us/microsoft-copilot-studio/guidance/kit-agent-library-templates-overview — prebuilt agent templates list
- https://learn.microsoft.com/en-us/microsoft-copilot-studio/guidance/kit-agent-library — Agent Library install/customize flow
- https://learn.microsoft.com/en-us/microsoft-365/copilot/extensibility/overview-declarative-agent — declarative agents, conversation starters, SharePoint ready-made agents
- https://learn.microsoft.com/en-us/microsoft-365/copilot/extensibility/agent-builder-build-agents — natural-language agent authoring
- https://gemini.google/sl/overview/gems/ — Gems pre-made + custom
- https://support.google.com/gemini/answer/16802014 — Gems from Google Labs (Opal mini-apps, remix/share)
- https://support.google.com/gemini/answer/15719111 — Deep Research plan-edit + source selection
