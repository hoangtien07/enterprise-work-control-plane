# Frontier execution-agent products demo gì cho business user?

**Câu hỏi:** điều gì tách một "frontier demo" (demo của sản phẩm agent thực thi hàng đầu, bán cho doanh nghiệp/non-developer) khỏi một "toy demo".

**Phạm vi nguồn:** docs sản phẩm, video demo chính thức, blog launch, và review độc lập khi có. Lưu ý: phần lớn bằng chứng là tài liệu marketing — các claim chỉ có nguồn vendor được gắn nhãn **[vendor claim]**. Nguồn bên thứ ba (Ars Technica, B17/Business Insider, blog review) được ghi chú riêng.

---

## 1. Devin (Cognition)

- **(a) Demo scenario:** Video launch gốc: Devin tự benchmark Llama trên nhiều API provider; tự build + deploy website tương tác; tự debug bằng cách thêm print statement; học công nghệ lạ bằng cách đọc docs trên browser; hoàn thành một job thật trên Upwork [vendor claim]. Docs enterprise: quy trình **Ask mode → Agent mode** — Ask trả lời câu hỏi/lập plan có citation, rồi bấm "Send to Devin" để Agent thực thi end-to-end (code, test, PR). Agent "Dana" chuyên data-analysis (query DB, visualization).
- **(b) UI:** session page với **plan view** (step-by-step plan trước khi chạy), **step log** live của command/editor/browser, Devin có browser + code editor + shell riêng đều hiển thị cho user; progress narration trong chat; Devin chủ động hỏi lại khi bị chặn; `@` mentions cho repos/files/playbooks/secrets/sessions; trên Slack: tag `@Devin`, Devin react 👀, update in-thread, tự tạo "Code Channel" kèm **status chip + nút stop**, session sleep→snapshot→wake; đổi agent mid-session bằng `!fast/!ultra`... Devin Desktop = "command center" gom agent sessions + PRs + context theo "spaces", cho phép sub-agents chạy song song, permission allow/ask/deny per file/command/network.
- **(c) Depth signals:** tự chạy test và sửa theo kết quả; đọc docs để học tool mới; job dài giờ với snapshot/resume; nhiều session song song (managed Devins); Devin Review tự review PR.
- **(d) Domain:** lõi là software engineering. Mặt tiếp xúc non-developer: Slack interface, Ask Devin, Dana analyst, scheduled automations/playbooks.
- **Nguồn:** https://www.youtube.com/watch?v=fjHtjT7GO1c (launch video), https://cognitionai-enterprise.mintlify.app/get-started/first-run, https://docs.devinenterprise.com/integrations/slack, https://devin.ai/blog/devins-slack-etiquette, https://www.youtube.com/watch?v=bS_L25u4lZ0 (Desktop tour).

## 2. Manus (Monica)

- **(a) Demo scenario:** general agent cho work+life: plan marketing với persona có tên + hướng dẫn implement trong HubSpot → đề xuất "turn into a website and deploy it permanently" rồi build+deploy thật (review độc lập của Loop Agency); phân tích cổ phiếu Tesla → xuất report + site host trên `manus.space`; SEO audit site trong ~10-15 phút; gallery use cases: research, data analysis, education, productivity.
- **(b) UI:** split view — chat trái, **"Manus's computer"** phải (live VM: browser, editor, files); danh sách file artifact tạo ra, tải về được; checklist tiến độ; **hỏi clarifying questions trước khi chạy**; user nhắn thêm mid-task để đổi hướng; **take-over**: user giành điều khiển browser/VS Code của Manus khi nó bí hoặc cần can thiệp (Manus tự prompt xin help); share public task link + **Replay** phát lại toàn bộ quá trình suy luận/hành động.
- **(c) Depth signals:** **Wide Research** — phân rã task thành hàng trăm sub-agents chạy song song, mỗi agent VM + context riêng, item #250 chất lượng như #1 [vendor claim]; plan→execute→**deploy artifact**; multi-app (browse, sheets, code, hosting).
- **(d) Domain:** knowledge work nói chung — market research, competitive intel, lead gen (200 prospect), content, data extraction.
- **Nguồn:** https://www.manus.im/docs/features/wide-research, https://www.manus.im/features/wide-research, https://help.manus.im/en/articles/11711218 (take-over), https://help.manus.im/en/articles/11711198 (share/replay), https://loopagency.ai/insights/manus-and-the-future-of-ai-agents (độc lập), https://github.com/agenaiguy/awesome-manus-replay, https://kivroglouparaskevi.substack.com/p/understanding-how-manus-ai-works.

