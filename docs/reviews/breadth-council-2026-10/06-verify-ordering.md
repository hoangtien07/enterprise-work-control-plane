# Verify ordering — Breadth council 2026-10 (vòng 2, researcher)

**Verdict một câu:** Ordering đúng hướng nhưng (a) P0 phải kèm spec spike của pack #3 — Rule of Three chỉ validate abstraction khi có instance thứ 3 thật; (b) criteria P1 nên đảo thành "buyer đã đặt tên > engine reuse > data > effort" — evidence named-buyer-pull rất mạnh; (c) có một lỗ hổng sequencing thật: distribution (email-ingest + scheduler + share-link) bị dồn xuống P3 trong khi nó là gap cấu trúc lớn nhất và nhân giá trị của cả 2 packs hiện có — nên rút phần rẻ lên P2.

---

## Verify ordering từng P

### P0 — pack contract refactor trước: **GIỮ, kèm guard**

**Evidence ủng hộ (refactor trước có tiền lệ tốt trong điều kiện của EWCP):**

- **Rule of Three** (Don Roberts, phổ biến qua Fowler *Refactoring*): "lần thứ ba bạn refactor". EWCP có 2 packs và pack #3 đã được quyết làm — refactor đúng *tại* instance thứ ba là đúng chữ sách, không phải abstraction sớm. Lưu ý quan trọng: pattern gốc của Roberts & Johnson ("Three Examples") nói abstraction chỉ *đáng tin* khi được rút ra từ ≥3 ví dụ thật — contract thiết kế chỉ trên 2 packs có rủi ro trừu tượng sai chỗ ingest/decision của pack #3 khác shape. → Guard: P0 phải gồm **spec spike của pack #3** (directory skeleton + spec của nó) để contract được kiểm bằng 3 shape, không phải 2.
- **MonolithFirst** (Fowler): gần như mọi success story modular hoá đều bắt đầu từ monolith rồi tách khi boundary đã rõ — EWCP đang ở đúng giai đoạn đó (registry/spec đã tồn tại, chỉ thiếu dispatch tập trung). Đây là *consolidation* chứ không phải *invention*.
- **Spolsky "Things You Should Never Do"** (Netscape rewrite): pattern chết là *rewrite from scratch* — mất 3 năm market share. P0 của council là bounded extraction ~1 session có done-gate đo được ("0 dòng sửa app.py ngoài register()") → **không thuộc danger class**.
- Tiền lệ nội bộ khớp: AGENTS rule 8 "abstraction pulled, not pushed" — contract được pull bởi pack #3 sắp tới, đúng rule.

**Khi nào contract-first là trì hoãn value (tổng quát hoá từ evidence):** (a) abstraction suy đoán — không có instance thứ 3 committed; (b) scope loại rewrite/nhiều tuần; (c) nó chặn giao hàng cho *named buyer* đang chờ; (d) nó là platform ngoài (extensibility — council đã NO_GO đúng). P0 hiện tránh cả 4 → chi phí ~1 session trì hoãn là bảo hiểm rẻ.

**So sánh với "ship pack 3 lộn xộn rồi refactor":** app.py đã có ~7 chỗ `outcome_type ==` cho 2 packs (`04-red-team`); ship-messy trước = refactor ở instance thứ 4 với ~10-14 chỗ hard-code → refactor muộn hơn tối ưu *và* đắt hơn. Hướng "ship rồi refactor" chỉ thắng trong một kịch bản: VBSE chốt settlement_recon là pack #3 với deadline deal — nhưng kịch bản đó vẫn cần contract trước vì pack mới sẽ là pack đầu tiên chạy trên contract. **Kết luận: P0→P1 đúng, nhưng P0 chưa đủ nếu founder chưa trả lời Q29/Q30.**

### P1 — đúng 1 pack tiếp theo: **GIỮ, nhưng sửa thứ tự criteria**

Council xếp "data có sẵn > buyer demand > effort". Evidence frontier/enterprise cho thấy pattern thắng là **named-buyer-pull**, không phải coverage:

