# Bản đồ cạnh tranh: governed-execution agent cho doanh nghiệp VN

**Câu hỏi:** EWCP (execution agent + governed outcomes + sealed evidence, hướng VN enterprise) có cạnh tranh được với frontier agents không — và thắng ở đâu?

**Ngày:** 2026-10-03. **Phương pháp:** desk research trên nguồn công khai. Mọi claim có URL, hoặc gắn nhãn `[vendor claim]` (con số marketing), `[suy luận]` (suy ra từ evidence), `[giả định]` (chưa kiểm chứng được).

---

## 0. Trả lời ngắn (verdict trước)

. **Head-to-head với frontier agents (ChatGPT/Claude/Genspark/Manus) ở "agent tổng quát": thua, và không nên đánh trận đó.** Frontier có model tốt hơn, distribution lớn hơn nhiều bậc, và giá đã rẻ tại VN (ChatGPT Go **132.000₫/tháng**, thanh toán tiền VND, từ 10/2025) [1,2,3]. "Biết tiếng Việt" và "UX non-IT" **không còn là moat** — Claude Cowork (ra mắt 1/2026, nay gộp vào Claude chính) chính là "Claude Code cho người không code" [4,5]; Genspark/Manus đều là prompt→deliverable.
. **Đối thủ nguy hiểm nhất không phải frontier** — là incumbent VN sở hữu kênh phân phối: **MISA AVA** (free-bundle ~30 tính năng AI trong AMIS Kế toán) [6,7], **Bizzi** (đã own JTBD đối soát hóa đơn, khách GS25 tự động 90% quy trình [vendor claim]) [8,9], **akaBot/FPT** (Techcombank 100+ process, 11 BU, >99% accuracy [vendor claim]; VietinBank 10 core process) [10,11], **FPT AI Agents** + **Viettel Software "nhân viên số"** [12,13], và **M365 Copilot/Copilot Studio** có sẵn trên desktop của DN đã mua M365 [14,15].
. **Wedge thật của EWCP = giao điểm của 3 thứ frontier không làm được trong ≤6–12 tháng:** (a) **sealed evidence** (VerificationManifest SHA-256 → bằng chứng đưa được cho kiểm toán/thanh tra), (b) **deploy trong infra khách / managed-deploy handover** (frontier là cloud-only theo business model — Devin chính thức bỏ self-hosted 5/2025 [16]), (c) **VN domain packs** (hóa đơn XML TCT, BHXH, NĐ30, back-office VSDC) — cần dữ liệu nghiệp vụ thật + SME VN, không mua được bằng tiền trong 6 tháng.
. **Câu chữ đúng:** EWCP không phải "Devin for business" — là **"agent nghiệp vụ có bằng chứng kiểm toán, chạy trong hạ tầng của khách, nói đúng nghiệp vụ VN"**. Người mua là người **chịu trách nhiệm giải trình** (kế toán trưởng, kiểm soát nội bộ, back-office CTCK), không phải "người muốn AI làm nhanh".

---

## 1. Trục đánh giá — nhu cầu đặc thù của VN enterprise

