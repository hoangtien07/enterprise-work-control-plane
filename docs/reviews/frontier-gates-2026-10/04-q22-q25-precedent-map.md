# Frontier gates — precedent map cho Q22–Q25 + 3 kill conditions

**Vai trò:** synthesis analyst, frontier-precedent branch. **Ngày:** 2026-10-04.
**Phương pháp:** đọc context repo (`docs/reviews/demo-council-2026-10`, `repo-base-council-2026-10`, `competitive-council-2026-10`, `docs/strategy/BASE_INTEGRATION_OPTIONS.md`, `DECISIONS_2026-10.md`) + web research trên nguồn công khai. Quy ước nhãn: `[vendor claim]` = con số từ chính vendor/PR của họ; `[suy luận]` = suy ra từ evidence; `[giả định]` = chưa kiểm chứng. Con số Sacra là estimate bên thứ ba, không phải audited.

**Verdict tóm tắt (trước, để founder đọc nhanh):**

- **Q22:** chọn **Studio đúc theo outcome** (grid đối soát + dossier + manifest card). Frontier chia rõ: ai bán cho *người giải trình* thì đúc surface theo domain artifact (Hebbia Matrix, Harvey Review Tables); workspace tổng quát chỉ thắng ở prosumer (Canva, Genspark).
- **Q23:** thứ tự founder đúng — polish đối soát trước, dossier_check sau; nhưng "polish" phải là *độ sâu validator + data thật*, không phải chrome UI. Veeva/Harvey/Datadog đều: wedge → độc quyền → **surface thứ hai là moat-surface** (Vault, Review Tables, APM).
- **Q24:** exploratory lane **không bắt buộc cho demo**; nếu có (qua PA-A) thì boundary phải ở tầng consequence (không đường nào từ lane output vào sealed manifest), không phải nhãn mỹ thuật. Nếu chọn PA-B, demo verified-only vẫn đứng được — Harvey/Hebbia chứng minh.
- **Q25:** defer prosumer — enterprise-first. Harvey/Hebbia/Glean/Veeva đều đạt $100M-quy-mô không có prosumer tier; mọi prosumer-first AI product (Jasper, Tome, Airtable) đều phải pivot lên enterprise với layoffs. Nhưng giữ "prosumer khi free-effort" làm trigger đã định nghĩa, không xóa hẳn.
- **Kill conditions:** commoditization gate có frontier precedent mạnh nhất (Jasper/Tome/Chegg). Velocity gate không có precedent — vẫn giữ được nhưng nên đổi thành "learning/traction velocity" (design partners, verified outcomes shipped) vì revenue velocity trước distribution không falsifiable.

---

## Q22 — "Studio" = màn hình nghiệp vụ đúc theo outcome pack, hay workspace tổng quát kiểu Canva/Genspark?

### 1. Frontier precedents

**Nhánh A — đúc surface theo domain artifact (cho người giải trình):**

