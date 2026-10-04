# GATE 2 — "DONE/VERIFIED" GATE: Frontier products quyết định & báo hiệu output đáng tin như thế nào

*Council research note cho EWCP. Mọi claim external đều có URL hoặc nhãn [suy luận]/[vendor claim]/[giả định].*

---

## 1. Survey từng sản phẩm

### 1.1 Devin (Cognition)

**Done = gì:** Chủ yếu self-report, có *optional* schema gate. V3 API có `structured_output_required`: khi `true`, agent *bắt buộc* gọi `provide_structured_output` với `is_final=true` trước khi kết thúc turn; schema chỉ validate *hình dạng* output, không validate tính đúng. [docs.devin.ai/api-reference/v3/sessions](https://docs.devin.ai/api-reference/v3/sessions/post-organizations-sessions). Session statuses phân biệt `finished` vs `blocked`/`error` — nhưng verdict nội dung vẫn do agent tự tuyên bố.

**Trust signaling:** Devin 2.1 giới thiệu **Confidence Ratings 🟢🟡🔴** — agent tự chấm confidence "at the start of the session, after creating a plan, whenever answering a question"; Cognition claim 🟢 "resulting in twice the likelihood of a merged PR compared to 🔴" [vendor claim: https://cognition.com/blog/devin-2-1]. Đây là confidence *tiền-hành* (self-assessed), không phải verification hậu-kỳ. Ngoài ra **Devin Review** quét PR riêng biệt, gắn nhãn Bugs/Flags/Security với severity tiers (Severe/Non-severe, Critical/Warning) — per-finding confidence labeling trên artifact. [docs.devin.ai/work-with-devin/devin-review]

**User re-verify:** Testing mode — agent tự chạy app end-to-end, **quay video gửi user làm bằng chứng** ("sends you video recordings as proof"). [docs.devin.ai/work-with-devin/testing-and-recordings]. Lưu ý: evidence do chính agent sản xuất — không có third-party re-verification hay public attest.

**Failure handling:** Confidence thấp → hỏi clarifying questions, "will wait for user approval when it is unsure about its plan" [cognition.com/blog/devin-2-1]. Testing docs yêu cầu "After CI is green and any review comments are addressed, Devin executes the test" — tức failure được surface qua CI/review trước khi agent claim xong.

**Eval evidence:** Chỉ có claim correlation giữa 🟢 và merge rate [vendor claim]; không public numeric launch gate.

### 1.2 Claude (Anthropic) — Artifacts & Citations

**Done = gì:** Artifacts được thiết kế là *draft để iterate* — "Your initial creation is just the starting point", iterate bằng follow-up, fork, "Fix with Claude". Không có trạng thái "verified/final" nào trong UI. [claude.com/resources/tutorials/use-artifacts...]. [suy luận] Artifact mặc định là draft — "done" hoàn toàn do user quyết định khi ngừng iterate.

**Trust signaling:** Citations API (GA 6/2025) là điểm mạnh: API *trích `cited_text` trực tiếp từ documents* → "citations are **guaranteed to contain valid pointers** to the provided documents" — tức citation→source pointer được enforce bằng mechanism (deterministic extraction), không phải model tự viết link. [docs.anthropic.com/en/docs/build-with-claude/citations; claude.com/blog/introducing-citations-api]. Nhưng đây là guarantee về *pointer đúng*, không phải claim đúng.

**User re-verify:** Click citation → thấy đoạn gốc trong document. Không có persistent attestation hay replay.

**Failure:** iterate trong chat; không có verification-failure state.

**Eval:** Anthropic claim "in Anthropic's evaluations, the citations feature is significantly more likely to cite the most relevant quotes" [vendor claim — không public methodology].

### 1.3 ChatGPT agent (OpenAI)

**Done = gì:** Self-report; deliverable trả về dạng message + files; agent "will pause for clarification or confirmation" [help.openai.com/articles/11752874-chatgpt-agent].

**Trust signaling:** "outputs include source links or screenshots" [help center, ibid]. Đáng chú ý: ~8/2026 OpenAI **giấu nút Sources xuống menu "More actions → View sources"** trong một số sessions — citation visibility bị giảm một click [relevantaudience.com/geo/chatgpt-sources-button-buried/]. Gates của agent là *action-time* (user confirmation trước hành động có hậu quả, "Watch Mode" bắt buộc giám sát khi gửi email, refusal cho high-risk tasks như chuyển khoản) — **kiểm soát hành động, không phải kiểm chứng output**. [openai.com/index/introducing-chatgpt-agent/; system card PDF: cdn.openai.com/pdf/6bcccca6-.../chatgpt_agent_system_card_launch.pdf]

**User re-verify:** Click sources panel. Không replay/hash.

**Failure:** confirmation prompts, refusals; không có "deliver with warnings" tier.

**Eval:** System card mô tả mitigations + evaluations về safety (prompt injection...), không public quality-gate threshold.

### 1.4 Perplexity — reference point cho provenance UX

**Done = gì:** Mỗi answer là final ngay khi sinh — không có draft tier.

**Trust signaling:** Inline citations hầu hết mọi answer + **source labels**: shield icon với nhãn Government/Academic/Trusted do "source review process" chấm theo domain (corrections policy, authorship, news-vs-opinion separation); "no label does not mean a site is low quality". [perplexity.ai/help-center/en/articles/20260806-understanding-source-labels]. Đây là **domain-level trust badge**, không phải per-claim verification.

**Evidence quan trọng cho EWCP:** Audit độc lập cho thấy provenance ≠ correctness — ~1/6 citations không support claim đi kèm (Fonzy 500-query study: 94% answers có citation nhưng chỉ 83.3% citations back claim) [fonzy.ai/blog/does-perplexity-cite-sources]; Stanford-style audit: ~1/4 citations không support statement [citeowl.com/blog/does-perplexity-make-up-citations]; CJR Tow Center: Perplexity sai 37% queries nhận diện article/publisher/URL [cjr.org, via fonzy]. Và Datos: chỉ ~18% user click qua source [fonzy, ibid] → hầu hết user coi citation là "proof" mà không check.

**User re-verify:** click-through thủ công. Không re-run.

**Eval:** không public.

### 1.5 Genspark Super Agent

**Done = gì:** Agent tự decompose → execute → "deliver" file cards; file delivered được lưu vào project, downloadable, shareable riêng lẻ [genspark.ai/helpcenter/super-agent]. Done = "agent delivered file" — self-report.

**Trust signaling:** Marketing claim "Reliable: Significantly fewer errors and hallucinations" nhờ Mixture-of-Agents cross-check [vendor claim: genspark.ai/blog/genspark-super-agent]. Không có citation→claim mapping, không verification badge, không draft tier nào được document. [suy luận] MoA cross-check là *generation-time ensemble*, không tạo audit trail cho recipient.

**User re-verify:** không có cơ chế ngoài tự đọc file.

**Failure:** steerable refinement qua chat.

### 1.6 Harvey & Hebbia — enterprise trust UX

**Harvey:**
- Done: answer kèm citations tới "exact sources"; docs khuyên "Avoid Requesting Citations Explicitly" vì tự generate khi phù hợp. **Explicit two-tier by policy:** "Harvey is engineered to minimize hallucinations, but *human verification is critical*" — tức AI output mặc định là draft-cho-lawyer-review. [eu.help.harvey.ai/articles/getting-started-with-harvey]
- Trust signaling: tích hợp LexisNexis → citation-supported answers + **Shepard's® Citations** — visual flags cho biết case còn "good law" hay đã bị overruled/criticized/followed — *external authority check* trên từng citation, không chỉ pointer. [help.harvey.ai/articles/ask-lexisnexis]
- Eval gate (public chi tiết nhất trong ngành legal AI): 3 pillars — expert-curated golden retrieval sets (precision/recall/NDCG), side-by-side expert A/B + Likert 1-7 cho answer quality (ví dụ GPT-4.1 vs 4o: mean 5.10→5.63, statistically significant), automated eval pipeline trả về **grade + confidence score cho chính cái grade đó**. [harvey.ai/blog/scaling-ai-evaluation-through-expertise]
- User re-verify: lawyer click tới source; không sealed artifact.

**Hebbia:**
- Done: "fully verifiable synthesis with citations" [vendor claim: hebbia.com/blog/matrix-and-openai-o1-smarter-ai-agents].
- Trust signaling: **Iterative Source Decomposition (ISD)** — "claims that link directly to the original document quotation... provides an audit trail to the precise source supporting the insight" — claim-level provenance, model-agnostic. [hebbia.com/blog/inside-hebbias-deeper-research-agent]
- User re-verify: audit trail → document quote. Vẫn là *inspection*, không phải re-execution.
- Eval: không public methodology chi tiết.

### 1.7 Google — Gemini double-check & Vertex grounding

**Gemini "double-check response"** (ra mắt ~7/2024): user bấm nút → Gemini dùng Google Search re-check từng statement và **tô màu per-claim**: green = tìm thấy content tương tự, orange = không tìm thấy, không màu = không đủ info để đánh giá. [indianexpress.com/article/technology/artificial-intelligence/google-gemini-check-ai-generated-information-using-google-search-9453995/; support.google.com/gemini/answer/13275745]. Đây là **consumer-facing per-claim verification tier gần nhất với ý tưởng UNVERIFIED/VERIFIED** — nhưng (a) user-triggered, không auto-run; (b) ephemeral, không persist trên artifact; (c) verify bằng "có content tương tự trên web" chứ không re-check logic.

**Vertex AI grounding (API level):** `GroundingMetadata.groundingSupports` map *từng text segment* → grounding chunks kèm `confidenceScores` — machine-readable per-claim confidence + webSearchQueries + searchEntryPoint để render. [cloud.google.com/vertex-ai/generative-ai/docs/reference/rest/v1/GroundingMetadata; .../grounding-search-suggestions]. Signal mạnh nhất ở API layer trong toàn bộ survey: per-segment, có score, có source chunk.

**General stance:** "Gemini Apps can make mistakes... double-check responses" — Google đẩy trách nhiệm verify về user. [support.google.com/gemini/answer/16279220]

### 1.8 Cursor & coding-agent verifiers — ai chạy test trước khi khai "done"?

**Cursor:** Agent Review = dedicated code review trên local changes, *có thể auto-run sau mỗi agent task/commit*, 2 depth levels [cursor.com/docs/agent/agent-review]. Bugbot review PR mỗi push, tìm logic bugs (khác với lint), có Bugbot Autofix spawn Cloud Agent fix luôn; BUGBOT.md support standards kiểu "Require tests for backend changes" [cursor.com/docs/bugbot.md]. Agent có thể tự viết test + browser-check UI [cursor.com/learn/reviewing-testing]. **Nhưng** tất cả là advisory — không có gate cứng: user vẫn là người quyết định merge.

**GitHub Copilot coding agent — mô hình gate rõ nhất trong survey:**
- Opens **draft PR tagged [WIP]**, push commits khi làm; khi xong mới update title/description và tag reviewer. [github.blog/ai-and-ml/github-copilot/github-copilot-coding-agent-101-...]
- **"coding agent's pull requests require human approval before any CI/CD workflows run"** + "All pull requests require independent human review since Copilot can't approve or merge its own work" + "can only push to copilot/* branches".
- Trong ephemeral dev env (GitHub Actions-powered) agent tự "explore codebase, make changes, **run tests and linters**" [docs.github.com/copilot/.../customize-the-agent-environment].
- → **Draft PR chính là UNVERIFIED tier tồn tại thật trong production**: artifact mang trạng thái draft *trên chính nó*, chuyển trạng thái bởi external gate (CI + human), không phải agent tự khai.

**OpenAI Codex cloud:** agent chạy "terminal commands in a loop... tries to validate its work" trong container riêng; launch post claim "Codex provides **verifiable evidence of its actions through citations of terminal logs and test outputs**... When uncertain or faced with test failures, the Codex agent explicitly communicates these issues" và kèm disclaimer "It still remains essential for users to manually review and validate all agent-generated code" [openai.com/index/introducing-codex/]. [suy luận] "Citations of terminal logs" = provenance-tới-execution-evidence — gần nhất với ý tưởng manifest, nhưng logs do agent's env sản xuất, không sealed, không re-executable.

### 1.9 Manus

- Done: lifecycle `running/stopped/waiting/error`; docs *explicitly cảnh báo* "read task.detail before treating a stopped Agent run as complete" vì `has_running_background_jobs` — task "stopped" chưa chắc "done" [open.manus.ai/docs/v2/task-lifecycle]. Structured output option: JSON Schema, agent "guarantees a result conforming to that schema" [open.manus.ai/docs/v2/structured-output] — giống Devin: validate shape không validate truth.
- Trust signaling: **public Replay URL** (`manus.im/share/<id>?replay=1`) replay toàn bộ thinking + tool steps [manus.im/docs/features/wide-research; github.com/hodorwang/manus-guide]. Shareable — recipient xem lại *process*, gần nhất với "audit trail công khai" trong survey. Marketing: "cites sources and validates information across multiple references" [vendor claim: manus.is].
- User re-verify: replay + download files. Replay là *recording*, không phải re-verification của kết quả.
- Failure: `waiting` + `task.confirmAction` cho action confirmations — gate ở action-time như ChatGPT agent.

### 1.10 Sierra & Decagon — enterprise agent QA

**Sierra:** hai lớp — **Supervisors**: AI guardrail chạy *song song real-time* với mỗi response, "verifying facts, enforcing policy, redirecting... or escalating to a human" + **Monitors**: LLM-as-judge review *mọi* conversation post-hoc cho quality/sentiment/compliance. Quan trọng: "Who monitors the monitors" — mỗi monitor tự đi qua eval loop với human-labeled conversations + model agreement trước khi deploy [sierra.ai/blog/confidence-in-every-conversation; sierra.ai/blog/agent-monitoring]. Đây là **verification-as-platform-service**: verification được outsource cho model khác, kết quả nội bộ — end user không thấy verdict.

**Decagon:** **Simulations** = test suite pre-deploy + mỗi update: auto-generate tests, "checkpoints at every stage" (đúng action, đúng data/tool, đúng business logic "at the exact moments intended"), inspectable "evaluation model rationale" cho từng pass/fail; **CI/CD integration** — "test every agent version... meets the quality bar without regressions" + scheduled regression runs; **Watchtower** = always-on monitoring post-deploy [decagon.ai/product/testing-qa; decagon.ai/modules/testing; decagon.ai/product/watchtower]. → **CI-for-agents**: gate = sim suite pass, nhưng threshold không public [vendor claim — không có "we don't ship under X%"].

### 1.11 OpenAI evals practice (public record)

- Framework public: evals = Specify → Measure → Improve; "golden set" curated bởi domain experts, error analysis → taxonomy of errors, dedicated test env mirror production; frontier evals gate models, "dozens of contextual evals" per product/workflow [openai.com/index/evals-drive-next-chapter-of-ai/].
- Codex-specific eval guidance: "a prompt → a captured run (trace + artifacts) → a small set of checks → a score" — deterministic checks (e.g. "did it run npm install? did it create package.json?") + rubric grading [developers.openai.com/blog/eval-skills].
- AgentKit từng có Evals product (datasets, trace grading, auto prompt optimization) — **đang wind down 30/11/2026** [openai.com/index/introducing-agentkit/] — [suy luận] managed-eval-as-product không đủ traction; eval vẫn core nhưng người dùng build qua SDK.
- **Không** có public numeric launch gate kiểu "không ship agent feature fail >X% eval set" — các con số gate giữ nội bộ.

---

## 2. Synthesis

### 2.1 Consensus về draft-vs-verified tiers — ai gần nhất?

**Không frontier product nào expose một two-tier trust model hoàn chỉnh kiểu EXPLORATORY → GOVERNED_OUTCOME cho artifact** — tức trạng thái trust đi *cùng artifact*, được chuyển bởi external check, và recipient nhìn thấy. Nhưng có 4 pattern tiệm cận:

| Pattern | Ai gần nhất | Cách label | Điểm thiếu |
|---|---|---|---|
| Draft state trên artifact, gate bởi CI+human | **GitHub Copilot coding agent** (draft PR [WIP] → open PR) | "Draft" là trạng thái nền tảng, không phải badge riêng | Gate = existing GitHub primitives (CI + review), không phải verification riêng của agent-output; không sealed |
| Per-claim verification UI | **Gemini double-check** (green/orange/none) | Tô màu trên text | User-triggered, ephemeral, verify bằng "web có nói tương tự" — không re-run checks |
| Per-claim confidence trong API | **Vertex groundingSupports** | confidenceScores per segment | Chỉ cho grounded answers, không tổng quát; consumer UI giấu score |
| Self-assessed confidence | **Devin 🟢🟡🔴** | Emoji rating per checkpoint | Confidence ≠ verification — đo trước/khi làm, không chứng nhận artifact |

Harvey là "two-tier by policy" (output = draft cho tới khi lawyer verify — nói thẳng trong docs). Sierra/Decagon là "two-tier by architecture" nhưng verdict ở nội bộ operator, recipient không thấy tier nào.

**[suy luận] Frontier đồng thuận ngầm:** (1) done = self-report của agent; (2) trust signal = *provenance* (citations, logs, replay), không phải *verdict*; (3) gate thật nằm ngoài agent — CI, human review, hoặc monitor model thứ hai. Không ai để executor tự seal kết quả; và không ai cho *recipient* (khác với operator) bề mặt re-verify độc lập.

### 2.2 Moat check — independent re-verification / sealed attestation

**Claim cần confirm/falsify:** "Không frontier nào làm sealed attestation + recipient-side independent re-verification."

**Confirmed với caveat.** Evidence:
- Mọi hệ thống surveyed rơi vào 3 nhóm: self-report (Devin structured output, Genspark, Manus schema), provenance-để-tự-check (Perplexity citations, Hebbia ISD quotes, Codex terminal-log citations, Harvey source links), hoặc route trust qua operator's existing gates (Copilot→CI+human approval, Sierra→internal monitors, Decagon→sim CI).
- Không sản phẩm nào có public `/verify`-style surface mà bên thứ ba không-trust-vendor có thể re-run checks lên output. Manus public replay là gần nhất — nhưng replay chứng minh "quá trình đã chạy gì", không chứng minh "checks còn pass trên input đã seal".
- Caveat moat: *process transparency* đã có người làm (Manus replay, Codex logs, Devin test-recording) → moat của EWCP không nằm ở "hiển thị evidence", mà ở **(a) seal hash trên input+output+checks và (b) re-execution bởi bên thứ ba** — hai thứ chưa ai ship.
- Anti-evidence cần thừa nhận: Vertex groundingSupports đã machine-readable per-claim (một mảnh của manifest); Copilot draft→open đã là two-state gate thật. Moat là *combination* + *recipient-facing* chứ không phải từng component.

### 2.3 UX patterns đáng copy

**(a) UNVERIFIED badge cho exploratory artifacts:**
- Copilot: Draft status *đi cùng artifact* (PR), không phải chỉ trong chat — mọi người mở PR đều thấy nó chưa verified. EWCP: badge phải survive export/share (watermark + header trong file, không chỉ UI chrome).
- Gemini orange-highlight = "không tìm thấy corroboration" → mẫu cho "checked but failed" state riêng biệt với "not yet checked".
- Perplexity shield labels = mẫu cho *tiered provenance* (Government/Academic/Trusted) — EWCP có thể tương tự tier theo check type (deterministic-verified vs model-judged vs self-reported).

**(b) Manifest card:**
- Codex: "citations of terminal logs and test outputs" → manifest nên link tới execution evidence, không chỉ verdict.
- Devin Review sidebar: Bugs/Flags/Security với severity levels → manifest card nên per-check verdict + severity, không một checkmark duy nhất.
- Vertex groundingSupports: segment→chunk mapping → mỗi claim/check trong manifest cần evidence pointer.
- Harvey Shepard's: external authority state trên từng source → với checks, hiển thị "check vẫn valid" vs "superseded".

**(c) Public /verify page:**
- Không có precedent trực tiếp. Gần nhất: Manus replay URL (process transparency) + Hebbia ISD audit trail (claim→quote).
- Design hint từ gaps: /verify phải *re-run* checks trên sealed inputs (hash), hiển thị seal gốc + kết quả re-run; khác replay ở chỗ replay chỉ phát lại quá khứ. Gemini double-check là mẫu "re-check on demand" — nhưng on-demand-verify của họ dùng web corroboration, của EWCP dùng deterministic re-execution → nói rõ khác biệt này trong UX copy.

---

## Kết luận cho EWCP

1. **Ship hai trạng thái artifact tường minh, và để trạng thái đi cùng artifact** — copy semantics Draft→Open của Copilot: EXPLORATORY mang badge "UNVERIFIED — receipt only" survive export (watermark/header trong file), GOVERNED_OUTCOME yêu cầu sealed manifest. Không frontier nào gắn trust-state vào chính artifact ở consumer level — đây là surface đầu tiên để claim.
2. **"Done" phải dual-channel:** agent self-report (structured output kiểu Devin/Manus, bắt buộc is_final) + verifier độc lập pass — executor không bao giờ được tự khai done. Frontier đã đồng thuận ngầm điều này (Copilot gate = CI+human, Codex = "essential for users to manually review"); EWCP chính thức hóa nó thành mechanism.
3. **Manifest ghi per-check, không per-artifact:** theo Vertex groundingSupports + Devin Review — mỗi check có verdict, severity, và evidence pointer (log/output hash). Một green check duy nhất sẽ không survive enterprise scrutiny; Perplexity đã chứng minh provenance-shallow bị over-trust (1/6 citations không support claim).
4. **Tách bạch confidence khỏi verification trong UI:** Devin 🟢🟡🔴 là pre-execution estimate — hữu ích để triage, nhưng nếu gắn lên artifact sẽ bị đọc nhầm thành "đã verify". Confidence nói "khả năng thành công", manifest nói "đã chứng minh" — đặt label khác hẳn nhau.
5. **/verify = re-execution, không phải replay.** Manus replay và Devin recording chiếm "process transparency" rồi; EWCP phải cao hơn một bậc: bên thứ ba submit manifest hash → hệ thống re-run checks → trả match/mismatch. Đây là phần moat được evidence confirm là chưa ai có.
6. **Failure semantics cứng:** theo Copilot/Codex — gate fail giữ artifact ở DRAFT/UNVERIFIED và notify, không silent-retry-thành-verified; agent phải "explicitly communicate" check nào fail (Codex pattern) thay vì deliver with vague warnings.
7. **Gate nội bộ bằng eval có đo lường trước khi gọi là "governed":** theo Harvey — golden sets + graded eval + confidence-on-the-grade; và nên publish một số đo được (vd verifier planted-fault catch rate) — frontier không ai public numeric gate, EWCP công khai sẽ là differentiator.
8. **Cảnh báo anti-pattern Perplexity:** citation chrome tạo over-trust (18% click-through, 1/6 unsupported). Nếu EXPLORATORY artifacts có citations, badge UNVERIFIED phải dominate hơn mọi provenance UI — nếu không user sẽ đọc citation như verification, đúng bẫy Perplexity đang mắc.