| Nhu cầu | Thực tế pháp lý / thị trường | Nguồn |
|---|---|---|
| **Data residency / dữ liệu cá nhân** | NĐ13/2023 Đ25: chuyển dữ liệu cá nhân ra nước ngoài phải lập **Hồ sơ đánh giá tác động** nộp Bộ Công an trong 60 ngày — gánh nặng tuân thủ, không cấm tuyệt đối. **Luật BV Dữ liệu cá nhân 91/2025/QH15 hiệu lực 01/01/2026** (nâng từ nghị định lên luật) + NĐ356/2025 hướng dẫn. NĐ53/2022 Đ26 (Luật ANM): DN trong nước thuộc ngành liệt kê (viễn thông, TMĐT, thanh toán, mạng xã hội…) **bắt buộc lưu dữ liệu người dùng tại VN**; DN nước ngoài bị yêu cầu thì phải lưu + đặt chi nhánh. | [17,18,19,20] |
| **Chứng khoán (VBSE/CTCK)** | TT134/2017 + TT73/2020 (giao dịch điện tử): hệ thống GDCK trực tuyến phải **tách biệt vật lý** khỏi hệ thống khác; QĐ379/QĐ-UBCK 2021 ban hành TCCS 01:2021/UBCK về tiêu chuẩn hạ tầng CTTT giao dịch trực tuyến. VSDC = lưu ký tập trung 2 cấp, thành viên lưu ký = CTCK. → Văn hóa + quy định đẩy core system về on-prem/phía khách. | [21,22,23] |
| **Định dạng nghiệp vụ VN** | Hóa đơn điện tử: NĐ123/2020 + TT78/2021 — XML theo **định dạng riêng của Tổng cục Thuế**, quy trình mã cơ quan thuế, cổng nhận/truyền dữ liệu. Văn thư hành chính: NĐ30/2020 — thể thức cứng (Quốc hiệu/Tiêu ngữ, Times New Roman Unicode TCVN 6909, lề trang, số trang). BHXH: biểu mẫu TK-series + VssID. | [24,25] |
| **Ngôn ngữ** | Frontier LLM xử lý tiếng Việt khá tốt ở mức văn bản thường `[suy luận — chưa có benchmark VN-domain công khai cho agent tasks]`; điểm thiếu là **tiếng Việt nghiệp vụ + đúng form**, không phải chat chung chung. | — |
| **Kênh người dùng** | VN dùng email/Zalo/in-app, không phải Slack (ghi nhận trong DECISIONS_2026-10). FPT AI Chat đã có kênh Zalo; frontier không có connector Zalo `[giả định — không thấy trong docs]`. Zalo Bot API không gửi file xlsx hai chiều (verify trước đó). | [26] |
| **Price sensitivity** | Hai phía: ChatGPT Go 132k₫/tháng rẻ → **price không phải moat ở tầng cá nhân/SMB nhỏ**. Nhưng seat enterprise ($30/user/tháng M365 Copilot, $25–30 ChatGPT Business) so lương kế toán VN (~10–15tr₫/tháng) là đắt, và chưa kèm hỗ trợ/triển khai/hóa đơn VN → moat còn ở **tầng enterprise nhưng mua theo kiểu VN** (hợp đồng, hóa đơn, VAT, đào tạo). | [1,2,14] |

**Hệ quả:** rào cản lớn nhất với frontier ở VN enterprise không phải ngôn ngữ hay giá — là **residency (với ngành bị quy định), định dạng/quy trình nghiệp vụ VN, và thiếu bằng chứng giải trình**. Ba thứ này trùng đúng 3 trụ EWCP.

---

## 2. Competitive map

### 2a. Frontier agents toàn cầu