## 3. Hebbia (finance)

- **(a) Demo scenario (live demo 1h cho phóng viên B17/Business Insider):** màn hình dạng spreadsheet — **mỗi hàng = deal/document, mỗi cột = câu hỏi** ("earnings flash", "debt commentary"); chạy nhiều "simulation" (biến thể query) trên cùng dataset; quét hàng trăm filings cùng lúc; tìm acquirer tiềm năng từ deal history; so sánh regulatory filings vs board recommendations; **build nguyên slide deck từ output của grid**; prebuilt agents cho deal memos, earnings summaries, credit-agreement review; "Drafts" xuất Word/PPT/Excel theo template của firm.
- **(b) UI:** **Matrix grid chính là UI** — quy trình quyết định nội bộ của AI được tách ra thành data grid quen thuộc; user xem được "vì sao hệ thống đi đến kết luận"; user edit/update/co-work live trong grid; prompt libraries theo use case; prompt-building assistant (AI giúp user viết prompt cho AI); truy cập đa model (GPT/Claude/Gemini).
- **(c) Depth signals:** decomposition của task thành single-steps; ingest song song tức thời, phân tích *toàn bộ* docs chứ không chỉ top-results [vendor claim]; multi-modal (charts/tables trong PDF, email chains, decks); decomposition cải thiện theo hành vi trước đó mà không cần retrain [vendor claim].
- **(d) Domain:** IB/PE/asset management (~60% user buy-side; site quảng bá KKR, T. Rowe Price, Permira [vendor claim]), law firms, insurers, consulting, pharma.
- **Nguồn:** https://www.hebbia.com/blog/introducing-matrix-the-interface-to-agi, https://b17news.com/i-demoed-a-buzzy-ai-startup-and-got-a-glimpse-of-what-investment-bankers-jobs-might-start-to-look-like/ (độc lập), https://www.youtube.com/watch?v=37JHKgXFNmo.

## 4. Harvey (legal)

- **(a) Demo scenario (Platform Overview video + help walkthrough):** litigator upload complaint → Harvey search web tìm evidence hỗ trợ defense → 1 click refine prompt → draft email cho client ra **editable document**; mỗi prompt = 100+ model calls orchestrated, benchmarked bởi lawyers [vendor claim]; trong Word: kéo precedent, draft/edit, chạy custom playbook để flag risky language, review/apply edits; trong Outlook: draft/summarize email+attachments, file vào Vault; **Vault** gom knowledge của firm; **Review Tables**: hàng=document, cột=question, mỗi cell có answer + reasoning + citations + **verification status** (verify/flag), comment/edit/refresh; **Workflow Agents/Builder**: codify expertise của firm thành repeatable workflows.
- **(b) UI:** clickable citations tới source; version history + diff giữa các bản; review-table với verify status; desktop/mobile/MS suite; Shared Spaces, permissions/governance.
- **(c) Depth:** context từ iManage, Vault, LexisNexis, EDGAR, 100+ legal datasets [vendor claim]; orchestration đa model; human verification per-cell; playbooks encode firm-specific logic.
- **(d) Domain:** litigation, transactional, regulatory, advisory — diligence, markups, issues lists, closing checklists, client alerts. Scale claim: 74k+ lawyers, 700 orgs, 58 quốc gia [vendor claim].
- **Nguồn:** https://www.youtube.com/watch?v=ydIT4EdLK54, https://help.harvey.ai/articles/harvey-product-walkthrough, https://developers.harvey.ai/guides/review_tables, https://eu.help.harvey.ai/topics/review-tables, https://www.harvey.ai/platform/vault, https://www.harvey.ai/resources/webinars/live-demo-accelerate-legal-work-across-every-practice-aug-2026.

