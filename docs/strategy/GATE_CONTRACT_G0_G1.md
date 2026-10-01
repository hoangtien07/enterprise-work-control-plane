# GATE CONTRACT — G0 & G1 (v1, 2026-09)

> Hợp đồng gate: mỗi gate là falsifiable contract — pass/fail bằng artifacts,
> không bằng cảm giác. Trượt gate = hành động định sẵn, không phải "cố thêm".
> Gate-graph trong `REBUILD_THESIS_V1.md`; file này spec G0/G1 chi tiết.

## G0 — Founder Constraint Sheet (điều kiện vào của mọi thứ)

**Tại sao**: mọi gate phía sau cần constraints để chấm — chưa có sheet này,
mọi lựa chọn trước đây đều thiếu input quyết định (lesson: chuỗi
CubePlex→DeerFlow→OpenHands đổi theo evidence mới nhất, không theo khung).

**Deliverable**: 1 file `docs/strategy/CONSTRAINT_SHEET.md` ≤1 trang, điền đủ:

| Trường | Câu hỏi |
|---|---|
| runway | Còn bao nhiêu tháng runway/kinh phí cho venture này? |
| time | Giờ/tuần thật sự dành được (không phải mục tiêu)? |
| distribution | Kênh phân phối đang có sẵn (công ty DVKT quen, cộng đồng, quan hệ)? |
| risk_appetite | Sẵn sàng mất gì / tối đa bao lâu không có revenue trước khi pivot? |
| hard_nos | Những thứ tuyệt đối không làm (vd: không raise vốn, không thuê >N người)? |

**Pass**: file tồn tại, đủ 5 trường, founder ký. **Fail**: không có constraint
sheet → mọi gate sau treo — không build.

## G1 — Mental-model minimum (thiết lập lại nền, KHÔNG phải syllabus)

**Mục tiêu**: chứng minh founder đã chuyển từ "nhận ra khi đọc" sang "dự đoán
được khi chưa biết đáp án". Gate đo bằng artifacts, không bằng giờ đọc.

**Exit criteria — cần đủ 4:**

| # | Artifact | Tiêu chí pass |
|---|---|---|
| 1 | `beliefs.md` có nội dung thật | ≥15 beliefs, **mỗi belief có falsifier cụ thể**; ít nhất 3 beliefs được update/sửa so với seed (chứng minh loop chạy, không phải copy) |
| 2 | ≥1 meaningful spike xong | Spike trong danh sách ưu tiên (S5 governed-write Odoo, S3 durability, S6 $/outcome, S4 injection threat-model — xem danh sách dưới). Spike log: hypothesis ghi TRƯỚC → artifact → beliefs được update. Spike đồ chơi educational (S2 loop-200-LoC) tính song song, không thay thế |
| 3 | ≥1 ADR mới viết tay | Format repo: quyết định + lựa chọn bị loại + "điều gì sẽ chứng minh mình sai" |
| 4 | Interviews đã bắt đầu | ≥5 buổi nói chuyện với kế toán dịch vụ/design-partner candidates; notes + trích dẫn được ghi lại. Mục tiêu 20 nhưng G1 chỉ yêu cầu bắt đầu |

**Unlearn check (phần mềm của G1)**: founder có thể whiteboard lại 4-layer map
và giải thích — không nhìn tài liệu — vì sao tournament FT1–FT9 là
"đúng-về-thứ-tự-sai" (xây đường đua trước quyết định cần đua).

**Pass** → mở M-0 (deterministic wedge) + repo mới `enterprise-work-control-plane`.
**Fail** → kill curriculum path, build thẳng MVP-0 (theo kill-signal R8: học
không sinh artifact = consumption cải trang).

## Spike catalogue (thứ tự ưu tiên đã sửa theo rebuttal)

| Spike | Câu hỏi | Artifact bắt buộc | Timebox |
|---|---|---|---|
| S5 | Governed write Odoo: draft→post qua approval; idempotency gap thực tế? | Spike report + threat notes cho L3 | ≤1 tuần |
| S3 | Durability: cùng 1 flow 3-step + human gate, in-memory vs durable — cảm nhận cost | Bảng so sánh + khi-nào-cần-DE | ≤1 tuần |
| S6 | $/verified-outcome trên outcome toy | Đơn giá + token breakdown | ≤5 ngày |
| S4 | Prompt-injection connector giả: untrusted content trigger write? | Threat model 1 trang | ≤5 ngày |
| S1 | pass^k tự sụt trên toy task (k=4–8) | Số đo + beliefs update | ≤3 ngày |
| S7 | LLM-judge vs deterministic trên cùng 20 outputs | Disagreement table | ≤3 ngày |
| S2 | (educational) tự viết agent loop ≤200 LoC rồi break | Failure list tay | ≤5 ngày |

Kỷ luật spike: hypothesis ghi trước; trễ timebox → kill + ghi lý do; code
spike **không merge** vào product repo; mỗi spike phải update beliefs.md.

## Sau G1 — nhắc lại thứ tự (không calendar)

```
G0 → G1 → [repo mới + port conformance/tests-first] → M-0 deterministic
     → G2 (user signal thật?) → spikes theo demand → G3 (workload cần gì?)
     → G4 substrate eval chỉ khi workload kéo
```

Cấm: milestone "chọn agent base" trước validated workload; shared package
trước 2 consumers; EXPLORATORY produce side-effects; pass^k auto-grant
authority (chỉ recommendation).