| Player | JTBD họ own hiện tại | Cho user/DN VN hôm nay | Giá (public) | Không serve được VN enterprise ở chỗ | Traction evidence |
|---|---|---|---|---|---|
| **OpenAI — ChatGPT agent + Codex** | Research tổng quát, browser automation, coding; "workspace agents" | Agent mode có ở mọi paid plan gồm VN; Go 132k₫/tháng tại VN; giới hạn nhỏ: Plus 40 msg/tháng, Pro 400, Business 30 credits/msg | Go ~$5 · Plus ~$20 · Pro ~$200 · Business ~$25–30/seat · Enterprise custom | Cloud-only; **Asia residency chỉ JP/IN/SG/KR — không có VN**, chỉ Enterprise/Edu workspace mới + API; không có validator/format VN; không on-prem; msg cap thấp với workload batch | VN WAU x3 trong năm; Go ra mắt VN 10/2025 | [27,28,29,1,2] |
| **Anthropic — Claude (Cowork + Claude Code Ent)** | Knowledge work agent (Cowork) + coding (Claude Code); non-coders chạy multi-step task trên files/tools | Claude web/desktop/mobile dùng được ở VN; Cowork gộp vào Claude chính, sessions chạy remote trên cloud (beta), scheduled tasks | Pro $20 · Max $100–200 · Team $25–30/seat · **Enterprise = seat fee + usage theo giá API** | **`inference_geo`/workspace geo chỉ có "us"** — không có residency VN/Asia trên first-party (EU qua AWS Bedrock); không on-prem; Cowork giải quyết đúng "non-IT UX" → mình chỉ còn phần VN-domain + residency | Cowork ra mắt 1/2026 (research preview Max, macOS) → đã merge vào Claude | [4,5,30,31,32] |
| **Devin (Cognition)** | Software engineering agent, PR/review/wiki | Dùng được từ VN (self-serve); đúng là "execution agent" nhưng domain = code | Pro $20 · Max $200 · Teams min $80 ($40/full seat) · Enterprise theo ACU | **Brain luôn ở Cognition Cloud** — kể cả Customer Dedicated cũng là VPC do Cognition host; **self-hosted bỏ vào maintenance mode 5/2025** → không true on-prem; không hướng business users | Self-serve pricing docs; enterprise deployment docs | [16,33,34] |
| **Genspark Super Agent** | Prompt → deliverable hoàn chỉnh (slides/sheets/docs/code), multi-model workspace | Dùng được ở VN; Plus $19.99–24.99, Pro $199.99; team ~$30/user | $19.99–$249.99/mo + team | Consumer/prosumer SaaS; cloud-only; không audit trail, không on-prem, không VN formats; GenTeam marketplace chưa có VN business agents | $36M ARR/45 ngày [vendor claim]; >$50M run-rate 11/2025; ~$250M annualized 3/2026 [Sacra est.]; định giá $1.25B | [35,36,37,38] |
| **Manus** | General autonomous agent (web/browser/file tasks) | Dùng được ở VN; Basic $19, Plus $39, Pro $199, Team ~$1.170 | $19–$1.170/mo | Cloud-only; trụ sở Singapore; **deal Meta ~$2–3B bị chặn bởi SAMR TQ 4/2026 — status chưa rõ** → rủi ro roadmap; không VN enterprise features | ~$125M ARR lúc Meta mua [Bloomberg via Decoder] | [39,40,41] |
| **Cognosys** | — | **Đã chết**: rebrand Ottogrid 10/2024 → Cohere mua 5/2025, standalone bị sunset vào Cohere North | (cũ $15–$59/mo) | — | Bài học: agent-wrapper nhỏ bị platform nuốt | [42,43] |
| **Microsoft 365 Copilot + Copilot Studio** | Knowledge work trong Word/Excel/Teams; build internal agents | DN VN đã có M365 là dùng được; Copilot Cowork metered; Studio build/publish agents | M365 Copilot **$30/user/tháng** (cần M365 plan); Studio $200/25.000 credits pack hoặc metered | Cần sẵn hệ M365; residency theo Azure region (không có VN region `[suy luận — Azure chưa có region VN]`); agents không có VN domain packs; nhưng **distribution trong DN lớn nhất** | $30/seat GA từ 2023–24; Copilot Studio GA | [14,15] |

### 2b. VN-local AI products

