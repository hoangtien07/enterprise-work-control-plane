# Platform/Super-app patterns: "chat front-door → spawned apps/studios"

Bối cảnh: EWCP đang chọn giữa (a) super-app platform, (b) single vertical studio, (c) chat-hub điều phối ecosystem. Report này mổ xẻ 9 nền tảng theo 4 câu hỏi: ranh giới studio là gì, context handoff ra sao, ai build studio, lợi thế/rủi ro của platform model.

**Verdict trước (chi tiết ở §5):** cho startup 1-outcome, super-app *frame* là sớm — nhưng *kiến trúc* nên platform-shaped từ ngày 1. Mọi platform thắng đều có distribution + tài sản chung (identity/data/thanh toán) **trước** khi có lớp app; mọi platform thua đều build store trước khi có demand. Minimum viable platform = shared data plane + 1 invocation contract + scoped execution — không phải marketplace.

---

## 1. Taxonomy: 5 tầng "studio"

| Tầng | Ranh giới studio | Ví dụ | Độ sâu moat |
|---|---|---|---|
| **T1 — Mode/persona** | Bundle instructions + knowledge, cùng 1 chat runtime | ChatGPT custom GPTs, Gemini Gems, Copilot declarative agents | ~0 (chỉ là prompt + files) |
| **T2 — Spawned surface** | Object có vòng đời riêng (doc/canvas/artifact), spawn từ chat, share state với chat | ChatGPT Canvas, Claude Artifacts, Copilot Pages, Gemini Canvas | Trung: durable state + collab |
| **T3 — Embedded app** | UI runtime nhúng trong chat (iframe/widget), expose tools qua protocol | ChatGPT Apps SDK widgets, MCP Apps, Slack modals, Teams tabs | Cao hơn: real UI + OAuth identity |
| **T4 — Connector/capability** | Không UI riêng; mở rộng reach của agent (data/actions) qua tool scope + auth | MCP connectors, Gemini Workspace apps, Copilot plugins/connectors | Cao khi data độc quyền; thấp khi chỉ là API wrapper |
| **T5 — Full runtime/app riêng** | Sandbox runtime + data scope riêng, launch từ host app | WeChat Mini Programs, Zalo Mini App, Odoo modules, Dify apps | Cao nhất — nhưng đắt nhất để build |

Insight chính: **T1 thất bại gần như chắc chắn vì không có moat** (GPT Store là case điển hình). T5 thắng lớn nhưng chỉ sau khi host app đã có distribution. T2/T3 là "sweet spot" hiện tại: đủ sâu để làm việc thật, đủ nông để ship nhanh. [suy luận — xem evidence §4]

---

## 2. Từng nền tảng

### 2.1 Google Gemini — "calls out app con" theo đúng nghĩa đen