- **Palantir**: CIA là *sole patron* 2005–2008, Gotham được co-develop với feedback trực tiếp của CIA → sản phẩm #2 (mở rộng sang agencies khác) đi từ credibility của buyer đầu. Canonical "follow the named buyer".
- **Harvey**: legal (2021) → tax (2024) qua *co-build với PwC*: PwC cung cấp curated datasets + expert feedback loop — tức buyer đã đặt tên *mang theo data luôn*. Series E 6/2025 mới tuyên bố expand rộng sang tax/accounting như vertical strategy — sau khi PwC pull đã chứng minh.
- **Sierra**: 4 design partners từ 40 ứng viên, hợp đồng trả tiền thật; expansion xảy ra *bên trong* named accounts (ADT: care → payments/scheduling; SiriusXM: Harmony → Agent Data Platform). Use case mới đến từ customer pull, không từ coverage map.
- **Hebbia**: finance → legal/gov/pharma — nhưng đó là *user pull trên blank-canvas platform* (khách tự kéo Matrix sang vertical khác), không phải coverage plan. Khớp với telemetry-driven expansion.
- **Devin**: horizontal hoàn toàn — breadth qua surfaces, không phải precedent cho chọn vertical.
- Pattern thua: chọn vertical theo coverage/TAM (BenchD 16 nghiệp vụ là bản đồ *demo*, không phải bản đồ buyer) — là tiêu chí demo, không phải tiêu chí product.

**Suy ra:** nếu VBSE còn là khách đầu → `settlement_recon` là pack #3 *bất kể* độ khó ingest — đúng như 04-red-team xếp "outrank tất cả". "Có data thật" đúng ra là ràng buộc *đi xin* (ask VBSE sample files), không phải veto. Criteria sửa: **buyer đã đặt tên > tái dùng engine/moat-fit > data availability > effort**. Giữ kill gate (>2 sessions → dừng ở 3 packs, chuyển depth).

### P1.5 — instrument fall-through: **GIỮ**

Rẻ, là decision input cho mọi bước sau (đó là điểm mạnh — đo trước khi quyết breadth thật). Gợi ý mở rộng 1 metric: **intake friction** (bao nhiêu run chết ở bước zip-upload vs có file thật) — vì distribution gap là cấu trúc lớn nhất (03 §D), cần đo nó cùng lúc. [suy luận — metric bổ sung, cùng cơ chế]

### P2 — depth luân phiên + boundary audit: **GIỮ**

Luật 1 pack mới → 1 depth item đúng (BenchD chấm production 2.5–3.5/10 — depth-debt là thật). Boundary audit UNVERIFIED rẻ và moat-critical. Chỉ đề xuất: slot các distribution item rẻ (share-link UX, scheduler v1) vào track này thay vì để P3 — chi tiết mục Missing items.

### P3 — gallery ≥4 packs + intake breadth: **TÁCH ĐÔI**

- **Gallery ≥4, auto-render từ registry: GIỮ** — red-team đúng: 2-item gallery tự khai nghèo; kill condition rõ.
- **Intake breadth ở P3: SỬA** — xem Missing items.

### P4 — assist lane + MCP sau có users: **GIỮ**

Lane exploratory đã tồn tại (deer-flow chat + EXPLORATORY enum) — không build thêm khi chưa có demand đo được. MCP "governed backend" đúng slot Claudeforce nhưng chỉ có giá trị khi có external agent muốn gọi vào — đúng quy tắc pulled-by-evidence.

---

## Missing items

**Lỗ hổng sequencing thật: distribution bị đánh giá cao nhất ở council B nhưng bị dồn xuống P3.**