| Player | JTBD own | Cho VN enterprise hôm nay | Giá | Gap của họ so với "governed execution" | Traction |
|---|---|---|---|---|---|
| **FPT AI Agents** (+ AI Chat, eKYC) | "Nhân sự AI" đa ngôn ngữ, tích hợp hệ thống DN; chatbot omni-channel (**có Zalo**); eKYC chuẩn iBeta PAD L2/ISO 30107-3 | Platform + services của tập đoàn lớn nhất ngành; quan hệ khách bank/enterprise sẵn có | Không public (sales-led) | Claims là marketing tổng quát ("tự học, đa nghiệp vụ"); **chưa thấy sealed-evidence/attestation hay $/outcome semantics** `[suy luận — đọc trang sản phẩm]`; model lớn là services project | eKYC chuẩn quốc tế; akaBot Techcombank/VietinBank (cùng hệ FPT) | [12,44,45] |
| **Viettel Software — AI Agent / "nhân viên số"** | Vision "doanh nghiệp tự vận hành": nhân viên số chuyên môn (tài chính, nhân sự, báo cáo) | Đang chạy nội bộ + bán enterprise; early | Không public | Mới là narrative + rollout nội bộ; chưa có evidence product về governed outcome | Báo 11/2025, internal-first | [13] |
| **CLEX / C-AI Legal (CMC)** | Trợ lý pháp lý cho **khu vực công**: tra cứu/soạn/thẩm định VBQPPL | 460k văn bản pháp luật, model riêng CMC-AI-Legal-32B trên C-OpenAI platform, VLegal-Bench riêng | Không public | Legal-vertical, không phải execution agent; nhưng **chứng minh mô hình "VN domain pack + model nội + khu vực công" viable** | AI4VN 2026 showcase; ASEAN Law Forum | [46,47,48] |
| **AILEGAL (KAP), clegal.vn** | Hỏi đáp pháp lý AI cho SMB/cá nhân | Legal Q&A nhỏ (clegal.vn live nhưng ít thông tin public) | — | Niche, không liên quan execution agent | — | [49] |
| **VinAI** | (đã là) PhoGPT-4B open-source, vision/auto | **GenAI division bị Qualcomm mua 4/2025**; VinAI còn lại focus automotive | — | Không còn là competitor sản phẩm enterprise agent VN | TechCrunch 4/2025 | [50,51] |
| **Got It AI** | Excelchat: marketplace chuyên gia Excel (human-in-loop), Slack/Office | Sản phẩm cũ, thị trường Mỹ; không phải enterprise agent VN | — | Không liên quan wedge | — | [52] |

### 2c. Horizontal incumbents trong DN VN

| Player | JTBD own | AI thực tế hôm nay | Chỗ mạnh vs EWCP | Chỗ yếu vs EWCP |
|---|---|---|---|---|
| **akaBot (FPT IS) — RPA** | Process automation cho **ngân hàng/DN lớn**: Techcombank 100+ process/11 BU, ~586.000 giờ tiết kiệm, >99% accuracy, 3 năm hành trình [vendor claim]; VietinBank 10 core process; Everest PEAK, Gartner VOC top 20 [vendor claim] | RPA + AI đính kèm (bot ảo) | Quan hệ + case bank thật + đội triển khai; "Make in Vietnam" được ngân hàng nhà nước ưu ái | RPA brittle, cần CoE/IT vận hành, mỗi process là một project; **không phải non-IT self-serve và không có sealed-outcome semantics** `[suy luận]` |
| **Bizzi** | **JTBD đối soát hóa đơn/AP automation** — đúng domain EWCP chọn validate: Bizzi Bot tải/kiểm/đối soát hóa đơn, 3-way matching, Expense, ARM (công nợ phải thu); middleware, không thay MISA/Fast; tích hợp SAP/Oracle/NetSuite/Fast | RPA+ML thật, có khách trả tiền (GS25: auto 90% quy trình, 1 nhân sự = 3–4 người [vendor claim]); ISO 27001; $3M Pre-A 2021 (Money Forward, Do Ventures, Qualgro) | Đã own từ khóa + quan hệ kế toán/CFO; product hoàn thiện trong 1 domain | SaaS trên AWS — **không on-prem**; single-domain (AP); không có attestation/audit-trail productized; multi-domain expansion của họ chưa thấy `[suy luận]` |
| **MISA AVA (AMIS)** | AI miễn phí bundle trong phần mềm kế toán số 1 SMB VN `[suy luận — vị thế MISA phổ biến]` | ~30 tính năng: auto hạch toán hóa đơn vào/ra, nhận diện chứng từ, **đối chiếu công nợ NCC + sao kê ngân hàng**, lập tờ khai thuế, đọc BCTC | **Free + distribution**: ai dùng MISA đã có; không thể thắng bằng giá | Kẹt trong hệ sinh thái MISA — không cross-system (Odoo/Bravo/custom), không evidence/audit cho bên thứ 3, không chạy ngoài phạm vi MISA |
| **FAST (Fast AI)** | Hướng dẫn sử dụng + auto hạch toán hóa đơn đầu vào + đọc/phân tích BCTC + FaceID + tích hợp ChatGPT | Feature-AI trong Fast Business Online/Accounting Online/e-Invoice | Gắn sẵn vào khách FAST | Feature-level, không phải agent; trong hệ FAST |
| **BRAVO 10 ERP** | AI tóm tắt văn bản, cảnh báo bất thường chi phí/doanh số, phân loại chứng từ — DN vừa-lớn | Feature-AI trong ERP | Quan hệ DN lớn 26 năm | Feature-level; ERP-centric |
| **Odoo AI** | AI assistant miễn phí trong Odoo: auto-fill, báo cáo, livechat bot, notes cuộc họp; $24.90/user tất cả app; bản VN | Generic AI ngang; SMB mê Odoo | Giá + OSS + 40k app cộng đồng | AI = assistant, không governed; cross-system nhưng không VN domain depth |

