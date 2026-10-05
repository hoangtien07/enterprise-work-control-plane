# Breadth council 2026-10 — từ "mỏng" tới "đủ dùng"

Ngày: 2026-10-05 · 4 sessions độc lập (swe-2-max):
`01` Claude ecosystem · `02` frontier breadth mechanisms · `03` gap + catalog · `04` red-team.
Founder verdict đầu vào: "phần mềm như hiện tại chưa đủ để dùng khi chỉ có vài tính năng phải chọn".

## Verdict tổng hợp

**Độ mỏng không nằm ở số pack — nó nằm ở % intent rơi vào governed lane.**
Với 2 outcomes, đa số intent thật của user rơi vào clarify dead-end → product đọc
như chatbot có badge UNVERIFIED (04). Mọi hướng fix đều phải đo bằng con số đó:
fall-through rate của intent vào governed.

**Điều frontier chứng minh (01+02):**

- Claude đạt độ rộng bằng *format đóng gói* (Skills = SKILL.md + progressive
  disclosure + description-as-routing) chứ không build từng nghiệp vụ. Governance
  của họ là **procedural** (permission rules, hooks, checkpoints) — **không có
  evidentiary layer** (sealed manifest, verify-public). EWCP hơn họ đúng ở chỗ đó
  và phải giữ làm wedge.
- Claudeforce (Salesforce×Anthropic) cho thấy Anthropic *mượn* lớp
  governed-execution chứ không tự build → slot EWCP nhắm tới là có thật:
  **"governed backend mà mọi agent gọi vào"**, đừng đua breadth.
- Frontier entry = 100% free-form; bounded packs là *output* (distill từ run
  thành công), không phải *menu*. Manus proof-gallery, Genspark combinatorial
  tools, ChatGPT/Copilot runnable starters, connectors nhân breadth.
- Manifest seal = replay engine bản địa của EWCP — audit-grade proof, mạnh hơn
  replay video của Manus. Đây là breadth mechanism riêng chỉ EWCP có.

**Điều gap-analyst chứng minh (03):** registry đã khai báo `description` +
`requires_inputs` sẵn nhưng không endpoint nào expose → pane hard-code
slots/buttons/clarify. `GET /outcomes` ~0.5 session mở khóa toàn bộ catalog UX.
EXPLORATORY mode tồn tại trong enum nhưng không path nào instantiate.

**Red-team sửa thứ tự (04):**
- Pack churn không phải "template hell" do số lượng mà do **API layer hard-code**
  `outcome_type ==` ~7 chỗ trong app.py → enabler đầu tiên là **pack contract**:
  rút hết dispatch vào spec, "API layer không biết tên pack".
- Gallery với 2 item = *tự khai* nghèo → chỉ build dạng auto-render từ registry,
  chỉ khi ≥4 packs, không card "sắp có" viết tay.
- Free-form lane **đã tồn tại** (chat deer-flow + EXPLORATORY enum) → vấn đề
  không phải build hay không mà là đo fall-through + audit boundary.
- Skill-pack extensibility: NO_GO lần 3 (đã 2 council trước). Pack = ~1000-1700
  LOC validator code — format skill không chứa được moat.

## Chiến lược phát triển (ordering)

**P0 — Enabler (~1 session): pack contract nội bộ.**
Dispatch theo `OutcomeSpec` thay `outcome_type ==` trong `app.py`; convention
"pack = một directory (spec+pipeline+checks+fixtures+tests), API layer không biết
tên pack". Điều kiện để thêm pack không thành template hell. Kèm `GET /outcomes`
expose registry (03) — pane render slots/intents/clarify từ spec, xóa hard-code.

**P1 — Đúng 1 pack tiếp theo, chọn theo data + buyer, không theo danh sách:**
- Sao kê ngân hàng thật có → `bank_gl_recon` (~2 sessions; khó ở ingest
  per-bank, match-engine reuse gần nguyên).
- Không có data thật → `three_way_match` (synthetic OK, ~1.5–2).
- **Nếu VBSE còn là khách đầu** → `settlement_recon` (đối chiếu bù trừ T+1/T+2,
  row #16 coverage) outrank tất cả (04).
- Done gate: ≥3 validator non-trivial + golden-free checks + fixtures + contract
  tests + **0 dòng sửa app.py ngoài register()**. >2 sessions hoặc validator
  mỏng → pack-velocity premise sai → dừng ở 3 packs, đầu tư depth.

**P1.5 — Instrument fall-through (~rẻ):** log mọi unmapped intent + tỷ lệ
clarify/exploratory. Fall-through >30% = chứng cứ cần thêm packs; đó cũng là
demand telemetry làm pack roadmap thay phỏng đoán.

**P2 — Depth luân phiên (mỗi item ~0.5–1 session, xen kẽ pack mới):**
dossier tờ khai đủ field (HS/trị giá/thuế) + C/O; currency-aware match;
hóa đơn điều chỉnh; `UNVERIFIED_SOURCE` emission. Luật: 1 pack mới → 1 depth
item — breadth ảo nếu production-gap BenchD còn mở.

**P2 — Boundary audit UNVERIFIED:** verify artifact exploratory không thể hiện
VERIFIED/sealed ở fork UI (04: tìm 1 đường breach → revert nếu có).

**P3 — chỉ sau ≥4 packs:** catalog gallery auto-render từ registry (no hand
cards); "Sắp có" tối đa 3 disabled cards. Intake breadth (email-ingest, folder
watch, scheduler) — combos nhân capability mà kernel không đổi (02: pack ×
intake × output × schedule).

**P4 — để sau có users:** assist lane executor cho EXPLORATORY (~1.5–2),
proof-gallery share links, MCP server expose TaskRequest+verify
(Claude pattern: governed backend). Pack cap 3–4 tới khi có user thật.

## Kill conditions (từ 04)

| Hướng | Ngưỡng |
|---|---|
| P1 pack #3 | >2 sessions hoặc validator mỏng → dừng ở 3 packs, chuyển depth |
| Gallery | >0.5 session hoặc ai đề xuất card viết tay → giết; user không kể "nó làm X,Y,Z" sau 30s → vấn đề breadth thật |
| Fall-through | >30% intent → chứng cứ thêm pack; boundary breach artifact exploratory hiện sealed → revert |
| Skill extensibility | NO_GO; revisit chỉ khi có external author thật (pull trigger) |

## Câu hỏi chờ founder

- **Q29 — VBSE còn là khách đầu không?** Có → `settlement_recon` là pack #3
  (outrank bank_gl). Không → theo danh sách P1.
- **Q30 — Có sao kê ngân hàng thật để seed `bank_gl_recon` không?** Có →
  bank_gl trước; không → `three_way_match` (synthetic được).
- **Q31 — Có chốt luân phiên depth:breadth 1:1** (mỗi pack mới kèm 1 depth item)
  không — hay ưu tiên breadth tới 4 packs trước?