- **(a) Boundary:** nhiều tầng chồng nhau. (i) *Workspace apps* (Gmail/Drive/Calendar/Keep/Tasks + Maps/YouTube) = T4 connector — không phải app riêng, là data scope admin-gated ([support.google.com/a/answer/15293691](https://support.google.com/a/answer/15293691)). (ii) *Gems* = T1 persona + knowledge files từ Drive, sync web↔mobile↔Workspace side panel ([support.google.com/gemini/answer/15146780](https://support.google.com/gemini/answer/15146780)). (iii) *Gems from Labs (Opal)* = mini-app = chuỗi workflow step, "Start app" chạy như app riêng — T2/T3 lai ([support.google.com/gemini/answer/16802014](https://support.google.com/gemini/answer/16802014)). (iv) *Canvas* = T2 spawned surface gen code/apps/infographic ([gemini.google/overview/canvas](https://gemini.google/overview/canvas/)). (v) *AI Studio Build mode* = T5 thật — full-stack web app hoặc Android app từ prompt, deploy được ([ai.google.dev/gemini-api/docs/aistudio-build-mode](https://ai.google.dev/gemini-api/docs/aistudio-build-mode)).
- **(b) Handoff:** Workspace apps = retrieval per-user qua Google permission model (Gemini "inherits" quyền user trên từng file). Gems = knowledge files attach vào instruction. Opal apps = NL description → workflow steps. Điểm mạnh Google: identity + data đã có sẵn trong account — handoff là *authorization*, không phải *data transfer*.
- **(c) Ai build:** Google build các surface (Canvas, Opal runtime); user build Gems/Opal mini-apps; chưa có third-party marketplace thật cho Gems (Gems chỉ share link, không có revenue model).
- **(d) Lợi thế/rủi ro:** lợi thế = Workspace data + distribution sẵn có — Gemini không cần ecosystem mới, nó mount lên data cũ. Rủi ro: tầng chồng tầng (Gems vs Gems-from-Labs vs Canvas vs AI Studio) — ngay cả Google cũng feature-sprawl; "classic Gems" không convert sang Labs Gems ([help doc xác nhận](https://support.google.com/gemini/answer/16802014)).

### 2.2 ChatGPT — 3 thế hệ boundary, cho thấy đường tiến hóa

- **(a) Boundary:** (i) *Custom GPTs* (Nov 2023) = T1 thuần: instructions + knowledge + actions(API calls). (ii) *Canvas* (Oct 2024) = T2: window riêng cạnh chat, doc state, inline edit, tự mở khi detect task cần ([openai.com/index/introducing-canvas](https://openai.com/index/introducing-canvas/)). (iii) *Apps in ChatGPT / Apps SDK* (Oct 2025) = T3 thật: MCP server + web component render trong iframe trong chat; gọi bằng tên ("Spotify, make a playlist...") hoặc ChatGPT tự suggest theo context ([openai.com/index/introducing-apps-in-chatgpt](https://openai.com/index/introducing-apps-in-chatgpt/)).
- **(b) Handoff:** Apps SDK chạy trên MCP — app khai tools, ChatGPT (model) quyết định call; UI widget nhận structured content qua `tool-result` notifications trên postMessage bridge; lần đầu dùng app → OAuth connect prompt, user biết data nào share ([developers.openai.com/apps-sdk/quickstart](https://developers.openai.com/apps-sdk/quickstart)). Canvas handoff = serialize working doc vào object riêng rồi edit cùng nhau.
- **(c) Ai build:** GPTs = user (no-code) → thất bại monetization. Apps SDK = third-party partners/devs, targeting "800M users" [vendor claim].
- **(d) Evidence đắt giá:** GPT Store là case "shallow shell" sách giáo khoa — WIRED (Oct 2024): revenue sharing chỉ cho invite-only pilot, analytics thiếu, devs ngoài US không eligible ([wired.com/story/openai-gpt-store](https://www.wired.com/story/openai-gpt-store/)); phân tích độc lập: barrier quá thấp → amateur GPTs không moat, pro GPTs bị giới hạn bởi chat UI nên redirect ra web ngoài ([sallysliu.substack.com](https://sallysliu.substack.com/p/why-openais-gpt-store-failed-to-gain-traction-7783972a5f90)). Bài học: OpenAI phải đi từ T1 → T2 → T3 để fix đúng 2 lỗi đó: thêm surface riêng (Canvas) rồi thêm real app runtime (Apps SDK).

### 2.3 Claude — artifacts + connectors + Cowork (agentic workspace)

- **(a) Boundary:** (i) *Artifacts* = T2: object riêng, save/share, có thể dùng connected apps — artifact share dùng **quyền của người xem**, không phải người tạo ([support.claude.com/en/articles/14729249](https://support.claude.com/en/articles/14729249-use-artifacts-in-claude-cowork)). (ii) *Connectors/MCP* = T4: remote MCP servers, Connectors Directory (verified + community) ([claude.com/docs/connectors/overview](https://claude.com/docs/connectors/overview)). (iii) *MCP Apps* = T3: server render interactive UI (charts/maps/forms) trong chat — cùng standard với Apps SDK của OpenAI. (iv) *Cowork* = runtime mode riêng: Claude đọc/edit/tạo files trong folders user chỉ định, chạy tasks multi-step, cloud tiếp tục khi máy tắt ([claude.com/product/cowork](https://claude.com/product/cowork)). (v) *Plugins* = bundle MCP+Skills+commands+subagents.
- **(b) Handoff:** connectors inherit per-user permissions từ service gốc (không access file thì Claude cũng không); Cowork handoff = permission scope theo folder + tools được chọn — **filesystem scope là boundary**, đúng tinh thần CapabilityLease.
- **(c) Ai build:** Anthropic build Cowork/artifacts runtime; devs build connectors/plugins; directory mở cho third-party.
- **(d) Data point quan trọng cho EWCP:** Cowork launch như mode riêng (Jan 2026) rồi **merge ngược về 1 front door** — "Claude decides whether that's a quick answer or a task" ([help center](https://support.claude.com/en/articles/13345190-get-started-with-claude-cowork)). Ngay cả Anthropic cũng kết luận: front door phải unified, "studio" chỉ là execution mode bên trong — không phải sản phẩm riêng.

### 2.4 Microsoft Copilot — agents là scoped Copilot, không phải app riêng

- **(a) Boundary:** (i) *Declarative agents* = T1+: chạy **cùng orchestrator, foundation model, UI** của M365 Copilot, chỉ scope instructions/actions/knowledge ([learn.microsoft.com/.../overview-declarative-agent](https://learn.microsoft.com/en-us/microsoft-365/copilot/extensibility/overview-declarative-agent)). (ii) *Copilot Studio agents* = 3 harness: GitHub Copilot harness (reasoning), standard harness (rule-based), Copilot chat harness ([learn.microsoft.com/microsoft-copilot-studio/agents-overview](https://learn.microsoft.com/en-us/microsoft-copilot-studio/agents-overview)). (iii) *Copilot Pages* = T2: durable canvas cạnh chat, share cho team — colleagues edit không cần chat gốc; export Word/PowerPoint ([support.microsoft.com](https://support.microsoft.com/en-US/Microsoft-365-Copilot/how-microsoft-365-copilot-pages-works)).
- **(b) Handoff:** enterprise data qua Graph connectors/SharePoint/OneDrive; agents kế thừa data protections + admin visibility của M365; distribution qua admin center (tenant-gated, không phải open marketplace).
- **(c) Ai build:** enterprise devs/IT (Copilot Studio), ISVs qua unified app manifest.
- **(d) Lợi thế/rủi ro:** model này là "agent = policy-scoped view của cùng 1 copilot" — gần nhất với EWCP. Lợi thế: governance kế thừa miễn phí. Rủi ro: mọi agent nông đều chết — chỉ đáng build agent khi nó mang data/workflow riêng của tenant.

### 2.5 Slack / Teams — chat là host, app là utility không phải vertical

- **(a) Boundary:** Slack app = bundle capabilities (bots, slash commands, shortcuts, modals, events, Workflow Builder) install theo workspace — T3/T4 lai ([docs.slack.dev/concepts/overview](https://docs.slack.dev/concepts/overview)). Teams = unified M365 manifest: 1 package = tab + bot + message extension + Copilot agent + Office add-in, chạy cross-Teams/Outlook/M365 ([learn.microsoft.com/.../m365-apps/overview](https://learn.microsoft.com/en-us/microsoftteams/platform/m365-apps/overview)).
- **(b) Handoff:** OAuth per-workspace + scopes; context = channel/message/user gửi qua events; tab iframe nhận Teams context qua TeamsJS SDK + SSO.
- **(c) Ai build:** ai cũng được; Marketplace curated (review security/UX trước khi list). Số liệu: 2500+ apps, 52 apps/enterprise customer trung bình [vendor claim — docs.slack.dev/slack-marketplace].
- **(d) Bài học:** Slack/Teams apps thắng ở *utility lót đường* (notifications, approvals, shortcuts) — không có Slack app nào thay thế vertical SaaS. Chat-platform apps là **điểm chạm**, không phải **điểm đến**. EWCP muốn studio là điểm đến → Slack model không đủ, chỉ mượn được phần connector/notify.

### 2.6 WeChat Mini Programs — super-app thắng duy nhất ở scale

- **(a) Boundary:** T5 thật — sandboxed runtime riêng trong WeChat, lifecycle riêng, >1.33M mini-apps đã index ([NSF measurement study](https://par.nsf.gov/biblio/10290097-measurement-study-wechat-mini-apps)).
- **(b) Handoff:** launch qua scan/search/share/deep-link với scene params; identity = wx.login → openid; thanh toán = WeChat Pay — **handoff = identity + payment + launch params**, không copy data.
- **(c) Ai build:** ecosystem thật — 8,200 service providers đã launch 630k mini programs tính tới 2019 ([Tencent](https://www.tencent.com/index.php/en-us/articles/2200910.html)); >1M developers.
- **(d) Scale:** 949M MAU mini-programs (Oct 2024, QuestMobile), ~70 lần/tháng/user, 1.7h/tháng; GMV >¥2 nghìn tỷ/quý Q3 2024 ([ciw.news](https://www.ciw.news/p/tencent-quarterly-q3-2024)). **Nhưng**: WeChat chat 2011 → WeChat Pay 2013 → mini-programs 2017 — 6 năm distribution + payments trước khi mở app layer. Đây là sequencing mà EWCP phải copy thứ tự, không copy kết quả.
- **Vietnam analog:** Zalo Mini App — 80M+ users, 10,000+ mini apps, partner program mở cho agency/startup ([docs.zaloplatforms.com/mini-app-platform](https://docs.zaloplatforms.com/mini-app-platform), [zalo.me case study](https://miniforbusiness.zalo.me/case-study/chuong-trinh-doi-tac-giai-phap-co-hoi-dong-hanh-cung-he-sinh-thai-zalo-mini-app)) — chứng minh model mini-app sống được ở VN, nhưng cũng trên nền chat app 80M MAU có sẵn.

### 2.7 Odoo — module trên shared data plane (analog gần nhất cho EWCP)

- **(a) Boundary:** app = module (models + views + workflows) trên **cùng 1 database** — ranh giới là data model scope, không phải runtime.
- **(b) Handoff:** không có message passing — module dùng chung bảng Đối tác/Đơn hàng/Tồn kho; "context handoff" = referential integrity của shared schema. Đây là handoff mạnh nhất trong tất cả các platform.
- **(c) Ai build:** Odoo SA build core apps; third-party bán module trên apps.odoo.com, **70% revenue share về dev** ([apps.odoo.com/apps/faq](https://apps.odoo.com/apps/faq)).
- **(d) Pricing insight:** "One app free" → all-apps subscription — bán 1 outcome trước, platform sau ([odoo.com/pricing](https://www.odoo.com/pricing)). Đúng mô hình MVP-platform: 1 module đầu tiên phải tự sống được, các module sau cưỡi shared data.

### 2.8 Dify — app = workflow DSL, marketplace = templates

- **(a) Boundary:** mỗi app là runtime riêng (chatbot/agent/workflow) với session state riêng; plugins (models/tools/agent strategies) tách ở tầng connector.
- **(b) Handoff:** yếu — app-to-app state gần như không có; handoff thật là *export/publish*: app → hosted web app / API endpoint / MCP tool / template DSL ([dify.ai/workflows](https://dify.ai/workflows)). Marketplace mới (Creator Center + Template Marketplace) cho phép publish app làm template có review + setup steps ([docs.dify.ai](https://docs.dify.ai/en/cloud/use-dify/publish/publish-to-marketplace), [dify.ai blog](https://dify.ai/blog/build-share-earn-dify-creator-center-and-template-marketplace-are-now-live)).
- **(c) Ai build:** platform team + community (template marketplace).
- **(d) Bài học:** khi "studio" là workflow riêng biệt không share data plane, ecosystem = template gallery (cloneable), không phải platform cộng sinh. EWCP phải tránh điểm này: nếu mỗi studio có DB/state riêng không nối nhau → chỉ là Dify clone, không có compound value.

### 2.9 FPT AI Agents — "nhân sự AI": studio = role, không phải app

- **(a) Boundary:** agent = "nhân sự số" theo vai trò (chatbot/voicebot đa ngôn ngữ), build trên dữ liệu/tri thức/văn hóa riêng của doanh nghiệp ([aihub.fpt.com](https://aihub.fpt.com/prod-serv/fpt-ai-agents-nen-tang-quan-ly-nhan-su-ai/), [fpt.ai](https://fpt.ai/vi/videos/gioi-thieu-fpt-ai-agents-nen-tang-tao-lap-va-van-hanh-ai-agent-da-ngon-ngu/)) — T1/T4 lai: persona + knowledge + channel deployment.
- **(b) Handoff:** per-agent knowledge base + omnichannel deploy; không có app-store handoff.
- **(c) Ai build:** doanh nghiệp tự build trên platform FPT (platform-only + customer-built, không có third-party dev ecosystem).
- **(d) Insight:** framing "nhân sự AI" = gán agent vào *org chart* thay vì *app grid* — phù hợp B2B VN vì mua theo outcome/role, không mua "app". Claim "10x năng suất" là [vendor claim]. Đây là evidence rằng ở VN, buyer hiểu "nhân sự cho domain X" dễ hơn "app trong super-app".

---

## 3. Context-handoff matrix

| Cơ chế handoff | Platform dùng | Context được chuyển | Điểm yếu |
|---|---|---|---|
| Instructions + knowledge files | GPTs, Gems, declarative agents | Prompt, static docs | Mỏng; moat≈0 |
| Serialized doc state | Canvas, Artifacts, Pages | Document draft, edit history | Chỉ cho doc-type work |
| MCP tool schema + structured result | ChatGPT apps, Claude connectors/MCP Apps | Tool outputs, widget state | Model phải chọn đúng tool |
| OAuth identity + permission inherit | Workspace apps, Claude connectors, Slack/Teams | Quyền truy cập data, không copy data | Cần SSO/permission infra |
| Folder/workspace scope | Claude Cowork | Files trong scope được chọn | Chỉ cho file-based work |
| Identity + payment + launch params | WeChat, Zalo mini-apps | openid, scene param, pay | Cần super-app distribution |
| **Shared data plane (same DB/schema)** | **Odoo** | Toàn bộ business objects | Coupling chặt, migration nặng |
| DSL export/clone | Dify templates | Toàn bộ app definition | Clone ≠ share state |

**Quy luật rút ra:** handoff càng về *authorization/scope* (quyền trên shared state) càng bền; càng về *data copy* (files đính kèm, prompt) càng mỏng. EWCP có sẵn tư duy đúng: WorkRun/CapabilityLease = spawn execution unit trên shared workspace với scoped capability — tức hàng "authorization handoff", không phải "prompt handoff". [suy luận]

---

## 4. Evidence: ai thắng, ai thành vỏ rỗng

**Thắng (hoặc đang thắng):**
- **WeChat mini-programs:** 949M MAU, ~70 uses/tháng, ¥2T GMV/quý — nhưng sau 6 năm build distribution+payments. Thắng vì app có *runtime thật* + *identity/payment chung*.
- **Odoo:** modular suite bền vững + third-party rev-share store thật sự trả tiền (70/30). Thắng vì shared data plane.
- **Slack:** 52 apps/enterprise [vendor claim] — nhưng thắng ở utility layer, không phải vertical depth.
- **Zalo Mini App:** 10k+ apps — chứng minh demand ở VN, trên nền 80M MAU có sẵn.

**Thua / vỏ rỗng:**
- **GPT Store:** revenue share invite-only, analytics thiếu, devs quay ra ngoài kiếm tiền (WIRED). Root cause [suy luận + 2 nguồn trên]: T1 apps không moat + chat UI ceiling + không có discovery/monetization loop.
- **Alexa Skills:** 160,000 skills nhưng <1% devs còn dùng reward program; Amazon ngừng trả tiền 6/2024 ([theverge.com/2024/4/10](https://www.theverge.com/2024/4/10/24126291/amazon-stop-paying-developers-alexa-skills), [theverge.com 10th-anniversary postmortem](https://www.theverge.com/24283253/amazon-alexa-skills-app-store-10th-anniversary)). Root cause: không có discovery surface (voice), không có monetization path, stateless skills.
- **Facebook Messenger bots (2016):** chính Messenger chief David Marcus thừa nhận "overhyped really quickly", bots tệ hơn native apps ([theverge.com/2016/9/12](https://www.theverge.com/2016/9/12/12890032/techcrunch-disrupt-david-marcus-bots-facebook-messenger), [techcrunch launch review](https://techcrunch.com/2016/04/13/facebooks-new-chatbots-still-need-work/)).
- **Cortana Skills Kit:** discontinued — Microsoft bỏ luôn assistant platform consumer.

**Pattern thống nhất:** platform thắng khi (i) front door đã có users trước, (ii) có shared hard asset (identity/payment/data), (iii) app là runtime thật không phải prompt. Platform thua khi build cửa hàng trước khi có khách, app chỉ là prompt, và UI chat làm trần độ sâu. Không có counter-example nào trong sample này về platform-first startup thắng. [suy luận từ tập evidence]

---

## 5. Phân tích thẳng cho EWCP: 3 lựa chọn của founder

**(a) Super-app platform — sớm.** EWCP chưa có distribution, chưa có third-party để "nền tảng hóa". Mọi platform trong sample đều là kết quả của traction, không phải nguyên nhân. Build marketplace/SDK/billing bây giờ = build GPT Store 2023.

**(c) Chat-hub orchestrating ecosystem — sớm hơn nữa.** "Orchestrate ecosystem" đòi hỏi ecosystem tồn tại. FPT/Slack orchestrate được vì có hàng nghìn partners; startup orchestrate ecosystem không có gì = middleware không có hai đầu.

**(b) Single vertical studio — đúng, nhưng kiến trúc platform-shaped.** Chọn 1 domain studio, làm cho nó 10x. Nhưng định nghĩa ranh giới studio = *contract* (kiểu TaskRequest: front door invoke studio bằng typed request, studio chạy như scoped execution unit trên shared workspace), không phải route + page riêng lẻ. Khi studio thứ 2,3 xuất hiện, "platform" đã có sẵn dạng contract — không phải rewrite.

**Minimum viable platform cho EWCP = 3 thứ, không hơn:**
. **Shared data/identity plane** — 1 workspace, 1 root object (TaskRequest-style), mọi studio đọc/ghi lên đó. Đây là thứ Odoo chứng minh là compound-value thật, và thứ Dify chứng minh thiếu nó thì chỉ là template gallery.
. **1 invocation contract** — cách front-door gọi studio + truyền context (typed, versioned). Tương đương "Spotify, make a playlist" hay MCP tool schema. Router có thể là rules đơn giản — không cần LLM routing ngay.
. **Scoped execution** — mỗi lần spawn studio = execution unit có capability/budget scope (WorkRun/CapabilityLease đã có trong docs). Đây chính là "authorization handoff" — pattern bền nhất trong matrix §3.

**Không build bây giờ:** marketplace, third-party SDK, revenue share, app review, billing theo studio. Cả Alexa lẫn GPT Store đều chết không phải vì thiếu store mà vì store có trước demand.

**Quy tắc kiểm chứng:** "platform" chỉ xứng tên khi ≥2-3 studio chia sẻ ≥1 tài sản khó-copy (shared data, identity, workflow state). Dưới ngưỡng đó nó chỉ là navigation. Và đọc lại case Claude Cowork: Anthropic build mode riêng rồi *merge về 1 front door* — kết luận của chính lab: front door unified, studio là execution mode bên trong. EWCP nên coi "chat là front door" là **UX shell**, và "studio" là **execution mode trên shared contract** — hai thứ này khớp trực tiếp với TaskRequest/WorkRun, không cần kiến trúc mới.

**Một rủi ro cuối cần ghi nhận:** founder pattern "Gemini calls out app con" đẹp ở demo nhưng evidence cho thấy cả Google cũng sprawl (4-5 loại app boundary chồng nhau). Nếu EWCP định nghĩa studio boundary không chặt ngay từ đầu (contract + data scope + lifecycle), sẽ lặp lại đúng lỗi đó ở quy mô nhỏ hơn. [suy luận]

---

## Nguồn chính
- OpenAI: [apps in ChatGPT + Apps SDK](https://openai.com/index/introducing-apps-in-chatgpt/), [Apps SDK quickstart](https://developers.openai.com/apps-sdk/quickstart), [Canvas](https://openai.com/index/introducing-canvas/); [WIRED GPT Store postmortem](https://www.wired.com/story/openai-gpt-store/); [GPT Store traction analysis](https://sallysliu.substack.com/p/why-openais-gpt-store-failed-to-gain-traction-7783972a5f90)
- Anthropic: [connectors/MCP](https://claude.com/docs/connectors/overview), [artifacts in Cowork](https://support.claude.com/en/articles/14729249-use-artifacts-in-claude-cowork), [Cowork product](https://claude.com/product/cowork), [Cowork help](https://support.claude.com/en/articles/13345190-get-started-with-claude-cowork)
- Google: [Gems](https://support.google.com/gemini/answer/15146780), [Workspace apps admin](https://support.google.com/a/answer/15293691), [Opal mini-apps](https://support.google.com/gemini/answer/16802014), [AI Studio build mode](https://ai.google.dev/gemini-api/docs/aistudio-build-mode), [Canvas](https://gemini.google/overview/canvas/)
- Microsoft: [declarative agents](https://learn.microsoft.com/en-us/microsoft-365/copilot/extensibility/overview-declarative-agent), [Copilot Studio harnesses](https://learn.microsoft.com/en-us/microsoft-copilot-studio/agents-overview), [Copilot Pages](https://support.microsoft.com/en-US/Microsoft-365-Copilot/how-microsoft-365-copilot-pages-works), [M365 unified apps](https://learn.microsoft.com/en-us/microsoftteams/platform/m365-apps/overview)
- Slack: [platform overview](https://docs.slack.dev/concepts/overview), [marketplace](https://docs.slack.dev/slack-marketplace) [số liệu = vendor claim]
- WeChat: [measurement study](https://par.nsf.gov/biblio/10290097-measurement-study-wechat-mini-apps), [Tencent service-provider data](https://www.tencent.com/index.php/en-us/articles/2200910.html), [Q3 2024 GMV](https://www.ciw.news/p/tencent-quarterly-q3-2024), [QuestMobile 2024](https://news.qq.com/rain/a/20241210A029UC00)
- Zalo: [mini-app platform](https://docs.zaloplatforms.com/mini-app-platform), [partner program](https://miniforbusiness.zalo.me/case-study/chuong-trinh-doi-tac-giai-phap-co-hoi-dong-hanh-cung-he-sinh-thai-zalo-mini-app)
- Odoo: [pricing](https://www.odoo.com/pricing), [apps store FAQ/rev share](https://apps.odoo.com/apps/faq)
- Dify: [workflow studio](https://dify.ai/workflows), [publish to marketplace](https://docs.dify.ai/en/cloud/use-dify/publish/publish-to-marketplace), [creator center launch](https://dify.ai/blog/build-share-earn-dify-creator-center-and-template-marketplace-are-now-live)
- Alexa: [payouts ended](https://www.theverge.com/2024/4/10/24126291/amazon-stop-paying-developers-alexa-skills), [10-year postmortem](https://www.theverge.com/24283253/amazon-alexa-skills-app-store-10th-anniversary), [Ars](https://arstechnica.com/gadgets/2024/04/amazon-virtually-kills-efforts-to-develop-alexa-skills-disappointing-dozens/)
- Messenger bots: [Marcus admission](https://www.theverge.com/2016/9/12/12890032/techcrunch-disrupt-david-marcus-bots-facebook-messenger), [TechCrunch review](https://techcrunch.com/2016/04/13/facebooks-new-chatbots-still-need-work/)
- FPT: [AI Agents](https://aihub.fpt.com/prod-serv/fpt-ai-agents-nen-tang-quan-ly-nhan-su-ai/), [intro video](https://fpt.ai/vi/videos/gioi-thieu-fpt-ai-agents-nen-tang-tao-lap-va-van-hanh-ai-agent-da-ngon-ngu/) [vendor claim]