---

## 3. Đánh giá wedge của EWCP — từng trụ một

| Trụ wedge | Có bền không? | Lý do evidence |
|---|---|---|
| **Sealed evidence / VerificationManifest** | ✅ Bền — nhưng chỉ có giá trị khi buyer phải giải trình | Không một frontier nào ship audit-grade attestation (chỉ có log/trace nội bộ). Giá trị cao nhất ở CTCK/bank/kế toán thuế — đúng khách đầu tiên (VBSE). Đây là phần khó replicate nhất về **mặt product** (phải thiết kế verify end-state từ đầu — frontier agent self-report completion). |
| **On-prem / managed-deploy vào infra khách** | ✅ Bền structural — nhưng lưu ý pivot | Frontier **structurally** không làm: OpenAI residency chỉ 4 nước châu Á (không VN) và chỉ cho Enterprise/API [29]; Anthropic inference US-only trên first-party [30]; Devin bỏ self-host 5/2025, Brain luôn Cognition cloud [16]; Manus/Genspark SaaS. ⚠️ Với founder đã cho phép LLM egress ra provider: moat residency là **nửa vời** — dữ liệu nghiệp vụ ở khách nhưng prompt/context đi ra ngoài. Với CTCK/bank bị NĐ53/TT134 siết, phải bán thêm "local model option" (PhoGPT-class / self-host) hoặc chấp nhận residency wedge chỉ đứng ở dữ liệu-at-rest. |
| **VN domain packs** (hóa đơn TCT, BHXH, NĐ30, VSDC back-office) | ✅ Bền — execution moat, không phải tech moat | Định dạng TCT/NĐ30/BHXH/VSDC cần: dữ liệu nghiệp vụ thật (founder có kênh kế toán thật), SME chấm validator, quan hệ quy định/tích hợp cổng. Bizzi chứng minh domain pack = commercial viable. Frontier có thể *đọc* XML nhưng không *chịu trách nhiệm* đúng chuẩn. |
| **Non-IT UX** | ❌ Không phải moat — đừng kể là moat | Claude Cowork (1/2026) + Genspark + Manus + M365 Copilot đều đã làm "giao việc cho agent". Chỉ còn giá trị khi ghép với domain pack: "kế toán nói tiếng Việt nghiệp vụ → file đúng thể thức". |
| **Giá rẻ hơn frontier** | ❌ Không phải moat ở tầng thấp | ChatGPT Go 132k₫/tháng kill luận điểm giá cho cá nhân/SMB nhỏ. Moat giá chỉ tồn tại ở tầng "mua enterprise kiểu VN" (hợp đồng VND + VAT + đào tạo + triển khai). |
| **Multi-provider LLM gateway ($/outcome)** | 🟡 Bền nhẹ — hedge tốt, không phải moat buyer nhìn thấy | Routing cost là moat nội bộ (margin), không phải reason-to-buy; nhưng cho phép "local model" option → củng cố residency wedge. |

### Wedge tổng hợp (intersection)
**"Agent nghiệp vụ chạy trong hạ tầng khách, output kèm bằng chứng sealed, nói đúng format/quy trình VN"** — intersection này nhỏ nhưng *không ai chiếm*: frontier thiếu residency+domain+attestation; incumbent VN thiếu attestation+cross-system+agentic execution; RPA thiếu non-IT+outcome semantics.

---

## 4. Chỗ EWCP sẽ thua head-to-head (honest list)

