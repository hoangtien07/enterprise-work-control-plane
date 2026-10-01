# docs/brain — Knowledge map cho agent sessions

Thư mục này là **bộ não làm việc của dự án** — không phải tài liệu cho
người đọc một lần, mà là context mà MỌI session agent (Devin hay khác)
phải nạp trước khi research, quyết định, hoặc viết spec/code cho dự án
mới (enterprise work control plane).

## Tại sao tồn tại

Project v1 thất bại không phải vì thiếu research — 835+ nguồn đã đọc —
mà vì research tạo ra *inventory* chứ không tạo ra *judgment*: không có
mental model nhân-quả, không có falsifier, không có bản đồ cái gì đã
chốt / cái gì đang hoãn / cái gì chưa biết. Brain này là lớp đã chưng
cất giữa corpus thô (`docs/research/`) và quyết định (`docs/strategy/`,
`docs/adr/`).

## Reading order

1. `00_EPISTEMIC_RULES.md` — kỷ luật tri thức: cite-hoặc-gắn-nhãn,
   falsifier trước quyết định, checklist chống sycophancy. **Đọc đầu
   tiên, áp dụng trong mọi output.**
2. `01_INDUSTRY_MAP.md` — ngành đang ở đâu: các kỳ, sự thật hội tụ,
   điểm còn tranh luận, frontier đang cược vào gì.
3. `02_MENTAL_MODELS.md` — ~16 mô hình nhân-quả cốt lõi, mỗi cái kèm
   cơ chế, bằng chứng, và falsifier.
4. `03_DECISION_ATLAS.md` — bản đồ quyết định: FROZEN (thesis v1),
   DEFERRED (pull-based, điều kiện kích hoạt), OPEN (ai sở hữu).
5. `04_TRAPS.md` — anti-patterns của chính dự án này + checklist
   "trước khi đồng ý / trước khi quyết định".
6. `05_GLOSSARY.md` — từ vựng dùng chuẩn (agent loop axes, evidence
   tiers, DE mechanisms…).

## Cách dùng

- Session mới vào dự án: đọc 00 → 01 → **02 (required — v1 chết vì
  thiếu mental models; skim toàn bộ + đọc kỹ model liên quan quyết
  định đang chờ)** → 03; tra 04/05 khi cần.
- Trước mọi quyết định kiến trúc: đối chiếu `03_DECISION_ATLAS.md`
  (đã frozen chưa? deferred với điều kiện gì?) và checklist trong 04.
- Khi phát hiện mental model sai hoặc đổi: sửa model + ghi falsifier
  đã kích hoạt, update `docs/strategy/beliefs.md` tương ứng.
- Brain là *living*: cập nhật khi spike/interview/đọc thêm làm đổi
  belief — KHÔNG append-only. Xóa cái đã falsified, ghi dấu vết vào
  phần "đã chết" nếu cần truy vết.
