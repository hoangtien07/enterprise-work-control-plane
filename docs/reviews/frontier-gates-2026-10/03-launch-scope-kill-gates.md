# GATE 3 — LAUNCH / SCOPE / KILL GATES: Frontier evidence cho EWCP

Council session: "how do frontier products solve the blocking gates" — phần Gate 3.
Ngày: 2026-10-04. Mọi claim external có URL; nhãn [vendor claim], [suy luận], [giả định] theo epistemic rules.

---

## PHẦN 1 — SCOPE GATES: frontiers quyết định hình dạng sản phẩm thế nào

### 1.1 OpenAI — "single front door" hấp thụ mọi surface

| Evidence | Ngày | Chuyện gì xảy ra | Gate/criterion nhìn thấy |
|---|---|---|---|
| [Introducing Operator](https://openai.com/index/introducing-operator/) | 2025-01-23 | Operator ra mắt như standalone product tại operator.chatgpt.com, chỉ Pro-US | Research preview + tier-gating làm scope-limit: "starting small… expand once we are confident in its safety and usability at scale" [vendor claim] |
| [Introducing ChatGPT agent](https://openai.com/index/introducing-chatgpt-agent) + [help-center note](https://help.openai.com/en/articles/11794368) | 2025-07-17 | Operator + deep research gộp thành "agent mode" **bên trong** ChatGPT; standalone Operator deprecated "in the coming weeks" | Merge trigger được nêu công khai: "many queries users attempted with Operator were actually better suited for deep research" → phân tích **query misallocation** giữa 2 surface là scope evidence [vendor claim] |
| [Wikipedia: OpenAI Operator](https://en.wikipedia.org/wiki/OpenAI_Operator) | 2025-08-31 | Standalone Operator tắt hẳn ~7 tháng sau launch; chức năng gập vào ChatGPT agent + Agents SDK (computer-use tool) | Kill-as-merge: capability sống, surface chết — biên độ product ≠ biên độ capability |
| [Help center: ChatGPT agent](https://help.openai.com/en/articles/11752874-chatgpt-agent) + [ChatGPT Work launch](https://openai.com/index/chatgpt-for-your-most-ambitious-work/) + [Wikipedia](https://en.wikipedia.org/wiki/OpenAI_Operator) | 2026-07-09 / 2026-08 | ChatGPT agent mode **bị gỡ khỏi ChatGPT** đầu 2026-08, không có deprecation notice trước; thay bằng ChatGPT Work (GPT-5.6, Codex built-in, "stay with a project for hours"). Codex app merge vào ChatGPT desktop app cùng ngày | Kill-as-replacement lần 2 trong ~19 tháng: Operator→agent→Work. Work launch kèm dogfood stat: "nearly 100% of teams inside OpenAI use ChatGPT Work and Codex"; Codex ">1M người dùng ngoài software dev" — scope expansion kéo bởi usage ngoài-vertical [vendor claim] |
| [Van Data Team timeline](https://vandatateam.com/blog/what-happened-to-openai-operator) (secondary) | 2026-08-09 | ChatGPT Atlas browser sunset ~9 tháng sau launch 2025-10 | Chuỗi kill liên tiếp ở browser/agent surfaces [nguồn thứ cấp — độ tin cậy thấp hơn, kiểm chứng lại nếu quyết định lớn phụ thuộc] |
| [Introducing canvas](https://openai.com/index/introducing-canvas/) | 2024-10-03 | Canvas = cửa sổ riêng **bên trong** ChatGPT cho write/code, beta → Plus/Team trước | Scope gate kiểu "expandable surface inside front door" — không tách product; launch chỉ khi UI mở tự động theo intent ("opens automatically when ChatGPT detects a scenario") |
| [Introducing GPT-5](https://openai.com/index/introducing-gpt-5/) + [TechCrunch](https://techcrunch.com/2025/08/12/chatgpts-model-picker-is-back-and-its-complicated/) | 2025-08-07 → 08-12 | GPT-5 deprecate model picker (router quyết định); backlash (user gắn với 4o) → OpenAI khôi phục Auto/Fast/Thinking + legacy models cho paid trong vài ngày; Altman hứa advance notice lần sau | Kill **đảo ngược** bởi reception evidence trong <1 tuần — kill gate có thể two-way khi metric phản hồi dữ |

**Pattern OpenAI:** scope boundary không nằm ở "product" mà ở "capability trong front door". Mọi thứ thua khi tách surface (Operator standalone, Atlas) → gập vào ChatGPT. Thứ sống sót duy nhất bên ngoài = protocol/SDK (Agents SDK).

### 1.2 Anthropic — một front door, capability là module

| Evidence | Ngày | Chuyện | Gate/criterion |
|---|---|---|---|
| [MCP launch](https://www.anthropic.com/research/model-context-protocol) | 2024-11-25 | MCP open-source như **protocol**, không phải product feature của Claude | Scope split có chủ đích: integration layer = open standard (về sau Anthropic nhận "protocol, not product" để ecosystem adopt) — chuẩn mở là scope decision, không phải hậu quả |
| [Artifacts → AI-powered apps](https://claude.com/blog/build-artifacts) + [build/share post](https://claude.com/blog/claude-powered-artifacts) | 2025-06-25 / 07-25 | Artifacts (launch 2024-08) mở rộng: dedicated space trong app, embed Claude API → "interactive AI-powered apps", beta; Team/Enterprise 2025-07-31 | In-product expansion theo usage: "over half a billion artifacts" [vendor claim]; tier ladder Free/Pro/Max → Team/Enterprise; "beta" label + explicit non-goals ("no external API calls yet, no persistent storage") = scope fence công khai |
| [Agent Skills](https://claude.com/blog/skills) + [engineering post](https://www.anthropic.com/engineering/equipping-agents-for-the-real-world-with-agent-skills) | 2025-10-16 | Skills = folder SKILL.md + scripts, progressive disclosure; apply đồng nhất Claude app, API (`/v1/skills`), Claude Code, Agent SDK; open standard 2025-12-18 | Scope unit = file-format portable, không phải per-app feature — một cơ chế chạy qua mọi surface thay vì N implementation |
| ["Claude Cowork and chat are one Claude" (Help Center)](https://support.claude.com/en/articles/16761823-claude-cowork-and-chat-are-one-claude) + [PYMNTS](https://www.pymnts.com/news/artificial-intelligence/2026/anthropic-consolidates-specialized-apps-into-one-unified-claude-platform/) | 2026-09-16 | Anthropic merge **Cowork + chat + Design → "one Claude"**: bỏ chọn mode, Claude tự quyết tool | Merge trigger nêu thẳng: user "không quyết được task thuộc tool nào" + work không carry over giữa tools — **UX-boundary evidence** làm scope gate. Rollout có thứ tự: Pro/Max trước, Enterprise admin báo trước ≥30 ngày [vendor qua PYMNTS + help center] |
| [Claude Code timeline](https://aicost.tools/q/claude-code/when-was-claude-code-released/) (tổng hợp từ 2 vendor posts) + [Claude 4 announcement](https://www.anthropic.com/news/claude-4) | 2025-02-24 → 05-22 | Limited research preview → GA sau **87 ngày**, "after receiving extensive positive feedback during our research preview" | Feedback-threshold gate: preview có kỳ hạn ẩn, GA khi feedback đạt mức [vendor claim, tiêu chí định lượng không công khai] |

**Pattern Anthropic:** giống OpenAI ở "one front door" (Cowork gập lại vì user phải chọn mode = friction đo được), khác ở chỗ giữ **open protocol** (MCP, Skills standard) làm bề mặt mở rộng thay vì tích hợp kín.

### 1.3 Google — sprawl có kiểm soát, rồi gập về Gemini

| Evidence | Ngày | Chuyện | Gate |
|---|---|---|---|
| [Gemini Canvas](https://blog.google/products-and-platforms/products/gemini/gemini-collaboration-features/) + [Workspace update](https://workspaceupdates.googleblog.com/2025/03/introducing-canvas-for-the-gemini-app.html) | 2025-03-18 | Canvas = interactive space **trong** Gemini app cho docs+code; rollout Workspace business/edu 1–3 ngày | In-app expansion (không tách product); release-tier theo edition |
| [Opal launch](https://developers.googleblog.com/introducing-opal/) + [TechCrunch](https://techcrunch.com/2025/07/25/google-is-testing-a-vibe-coding-app-called-opal/) | 2025-07-24 | Opal vibe-coding mini-apps, **US-only public beta dưới Google Labs** | Labs = scope-limiting sandbox: "experimental… build with our community right from the start" — địa lý + branding như gate [vendor claim] |
| [AI Studio vibe coding / Build mode](https://blog.google/innovation-and-ai/technology/developers-tools/introducing-vibe-coding-in-google-ai-studio/) + [docs](https://ai.google.dev/gemini-api/docs/aistudio-build-mode) | 2025-10-26 | AI Studio Build mode: prompt→full-stack web app / Android app, gallery remix, GitHub import | Google chạy **2 surface song song** cho cùng "vibe-code apps" (Opal consumer vs AI Studio dev) — sprawl được chấp nhận ở dev side, trong khi consumer side gập về Gemini |
| [Assistant → Gemini](https://blog.google/products-and-platforms/products/gemini/google-assistant-gemini-mobile/) + [Ars](https://arstechnica.com/google/2025/03/end-of-life-gemini-will-completely-replace-google-assistant-later-this-year/) | 2025-03-14 | Assistant (2016) bị thay bằng Gemini trên mobile/tablet/car/wearable; "classic Assistant will no longer be accessible" | Kill-succession khi đã có **migration evidence**: "millions of people have already made the switch" — deprecate sau khi đo được mass-migration, không phải trước |

### 1.4 Genspark — breadth-fast, rồi lắp "spine"

| Evidence | Ngày | Chuyện | Gate |
|---|---|---|---|
| [Genspark engineering blog](https://www.genspark.ai/blog/genspark-less-control-more-tools) | 2025-07-29 | Super Agent launch 2025-04; **8 products trong 10 tuần** (AI Browser, Secretary, Calls, Download, Drive, Sheets, Slides, Super Agent); 80+ tools | Breadth-first với lý do nêu rõ: "each new tool creates exponential combinations" — sequencing theo **tool-combination surface**, không theo vertical depth. $10M ARR/9 ngày, $36M/45 ngày [vendor claim] |
| [AI Workspace 2.0, $100M ARR](https://www.businesswire.com/news/home/20260128322682/en/) | 2026-01-28 | $100M ARR trong 9 tháng; Workspace 2.0 gộp voice (Speakly), inbox automation, slides, media | [vendor claim qua press release] — breadth claim được dùng làm proof của "all-in-one workspace" |
| [AI Workspace 6.0](https://www.businesswire.com/news/home/20260721503339/en/) + [product post](https://www.genspark.ai/blog/genspark-ai-workspace-6) | 2026-07-21 | 6.0 = 4 lớp: **SecondBrain (memory)** → Super Agent → Build/Office/Content suites → GenTeam collab; suite chia theo **loại artifact** (code/docs vs slides/sheets vs media) | Sau breadth: consolidation quanh "persistent memory spine" + suites chia theo output-artifact. Domain sequencing: content/office trước, collaboration sau [vendor claim] |

### 1.5 Devin / Cognition — một vertical, rồi modes, rồi M&A

| Evidence | Ngày | Chuyện | Gate |
|---|---|---|---|
| [Introducing Devin](https://cognition.com/blog/introducing-devin) + [SWE-bench report](https://cognition.com/blog/swe-bench-technical-report) | 2024-03-12 | Launch bằng benchmark claim: SWE-bench 13.86% vs best-prior 1.96% (25% test set, nêu công khai) [vendor claim]; access = waitlist + "weekly invite releases" [Dec'24 update] | Launch gate = số benchmark > baseline công khai; distribution gate = invite rồi mở dần |
| [Devin GA](https://cognition.com/blog/devin-generally-available) | 2024-12-10 | GA $500/tháng, ~9 tháng sau announce | Waitlist→GA ~9 tháng; giá cao như self-selection filter cho engineering teams |
| [Devin 2.0](https://cognition.com/blog/devin-2) + [TechCrunch](https://techcrunch.com/2025/04/03/devin-the-viral-coding-ai-agent-gets-a-new-pay-as-you-go-plan/) + [SiliconANGLE](https://siliconangle.com/2025/04/03/cognition-ai-launches-revamped-coding-assistant-devin-2-0-much-lower-starting-price/) | 2025-04-03 | 2.0: IDE + Interactive Planning + Devin Search + Devin Wiki; entry $20 | Expansion order: execution agent → planning/search/wiki (read-tools trước khi mở rộng); **price-tier kill** $500→$20 sau khi "adoption stalled" (SiliconANGLE, secondary) — pricing cũng là gate bị evidence kéo |
| [Windsurf acquisition](https://cognition.com/blog/windsurf) + [Reuters](https://www.reuters.com/legal/transactional/cognition-ai-buy-windsurf-doubling-down-ai-driven-coding-2025-07-14/) | 2025-07-14 | Cognition mua Windsurf (IDE, $82M ARR, 350+ enterprise customers [vendor]) sau khi Google mất $2.4B licensing | Scope expansion bằng **M&A** khi build chậm hơn mua — frontier không build mọi surface in-house |
| [Devin Review](https://cognition.com/blog/devin-review) + [dogfooding post](https://cognition.com/blog/how-cognition-uses-devin-to-build-devin) | 2026-01-21 / 02-27 | Devin Review launch: "customers that code review — not code generation — is now the bottleneck"; free in early release; "we use it for every PR now" | Expansion được **pull bởi bottleneck-shift evidence** từ khách, không push theo roadmap; dogfood = gate trước khi release ("we use it for every PR") [vendor claim] |

### 1.6 Harvey / Hebbia — depth-first rồi expand

| Evidence | Ngày | Chuyện | Gate |
|---|---|---|---|
| [Sacra: Harvey](https://sacra.com/c/harvey/) + [The Harvey Playbook](https://falkster.com/blog/the-harvey-playbook) | 2022→2026 | Legal-only: 50% Am Law 100, ~$195M ARR cuối 2025, ~$400M 2026-08 [Sacra estimate — secondary]; **scrapped proprietary legal model** khi frontier reasoning models thắng model riêng trên chính BigLaw Bench của Harvey | Kill gate nội bộ rõ nhất trong tập: giết tài sản chiến lược (custom model) khi eval **do mình tự viết** chứng minh frontier tốt hơn → moat dời sang workflows/distribution [Sacra + secondary playbook] |
| [TechCrunch Hebbia](https://techcrunch.com/2024/07/09/ai-startup-hebbia-rased-130m-at-a-700m-valuation-on-13-million-of-profitable-revenue/) + [a16z](https://a16z.com/announcement/investing-in-hebbia/) + [Sacra](https://sacra.com/c/hebbia/) | 2024-07 | Finance depth: Matrix cho asset managers/banks ("30% of all asset managers" [vendor claim]), profitable $13M ARR; expand sang law/pharma **chỉ sau** khi chiếm finance | Depth-first canonical: đạt penetration trong một vertical có trust-bar rồi mới ngang hóa |

### 1.7 Manus — breadth + scarcity gate

| Evidence | Ngày | Chuyện | Gate |
|---|---|---|---|
| [MIT Tech Review](https://www.technologyreview.com/2025/03/11/1113133/manus-ai-review/) + [TechNode](https://technode.com/2025/03/07/chinas-agent-manas-gains-traction-amid-growing-demand-for-autonomous-ai/) | 2025-03-06 | General-agent launch với GAIA SOTA claim [vendor]; invite-only, <1% waitlist được vào, code bị resell tới ~$13.9k | Scarcity launch = demand-gauge gate (đo hype trước khi scale infra) |
| [TechCrunch paid plans](https://techcrunch.com/2025/03/31/manus-launches-paid-subscription-plans-and-a-mobile-app/) + [SCMP open registration](https://www.scmp.com/tech/tech-trends/article/3310122/chinas-manus-ai-offers-free-registration-after-fresh-funding-amid-ai-agent-competition) | 2025-03-31 / 05-13 | Paid $39/$199 sau ~3 tuần; mở đăng ký công khai 2025-05 sau khi raise $75M | Waitlist→paid→open sequencing: gate mở rộng được mở **bởi funding + capacity**, không phải calendar |

---

## PHẦN 2 — LAUNCH GATES: cơ chế frontiers dùng trước khi ship

1. **Eval/capability threshold trước launch — có khi "precautionary"**:
   - OpenAI: ChatGPT agent được xếp **"High capability" Bio/Chem** trong Preparedness Framework → kích hoạt safeguard dù chưa có bằng chứng chắc ("we have chosen to take a precautionary approach") — [system card, 2025-07-17](https://openai.com/index/chatgpt-agent-system-card/).
   - Anthropic: Claude Opus 4 deploy dưới **ASL-3** vì không loại trừ được CBRN-3 threshold — [anthropic.com/news/activating-asl3-protections, 2025-05-22](https://www.anthropic.com/news/activating-asl3-protections). Sonnet 4 được chứng minh **không** cần ASL-3 → deploy ASL-2. Gate là *threshold có tên*, không phải cảm giác.
   - Benchmark-as-launch-proof: Devin SWE-bench 13.86% vs 1.96% (nêu rõ 25% test set) [vendor claim]; Manus GAIA SOTA [vendor claim]. Launch post = bảng eval + system card → threshold công khai trước mắt khách.

2. **Staged tier rollout với thứ tự + mốc công khai**: Operator Pro-US-only (2025-01-23) → expand theo plan nêu trong launch post; ChatGPT agent Pro/Plus/Team ngày 1 → Enterprise/Edu 2025-08-08; ChatGPT Work Pro/Ent/Edu → Plus/Business "over next few days"; Claude Code preview→GA 87 ngày; Anthropic Cowork-merge Pro/Max → Team/Free → Enterprise (admin báo trước ≥30 ngày). Gate = blast-radius containment theo tier.

3. **Nhãn "research preview"/"beta"/Labs có chức năng gate**: Operator gọi thẳng "research preview… evolve based on user feedback"; Claude Code "limited research preview"; Opal sống trong Google Labs US-only; Artifacts-apps "beta" kèm non-goals công khai ("no external API calls yet"). Nhãn giới hạn kỳ vọng + quyền mở rộng — là contract với user.

4. **Dogfooding làm pre-launch evidence**: OpenAI "nearly 100% of teams inside OpenAI use ChatGPT Work and Codex" [vendor claim, 2026-07]; Anthropic công bố cách teams nội bộ dùng Claude Code ([2025-07-24](https://www.anthropic.com/news/how-anthropic-teams-use-claude-code)) trước/song song expansion; Cognition "we use Devin Review for every PR" [vendor claim, 2026-02]. Dogfood dùng như *proof artifact* trong chính launch comms.

5. **Waitlist/invite như demand-gauge**: Devin ~9 tháng waitlist + weekly invites trước GA; Manus <1% waitlist rồi paid sau 3 tuần, open sau funding. Scarcity vừa đo demand vừa giới hạn blast radius khi capability chưa ổn.

---

## PHẦN 3 — KILL / PIVOT GATES: cái gì bắn còi kết thúc

| Product | Sống | Kill trigger công khai / suy ra | Kiểu kill |
|---|---|---|---|
| ChatGPT plugins | 2023-03 → 2024-04-09 (~13 tháng) | Supersession: GPTs "full feature parity + more"; plugins ~1k vs GPTs "hundreds of thousands" | Replace ([help center](https://community.openai.com/t/error-plugins-are-no-longer-supported/715523)) |
| GPT Store monetization | Announce 2023-11, live 2024-01 → vẫn pilot invite-only 2024-10 | Revenue-share chỉ pilot nhỏ, analytics thiếu; commenter suy ra "not enough popular GPTs" | **Zombie** — không kill hẳn, ngừng đầu tư ([WIRED 2024-10-11](https://www.wired.com/story/openai-gpt-store/)) |
| Operator (standalone) | 2025-01-23 → 2025-08-31 (~7 tháng) | Query misallocation (user gửi task hợp deep research hơn); secondary sources nói thêm reliability gap trên commerce flows | **Merge vào front door** ([openai.com](https://openai.com/index/introducing-chatgpt-agent)) |
| ChatGPT agent mode | 2025-07 → 2026-08 (~13 tháng) | Replaced bởi ChatGPT Work (GPT-5.6, Codex inside); không advance notice | Replace ([help center](https://help.openai.com/en/articles/11752874-chatgpt-agent)) |
| Meta celebrity AI bots | 2023-09 → 2024-07-30 (~10 tháng) | "Fell flat with users" (The Information); trả celeb tới ~$5M/likeness | Kill + pivot sang self-serve AI Studio; học được gì mang theo ("took a lot of learnings") ([Verge](https://www.theverge.com/2024/7/30/24209918/meta-celebrity-lookalike-ai-chatbots-moves-on), [BI](https://www.businessinsider.com/meta-scraps-kendall-jenner-tom-brady-celebrity-ai-chatbots-2024-8)) |
| Meta AI character profiles | 2023 → 2025-01-03 | Viral backlash "creepy and unnecessary"; most đã ngừng post từ trước | Kill trên reception evidence ([NBC](https://www.nbcnews.com/tech/social-media/meta-ai-insta-shuts-character-instagram-fb-accounts-user-outcry-rcna186177), [Guardian](https://www.theguardian.com/technology/2025/jan/03/meta-ai-powered-instagram-facebook-profiles)) |
| Cortana | 2015 → 2023-08 (~8 năm; deprioritize từ 2019) | Strategic supersession bởi GPT-4 Copilot; iOS/Android kill 2021, Windows app 2023 | **Slow fade → retire** ([TechCrunch](https://techcrunch.com/2023/08/04/microsoft-kills-cortana-in-windows-as-it-focuses-on-next-gen-ai/), [MS support](https://support.microsoft.com/en-US/cortana/end-of-support-for-cortana)) |
| Google+ consumer | 2011 → 2019-04-02 (~8 năm) | **Quantified engagement kill**: "90% of Google+ user sessions are less than five seconds" + API bug (Project Strobe); announce 2018-10, 6 tháng wind-down | Kill có metric công khai + giữ enterprise version ([Google blog](https://blog.google/innovation-and-ai/technology/safety-security/project-strobe/), [FAQ](https://support.google.com/answer/2451065)) |
| Stadia | 2019-11 → 2023-01-18 (~3 năm) | "Hasn't gained the traction with users that we expected"; refund toàn bộ hardware+game | Clean kill + restitution ritual ([Google blog](https://blog.google/products-and-platforms/products/stadia/message-on-stadia-streaming-strategy/)) |
| Google Assistant | 2016 → 2025 (~9 năm) | Succession sau khi "millions already made the switch" sang Gemini | Migrate-then-kill ([Google blog](https://blog.google/products-and-platforms/products/gemini/google-assistant-gemini-mobile/)) |
| Alexa skills model | ~2015 → 2025-02 | Superseded: Alexa+ thay "skills" bằng "experts" + agentic SDKs (LLM reasoning) | Architecture rewrite, không gọi là kill ([Amazon](https://www.aboutamazon.com/news/devices/new-alexa-generative-artificial-intelligence), [dev blog](https://developer.amazon.com/en-US/blogs/alexa/alexa-skills-kit/2025/02/new-alexa-announce-blog)) |
| Harvey proprietary legal model | ~2022-23 → ~2024-25 | **Own eval** (BigLaw Bench) chứng minh frontier models tốt hơn model riêng | Kill tài sản, giữ workflows ([Sacra](https://sacra.com/c/harvey/)) |
| Devin $500 tier | 2024-12 → 2025-04 (~4 tháng) | Adoption stalled dưới giá entry (secondary: SiliconANGLE/TechCrunch) | Price-tier kill, product giữ nguyên |
| GPT-5 model-picker removal | 2025-08-07 → ~08-12 (~5 ngày) | Backlash: attachment tới 4o + router bug ngày đầu | Kill **đảo ngược** nhanh ([TechCrunch](https://techcrunch.com/2025/08/12/chatgpts-model-picker-is-back-and-its-complicated/)) |
| Mosseri / "AI slop" rebalancing | 2025-12-31 | "Improve ranking for originality", label AI, verify authentic | Không kill — recalibrate ranking trên authenticity evidence ([Threads/Mosseri](https://www.threads.com/@mosseri/post/DS76UiklIDf), [Verge](https://www.theverge.com/news/852124/adam-mosseri-ai-images-video-instagram)) |

**Pattern kill chung:** (i) trigger là *metric tiếp xúc với artifact* (engagement, query-mix, eval của chính mình) chứ không phải calendar; (ii) kill mặc định = **merge/supersede**, capability sống sót surface chết; (iii) có ritual công khai ngắn (postmortem-lite: lý do 1 câu + restitution cho user khi cần — Stadia refund, Assistant migration notice); (iv) lifespan standalone ngắn và co dần: Operator 7 tháng, agent mode 13 tháng, Atlas ~9 tháng, Meta bots ~10 tháng — frontier kill nhanh nhất khi product là *surface* tách rời front door.

---

## PHẦN 4 — BREADTH vs DEPTH: dữ liệu sequencing

**Depth-first thắng khi buyer có trust-bar (vertical, regulated, high-cost-of-error):**
- Harvey: legal-only trước, 50% Am Law 100, ~$400M ARR [Sacra]; kể cả khi giết model riêng vẫn giữ moat ở workflows+distribution. Expand ngang chỉ sau khi chiếm vertical.
- Hebbia: finance-only, "30% asset managers" [vendor claim], profitable; expand law/pharma sau.
- Devin: SWE vertical trước; expand bằng *modes trong cùng domain* (Search/Wiki/Review/Planning) + M&A (Windsurf) — không nhảy vertical.

**Breadth thắng chỉ khi có (a) front door + (b) spine:**
- OpenAI/Anthropic breadth được vì sở hữu model + channel: mọi capability gập vào một front door (agent mode, one Claude). Breadth ra ngoài front door chết (Operator standalone, Atlas).
- Genspark: breadth không cần sở hữu model (dùng 80+ tools, third-party models) NHƯNG phải có spine: 6.0 gộp mọi suite dưới SecondBrain persistent memory + GenTeam — và suites chia theo *artifact type*, không theo business-domain. $100M ARR/9 tháng [vendor claim].
- Manus breadth: viral spike → phải chuyển paid/teams; durability chưa chứng minh [suy luận].

**Breadth-không-spine chết hoặc zombie:** GPT Store (marketplace breadth, không monetization depth → zombie), Meta celebrity bots (persona breadth, không utility → kill <1 năm), Alexa skills (catalog breadth, thin utility → superseded).

**Kết luận phần này:** evidence ủng hộ "one deep domain beats N shallow studios" **có điều kiện**: unit sống sót là *front door + spine*, không phải studio. "N shallow" chết khi là N *product/surface*; sống khi là N *capability* trong một front door (artifacts/apps/skills của Claude; suites của Genspark). Harvey làm chứng depth tạo trust-bar moat; Genspark làm chứng breadth chỉ trả tiền khi có memory spine gộp.

---

## PHẦN 5 — Synthesis cho EWCP: 3 kill conditions trên cân frontier

### (a) Velocity gate: "một studio không xong trong ≤3 sessions → shrink scope"
- Frontier tương đương: KHÔNG ai dùng time-box ngắn cho scope — lifespan kill ngắn nhất vẫn ~7-10 tháng (Operator, Meta bots). Nhưng frontier gate đều **evidence-shaped** (query-mix, engagement metric, own-eval), không calendar-shaped.
- Đánh giá: gate của ta đúng ở chỗ nó là *scope-shrink trigger*, không phải kill — tương đương "shrink to Labs/beta" hơn là shutdown. Nhưng "3 sessions" đo build-velocity, không đo demand — rủi ro giết một domain đúng vì scaffolding kém [suy luận]. Gợi ý hiệu chỉnh: giữ ≤3 sessions làm *checkpoint ép shrink*, nhưng cấm dùng nó làm kill-signal đơn độc; kill quyết ở usage/persona evidence (gate b).
- Frontier-harder hay softer? Frontier **mềm hơn về thời gian, cứng hơn về metric** — mỗi kill đều gắn con số cụ thể (90% sessions <5s; own-benchmark). Gate (a) của ta ngược: cứng về thời gian, mềm về metric ("not done" chưa định nghĩa deliverable-measurable). Cần định nghĩa "done" = artifact có VerificationManifest chạy được trên ≥N doc thật — measurable, không cảm tính.

### (b) Persona gate: "buyer engage inbox+manifest chứ không engage studio-spawn → kill studios"
- Frontier tương đương **mạnh nhất trong 3 gate**: OpenAI giết Operator standalone vì query-mix chứng minh user muốn ở trong chat; Anthropic merge Cowork vì user "không quyết được task thuộc tool nào"; Meta giết persona-bots vì engagement flop; Google+ "90% <5s".
- Đánh giá: gate này frontier-validated và đúng chiều — người mua ở kênh họ đã có (inbox/email), không ở surface mới ta spawn. Khuyến nghị: **định danh metric** — đo engagement trên artifact (manifest được mở/actioned, correction được submit, email reply-rate) chứ không đo "buyer có join call". Đây là kill-criterion chính của EWCP; giữ ở vị trí primary.
- Lưu ý chiều ngược: một số kill-frontier là *chậm phản ứng* (GPT Store zombie, Cortana fade nhiều năm) — với runway của EWCP thì không được phép zombie; kill phải nhanh hơn frontier [suy luận].

### (c) Commoditization gate: "horizontal agent ship per-task workspace+verification trước → prosumer tier chết"
- Phần "per-task workspace" **đã xảy ra**: ChatGPT Work ship finished deliverables (sheets/slides/docs/web apps) từ 2026-07; Claude Cowork làm việc trên files user chọn; Genspark suites theo artifact-type. Nửa đầu của trigger đã fire.
- Phần "**verification** first" **chưa xảy ra**: không horizontal nào ship end-state verification manifest / sealed-evidence-per-run; họ ship citations (Hebbia, ChatGPT citations) và review-UX (Devin Review) — nhưng verification-as-contract vẫn là whitespace [suy luận]. Điều này khớp thesis EWCP (moat = validators + correction data).
- Đánh giá: trigger của gate cần **siết lại** — kill prosumer tier khi horizontal ship *verified* per-task workspace (state-check + correction loop + evidence trail), không phải khi họ ship deliverable workspace (đã ship rồi). Nếu giữ trigger hiện tại, gate sẽ báo "đã chết" sai — workspace đã commoditized nhưng tier vẫn sống được vì verification chưa commoditized [suy luận].
- Bằng chứng phụ về "prosumer tier chết": Devin $500→$20 sau adoption stall; GPT Store monetization không bao giờ scale → creator-tier hình thành không nổi. Horizontals ép giá/tier là thật — nhưng nó giết *pricing power*, chưa giết *verified-workflow niche*.

### Gates frontier có mà EWCP đang thiếu
1. **Launch eval threshold theo tên** (ASL-3 / Preparedness-style): không có bar "được đưa artifact ra buyer khi nào". Hiện chỉ có spike falsifiers kỹ thuật. Thiếu một *precautionary bar* cho domain mới: "validator bắt được ≥X% seeded error trên corpus thật đã anonymize trước khi buyer chạm artifact" — quan trọng gấp đôi vì target VBSE là regulated buyer (Harvey lesson: trust là product).
2. **Staged exposure ladder với evidence-to-advance**: frontier luôn ghi thứ tự tier (Pro-US → Plus → Enterprise) và label ("research preview", "beta", "Labs"). EWCP cần tương đương: concierge → design-partner (kế toán của founder) → VBSE pilot → self-serve; mỗi bước nêu evidence được phép đi tiếp.
3. **Kill-merge ritual + postmortem-lite**: frontier kill mặc định = merge capability vào front door/platform, capability sống sót; và nói 1 câu lý do công khai. EWCP nên có ritual: studio chết → validators/parsers/correction-data **merge về wedge platform** (không xóa), + postmortem 1 trang ghi metric nào bắn. Vừa tích lũy moat (validators là moat thật) vừa nuôi evidence archive.
4. **Dogfood-as-precondition**: OpenAI "~100% teams", Cognition "every PR", Anthropic internal-usage post — dogfood được dùng như *launch artifact*. EWCP đã có hướng này (invoice thật qua kế toán của founder) — nên nâng thành **hard gate**: không có artifact nào ra design partner nếu chưa chạy trên doc thật trong chuỗi nội bộ.

---

## Kết luận cho EWCP

Bộ 3 kill conditions của EWCP **đúng hướng và frontier-shaped hơn tưởng tượng**: kill trigger của cả ba đều là evidence trên artifact/behavior chứ không calendar — đúng chuẩn Google+ (engagement metric), Harvey (own-eval), Operator (query-mix). Hai điểm cần siết: (i) metric phải định danh cụ thể (engagement-on-artifact, seeded-error catch-rate) trước khi gate có ý nghĩa; (ii) commoditization trigger phải chỉ vào *verified* workspace — phần đó horizontal chưa ship.

3 cơ chế frontier nên adopt, theo thứ tự ưu tiên:

1. **Usage-evidence gate làm kill-signal chính** (giữ persona gate, gắn metric: % manifest được buyer mở/action trong vòng X ngày, correction-submit rate trên doc thật). Frontier chứng minh đây là trigger duy nhất mọi kill bên ngoài đều quy về — Operator, Meta bots, Google+ đều chết vì engagement-on-artifact, không phải vì build chậm.
2. **Launch eval threshold + staged ladder** (ASL-style precautionary bar): trước khi artifact chạm buyer, validator phải bắt ≥ ngưỡng seeded-error trên corpus thật anonymized; lộ trình exposure concierge→design-partner→pilot→self-serve, mỗi bước ghi evidence-to-advance. Trust-bar của buyer regulated (VBSE) đòi hỏi đúng kiểu gate này — Harvey thắng bằng trust, Stadia/Google+ chết vì ship breadth trước traction.
3. **Kill-merge default + postmortem 1 trang**: studio/scope chết → capability (validators, parsers, correction data) merge về wedge platform thay vì xóa; postmortem ghi đúng metric đã bắn. Đây là cách frontier giữ moat khi kill (CUA→API, Operator→agent, bots→AI Studio) và cách EWCP biến mỗi lần kill thành tài sản moat thay vì sunk cost.

Verdict tổng: **adopt cả 3**; gate hiện tại mềm ở chỗ chưa định danh metric, không phải ở chỗ quá nhanh — frontier evidence không phản bác việc kill nhanh (với đơn vị chi phí là sessions, kill chậm mới là phi lý).