. **Mọi việc general-purpose** (research, slides, tóm tắt, code, email): frontier rẻ hơn ($5–20), tốt hơn, 5 phút signup.
. **SMB kế toán không bị kiểm soát chặt**: MISA AVA miễn phí và "đủ tốt"; Bizzi own AP-automation. EWCP là over-engineered cho phân khúc này.
. **Ngân hàng/DN lớn muốn automation truyền thống**: akaBot/FPT có case Techcombank/VietinBank + đội triển khai; họ bán "project", mình bán "product" — sales motion yếu hơn với buyer thích services.
. **DN đã sống trong M365**: Copilot + Studio có distribution sẵn; thua về kênh trừ khi buyer cần residency/attestation Copilot không có.
. **Model quality frontier**: EWCP chạy trên model của họ — nếu họ giá rẻ hóa thêm hoặc mở VN residency, wedge mỏng đi ở phía "UX/chất lượng".

---

## 5. Frontier KHÔNG replicate được trong ≤6 tháng vs CÓ THỂ

**Không làm được trong ≤6–12 tháng** (structural/distribution, không phải model quality):
- **True on-prem/managed-deploy cho SMB VN** — mâu thuẫn business model (Devin đã chủ động rút self-host; OpenAI/Anthropic không bán appliance). Dedicated-cloud VPC của họ ≠ infra của khách, và giá enterprise-tier.
- **VN domain packs có trách nhiệm**: định dạng TCT/NĐ30/BHXH/VSDC + validator được SME nghiệp vụ chấm + dữ liệu thật. Bizzi mất nhiều năm cho riêng AP. Không mua nhanh được.
- **Attestation cho thanh tra/kiểm toán VN**: bằng chứng đưa được ra cơ quan, không phải chain-of-thought log. Cần product + quan hệ quy định + case law vận hành.
- **Tích hợp kênh VN thật**: cổng TCT nhận/truyền hóa đơn, VSDC member reporting, Zalo/email-in; Zalo Bot không mang file hai chiều → cần adapter riêng.
- **Sales motion VN**: hóa đơn đỏ, hợp đồng VND, đào tạo tiếng Việt, triển khai tận nơi — frontier không build cái này cho SMB VN.

**Làm được sớm — đừng xây moat quanh chúng:**
- Vietnamese UX tốt hơn, agent cho office work (Cowork/Copilot Cowork đã có).
- Generic "đối soát" demo-level; MCP connector cho file/Excel.
- Thêm residency region mới (OpenAI từng thêm 4 nước một lần) — nhưng đó vẫn là "cloud của họ ở VN", không phải infra của khách; và với NĐ53 ngành liệt kê, "at-rest trong nước" chưa giải bài toán inference ra nước ngoài.

---

## 6. Đề xuất positioning + thứ tự wedge

. **Không bán "agent" — bán "outcome có bằng chứng, chịu trách nhiệm giải trình".** Messaging: né "control plane" (Microsoft Agent 365 đã chiếm) và né "Devin for business" (frontier nuốt). Ngôn ngữ buyer = "đối soát/chứng từ/bằng chứng kiểm toán/ký số", không phải "agent".
. **Thứ tự domain theo moat, không theo độ dễ:**
   - **CTCK/securities back-office (VBSE) — wedge số 1**: regulated + sealed evidence + infra khách + định dạng VSDC; competitor thực tế = akaBot (services-project) và in-house IT. Match với target founder đã chọn.
   - **Invoice-recon cho DN đã có ERP không-MISA / multi-system**: phải phân biệt với Bizzi bằng "evidence + deploy-trong-infra + multi-domain", KHÔNG đánh feature-đối-soát trần. Rủi ro: Bizzi đã own keyword + giá SaaS thấp — cân nhắc domain này làm **validation domain** (đúng decision hiện tại) chứ không làm wedge đầu tiên.
   - **Văn thư NĐ30 + BHXH packs**: ít competitor nhưng thị trường nhỏ, buyer là cơ quan/khu vực công — chu kỳ sales dài.
