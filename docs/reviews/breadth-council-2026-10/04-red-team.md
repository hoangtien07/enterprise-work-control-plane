# Red-team: 4 hướng "đủ dùng" cho EWCP

**Base đọc:** `enterprise-work-control-plane@9bf70c2` + `ewcp-product@64af7bf5` + 4 council cũ trong `docs/reviews/`. Claim không gắn nguồn đều đánh nhãn [suy luận].

## Attack từng hướng

### (a) Thêm outcome packs — rủi ro thật, nhưng nằm ở chỗ khác với "template hell"

- **API layer chưa pack-generic — đây là nguồn churn thật.** `OutcomeRegistry`/`OutcomeSpec` đã có, nhưng `src/ewcp/api/app.py` (1769 dòng) chứa ~7 chỗ hardcode `outcome_type == "dossier_check"` (dòng ~475, 576, 663, 708, 892, 1032, 1387). Pack #3 = sửa app.py nhiều chỗ → mỗi pack thêm làm lớp API phình ra, chính là cơ chế sinh "template hell". Kết luận: **không phải "nhiều pack = xấu", mà là "thêm pack trước khi có contract = tích nợ".**
- **"Breadth giả" không đến từ số lượng mà từ validator mỏng.** Moat = validator có oracle (coverage report `03-vn-domain-coverage` đã rank: bank_gl 5/5 nhờ "deterministic 100%"). Một pack chỉ check schema/format đọc như demo giả — phản tác dụng đúng như founder sợ.
- **Rủi ro bị bỏ qua trong brief: nhắm sai audience.** DECISIONS ghi khách đầu = **VBSE (CTCK, regulated)** — pack killer của họ là **đối chiếu bù trừ T+1/T+2** (row #16 trong bảng coverage), không phải VAT/công nợ. Danh sách pack đề xuất tối ưu cho "SME kế toán nói chung" — tức tối ưu cho demo, không cho buyer đã đặt tên.
- **Dossier_check là bằng chứng phản:** pack #2 chỉ rẻ vì `classify.py` đã nhận 7 loại chứng từ từ trước — pack kế tiếp không hưởng sẵn gì như vậy, ước lượng "~1 session/pack" sẽ lạc quan.

### (b) Catalog/gallery UX — với 2 item thì không phải "lộ nghèo", mà là *tự khai* nghèo

- Gallery tồn tại để trả lời "nó làm được gì?" — câu hỏi mà **task list + fixture buttons đã trả lời thật** (`/demo/fixtures/{name}` #54, sample-data buttons #12). Gallery vẽ tay với card "coming soon" = catalog theater đúng nghĩa: UI khẳng định breadth mà registry không có.
- Precedent nội bộ phạm viện này: quy tắc queue (`docs/NEXT.md` §"Quy tắc queue") cấm build sớm thứ chưa được pull — một gallery có card cho pack chưa build vi phạm đúng quy tắc đó.
- [suy luận] Thời điểm gallery trả lãi: ≥4 packs — dưới đó, free-text intent + clarify đã là "catalog" trung thực hơn.

### (c) Free-form lane + UNVERIFIED — attack ngược: **lane đã tồn tại, và đang là default**

- Khung câu hỏi sai: lane không phải thứ "có nên build không" — **nó đã có hai lần**: chat native của deer-flow (lead_agent = exploratory lane, đã lock trong DECISIONS §Q20) + section "Lane khám phá" + `unverified-badge.tsx` trên `/ewcp`. EXPLORATORY mode nằm sẵn trong ontology (`models.py:25`).
- Rủi ro thật là **traffic share, không phải label**: chỉ có 2 outcome → đa số intent thật của user sẽ miss router → rơi vào clarify/exploratory. Tức **UNVERIFIED đã là de facto default ngay bây giờ** — moat không bị lane ăn mất, moat bị *tỷ lệ fall-through* ăn mất. Fix là (a) chứ không phải xóa lane.
- Điểm an toàn đã có (giữ nguyên): seal không thể cấp cho exploratory — `close()` enforce governed, badge comment ghi "exploratory output can never promote — must re-enter governed lane". Boundary này đúng thiết kế; việc còn lại là **audit nó giữ đúng trong fork UI** (lead_agent output luôn render UNVERIFIED chrome) và **đo fall-through**.

### (d) Skill-pack extensibility — NO_GO, và project đã bỏ phiếu vụ này 2 lần

- **Đã có verdict:** workspace-council `02-super-app-patterns` — platform-first chết toàn tập (GPT Store, Alexa Skills, Messenger bots); kết luận ghi thẳng "EWCP không có distribution → không build platform frame". OpenClaw red-team: ClawHub 341/2857 skill độc hại — founder đã chốt "bỏ qua các skill độc hại". Làm lại council này = re-litigate quyết định đã đóng.
- **Lý do kỹ thuật sắc hơn "chưa có người dùng":** một outcome pack = ~1000–1700 LOC *code* — byte-level ingest parser + domain model + deterministic validators + fixtures + tests. Skill-pack format (markdown + prompt) **không mang được validator** — đúng phần moat. Cho bên thứ 3 viết pack = outsource chính thứ làm moat.
- Phần trung thực duy nhất của (d): formalize **internal pack contract** (pack = directory convention: spec+pipeline+checks+fixtures+tests) — nhưng đó là refactor nội bộ phục vụ (a), không phải extensibility.

## Kill conditions (evidence đóng được trong 1–2 sessions)

| Hướng | Test giết | Ngưỡng quyết định |
|---|---|---|
| **(a)** | Build pack #3: `bank_gl_recon` nếu founder giao sao kê thật trong vài ngày, nếu không `three_way_match` (synthetic-ok). Done = spec+ingest+**≥3 validator non-trivial**+golden-free checks+fixtures+contract tests+**0 dòng sửa app.py ngoài `register()`** | >2 sessions hoặc validator mỏng → pack-velocity premise sai → dừng ở 3 packs, đầu tư depth cho 2 pack hiện có |
| **(b)** | Chỉ được build dạng **auto-render từ `OutcomeRegistry`** (page `/packs` đọc spec trực tiếp); cho kế toán trưởng của founder xem 30s | >0.5 session, hoặc ai đề xuất card viết tay → theater, giết. User không kể được "nó làm X,Y,Z" sau 30s → vấn đề là breadth thật, không phải gallery |
| **(c)** | Instrument: của ~20 intent demo gần nhất, bao nhiêu % route vào governed vs clarify/exploratory | Fall-through >30% → chứng cứ cho (a), không phải (c). Boundary audit: tìm 1 đường để artifact exploratory hiện VERIFIED/sealed trong fork UI → nếu có = moat breach, revert |
| **(d)** | Falsifier 10 phút: thử viết `dossier_check` dưới dạng "skill" (manifest markdown). Nó đòi byte-ingest + validator code + fixtures | Format skill không chứa được 3 thứ đó → external extensibility defer tới khi có 1 external author thật xin viết pack (pull trigger — theo đúng rule "substrate pulled by evidence" của founder) |

## Đề xuất thứ tự

1. **Enabler trước (~1 session): pack contract nội bộ.** Rút hết branch `outcome_type ==` khỏi `app.py` vào dispatch theo spec; ghi convention "pack = một directory, API layer không biết tên pack". Đây là mảnh 20% đúng của (d) và điều kiện để (a) không thành template hell.
2. **(a) — đúng 1 pack, chọn theo data, không theo danh sách:** sao kê thật có → `bank_gl_recon`; không có → `three_way_match`. **Và hỏi founder một câu trước:** VBSE còn là khách đầu không? Có → settlement-recon outrank tất cả. Cap cứng 3–4 packs cho tới khi có user thật.
3. **(c) — không build lane mới; đóng lane đang mở:** audit boundary UNVERIFIED trong fork + metric fall-through. Rẻ vì đã build một nửa; giá trị là measurement, không phải feature.
4. **(b) — chỉ sau khi ≥4 packs, và chỉ dạng auto-generated từ registry.** Anti-theater rule: element nào trên UI cũng phải sinh từ registry/sealed run sống — pack không tồn tại thì không được xuất hiện.
5. **(d) — NO_GO.** Revisit chỉ khi có external author thật.

## Verdict

**Câu hỏi "đủ dùng" được đặt sai.** Thin-ness không chia đều cho 4 hướng — nó tập trung ở một con số: **% intent rơi vào governed lane**. Với 2 packs, số đó nhỏ, nên product đọc như chatbot có badge UNVERIFIED. Thứ tự đúng là: **pack contract (enabler) → 1 pack có data thật → đo fall-through**; gallery và extensibility đều là downstream của số packs và distribution — build chúng bây giờ là tối ưu cho thứ chưa tồn tại. (d) đã có NO_GO từ 2 council trước — không nên thảo lại.