## 5. Sierra (customer experience)

- **(a) Demo scenario:** product demo video — 1 agent xử lý liền mạch order tracking → product recommendation → purchase → subscription management. Agent Studio blog: retailer mở 5 journeys (FAQ, order tracking, returns, sizing, lead routing) trong vài tuần, resolution 75% [vendor claim]; entertainment brand launch cả chat+voice trong 3 tháng, resolution 86%/79% [vendor claim]; apparel brand xử lý spike 65% inquiries bằng cách update knowledge tức thì; fintech tích hợp API bên thứ 3 để reset MFA, giảm resolution 23→4 phút [vendor claim].
- **(b) UI:** **Agent Studio** no-code: connect knowledge (help center, docs, JSON) — hệ thống **flag "knowledge gaps"** chỗ thiếu/thiếu chính xác; **journeys** viết bằng natural language, step riêng per channel (auth link qua chat, mã xác nhận qua phone); **real-time traces của mọi decision/tool call/response** trong khi build; 40+ integrations; agent actions (act on customer's behalf, route sang care team kèm context); brand customization (tên, voice, logo, màu — vd agent "Barbra" của ThirdLove, "Harmony" của SiriusXM); multimodality (ảnh/video trong hội thoại); update real-time.
- **(c) Depth/governance:** **Simulations** — hàng loạt mock user personas (ngôn ngữ, độ am hiểu công nghệ, tone) test agent trước launch và chống regression mỗi thay đổi; **Experience Manager** — CX team (non-technical) audit mẫu hội thoại mỗi ngày, annotate đúng/sai decision, tone, thiếu knowledge; trace reasoning sau mỗi decision cho phép định vị chính xác lỗi và re-simulate; **immutable releases + instant rollback + A/B test theo business goal**; τ-bench benchmark (research paper).
- **(d) Domain:** CX cho consumer brands — Sonos, SiriusXM, WeightWatchers, ADT, Brex, Chubbies; claims filing (insurance UK), triage y tế, troubleshoot hardware.
- **Nguồn:** https://sierra.ai/resources/videos/sierra-product-demo, https://sierra.ai/product/agent-studio, https://sierra.ai/blog/meet-agent-studio, https://sierra.ai/blog/agent-studio-2-0, https://sierra.ai/blog/simulations-the-secret-behind-every-great-agent, https://sierra.ai/blog/agent-development-life-cycle, https://sierra.ai/blog/benchmarking-ai-agents.

## 6. Decagon (customer ops)

- **(a) Demo scenario:** **AOPs (Agent Operating Procedures)** — viết hành vi agent bằng natural language như SOP cho nhân viên; cả inbound lẫn outbound workflows; xem giải thích **reasoning của agent tại từng điểm hội thoại kèm runtime + latency numbers**; suite testing/versioning/alerting; Git-based version tracking cho engineering; guardrails cho brand voice/escalation/hallucination trên chat+voice+email; integrations kéo live data + trigger workflows.
- **(b) UI:** console cho CX team build+iterate không cần engineer; trace/audit viewer; **Duet**: upload transcript → tự tạo AOP, surface recommendations; **Duet Autopilot** (video demo): tự tìm high-impact issues trên **100% production conversations**, đề xuất fix có địa chỉ, **tự validate** đối chiếu conversations thật + golden test set (iterate tới khi pass), rồi đưa qua **human approval workflow với versioned diffs + health report**; Agent Workbench = AI assistant debug workflow; Proactive Agents: outbound voice + user memory.
- **(c) Depth signals:** vòng đời agent đầy đủ build→test→observe→self-improve, nhưng mọi thay đổi qua approval + diff; omnichannel (chat/voice/email) với cross-channel memory.
- **(d) Domain:** customer support/CX — Rippling, Substack, Chime (quote COO: 70% chat+voice resolution [vendor claim]), Bilt, Duolingo, Oura.
- **Nguồn:** https://decagon.ai/product/aop, https://decagon.ai/videos/meet-duet-autopilot, https://decagon.ai/videos/introducing-proactive-agents-video.

## 7. Moveworks (employee ops — IT/HR/finance)

- **(a) Demo scenario:** "một AI Assistant" trong Slack/Teams cho mọi phòng ban: IT (xin quyền software, reset password), HR (PTO, benefits, payslip), finance/procurement; **Approvals in chat**: ServiceNow + native workflow approvals render thành card có nút Approve/Deny/Deny-with-comments, list pending approvals, nút "View next approval" để lướt qua hàng loạt, approve bằng cách gõ lệnh; front-door cho ServiceNow: "one place to find answers, take action".
- **(b) UI:** assistant sống trong Slack/Teams (user không rời môi trường quen thuộc); approval card với metadata (ID hyperlink, requester, thời gian, action buttons); **Agent Studio + Plugin Workspace** cho dev; **AI Agent Marketplace** — 100+ prebuilt agents cài được cho Workday, Salesforce, SAP, Jira, Coupa, ServiceNow [vendor claim]; **Agent Architect**: domain expert build agent bằng prompt, không cần DSL; Ambient agents lắng nghe system signal và tự hành động.
- **(c) Depth signals:** HITL approval là surface hạng nhất (manager approve trong chat → provisioning chạy tiếp); multi-system action; ambient/triggered agents; marketplace → deploy nhanh.
- **(d) Domain:** ITSM, HR, finance, procurement, sales/marketing ops; bối cảnh: ServiceNow công bố mua lại Moveworks 3/2025.
- **Nguồn:** https://help.moveworks.com/ai-assistant/capabilities/enterprise-approvals/approvals-assistant.mdx, https://help.moveworks.com/ai-assistant/chat-platform-experiences/slack.mdx, https://www.moveworks.com/us/en/resources/videos/build-the-ai-agents-your-enterprise-needs-with-moveworks, https://www.moveworks.com/us/en/resources/videos/moveworks-agent-architect-take-vibe-coding-to-the-extreme, https://www.youtube.com/watch?v=AQtC5NmDPNw (marketplace), https://www.moveworks.com/us/en/resources/webinars/servicenow-agentic-ai-use-cases.

## 8. Aisera (agentic service desk)

- **(a) Demo scenario (Demo Series #1):** user xin quyền Salesforce trong Teams → agent hiểu có business process → **gửi approval request cho manager ngay trong Teams** → manager approve → provisioning chạy → user refresh thấy Salesforce đã có. Catalog demo trên site: WhatsApp assistant; monitor Slack → auto-create IT tickets; proactive detect+resolve trong Slack; automate change/incident/problem mgmt; auto-generate knowledge articles từ tickets đã giải; auto-generate runbooks; cluster tickets trùng nhau để phát hiện outage; auto-tạo Slack swarm channel cho incident; HR: paternity leave.
- **(b) UI:** agent sống trong Slack/Teams/WhatsApp; approval flow in-chat; ticket enrichment (intent, entities, user context từ CRM/Snowflake); agent-assist plugin trong Salesforce/ServiceNow/Zendesk với summary + similar tickets + next-best-actions.
- **(c) Depth signals:** domain-specialized LLMs [vendor claim]; end-to-end resolve "without human intervention" nhưng vẫn có approval gate; auto-learn: tickets → knowledge/runbooks.
- **(d) Domain:** IT, HR, procurement, finance, CX. Claims: 84% auto-resolution, $5M tiết kiệm, +55% productivity, +78% eSat — **[vendor claim]**; case NJ Transit "Travis".
- **Nguồn:** https://aisera.com/product-demos/, https://www.youtube.com/watch?v=DVAcmV22Y3w, https://www.automationanywhere.com/agentic-demo.

## 9. Cognosys (general agent, thế hệ AutoGPT-era)

- **(a) Demo scenario (site):** nhập objective (vd "phân tích thị trường sustainable packaging Bắc Mỹ") → agent **tự tạo danh sách task** (trends, consumer prefs, regulatory, players) → mỗi task chạy search, hiển thị "considering 5 sources" kèm danh sách nguồn → report deliverable; tích hợp Gmail/Notion/Calendar/Drive/Maps/Outlook; ví dụ meeting-notes → email tóm tắt action items; workflows: one-time / **scheduled** (8AM tóm tắt news hôm qua) / **triggered** (email mới → label work/personal); card workflow có nút "Save and Approve" (duyệt automation trước khi bật).
- **(b) UI:** objective box → task list tự sinh; per-task progress + nguồn; app connectors; workflow cards.
- **(c) Depth signals:** decomposition + iterate-đến-khi-xong, retry system; always-on (schedule/trigger); song song hóa subtasks. **Điểm yếu làm nó giống "toy":** review độc lập (video tutorial 2023) nhận xét thế hệ này chủ yếu *research + strategy*, không thật sự *execute* (không dám/được cấp quyền vào hosting, DNS, domain…) — tức deliverable dừng ở văn bản.
- **(d) Domain:** research analyst, newsletter, email triage, meeting notes → actions; hướng non-technical user (CEO Sully Omar xác nhận positioning consumer-facing, interview E2B).
- **Nguồn:** https://www.cognosys.ai/, https://e2b.dev/resources/about-deployment-evaluation-and-testing-of-agents-with-sully-omar-the-ceo-of-cognosys-ai.md, https://videodb.org/agent-gpt-rival-on-the-browser-cognosys-ai-beginners-tutorial-no-code-ai-agent/0QZLLyJKL4A (độc lập).

## 10. Factory (Droids — engineering ops)

- **(a) Demo scenario:** gán Linear issue cho `@Factory` → Droid mở workspace cloud riêng, đọc full context (description, comments, linked tickets, dependencies) → **stream "agent activities" ngược vào Linear**: thinking, tool invocations, explanations real-time → tự code/test/lint/refactor khi fail, validate với requirements → mở PR link tới issue + summary; PR Review Droids auto-review trên GitHub/GitLab (inline comments, severity P0–P3). Incident Response: nối channel Slack nhận alert (Sentry/Datadog/…) → Droid mở session trên "Droid computer", RCA, report lại Slack, học vào **persistent runbook** để lần sau tốt hơn.
- **(b) UI:** droid sống trong Linear/Slack (người dùng không rời tool); activities feed; Software Factory page + Automations tab + templates; fine-grained controls/guardrails.
- **(c) Depth signals:** full SDLC (triage→plan→execute→review→release), security checks STRIDE/OWASP/supply-chain, org+user memory; demo repo bên thứ ba (addyosmani/factory-demo, Claude Code/Codex harness): queue, deterministic claim branches, test-first, fail-closed gates, **independent fresh-context verifier reject → human comment cấp phép retry hẹp**, immutable run records, **droids never merge** — human giữ bước consequential.
- **(d) Domain:** engineering org (code, PR review, incidents, migrations, docs). Claim: incident MTTR 4h→45m, 30% incidents auto-resolved trước khi page người; MongoDB/Zapier/Framer/Clari [vendor claim].
- **Nguồn:** https://linear.app/integrations/factory, https://docs.factory.ai/remote-delegations/linear, https://factory.ai/product/software-factory, https://factory.ai/news/factory-is-ga, https://factory.ai/news/incident-response, https://github.com/addyosmani/factory-demo, https://docs.factory.ai/software-factory/code-review-ci.

## 11. LangSmith / LangChain agent demos (dev platform → no-code builder)

- **(a) Demo scenario:** LangSmith core (dev-facing): **trace viewer** — Messages view, từng LLM/tool call với input/output/latency; **LangGraph Studio** — graph visualization, threads, **interrupt() debugging**; reference demo `travel-planner`: graph có parallel nodes (ingest input + infer origin), weather research, `interrupt()` hỏi preferences của traveler, geocode + assemble itinerary — chạy local và deployed giống nhau; human-in-the-loop server API: review/edit/approve tool calls.
- **(b) UI:** **Agent Builder** (public beta 12/2025) mở rộng cho non-developer: **chat-driven** — một "agent xây agent" dẫn từ idea → deployed agent, tự viết prompt + chọn tools; 4 thành phần: Prompt (mọi logic đẩy vào prompt thay vì visual workflow), Tools (MCP + **Agent Authorization** kết nối an toàn Gmail/Slack/LinkedIn/Linear), Triggers, Memory; hàng nghìn agent đã được build: sales prospect research, bug ticket creation, email triage, sourcing talent [vendor claim].
- **(c) Depth signals:** stateful graph, parallel branches, interrupt/resume, deploy pipeline, memory system; LangChain tự positioning: agent ≠ workflow — "reason on the fly", chạy đến khi việc xong.
- **(d) Domain:** observability/evals (dev) + productivity agents (email, tickets, prospecting, recruiting).
- **Nguồn:** https://docs.langchain.com/langsmith/trace-with-langgraph, https://github.com/langchain-samples/demos-travel-planner-agent, https://langchain-5e9cc07a.mintlify.app/langsmith/add-human-in-the-loop, https://www.langchain.com/blog/langsmith-agent-builder, https://www.langchain.com/blog/langsmith-agent-builder-now-in-public-beta, https://www.langchain.com/blog/how-we-built-agent-builders-memory-system.

## 12. Adept ACT-1 (2022 — mốc "pre-frontier" để so sánh)

- **(a) Demo scenario:** Chrome extension observe viewport + act (click/type/scroll); gõ "find me a house in Houston… family of 4, $600K" → tự thao tác Redfin tới khi ra nhà phù hợp; Salesforce: "add Max Nye at Adept as a new lead", "log a call with James Veel…" — việc 10+ click gói thành 1 câu lệnh; Google Sheets, Wikipedia research; liên kết hành động xuyên site (Craigslist fridge → ghi vào sheet) [Ars Technica + The Decoder, độc lập].
- **(b) UI:** **cố ý tối giản** — một ô text input; demo = trình duyệt tự thao tác. Không có plan view, không approval, không artifact preview → điểm neo cho thấy phần lớn "UI of frontier" đều được bổ sung SAU 2022.
- **(c) Depth signals:** action loop dài trên một mục tiêu (observation→action lặp lại), cross-site; vision của Adept: "documentation dành cho model, không cho người".
- **(d) Domain:** knowledge-worker UI tasks (CRM, real-estate, spreadsheets, research). Bối cảnh: Adept licensing/team sang Amazon 6/2024; ACT-1 giờ là chuẩn tham chiếu lịch sử.
- **Nguồn:** https://www.adept.ai/blog/act-1/, https://arstechnica.com/information-technology/2022/09/new-ai-assistant-can-browse-search-and-use-web-apps-like-a-human/, https://the-decoder.com/startup-adept-shows-off-universal-ai-software-control-via-text-input/.

---

## Bảng so sánh — UI elements

| Product | Plan/task queue | Live trace/step log | Artifact preview | HITL (approve/take-over/ask) | Progress narration | Error/recovery display | Share/replay |
|---|---|---|---|---|---|---|---|
| Devin | ✔ plan view | ✔ shell/editor/browser log | PR, video, deployed app | hỏi khi bị chặn; status chip+stop; allow/ask/deny | ✔ | test/debug loop hiển thị | session link, video drop |
| Manus | ✔ checklist | ✔ "Manus's computer" | docs/site deploy, file list | clarifying Qs, take-over browser/VS Code, mid-task redirect | ✔ | Manus xin help khi bí | public link + Replay |
| Hebbia | ✔ grid columns=tasks | ✔ cell-level provenance | deck/memo/Drafts doc-xlsx-ppt | co-work, edit cells | ✔ (trong grid) | re-query/simulate variants | share grid |
| Harvey | ✔ review tables | ✔ reasoning per cell | editable doc, markups, tables | verify/flag per cell, playbook apply review | ✔ | verification status | shared spaces |
| Sierra | ✔ journeys | ✔ real-time traces mọi decision | journey/kb/config | route to human w/ context; QA annotate queue | ✔ | simulations, knowledge-gap flags | nội bộ (B2B) |
| Decagon | ✔ AOPs | ✔ reasoning + runtime/latency | AOP diff, health report | approval workflow cho Autopilot diffs | ✔ | golden-set self-validation fail→iterate | nội bộ |
| Moveworks | workflow/plugins | agent activities | answer cards, approval cards | **approve/deny buttons in-chat** | ✔ | escalation trong ticket | nội bộ |
| Aisera | ticket lifecycle | process trace | ticket resolved, KB article | **manager approval in Teams** | ✔ | auto-swarm/escalate | nội bộ |
| Cognosys | ✔ auto task list | per-task search trace | report | "Save and Approve" workflow | ✔ | retry system [vendor claim] | share ít |
| Factory | Linear issue = task | ✔ agent activities in Linear | PR + review comments | **droids never merge; human authorize retry** | ✔ | gates fail→refactor; verifier reject | run record |
| LangSmith | graph nodes | ✔ trace tree mọi call | deployed agent | **interrupt() review/edit tool calls** | ✔ (dev) | Studio debug, evals | share project |
| ACT-1 | ✗ | ✗ (browser = trace) | kết quả trong site | ✗ | tối thiểu | ✗ hiển thị | video |

## Bảng so sánh — depth & domain

| Product | Persona đích | Multi-app/integrations | Scale/parallelism | Post-deploy loop | Domain |
|---|---|---|---|---|---|
| Devin | engineer / eng org | repo, browser, Slack, CLI | managed parallel sessions | snapshots, review, automations | software eng (+ data via Dana) |
| Manus | mọi người | browse→build→deploy, apps | Wide Research 100+ agents | knowledge, credits | knowledge work tổng quát |
| Hebbia | finance analyst | đa-model, data rooms | hàng trăm docs × queries | prompt libraries = IP | IB/PE/legal/consulting/pharma |
| Harvey | lawyer | iManage/Lexis/EDGAR/MS365 | bulk review tables | playbooks, verify workflow | legal toàn diện |
| Sierra | CX ops (no-code) | 40+ integrations, voice | simulations at scale | Experience Manager QA, A/B, rollback | customer experience |
| Decagon | CX ops | support stack, voice/email | 100% convo coverage | **Duet Autopilot self-improve + approval diffs** | customer support |
| Moveworks | employee/IT+HR ops | Workday/SAP/ServiceNow… 100+ marketplace agents | org-wide deploy | ambient agents, marketplace | IT/HR/finance/procurement |
| Aisera | service desk | ServiceNow/Salesforce/Zendesk | ticket clustering at scale | auto-KB/runbooks | ITSM/HR/procurement/CX |
| Cognosys | consumer/non-technical | Gmail/Notion/Office | parallel subtasks | scheduled/triggered workflows | personal productivity |
| Factory | eng org | GitHub/GitLab/Jira/Slack/PagerDuty | queue of issues | runbook memory, audit trail | full SDLC |
| LangSmith | dev → business (builder) | MCP tools, Agent Authorization | — | evals, traces, memory | platform (bất kỳ) |
| ACT-1 | knowledge worker | mọi web app qua browser | — | — | UI tasks (mốc 2022) |

---

## Bottom line: ~10 yếu tố khiến demo trông "frontier" chứ không "toy"

1. **Deliverable là artifact kinh doanh thật, không phải text trong chat** — PR sẵn sàng review (Devin/Factory), website deployed (Manus), Word/PPT/Excel theo template firm (Hebbia Drafts, Harvey), quyền Salesforce được provision thật (Aisera), ticket resolved (Moveworks). Toy demo kết thúc bằng "đây là câu trả lời".
2. **Plan/decomposition nhìn thấy và can thiệp được TRƯỚC khi chạy** — Devin Ask→plan→Send to Agent; Cognosys tự sinh task list; Sierra journeys/Decagon AOP viết bằng ngôn ngữ tự nhiên mà ops team đọc/sửa được. Toy demo: prompt → spinner → kết quả.
3. **Live trace audit được, không phải spinner** — step log/tool call/decision reasoning kèm timestamp-latency (Decagon hiển thị runtime+latency từng decision; Sierra traces mọi decision/tool call; LangSmith trace tree; Devin shell/editor log; Manus "computer" cho nhìn tận mắt). Mỗi decision giải thích được "vì sao".
4. **HITL là affordance hạng nhất đúng chỗ việc diễn ra** — nút Approve/Deny trong Teams/Slack (Aisera, Moveworks), take-over browser/VS Code (Manus), interrupt() review/edit tool call (LangGraph), route sang human kèm full context (Sierra), "human authorize retry" + "droids never merge" (Factory). Toy demo: hoặc full-auto mù, hoặc coi con người là chatbot partner.
5. **Verification + recovery được SHOW, không giấu** — test chạy thật và sửa theo kết quả (Devin/Factory), verifier độc lập reject rồi retry được cấp phép (Factory demo), verification flag từng cell (Harvey review table), golden test set tự iterate tới khi pass (Decagon Autopilot), simulations chống regression (Sierra). Toy demo không có khái niệm fail.
6. **Xuyên nhiều system of record thật** — đọc+ghi qua Salesforce/ServiceNow/Workday/Gmail/Linear… (Sierra 40+, Moveworks marketplace 100+, Aisera provisioning, Manus browse→deploy, ACT-1 cross-site). Toy demo chạy trong 1 sandbox.
7. **Scale là điểm của demo** — hàng trăm docs × câu hỏi song song (Hebbia matrix, Harvey review tables), 100+ agents song song (Manus Wide Research), 100% production conversations phân tích (Decagon), cluster hàng nghìn tickets (Aisera). "Exhaustive, không phải top-N" là câu khác biệt lớn nhất.
8. **Thời gian dài + lifecycle** — job chạy giờ/ngày, sleep→snapshot→resume (Devin), scheduled/triggered/ambient (Cognosys, Moveworks, Decagon proactive), incident response kéo dài và nhớ runbook (Factory). Kèm metric kinh doanh: MTTR 4h→45m, resolution 70-86%, 23→4 phút [vendor claims] — frontier demo quote số đo, toy demo quote "wow".
9. **Governance + vòng lặp cải thiện sau deploy** — versioning, rollback, A/B releases (Sierra immutable releases), approval workflow + versioned diffs cho self-improvement (Decagon Duet), QA annotation queue hằng ngày (Sierra Experience Manager), knowledge-gap flag tự động (Sierra). Demo frontier bán cả "day-2 operations", không chỉ "day-1 magic".
10. **Surface được đúc theo domain + bằng chứng shareable** — analyst thấy grid (Hebbia), lawyer thấy review table + citations (Harvey), CX ops thấy console/traces (Sierra/Decagon), employee ở nguyên trong Slack/Teams; agent có tên/voice/brand (Sierra); prompt library encode IP của firm. Và chính demo là proof phát được: replay link (Manus), session URL/video drop (Devin), public task link.

**Anti-signals của toy demo** (đối lập): output chỉ là văn bản; không plan/trace; không cơ chế can thiệp; không hiển thị fail/retry; một app duy nhất; kết thúc trong <1 phút; không governance, không số đo; demo không replay/share được. Cognosys (thế hệ AutoGPT-era) là ví dụ điển hình ở giữa: có decomposition + source listing nhưng reviewer độc lập đánh giá chủ yếu "research, không execute" — đúng ranh giới frontier/toy là **có ghi được vào hệ thống thật không**.

**Caveat nguồn:** phần lớn claims hiệu năng/quy mô là marketing [vendor claim]; nguồn độc lập hands-on chỉ có cho Hebbia (B17), Manus (Loop Agency, Substack reviews), Adept (Ars/Decoder), Cognosys (videodb). Devin/Factory/LangSmith là dev-facing — các yếu tố "cho business user" của họ nằm ở Slack/Ask surface và no-code builder, không phải lõi sản phẩm.