. **Coexist strategy**: EWCP chạy trên frontier models (multi-provider gateway) → frontier mạnh lên không giết mình; "residency" mà bán = **data+execution ở khách, model egress có consent**, và lộ trình local-model cho ngành siết cứng (NĐ53/TCCS).
. **Flywheel cần chứng minh = correction/interaction data từ domain pack đầu** — đây mới là moat kéo dài (đúng REBUILD_THESIS: moat = validators + correction data + integrations + approval UX + $/outcome), chứ không phải kiến trúc control plane.

---

## 7. Evidence gaps (cần dữ liệu để đóng — chưa kết luận được)

- **Giá thực + traction mới nhất của Bizzi** (funding dừng ở Pre-A 2021; hiện chỉ có vendor claims) — quyết định mức độ né/tranh domain AP.
- **FPT AI Agents**: giá, deploy model (on-prem được không?), case thật ngoài marketing — nếu FPT ship "nhân sự AI + dịch vụ triển khai" cho bank, họ là đối thủ trực tiếp nhất trong wedge CTCK.
- **Mức enforcement thực tế của NĐ53/NĐ13** với DN tư (không public, `[suy luận]`: enforcement chọn lọc, mạnh nhất ở ngân hàng/chứng khoán/viễn thông) → quyết định residency wedge cứng hay mềm.
- **ChatGPT/Claude Enterprise có khách enterprise VN nào chưa** — không public.
- **Benchmark tiếng Việt nghiệp vụ** cho agent task (không chat chung): chưa có public — EWCP tự đo được qua corpus pack sẽ là asset.

---

## Nguồn

**Frontier:**
. https://vietnamnet.vn/openai-ban-goi-chatgpt-go-gia-132-000-dong-tai-viet-nam-2451002.html
. https://www.marketing-interactive.com/chatgpt-go-subscription-plan-lands-in-malaysia-and-philippines
. https://e.vnexpress.net/news/tech/tech-news/openai-s-most-affordable-chatgpt-plan-now-available-in-vietnam-4949761.html
. https://claude.com/product/cowork
. https://support.claude.com/en/articles/13345190-get-started-with-claude-cowork
. https://www.microsoft.com/en-us/microsoft-365-copilot/pricing/enterprise
. https://www.microsoft.com/en-us/microsoft-365-copilot/pricing/copilot-studio
. https://devin.ai/blog/self-hosted-deployment-maintenance-mode
. https://help.openai.com/en/articles/11752874-chatgpt-agent
. https://help.openai.com/en/articles/11481834-chatgpt-rate-card-business-enterpriseedu
. https://openai.com/index/introducing-data-residency-in-asia/ (TechCrunch: https://techcrunch.com/2025/05/08/openai-launches-a-data-residency-program-in-asia/)
. https://platform.claude.com/docs/en/manage-claude/data-residency
. https://support.claude.com/en/articles/9797531-what-is-the-enterprise-plan
. https://www.anthropic.com/news/claude-code-on-team-and-enterprise
. https://cognitionai.mintlify.app/admin/billing/self-serve
. https://docs.devin.ai/enterprise/deployment/overview (+ https://cognition.com/blog/new-self-serve-plans-for-devin)
. https://www.genspark.ai/membership-benefits-lp
. https://www.businesswire.com/news/home/20251120036880/en/Genspark-Raises-%24275M-Series-B-Launches-AI-Workspace-to-Put-Busywork-on-Autopilot
. https://venturebeat.com/technology/whats-inside-genspark-a-new-vibe-working-approach-that-ditches-rigid-workflows-for-autonomous-agents
. https://sacra.com/c/genspark/
. https://the-decoder.com/meta-pays-3-billion-for-manus-ai-after-startup-cut-all-chinese-ties-to-clear-regulatory-hurdles/
. https://theairankings.com/butterfly-effect/manus/
. https://checkthat.ai/brands/manus-ai/pricing
. https://aiagentstore.ai/ai-agent/cognosys
. https://coldiq.com/tools/cognosys