1. **Email-ingest** — 03 §D: "đường input là gap cấu trúc lớn nhất"; 03 §6: "đừng để catalog work trì hoãn email-ingest"; founder M-1: email là kênh file-ingest chính; BenchD §3: incumbents pull trực tiếp từ portal trong khi EWCP bắt zip-upload. Cả 2 packs hiện có đều file-ingest-bound → email-ingest nhân giá trị *ngay lập tức*, không chờ pack #4. Để nó sau ≥4 packs nghĩa là 2-3 packs thiếu đường nạp tự nhiên trong khi gallery chờ đợi các packs không có data chạy được. Frontier evidence (02): connectors/intake là breadth thật rẻ nhất — kernel không đổi. [Lưu ý constraint: on-prem/data-residency → dạng khả thi là IMAP polling customer-side hoặc watch-folder-as-mailbox-proxy, không phải SaaS webhook — effort chưa biết → cần spike.]
2. **Scheduled runs** — ChatGPT scheduled tasks + Devin Slack/schedules là breadth theo trục thời gian (02). Kế toán SME có nhịp tháng tự nhiên (recon hàng tháng) — scheduler biến 2 packs thành "nhân viên chạy định kỳ". Rẻ (cron + TaskRequest template). Để P3 vô lý vì nó không phụ thuộc số packs.
3. **Verify permalink sharing** — API đã xong (`GET /verify/{manifest_hash}`, PR #51). Phần còn thiếu chỉ là share-UX (nút copy link trên manifest card / run card) — effort tầm giờ, đúng moat, là điểm khác biệt loại so với Claude/frontier. Để moat-ready item này chờ P3 là tự kìm wedge mạnh nhất.
4. [Nhỏ] **Intent-first entry** — 02 khuyến nghị intent box là entry chính, packs là accelerator. P-ordering giải quyết một nửa qua GET /outcomes nhưng không có item "suggest pack từ intent" — khớp description-as-routing của Claude skills. Đặt lẫn trong P2 rẻ.
5. [Thiếu ở mức meta] **Milestone "first real user"** — toàn bộ ordering là product-side; Q29 (VBSE?) và Q30 (data thật?) là input quyết định P0/P1 mà chưa có gate bắt founder trả lời *trước* khi P0 bắt đầu. Contract design cần shape của pack #3 → founder gate phải đứng đầu P0.

## Đề xuất ordering sửa

| # | Item | Đổi gì |
|---|------|--------|
| **G0** | Founder trả lời Q29/Q30 | MỚI — block P0 cho tới khi có câu trả lời (pack #3 identity định hình contract) |
| **P0** | Pack contract + `GET /outcomes` + **spec spike pack #3** | +spike: contract kiểm bằng 3 shapes (Rule-of-Three guard); timebox ≤1.5 session |
| **P1** | Đúng 1 pack — criteria: **named buyer > engine reuse > data > effort** | Đảo criteria; VBSE còn → settlement_recon + xin sample files |
| **P1.5** | Instrument fall-through **+ intake-friction** | +1 metric đo zip-upload dead-rate |
| **P2a** | **Distribution wedge** (MỚI, ~1–1.5 session): share-link UX (giờ) + scheduler v1 (rẻ) + **email-ingest spike → impl nếu ≤2 sessions** | Rút từ P3; nếu spike >2 sessions → defer full email, giữ quyết theo evidence |
| **P2b** | Depth luân phiên 1:1 + boundary audit UNVERIFIED | Giữ nguyên |
| **P3** | ≥4 packs → gallery auto-render + folder watch + intake còn lại | Giữ, chỉ còn phần phụ thuộc số packs |
| **P4** | Assist lane + MCP | Giữ, sau có users thật |

Logic tổng: P0 mở đường → P1 chứng minh pack-velocity với buyer kéo → P1.5 đo → P2a nhân giá trị của packs đã có bằng đường nạp + thời gian + proof-sharing → P2b trả depth-debt → gallery/assist là downstream của số packs và số users.

## Sources

**Refactor/contract-first:**
- Rule of Three (Roberts via Fowler): en.wikipedia.org/wiki/Rule_of_three_(computer_programming); origins (Roberts & Johnson "Three Examples" — abstraction cần ≥3 apps): eoinnoble.com/posts/origins-of-the-rule-of-three/
- MonolithFirst: martinfowler.com/bliki/MonolithFirst.html
- Netscape rewrite cautionary: joelonsoftware.com/2000/04/06/things-you-should-never-do-part-i/

**Vertical/pack selection (named-buyer pull):**
- Palantir CIA sole patron 2005–2008 + FDE co-develop: theaiopportunities.com/p/the-palantir-origin-playbook-20032013; blog.palantir.com/a-day-in-the-life-of-a-palantir-forward-deployed-software-engineer-45ef2de257b1
- Harvey legal→tax: harvey.ai/blog/harvey-co-builds-custom-model-for-tax-with-pwc (PwC co-build, curated datasets + expert feedback); n24.com.tr/en/harvey-secures-300m-to-grow-legal-ai-presence-worldwide/ (Series E → tax/accounting expansion)
- Sierra design partners + in-account expansion: review.firstround.com/sierra-design-partnership/; sierra.ai/customers/adt; sierra.ai/blog/siriusxm-adp-announcement
- Hebbia finance→legal/gov/pharma user-pull: a16z.com/announcement/investing-in-hebbia/; openai.com/index/hebbia/

**Breadth mechanisms (distribution trước):**
- ChatGPT scheduled tasks, Devin surfaces, connectors/combos: đã cite trong `docs/reviews/breadth-council-2026-10/02-frontier-breadth.md` (learn.chatgpt.com/docs/automations, docs.devin.ai)

**Nội bộ repo:**
- `docs/reviews/breadth-council-2026-10/` README + 01–04 (ordering gốc, fall-through, hard-code sites, VBSE Q29, kill gates)
- `docs/reviews/frontier-benchmark-2026-10/` BenchD §3 (incumbent direct-pull vs zip-upload) — theo 03-gap-catalog §D
- AGENTS.md rule 8 (abstraction pulled, not pushed); PR #51 (verify permalink); PR #54 (demo fixtures)