- **Hebbia — Matrix.** Một surface duy nhất: grid hàng=documents, cột=câu hỏi — trực tiếp mô phỏng artifact mà buy-side analyst giao nộp (bảng so sánh deal). Không có canvas tổng quát. Outcome: $13M ARR *có lãi* tại Series B (7/2024, a16z lead, valuation ~$700M); Sacra ước ~$48M ARR 8/2026; "30% asset managers" dùng [vendor claim qua TechCrunch]. Nguồn: [TechCrunch](https://techcrunch.com/2024/07/09/ai-startup-hebbia-rased-130m-at-a-700m-valuation-on-13-million-of-profitable-revenue/), [Sacra](https://sacra.com/c/hebbia/), [a16z](https://a16z.com/announcement/investing-in-hebbia/), [Hebbia blog](https://www.hebbia.com/blog/introducing-matrix-the-interface-to-agi).
- **Harvey — Review Tables.** Surface đúc cho diligence/review: hàng=document, cột=question, mỗi cell có answer + reasoning + citations + **verification status** (verify/flag), versioned, embed trong Word/Outlook/Vault. Outcome: $100M ARR 8/2025 (3 năm sau launch), 500+ khách, 42% AmLaw 100. Nguồn: [CNBC](https://www.cnbc.com/2025/08/04/legal-ai-startup-harvey-revenue.html), [Artificial Lawyer](https://www.artificiallawyer.com/2025/08/04/harvey-reaches-100m-arr-42-of-amlaw-100/), [Harvey Vault](https://www.harvey.ai/platform/vault), [help.harvey.ai review tables](https://eu.help.harvey.ai/topics/review-tables).
- **Palantir — Workshop/AIP apps.** Enterprise ship surfaces đúc theo Ontology (object-type → app), không ship general editor cho operational work. [Palantir docs](https://palantir.com/docs/foundry/platform-overview/overview/).

**Nhánh B — workspace/editor tổng quát (cho prosumer/consumer):**

- **Canva.** Một general canvas phục vụ mọi loại design. Thắng lớn ở prosumer: $2.2B ARR, 185M MAU, 20M paid subs khi ra Canva Enterprise (5/2024) — **11 năm sau** khi launch 2013; bản "enterprise" 2019 thực chất chỉ là tier cho team 5–100 người. Outcome: general editor = distribution machine ở consumer, nhưng enterprise là build riêng đến rất muộn. Nguồn: [TechCrunch](https://techcrunch.com/2024/05/23/canva-launches-a-proper-enterprise-product-and-they-mean-it-this-time/), [Canva newsroom](https://www.canva.com/newsroom/news/canva-enterprise/), [BNA](https://www.businessnewsaustralia.com/articles/enterprise-roll-out--one-of-the-biggest-launches-in-canva-s-history--as-arr-hits--2-2b.html), [Wikipedia](https://en.wikipedia.org/wiki/Canva.com).
- **Genspark — AI Workspace (suite-of-studios).** 8 products trong 10 tuần (Browser, Secretary, Calls, Drive, Sheets, Slides, Super Agent). Outcome: $10M ARR/9 ngày → $36M/45 ngày [vendor claim: [Genspark blog](https://www.genspark.ai/blog/genspark-less-control-more-tools)]; $50M run-rate 5 tháng; $275M Series B, valuation $1.25B ([Businesswire](https://www.businesswire.com/news/home/20251120036880/en/), [Forbes](https://www.forbes.com/sites/annatong/2025/11/20/genspark-joins-the-unicorn-club-with-latest-funding-round/)). Buyer = knowledge worker cá nhân; churn/retention chưa được chứng minh ở enterprise `[suy luận]`.

**Quy luật rút ra:** trong tập frontier, *không có ngoại lệ* — mọi sản phẩm bán cho người phải giải trình (law, finance, enterprise ops) đều đúc surface theo artifact-of-record của domain (grid theo deal, review table theo bộ hồ sơ); mọi sản phẩm chọn general workspace đều monetize prosumer/consumer. Hai nhánh này không tranh luận — chúng trả lời hai câu hỏi khác nhau.

### 2. Decision criteria frontier dùng (inferred `[suy luận]`)

1. **Buyer phải chứng minh output hay muốn tự do sáng tạo?** Hebbia/Harvey: output là bằng chứng trong workflow có người chịu trách → surface phải làm *từng cell truy về nguồn*. Canva: output là ảnh — không ai kiểm toán.
2. **Moat nằm ở đâu?** Moat của Hebbia (ISD decomposition) và Harvey (verify per-cell + corpus LexisNexis/EDGAR) chỉ *hiển thị được* qua domain surface. General canvas làm moat thành invisible backend → không kể được câu chuyện.
3. **Distribution top-down hay bottom-up?** General editor thắng khi có flywheel share tự nhiên (Canva link, Genspark referral). Enterprise gated-outcomes không share được ra ngoài → flywheel này không tồn tại để exploit.

### 3. EWCP vs họ

| Tiêu chí | EWCP | Precedent khớp |
|---|---|---|
| Buyer = người giải trình (kế toán trưởng, kiểm soát, CTCK) | ✅ đúng | → Harvey/Hebbia |
| Moat = sealed evidence + verify end-state, cần *hiển thị* | ✅ manifest card, per-row verify status | → Review Tables pattern |
| Distribution bottom-up có flywheel share | ❌ không (outcome sealed = nội bộ tenant) | → Canva/Genspark không transfer |
| Deliverable diversity cao không đóng khung được | ❌ — outcome packs định nghĩa sẵn shape | → không cần canvas tổng quát |

**Precedent có transfer không?** Có — vì ba tiêu chí quyết định của frontier đều nghiêng cùng phía. Rủi ro duy nhất của nhánh đúc-surface: mỗi outcome pack cần surface riêng → chi phí build tuyến tính theo packs; điều này *đã có* trong repo (`commodity surfaces` — grid đối soát tái dùng được cho dossier vì cùng pattern "hàng=chứng từ, cột=check") `[suy luận]`.

### 4. Recommendation

**Chọn Studio đúc theo outcome pack** (grid đối soát + dossier view + manifest card), dùng chung primitive "rows=documents, cols=checks/questions" của Hebbia/Harvey. Workspace tổng quát là trả lời cho câu hỏi khác (prosumer breadth) — không phải câu hỏi của EWCP.

**Confidence: cao.** Evidence tags: precedents có outcome đo được (ARR, % AmLaw), label `[vendor claim]` đã ghi nơi cần.
**Falsifier:** (a) trong ≥2 demo đầu với prospect thật, khán giả không map được grid vào việc của họ (surface shape mismatch); (b) một general-workspace player ký được deal regulated-VN với attestation (thị trường chứng minh generic surface đủ).

---

## Q23 — Thứ tự Studio: polish đối soát (đã build) → dossier_check. Đúng chưa?

### 1. Frontier precedents

- **Veeva — wedge → moat-surface.** 2007: chỉ Veeva CRM cho pharma; đến khi "indispensable to Big Pharma" ([Forbes](https://www.forbes.com/sites/alexkonrad/2017/05/23/veeva-second-act-pushes-stock-to-new-highs/)) mới bắt đầu second act Vault (2010–2011, [Wikipedia](https://en.wikipedia.org/wiki/Veeva_Systems)) — và Vault chính là *content/dossier management product*, moat sâu hơn CRM wedge. FY2026 revenue $3.195B. Sequence: wedge commodity → chiếm distribution → **surface thứ hai là moat-surface**, không phải thêm wedge.
- **Harvey — Assistant trước, Review Tables sau.** Assistant (chat research/drafting — surface *tổng quát hơn*, tương đối commodity) chạy ~2 năm trước; Vault + Review Tables (surface đúc-domain, moat) upgrade lớn 11–12/2024 ([harvey.ai](https://www.harvey.ai/blog/introducing-the-next-version-of-vault), [release notes](https://help.harvey.ai/release-notes/page/11)) — khi ARR đã ~$50M. → $100M ARR 8/2025.
- **Datadog — một product 5–6 năm trước khi mở pillar thứ hai.** Infra monitoring 2010–2016; APM 2016–17; Log Management 2018 ([Wikipedia](https://en.wikipedia.org/wiki/DataDog), [r40](https://r40.io/stocks/ddog/)). Mở rộng chỉ sau khi wedge = distribution standard; product thứ hai (APM) là tầng moat sâu hơn (tracing ≠ commodity dashboards).
- **Counter — Genspark breadth-first.** 8 studios trong 10 tuần, $50M run-rate 5 tháng — nhưng đây là prosumer land-grab; không có evidence về durability `[suy luận — chưa đủ thời gian để quan sát retention]`.
- **Counter — Hebbia single-surface.** 5 năm vẫn gần như một surface → polish-chiều-sâu cũng là lựa chọn hợp lệ.

**Quy luật rút ra:** ở enterprise AI, gần như phổ biến là "wedge surface trước → moat-surface sau", vì (i) moat-surface cần distribution + data từ wedge, (ii) moat-surface đắt hơn nên chỉ build sau khi wedge chứng minh pull. Không thấy frontier nào build moat-surface trước rồi wedge sau.

### 2. Decision criteria

1. Surface #2 có tái dùng data/validator/distribution của #1 không? (Veeva: Vault dùng chung Vault platform + quan hệ pharma; Harvey: Review Tables đọc Vault corpus; Datadog: APM dùng chung agent/agent install base.)
2. Wedge đã đến trạng thái "đủ tin để khách giao việc tiếp" chưa? (Cả 3 precedents đều expand *sau* khi wedge đã là standard.)
3. Surface nào là *moat-visible*? Veeva = Vault, Harvey = Review Tables, Datadog = APM — đều là cái đến sau.

### 3. EWCP vs họ

- `invoice_recon` = wedge (validator nội sinh, đã build, demo được) ↔ tương đương Harvey Assistant / Veeva CRM.
- `dossier_check` = moat-surface: tái dùng `classify.py` (đã nhận 7 loại chứng từ) + data dossier Ningbo thật chỉ founder có — đúng pattern "surface thứ hai chạy trên tài sản wedge để lại". Cross-check MST/HAWB giữa các chứng từ = loại check golden-free mà moat cần.
- Điểm khác biệt cần ghi nhận: các precedent "polish wedge" nghĩa là đào sâu **validator + data thật + độ phủ ngoại lệ**, không phải polish UI. Veeva polish CRM = depth workflow pharma, không phải đẹp hơn `[suy luận]`.

### 4. Recommendation

**Giữ thứ tự founder: polish đối soát → dossier_check.** Nhưng định nghĩa lại "polish" = (a) golden-free validators đủ để chịu data thật của kế toán trưởng, (b) quarantine-per-file + exceptions-not-fatal (phần depth mà red-team §1b chỉ ra hệ thống đang ~0 lỗi tự phục hồi), (c) data thật `real_anonymized/`; sau đó dossier_check là surface #2. Thứ tự này cũng là thứ tự demo 5 phút trong `04-red-team-gap` — beat breadth đến sau beat depth.

**Confidence: cao.**
**Falsifier:** nếu trong demo thật, prospect hỏi "check bộ chứng từ chi hộ" trước/thường xuyên hơn "đối soát sổ" → moat-surface thành wedge thật, reorder (dossier trước, recon thành pack phụ). Theo dõi: câu hỏi đầu tiên của 3 prospect đầu tiên.

---

## Q24 — Demo đầu tiên có cần creative/exploratory lane (unverified, provenance-light)? → quyết định PA-A vs PA-B

### 1. Frontier precedents

**Chỉ lane unverified (prosumer/general):**

- **ChatGPT agent** — mọi output unverified; trust management = user confirmations + "Watch mode" + injection monitors + refusal training; OpenAI system card ghi thẳng "these measures don't eliminate all risks". **Không có verified tier nào.** Nguồn: [OpenAI help](https://help.openai.com/en/articles/11752874-chatgpt-agent/), [system card](https://cdn.openai.com/pdf/6bcccca6-3b64-43cb-a66e-4647073142d7/chatgpt_agent_system_card_launch.pdf).
- **Manus/Genspark** — toàn bộ deliverable unverified, monetize bằng wow-breadth; không có attestation concept (đã ghi trong competitive-map §2a).

**Ship CẢ HAI lanes trong một product:**

- **Palantir AIP** — AIP Logic (LLM functions, reasoning unverified) + Ontology actions. Cơ chế chặn trust leakage: (i) LLM tool calls **execute trong quyền của user gọi** (row/column ACLs filter cái model đọc được); (ii) Ontology edits "staged for human review"; (iii) markings/CBAC propagate downstream. Boundary ở tầng permission/action, không phải nhãn UI. Nguồn: [Palantir AIP Logic docs](https://palantir.com/docs/foundry/logic/overview/), [blocks docs](https://palantir.com/docs/foundry/logic/blocks/).
- **GitHub Copilot coding agent** — lane unverified produce (chat, code, PR) + lane verified-by-process: PR của Copilot cần người khác approve ("your approval of a Copilot pull request won't count"), Actions workflows **không tự chạy** trên Copilot PRs (approve-and-run riêng), Copilot review mặc định chỉ "Comment" không "Approve". Boundary = branch protection + CI gate — *consequence boundary do platform sở hữu*, agent không bao giờ merge. Nguồn: [GitHub docs](https://docs.github.com/en/copilot/how-tos/use-copilot-agents/coding-agent/review-copilot-prs), [code review docs](https://docs.github.com/en/copilot/how-tos/agents/copilot-code-review/using-copilot-code-review).
- **Harvey** — Assistant (drafting unverified, gắn citations) + Review Tables (per-cell verification status + citations) trong cùng product; 1/2026 thêm "Assistant recommend review tables khi prompt phù hợp" — tức cố gắng *route* câu hỏi sang surface verified thay vì trả lời unverified ([release notes](https://help.harvey.ai/release-notes/category/assistant)).

**Cảnh báo trust leakage (evidence cứng):**

- **Stanford JELS study (pre-registered, 2025):** Lexis+AI và Thomson Reuters AI (RAG closed-corpus, quảng cáo "hallucination-free") vẫn hallucinate **17–33%** queries ([Stanford HAI](https://hai.stanford.edu/news/ai-trial-legal-models-hallucinate-1-out-6-or-more-benchmarking-%71ueries), [Wiley](https://onlinelibrary.wiley.com/doi/full/10.1111/jels.12413)). → "có citations/corpus đóng" **không phải** verification; nếu lane exploratory dùng chung brand "verified", leakage là có thật và đo được.
- **Cognosys** — exploratory-only wrapper: rebrand Ottogrid → bị Cohere mua 5/2025, standalone sunset. Lane unverified không moat = bị platform nuốt (repo citation: `docs/reviews/competitive-council-2026-10/02-competitive-map.md` §2a nguồn [42,43] trong file đó).

**Trả lời câu phụ "ai ship cả hai + ngăn leakage thế nào":** Palantir, GitHub, Harvey đều ship cả hai; cơ chế chung = **boundary đặt ở consequence point** (merge/seal/action gated bởi non-model layer: branch protection, human review, permission scope), không bao giờ chỉ bằng nhãn; lane unverified *không có đường* trở thành artifact có trách nhiệm pháp lý.

### 2. Decision criteria

1. **Demo phải chứng minh claim gì?** Nếu claim = "verify end-state / sealed evidence" → lane unverified phải được cách ly khỏi claim đó hoàn toàn, nếu không nó *phản bác* demo (fake-breadth trap, `BASE_INTEGRATION_OPTIONS` §0 đã ghi).
2. **Boundary enforcement ở đâu?** Frontier đều enforce tại action/commit layer. EWCP có sẵn tương đương tốt hơn: Capability Gateway + manifest seal — tức cơ chế "consequence boundary" đã là invariant 2–3.
3. **Cost của lane:** PA-A mua exploratory lane ~miễn phí (lead_agent của deer-flow); PA-B không có → tự build = nhiều sessions. Nếu lane phải trả giá sessions, frontier precedent nói "không đáng cho demo đầu" — Harvey/Hebbia bán $13–100M ARR mà không cần lane đó.

### 3. EWCP vs họ

- Giống Palantir/GitHub ở bản chất: đã có consequence boundary thật (seal/grant). Đây là lợi thế hiếm — trust separation của EWCP mạnh hơn của Harvey (vốn dựa citations + status field, và Stanford cho thấy lớp đó còn rò).
- Khác ChatGPT/Manus: họ *cần* unverified lane vì product = breadth; EWCP product = accountability → lane unverified là phụ, không phải thân.
- Rủi ro riêng của EWCP `[suy luận]`: investor demo nhớ "con mở rộng" hơn nhớ "con xác minh" — nếu lane exploratory xuất hiện *trước* beat verify trong narrative demo, positioning bị lật.

### 4. Recommendation

- **Lane exploratory không phải requirement của demo đầu.** Verified-only là đủ để bán cho persona này (Harvey/Hebbia evidence).
- **PA-B vẫn hợp lệ** — nó chọn "không mua lane" chứ không phải "thiếu lane". Quyết định PA-A vs PA-B nên quyết bằng các tiêu chí khác (upstream tracking, effort, deploy shape), **không** bằng "cần exploratory lane".
- Nếu chọn PA-A: giữ lane exploratory **nhưng** firewall đúng chuẩn Palantir/GitHub: (a) output lane không bao giờ render trong manifest/sealed surfaces; (b) intent ∈ registered outcomes → fast-path, không qua lead_agent (đã là điều kiện §2 BASE_INTEGRATION_OPTIONS); (c) nhãn UNVERIFIED + không cho lane gọi verbs có side-effect ngoài scope grant của nó.

**Confidence: trung-cao** — precedents rõ về *cơ chế* tách lane, nhưng "demo verified-only đủ wow" là [suy luận] từ Harvey/Hebbia outcome, chưa đo trên audience VN.
**Falsifier:** (a) ≥2 demo prospect đòi "agent làm việc ngoài danh sách packs" và phản ứng kém khi nghe "không có lane mở"; (b) exploratory lane chiếm >20% effort của PA-A hoặc bắt được leakage trong rehearsal (output lane xuất hiện như verified).

---

## Q25 — Defer prosumer tier tới khi "free effort" (shared kernel)?

### 1. Frontier precedents

**Enterprise-first → thắng, không cần prosumer:**

- **Harvey:** không có self-serve tier; 500+ orgs, $100M ARR/3 năm ([CNBC](https://www.cnbc.com/2025/08/04/legal-ai-startup-harvey-revenue.html)).
- **Hebbia:** enterprise-only; $13M ARR profitable → ~$48M est. ([TechCrunch](https://techcrunch.com/2024/07/09/ai-startup-hebbia-rased-130m-at-a-700m-valuation-on-13-million-of-profitable-revenue/), [Sacra](https://sacra.com/c/hebbia/)).
- **Glean:** enterprise-only work-AI; $100M ARR trong <3 năm ([Businesswire](https://www.businesswire.com/news/home/20250205543527/en/), [CNBC](https://www.cnbc.com/2025/06/10/glean-gen-ai-search-startup-raises-150-million-at-7-billion-value.html)).
- **Veeva/ServiceNow/Workday/Palantir:** không có prosumer tier nào cả đời; Veeva $3.195B FY2026.

**Prosumer-first → phải trả giá để lên enterprise:**

- **Canva:** prosumer win ($2.2B ARR) nhưng enterprise product thật đến 2024 — 11 năm ([TechCrunch](https://techcrunch.com/2024/05/23/canva-launches-a-proper-enterprise-product-and-they-mean-it-this-time/)).
- **Airtable:** prosumer/PLG ceiling → layoffs ~40% (12/2022 + 9/2023, 491 người) → pivot enterprise (segment đó đang +100% YoY, NDR 170%) ([Forbes](https://www.forbes.com/sites/stevenbertoni/2023/09/14/unicorn-startup-airtable-lays-off-27-of-firm-shifts-focus-to-big-clients/), [Sacra](https://sacra.com/research/airtable-at-375m-arr/)).
- **Slack:** bottoms-up thành công nhưng phải build enterprise layer (Grid, EKM, compliance) sau — đường này *cần* consumer viral, EWCP không có `[suy luận]`.

**Prosumer AI tier bị frontier nuốt:**

- **Jasper:** $80M ARR 2022 → flat→decline sau ChatGPT; layoffs 7/2023; CEO+CTO ra đi 9/2023; customers 120K→100K ([Sacra](https://sacra.com/research/copy-ai-jasper-ai-writing-tools/), [Contrary](https://research.contrary.com/report/jasper), [ABJ](https://www.bizjournals.com/austin/news/2023/07/17/austin-ai-startup-jasper-makes-layoffs.html)).
- **Tome:** 20M users, <2% paid conversion, $3.5M ARR → layoff 20% 4/2024 → pivot enterprise sales enablement; bundle của MS/Google/Canva giết phần "free wow" ([Semafor](https://www.semafor.com/article/04/16/2024/ai-startup-tome-lays-off-staff-to-focus-on-revenue), [Forbes](https://www.forbes.com/sites/rashishrivastava/2024/04/23/the-prompt-the-latest-ai-startup-to-face-reality/), [Sacra](https://sacra.com/chat/h/86a38577-a643-49cd-95e5-8fb8429df303/)).

### 2. Decision criteria frontier dùng

1. **Value có cần org-context không?** Harvey/Hebbia value = query trên *corpus của firm* → cá nhân không trải nghiệm được → self-serve vô nghĩa. EWCP giống: sealed evidence + tenant grants + deploy-in-infra là giá trị *tổ chức*.
2. **Flywheel share tự nhiên?** Canva: design được share public → PLG tự chạy. Outcome đối soát của một tenant không share được → không flywheel.
3. **Bundling risk:** prosumer tier đối đầu trực tiếp ChatGPT Go (132k₫/tháng tại VN) — Jasper/Tome/Chegg là bằng chứng segment này bị nền tảng nuốt.

### 3. EWCP vs họ

EWCP khớp toàn bộ tiêu chí enterprise-first: buyer = tổ chức giải trình (không phải cá nhân), moat = org-context, kênh bán VN = hợp đồng + hóa đỏ + triển khai (competitive-map §1), prosumer price point tại VN đã bị ChatGPT Go chiếm. Red-team gọi prosumer là WRONG_PERSONA hedge — evidence ủng hộ; nhưng nói chính xác hơn: sai *bây giờ*, không sai vĩnh viễn — Airtable enterprise eclipsing self-serve cho thấy hướng đi là enterprise→(maybe) prosumer, không ngược lại `[suy luận]`.

### 4. Recommendation

**Defer prosumer, enterprise-first.** Giữ phần "free effort" như *điều kiện kích hoạt* chứ không phải kế hoạch: prosumer tier chỉ kích hoạt khi (a) shared-kernel self-serve deploy tồn tại (zero marginal deploy effort) **và** (b) có pull evidence (kế toán freelancer/hộ kinh doanh tự đến dùng studio không cần deploy hộ). Định nghĩa này làm câu "defer until free effort" thành falsifiable thay vì vibes.

**Confidence: cao.**
**Falsifier:** design-partner pipeline nghẹt vì end-user non-IT đòi "dùng thử ngay không cần anh deploy" — nếu ≥2 prospect bỏ vì thiếu self-serve, mở lại câu này.

---

## Kill conditions — frontier precedent audit

| Kill condition | Frontier precedent | Đánh giá |
|---|---|---|
| **Commoditization gate** (kill nếu frontier/incumbent ship capability natively) | **Mạnh nhất.** Jasper: ChatGPT nuốt $50/mo prosumer → ARR flat→decline, layoffs, founders ra đi ([Sacra](https://sacra.com/research/copy-ai-jasper-ai-writing-tools/)). Tome: MS/Google/Canva bundle slides → pivot+layoff ([Semafor](https://www.semafor.com/article/04/16/2024/ai-startup-tome-lays-off-staff-to-focus-on-revenue)). Chegg: -99% stock, $14.5B wiped, 500K+ subs mất vào ChatGPT ([WSJ](https://www.wsj.com/tech/ai/how-chatgpt-brought-down-an-online-education-giant-200b4ff2), [Fortune](https://fortune.com/2023/05/02/chegg-shares-tumble-students-fleeing-chatgpt-a-i/)). Cognosys: acquired/sunset. Analogous frontier gate: **"wrapper kill" — platform hấp thụ feature**. | Giữ nguyên. Đây là gate duy nhất có precedent dạng "công ty chết thật". Trigger của ta: MISA AVA free-bundle đối soát / frontier mở VN residency + domain pack — theo dõi đúng 2 tín hiệu này. |
| **Persona gate** (kill/pivot nếu người trả tiền thực tế sai persona thiết kế) | **Trung bình, dạng "expensive pivot" không phải "kill".** Airtable: prosumer ceiling → 40% layoffs → enterprise pivot thành công (170% NDR). Tome: consumer 20M users → pivot sang sales-teams persona. Jasper: prosumer persona chết, enterprise pivot muộn. Precedent tồn tại nhưng frontier *sống sót được qua pivot* nếu còn runway — với founder-scale, runway cho pivot ≈ 0 → gate hợp lý hơn precedent gợi ý. | Giữ, nhưng viết lại thành "persona-falsification gate": kill *the tier/ICP giả định*, không kill product. Metric: ai ký LOI/trả tiền — nếu không phải người-giải-trình persona sau N pitch, falsify. |
| **Velocity gate** (kill nếu không đạt X traction trong Y thời gian) | **Không có frontier precedent.** Frontier enterprise AI phân kỳ cực lớn về velocity: Harvey $100M/3yr; Hebbia $13M/4yr (vẫn $700M valuation, profitable); Palantir ~thập kỷ mới IPO; Datadog 6 năm 1 product. Không công ty nào trong tập bị "kill vì chậm" — chúng chết vì commoditization hoặc sai persona, không vì tốc độ `[suy luận — từ tập precedent đã khảo sát; không tìm thấy phản ví dụ nào trong nguồn công khai]`. | **Vẫn giữ được nhưng đổi bản chất:** velocity theo nghĩa VC (revenue growth) trước distribution là không falsifiable — không ai biết baseline của "governed execution agent VN". Thay bằng **learning/verification velocity**: # design-partner conversations, # verified outcomes chạy trên data thật, # falsifier kích hoạt mỗi tháng (đúng tinh thần gate contract + Q10 meta-metric). Đó là gate về *tốc độ học*, có precedent: Veeva chờ wedge "indispensable" mới expand — gate đo "indispensability", không đo tốc độ. |

**Trả lời câu "cái nào không có precedent, vẫn justified không":** velocity gate — không có precedent kill-theo-tốc-độ; vẫn justified *nếu* viết lại là gate tốc độ học/traction-falsification, vì function thật của nó ở founder-scale là chặn zombie-effort (tiếp tục vì đã bắt đầu), chứ không phải so growth với VC benchmark.

---

## Ma trận quyết định

| Gate | Frontier precedent (đại diện) | Recommendation cho EWCP | Confidence | Falsifier |
|---|---|---|---|---|
| **Q22** Studio shape | Hebbia Matrix ($13M profitable → ~$48M est., 1 surface đúc-domain); Harvey Review Tables ($100M ARR, per-cell verify); vs Canva/Genspark general-workspace = prosumer | **Đúc theo outcome pack** — primitive chung "rows=chứng từ, cols=checks"; manifest card = hero | Cao | Prospect demo không map được grid vào việc của họ; một general-workspace ship attestation cho regulated VN trước mình |
| **Q23** Thứ tự studio | Veeva (CRM wedge 2007→"indispensable"→Vault moat-surface 2010-11→$3.2B); Harvey (Assistant→Vault/Review Tables khi đã ~$50M); Datadog (6yr 1 product→APM); counter: Genspark breadth-first (prosumer) | **Giữ thứ tự founder** (đối soát→dossier) — nhưng "polish" = validator depth + data thật + error-recovery, không phải chrome | Cao | Prospect đòi dossier/completeness-check trước, recon thành nhu cầu phụ → đảo thứ tự |
| **Q24** Exploratory lane | ChatGPT agent = unverified-only; Palantir AIP + GitHub Copilot + Harvey ship CẢ 2 lanes, boundary ở consequence layer (permissions/staged-review/merge-gate/per-cell status); Stanford: RAG closed-corpus vẫn hallucinate 17-33% | **Lane không bắt buộc cho demo.** PA-B verified-only hợp lệ; nếu PA-A thì firewall ở action layer, không nhãn | Trung-cao | Prospect bỏ demo vì không có lane mở; leakage quan sát được trong rehearsal |
| **Q25** Prosumer defer | Enterprise-first thắng: Harvey/Glean $100M<3yr, Hebbia profitable, Veeva. Prosumer-first trả giá: Airtable 40% layoffs, Jasper collapse, Tome pivot | **Defer, enterprise-first**; định nghĩa "free effort" = self-serve deploy tồn tại + pull evidence | Cao | ≥2 prospect rời vì không có self-serve trial |
| **KC-1** Commoditization gate | Jasper/Tome/Chegg/Cognosys — "wrapper kill" là precedent chết-thật duy nhất | **Giữ, mạnh nhất**; trigger cụ thể: MISA AVA bundle đối-soát + frontier VN residency/domain | Cao | — |
| **KC-2** Persona gate | Airtable/Tome/Jasper — precedent dạng expensive pivot | **Giữ**, viết lại kill-the-ICP không kill-product; metric = ai ký/trả | Trung | — |
| **KC-3** Velocity gate | **Không có** frontier precedent (Harvey nhanh, Hebbia chậm, Palantir rất chậm — đều sống) | **Đổi thành learning-velocity gate**: DP conversations + verified outcomes + falsifiers/tháng; mục đích = chặn zombie-effort | Trung | — |

---

## Nguồn chính (dedup)

- Hebbia: techcrunch.com/2024/07/09/ai-startup-hebbia-rased-130m-at-a-700m-valuation-on-13-million-of-profitable-revenue/ · sacra.com/c/hebbia/ · a16z.com/announcement/investing-in-hebbia/ · hebbia.com/blog/introducing-matrix-the-interface-to-agi
- Harvey: cnbc.com/2025/08/04/legal-ai-startup-harvey-revenue.html · artificiallawyer.com/2025/08/04/harvey-reaches-100m-arr-42-of-amlaw-100/ · harvey.ai/platform/vault · harvey.ai/blog/introducing-the-next-version-of-vault · help.harvey.ai (walkthrough, release-notes)
- Canva: techcrunch.com/2024/05/23/canva-launches-a-proper-enterprise-product-and-they-mean-it-this-time/ · canva.com/newsroom/news/canva-enterprise/ · businessnewsaustralia.com/articles/enterprise-roll-out--one-of-the-biggest-launches-in-canva-s-history--as-arr-hits--2-2b.html
- Genspark: genspark.ai/blog/genspark-less-control-more-tools · businesswire.com/news/home/20251120036880/en/ · forbes.com/sites/annatong/2025/11/20/genspark-joins-the-unicorn-club-with-latest-funding-round/
- Palantir: palantir.com/docs/foundry/logic/overview/ · palantir.com/docs/foundry/logic/blocks/ · palantir.com/docs/foundry/platform-overview/overview/
- GitHub Copilot: docs.github.com/en/copilot/how-tos/use-copilot-agents/coding-agent/review-copilot-prs · docs.github.com/en/copilot/how-tos/agents/copilot-code-review/using-copilot-code-review
- ChatGPT agent: help.openai.com/en/articles/11752874-chatgpt-agent/ · cdn.openai.com/pdf/6bcccca6-3b64-43cb-a66e-4647073142d7/chatgpt_agent_system_card_launch.pdf
- Stanford legal-RAG: hai.stanford.edu/news/ai-trial-legal-models-hallucinate-1-out-6-or-more-benchmarking-%71ueries · onlinelibrary.wiley.com/doi/full/10.1111/jels.12413
- Veeva: forbes.com/sites/alexkonrad/2017/05/23/veeva-second-act-pushes-stock-to-new-highs/ · en.wikipedia.org/wiki/Veeva_Systems · SEC 10-K veev-20250131
- Datadog: en.wikipedia.org/wiki/DataDog · r40.io/stocks/ddog/
- Glean: businesswire.com/news/home/20250205543527/en/ · cnbc.com/2025/06/10/glean-gen-ai-search-startup-raises-150-million-at-7-billion-value.html
- Jasper: sacra.com/research/copy-ai-jasper-ai-writing-tools/ · research.contrary.com/report/jasper · bizjournals.com/austin/news/2023/07/17/austin-ai-startup-jasper-makes-layoffs.html
- Tome: semafor.com/article/04/16/2024/ai-startup-tome-lays-off-staff-to-focus-on-revenue · forbes.com/sites/rashishrivastava/2024/04/23/the-prompt-the-latest-ai-startup-to-face-reality/ · sacra.com/chat/h/86a38577-a643-49cd-95e5-8fb8429df303/
- Airtable: sacra.com/research/airtable-at-375m-arr/ · forbes.com/sites/stevenbertoni/2023/09/14/unicorn-startup-airtable-lays-off-27-of-firm-shifts-focus-to-big-clients/
- Chegg: wsj.com/tech/ai/how-chatgpt-brought-down-an-online-education-giant-200b4ff2 · fortune.com/2023/05/02/chegg-shares-tumble-students-fleeing-chatgpt-a-i/ · indianexpress.com/article/technology/chegg-vs-chatgpt-how-an-edtech-giant-lost-its-business-to-ai-9665511/
- Intercom Fin (outcome-pricing reference): intercom.com/help/en/articles/8205718-fin-ai-agent-outcomes · intercom.com/blog/from-resolutions-to-outcomes-evolving-how-fin-delivers-value/

*Honesty note: Sacra figures là ước tính bên thứ ba; revenue claims của Genspark (36M/45d), Bizzi, akaBot, FPT là [vendor claim]; "quy luật rút ra" và "decision criteria frontier dùng" là [suy luận] trừ khi có nguồn trực tiếp. Tập precedent cố ý lấy products có outcome public — survivorship bias tồn tại [giả định — không quantified]: mình không đếm được các sản phẩm chọn đúng nhánh mà vẫn chết vì lý do khác.*