**VN-local:**
. https://helpact.misa.vn/kb/tich-hop-agent-ava-ke-toan-tren-amis-ke-toan/
. https://helpava.misa.vn/ (+ https://www.misa.vn/ai/)
. https://bizzi.vn/
. https://bizzi.vn/en/bizzi-calls-pre-series-a-worth-3-million/ (+ https://bizzi.vn/phan-mem-xu-ly-hoa-don-ai/)
. https://fpt-is.com/en/customers/techcombank-reaches-world-class-operational-excellence-with-akabot-automation-platform/
. https://fpt.com/en/news/fpt-news/vietinbank-and-fpt-launch-process-automation-project-with-akabot
. https://fpt.ai/vi/san-pham/fpt-ai-agents/
. https://www.24h.com.vn/kham-pha-cong-nghe/ai-agent-luc-day-chien-luoc-dua-viettel-software-tien-gan-hon-den-doanh-nghiep-tu-van-hanh-c675a1710146.html
. https://fpt.ai/products/fpt-ai-chat/
. https://fpt.ai/vi/san-pham/fpt-ai-ekyc/
. https://cls.cmcai.vn/
. https://vnexpress.net/khoa-hoc-cong-nghe/ai4vn-2026/san-pham/clex-c-ai-legal-tro-ly-ai-phap-ly-cho-khu-vuc-cong-234 (+ https://vlegalbench.cmcai.vn/)
. https://vietnamnet.vn/en/cmc-openai-showcases-legal-ai-capabilities-at-asean-law-forum-2547630.html
. https://www.ailegal.vn/
. https://techcrunch.com/2025/04/01/qualcomm-acquires-generative-ai-division-of-vietnamese-startup-vinai/
. https://github.com/vinairesearch/PhoGPT
. https://vn.got-it.ai/products
. https://fast.com.vn/phan-mem-erp-fast-business-online-fast-ai/ (+ https://faonline.vn/fast-ai-nang-tam-trai-nghiem-nguoi-dung-bang-tri-tue-nhan-tao/)
. https://www.bravo.com.vn/bravo/bravo-erp/xu-huong-tich-hop-ai-vao-he-thong-erp-va-cac-tinh-nang-ai-tren-bravo-10-erp/
. https://www.odoo.com/vi_VN/app/artificial-intelligence (+ https://www.odoo.com/vi_VN)

**Pháp lý / quy định VN:**
. https://baovedlcn.gov.vn/thu-tuc-hanh-chinh/ho-so-danh-gia-tac-dong-chuyen-du-lieu-ca-nhan-ra-nuoc-ngoai (NĐ13/2023 Đ25, mẫu 06a/06b, Đ25-DLCN-04)
. https://chinhphu.vn/?docid=214590&pageid=27160 (Luật 91/2025/QH15, hiệu lực 01/01/2026)
. https://congbao.chinhphu.vn/van-ban/nghi-dinh-so-356-2025-nd-cp-468371.htm
. https://mst.gov.vn/van-ban-phap-luat/24998.htm (NĐ53/2022 Đ26 — data localization)
. https://luatvietnam.vn/tai-chinh/van-ban-hop-nhat-37-vbhn-btc-2020-giao-dich-dien-tu-tren-thi-truong-chung-khoan-191886-d5.html (TT134/2017 + TT73/2020)
. https://www.dulieuphapluat.vn/van-ban/linh-vuc-khac-van-ban/quyet-dinh-379qd-ubck-nam-2021-ve-tieu-chuan-co-so-ky-thuat-he-thong-cong-nghe-thong-tin-trong-hoat-dong-cung-cap-dich-vu-giao-dich-chung-khoan-truc-tuyen-tren-thi-truong-chung-khoan-do-uy-ban-chung-khoan-nha-nuoc-ban-hanh-9217.html
. https://opes.com.vn/posts/tai-chinh/luu-ky-chung-khoan-la-gi (+ https://www.vsd.vn/ad/162926)
. https://congbao.chinhphu.vn/van-ban/thong-tu-so-78-2021-tt-btc-34547/37156.htm (TT78/2021; NĐ123/2020)
. https://congbao.chinhphu.vn/van-ban/nghi-dinh-so-30-2020-nd-cp-30858/30246.htm (+ Phụ lục I thể thức: https://vanban.vcci.com.vn/hm_content/uploads/van-ban/ND_30-2020-ND-CP_Phu_luc.pdf)
. https://fpt.ai/products/fpt-ai-chat/
