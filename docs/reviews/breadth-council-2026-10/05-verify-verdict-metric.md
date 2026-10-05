# Council vòng 2 — Verify verdict "fall-through rate"

**Nhiệm vụ:** kiểm chứng verdict synthesis `breadth-council-2026-10`: *"độ mỏng không nằm ở số pack — nó nằm ở % intent rơi vào governed lane (fall-through rate)"*.
**Phương pháp:** đối chiếu với metric thật của 6+ enterprise agent products (Intercom Fin, Salesforce Agentforce, Copilot Studio, Moveworks/ServiceNow, Sierra, Devin, Harvey, Hebbia) + code router EWCP. Claim không gắn URL được gắn nhãn [suy luận]/[vendor claim]/[giả định].

---

## Verify verdict

**Kết luận: đúng hướng, sai form. Verdict chọn đúng *trục* đo (mỗi intent kết thúc ở lane nào), nhưng viết sai *tử số*: industry không đo "% routed vào lane tốt", mà đo "% resolved/verified" — và hai con số đó khác nhau đúng ở chỗ metric bị cheat.**

### Q1 — Enterprise products đo "đủ dùng" thế nào? Có tiền lệ "coverage của intent" không?

**Có tiền lệ — và đây là north-star chính thức của cả một ngành (bounded-domain agents), nhưng luôn ở dạng tích hai nhân tử:**

| Product | North-star / metric công khai | Cấu trúc |
|---|---|---|
| **Intercom Fin** | **Automation rate** — docs gọi nguyên văn là *"a North Star"*: `Automation rate = Involvement rate × Resolution rate` | Involvement = % hội thoại Fin tham gia (= 1 − fall-through); Resolution = % giải quyết xong khi đã tham gia. Pricing $0.99/**outcome** — chỉ charge khi resolved/handoff hoàn tất, "never for attempts" |
| **Salesforce Agentforce** | 3 bucket: **resolution / hand-off / abandoned**, cộng **Customer-Confirmed Resolution** và Task Resolution detector (LLM judge). 84% câu hỏi trên help.salesforce.com resolved; **4% handoff giữ cố ý** — "we do not aim to lower this rate" | Đo *kết quả* phân phối, không đo routing. Giữ cửa thoát human chủ động |
| **Copilot Studio** | Engaged session → **Resolved / Escalated / Abandoned**; resolved = confirmed hoặc implied | Cùng phân rã 3-trạng-thái; escalation là outcome hợp lệ được đo riêng |
| **Moveworks → ServiceNow** | **Autonomous resolution rate** (88% tại Achieve); metrics blog xếp resolution rate #1, TTV #2; marketing nói thẳng "**automation coverage**"; "AI Readiness Assessment" phân tích phân phối intent của khách *trước khi deploy* | Denominator = **mọi issue employee submit** — đúng khung coverage-của-intent; numerator = *solved*, không phải routed |
| **Sierra** | Outcome-based pricing: chỉ charge outcome đã định nghĩa trước per-customer; "escalated → in most cases no charge"; "atomic unit of AI productivity is a process" | Chống cheat bằng *hợp đồng*: outcome phải thỏa thuận từng khách |
| **Devin enterprise** | PR merged/tuần (Ramp: 80), giờ kỹ sư tiết kiệm (Nubank: 12×), task-completion trên eval set nội bộ | Open-ended domain → không có taxonomy intent cố định → đo *accepted output*, không đo coverage |
| **Harvey** | Adoption: monthly/daily users, độ sâu usage, benchmark theo peer (Command Center) | Open-ended (legal) → adoption là north-star |
| **Hebbia** | Accuracy trên benchmark chuyên môn (92% vs 68% RAG); "automate 90% of finance/legal work" [vendor claim] | Capability benchmark, không phải runtime coverage |

**Pattern:** sản phẩm **bounded-domain** (support, ITSM, quy trình nghiệp vụ đóng) — đúng loại của EWCP — *đều* dùng metric họ "coverage của intent". Nhưng tử số luôn là **outcome đã xong** (resolved/confirmed/sealed), tử số "% được route" chỉ là một nhân tử trong phép nhân. Sản phẩm open-ended (Devin, Harvey) không dùng khung này vì không có taxonomy intent — EWCP có taxonomy (registry) nên khung áp dụng được.

Tức verdict của council **không phải khung sai** — nó là phiên bản *chưa hoàn chỉnh* của đúng metric industry đã chuẩn hóa. Fin gọi involvement rate, council gọi (1 − fall-through rate): cùng một thứ. Thiếu nửa còn lại: nhân với in-lane success.

### Q2 — Fall-through có cheatable không? North-star nên là gì?

**Có — và fall-through nằm đúng trong họ metric bị game nhiều nhất của ngành.** "Containment/deflection rate" đã bị industry kết án: cùng một tuần conversation, một vendor báo 45%, vendor khác báo 93% chỉ bằng cách đổi định nghĩa denominator và rule "im silent = resolved". Containment "đo sự vắng mặt của con người, không đo sự hiện diện của câu trả lời" — một phiên chat bị bỏ dở giận dữ và một phiên giải quyết đúng đều tính là "contained".

**Trong EWCP cụ thể có 3 cheat vector** (đọc từ `src/ewcp/runtime/router.py`):

1. **Prompt vector**: `_llm_route` chỉ là một câu "Chỉ chọn outcome_type=null khi yêu cầu không thuộc outcome nào" — sửa thành "khi nghi ngờ, chọn outcome gần nhất" là involvement tăng ngay, không cần thêm capability nào.
2. **Regex vector**: `_INVOICE_RE`/`_DOSSIER_RE` nới pattern → keyword fallback nuốt thêm intent.
3. **Denominator vector**: "% intent" của ai? ~20 intent demo ≠ phân phối intent production của tenant. Chọn tập intent nào để đo đã là một nửa kết quả.

**Và EWCP có failure mode đặc thù nguy hiểm hơn chatbot:** seal chứng thực *validators của pack chạy trên input*, **không** chứng thực *đúng pack được chọn*. Nới router → sao kê ngân hàng bị route vào invoice_recon → (a) ingest fail → burn budget, clarify lại — tệ; hoặc (b) tệ hơn: run ra artifact sealed cho *việc sai* — badge VERIFIED trên sản phẩm không phục vụ intent user. Đây chính là failure mode **Air Canada**: hệ thống tự tin trả lời ngoài năng lực → bị tribunal buộc hỗ trợ "policy" mà chính chatbot bịa ra. Với sản phẩm mà moat là attestation, sealed-sai-việc không chỉ fake metric mà **ăn mòn moat**.

**Bằng chứng ngược chiều:** Agentforce cố tình giữ 4% handoff; Copilot/Sierra coi escalation là outcome hợp lệ. → Mục tiêu không phải fall-through = 0%; mà là fall-through *chỉ tập trung ở intent đúng-ngoài-scope*. Một router "nới" đẩy fall-through xuống 5% mà misroute rate cao là **xấu hơn**, không tốt hơn.

**North-star đề xuất theo evidence (công thức Fin):**

```
governed_resolution_rate = involvement_rate × in_lane_success
  involvement_rate   = % intent route vào governed lane         (= 1 − fall-through)
  in_lane_success    = % governed runs kết thúc sealed manifest
                        AND deliverable được approve (không request_changes)
```

- Tử số = **sealed AND accepted** — cheat-resistant vì misroute làm tăng involvement nhưng làm giảm in_lane_success (seal sai việc → bị reject/không ai tải) → tích không tăng. Đây đúng cơ chế của Fin (chỉ charge khi outcome xảy ra) và Sierra (escalation không charge).
- Giữ fall-through làm **diagnostic metric** (đúng vai trò P1.5 trong synthesis), không phải north-star: nó chỉ hướng "thiếu pack", không nói "pack có ra việc không".
- Guard metrics bắt buộc kèm: **misroute rate** (proxy: seal xong nhưng deliverable bị reject / user re-submit cùng intent — [giả định] cần thêm instrumentation), **clarify→governed conversion** (clarify mà user rephrase thành governed = partial credit, không phải fail), **exploratory share** theo tenant.

### Q3 — Verdict bỏ sót gì?

1. **Time-to-first-value** — industry đo riêng và coi trọng (Moveworks xếp TTV #2 ngay sau resolution rate; benchmark enterprise AI <4 tuần tới go-live; Agentforce 6–10 tuần tới agent đầu). Cho EWCP: **time-to-first-sealed-run per tenant**. Quan trọng hơn: *lane của intent đầu tiên* nặng hơn trung bình — demo bị judge ngay contact đầu. Nên tách: "% first-intent đạt governed" là metric riêng.
2. **Perceived breadth ≠ measured coverage** — complaint của founder là *cảm giác* ("vài tính năng để chọn"), tức bài toán perception tại first-contact. Evidence Manus: proof-gallery tạo cảm giác rộng không cần coverage tăng; EWCP có manifest seal = proof mạnh hơn replay (report 02). Hai bài toán khác nhau bị gộp vào một verdict — coverage thật và breadth-trông-thấy cần hai metric riêng; kill-condition "user kể được X,Y,Z sau 30s" trong README thực chất đã là metric perception, nên ghi nhận tường minh.
3. **Buyer language / weighted coverage** — buyer không có phân phối intent đều. Precedent: Sierra thỏa thuận outcome definition *per customer*; Moveworks chạy readiness assessment trên *issue history của chính khách*; Fin phân rã automation rate theo topic/segment. → Metric đúng là **coverage weighted theo intent distribution của buyer đã đặt tên** (VBSE: settlement T+1/T+2 outrank generic intent). Điều này củng cố Q29 của council chứ không phủ nhận verdict.
4. **Time horizon / trajectory** — frontier products tăng coverage bằng distillation (Devin playbook từ session thành công, Genspark/Manus skills). Metric bền là **tốc độ chuyển unmapped intent → pack mới** và coverage trend theo tuần. Precedent trực tiếp cho "demand telemetry" của council: Fin **Unresolved questions** tự cluster intent chưa xử lý thành topic groups làm roadmap input — đúng thiết kế P1.5, đã có validation ngành.
5. **Trục depth bị che** — BenchD chấm demo 7/10 nhưng production 2.5–3.5/10. Fall-through nói gì về breadth-route mà nín về depth: product có thể fall-through 0% mà vẫn mỏng (mọi intent vào governed nhưng validator mỏng). Cặp bắt buộc: per-pack acceptance/production-readiness — kill-condition "≥3 validator non-trivial" trong README là đúng hướng nhưng cần nằm *trong* metric chính, không chỉ là gate.

---

## Metric alternatives

**Giữ:** fall-through rate làm diagnostic (P1.5) — đúng chỗ, có precedent (Fin Unresolved questions, Moveworks readiness assessment).

**Sửa north-star thành:** `governed_resolution_rate = % intent kết thúc sealed + accepted` (tích involvement × in-lane success), đo theo tenant và theo buyer-weighted intent set.

**Thêm:**
- % first-intent-per-demo-script đạt governed (perception/TTFV metric)
- misroute rate (guard chống nới router)
- clarify→governed conversion (partial credit)
- per-pack production acceptance rate (depth guard)
- coverage trajectory + unmapped-intent→pack conversion (horizon metric)

**Ngưỡng >30% trong kill-condition** là [giả định nội bộ] hợp lý làm gate, nhưng phải đọc cùng misroute rate — một fall-through thấp kèm misroute cao là tín hiệu xấu hơn fall-through cao.

---

## Kết luận

1. **Verdict đứng — sau khi sửa một từ.** "Độ mỏng nằm ở % intent rơi vào governed lane" → sửa thành "độ mỏng nằm ở % intent *được giải quyết có niêm phong* trong governed lane". Coverage-of-intent là khung đúng và có tiền lệ north-star (Fin gọi thẳng North Star; Moveworks gọi automation coverage) — nhưng tử số phải là *outcome xong*, không phải *được route*.
2. **Fall-through đơn độc là containment-metric — họ metric bị game nhiều nhất ngành, và trong EWCP cheat còn phá moat** (seal sai việc = attestation gian). Chống cheat = nhân với in-lane success + yêu cầu acceptance downstream.
3. **Bỏ sót thật:** TTFV/first-intent, perceived-breadth (bài toán riêng khỏi coverage), buyer-weighted distribution, trajectory/distillation-rate, và trục depth. Synthesis nên ghi metric là *bộ* metric (1 north-star + 4 guard) chứ không một con số.
4. **Hàm ý roadmap giữ nguyên:** P0 pack contract → P1 một pack theo data/buyer → P1.5 instrument — thứ tự này khớp evidence (mọi bounded-domain player đều mở rộng coverage domain-by-domain sau khi đo được, Moveworks từ IT sang HR/finance đúng cách đó).

## Sources

| Claim | Nguồn |
|---|---|
| Fin automation rate là North Star; = involvement × resolution; decompose theo topic/channel/segment | https://www.intercom.com/help/en/articles/13533623-fin-ai-agent-automation-rate · https://intercom.help/fin4all/en/articles/13560797-fin-ai-agent-automation-rate |
| Fin $0.99/outcome; outcome = confirmed resolved / no-more-help / procedure done; "never for attempts" | https://www.intercom.com/help/en/articles/8205718-fin-ai-agent-outcomes · https://www.intercom.com/pricing |
| Fin Unresolved questions: cluster intent chưa xử lý → roadmap | https://intercom.help/fin4all/en/articles/10672146-analyze-unresolved-questions |
| Agentforce: 84% resolved, 4% handoff cố ý, 3-bucket tracking, customer-confirmed resolution | https://www.salesforce.com/news/stories/agentforce-customer-support-lessons-learned/ · https://www.salesforce.com/blog/support-metrics-agentforce/ |
| Agentforce metric taxonomy: deflection/escalation/abandonment/task-resolution detector | https://trailhead.salesforce.com/content/learn/modules/agent-analytics-and-monitoring/monitor-agent-metrics-and-scores |
| Copilot Studio: engaged session → resolved/escalated/abandoned; resolution rate định nghĩa | https://learn.microsoft.com/en-us/microsoft-copilot-studio/guidance/measuring-outcomes · https://learn.microsoft.com/en-us/microsoft-copilot-studio/guidance/agent-business-value-metrics-reference |
| Moveworks: autonomous resolution 88%; metric #1 resolution rate (#2 TTV); denominator = mọi submitted issue; "automation coverage"; readiness assessment phân tích intent khách | https://www.moveworks.com/us/en/solutions/ai-help-desk · https://www.moveworks.com/us/en/resources/blog/virtual-agent-success-metrics |
| ServiceNow×Moveworks: "intent → governed end-to-end execution"; 90%+ IT requests autonomous | https://www.moveworks.com/us/en/company/news/press-releases/servicenow-adds-moveworks-to-the-servicenow-ai-platform |
| Sierra outcome-based pricing; escalation không charge; per-customer outcome defs | https://sierra.ai/blog/outcome-based-pricing-for-ai-agents · https://sierra.ai/blog/outcomemaxxing |
| Devin enterprise: Ramp 80 PR merged/tuần; Nubank 12× hours; eval-set task completion | https://devin.ai/customers/ramp/ · https://devin.ai/customers/nubank/ |
| Harvey: adoption metrics (monthly/daily usage, Command Center benchmarking) | https://www.harvey.ai/blog/10-legal-ai-adoption-metrics-for-law-firms · https://www.harvey.ai/platform/command-center |
| Hebbia: 92% vs 68% RAG trên benchmark; "automate 90% finance/legal work" [vendor claim] | https://openai.com/index/hebbia/ · https://www.hebbia.com/blog/matrix-and-openai-o1-smarter-ai-agents |
| Air Canada liable cho chatbot bịa policy (Moffatt v. Air Canada, BC CRT) | https://www.cbc.ca/news/canada/british-columbia/air-canada-chatbot-lawsuit-1.7116416 · https://arstechnica.com/tech-policy/2024/02/air-canada-must-honor-refund-policy-invented-by-airlines-chatbot/ |
| Containment rate gamed: cùng tuần = 45% hay 93% tùy định nghĩa; "absence of human, not presence of answer" | https://customerservicemanager.com/how-to-read-an-ai-resolution-rate-before-you-believe-it/ · https://www.rippit.com/guides/chatbot-containment-rate-misleading-what-to-measure-instead · https://www.ada.cx/blog/why-customer-service-leaders-are-sounding-the-alarm-on-containment-rate/ |
| Enterprise AI TTFV benchmarks (<4 tuần go-live; Agentforce 6–10 tuần) | https://www.freeday.ai/blog-posts/enterprise-ai-benchmark-2026 · https://phenoble.com/blogs/agentforce-roi-benchmarks-what-implementations-actually-deliver |

*Repo-internal evidence: `src/ewcp/runtime/router.py` (LLM prompt + keyword regex = 2 cheat vector), `models.py:25` (EXPLORATORY enum), `app.py:1149-1155` (clarify dead-end), `docs/reviews/breadth-council-2026-10/{README,03,04}.md` (verdict + kill conditions đang verify).*
