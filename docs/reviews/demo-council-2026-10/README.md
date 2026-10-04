# Demo-council 2026-10 — đường lên "frontier-level demo"

**Bối cảnh:** founder đánh giá demo hiện tại (PR #15) — *"Nghiệp vụ quá đơn giản và UI UX quá đơn giản. Hãy xem các repo và các frontier để thấy được độ phủ của nghiệp vụ và số lượng lỗi được fix. Kernel riêng cũng được nhưng như hiện tại quá đơn giản và thiếu sót."*

4 agent nghiên cứu độc lập (reports trong thư mục này):

| Report | Nội dung |
|---|---|
| `01-frontier-demo-patterns` | 12 frontier agent products (Devin, Manus, Hebbia, Harvey, Sierra, Decagon, Moveworks, Aisera, Cognosys, Factory, LangSmith, ACT-1): demo scenario, UI elements, depth signals → 10 yếu tố "frontier vs toy" |
| `02-oss-workbench-ui` | 35 repo UI/frontend agent — license verify, tách-rời-khỏi-backend hay fused, maturity → shortlist adopt/clone |
| `03-vn-domain-coverage` | 20 nghiệp vụ VN (từ Odoo/ERPNext/n8n/Camunda coverage) — validator → data availability → wow score → top 5 packs |
| `04-red-team-gap` | Đọc code thật + chạy demo thật: gap analysis từng điểm "toy", kịch bản demo 5 phút, 3 phương án, 9 rủi ro phản tác dụng |

## Verdict tổng hợp

Founder đúng ở bản chất — demo hiện tại là **proof-of-kernel, chưa phải proof-of-product**. Nhưng chẩn đoán tách 3 lớp, và **kernel không phải chỗ thiếu**:

1. **Độ phủ nghiệp vụ** — 1 outcome duy nhất; router phải tự thừa nhận "chỉ đối soát hóa đơn". Khán giả extrapolate breadth → cần 3–4 packs.
2. **Độ sâu xử lý lỗi** — hệ thống tự phục hồi được **~0 loại lỗi**; mọi recovery đều hỏi người. 1 file hỏng = cả run chết terminal. Frontier agent *tự* quarantine/retry/alternate-path trước khi làm phiền người — đây là "số lượng lỗi được fix" founder đòi.
3. **UI** — chat 1 cột vs workbench: thiếu task queue, step timeline, artifact preview, decision inbox, persisted thread (F5 là mất), verify-by-them bị chôn cuối trang.

Cả 3 gap nằm **trên** kernel — kernel đã có đủ khái niệm frontier (verify end-state, sealed evidence, grants, ask-back typed). Không cần repo base/platform fork.

## Phương án đề xuất: (a) kernel giữ + workbench UI + outcome packs

Ba phương án đã so (chi tiết `04`): (a) giữ kernel, build lên — **khuyến nghị**; (b) adopt OSS agent-UI cho frontend — khả thi, là chân phụ của (a); (c) fork platform lớn — **từ chối** (đã có verdict ở dependency-council: license EE-gated đúng phần governance + ontology mismatch + moat vẫn phải tự viết; "đẹp nhanh" nhưng không giải quyết gap thật — founder chê nghiệp vụ đơn giản, không phải thiếu platform).

### Workbench UI (~1.5–2 sessions)

Mục tiêu layout: sidebar trái = thread queue có badge "N chờ duyệt" + decision inbox; pane giữa = thread + step timeline (receipt events thật — kernel đã persist ExecutionReceipt, chỉ cần emit per-step); pane phải = artifact preview (render bảng recon/exceptions trong trang) + governance card (grant denies, budget ledger — đã persist, chưa show) + verify-by-them nổi bật.

Options frontend (từ `02` + `04`):

- **Chainlit** (Apache-2.0, Python-native, mount vào FastAPI): Steps/TaskList/AskUserMessage/file elements sẵn — fit nhất stack hiện tại, ~1–2 sessions. Nhanh nhất.
- **CopilotKit + AG-UI** (MIT): protocol chuẩn events + HITL first-class + Python SDK; kéo Node/React build chain, ~2–3 sessions.
- **Clone shell OpenHands (89.9k★, MIT) hoặc deer-flow (83.4k★, MIT)**: visual đúng chuẩn workbench nhất; cost = viết lại event adapter (Socket.IO/SSE của họ → poll/events của ta).
- Tránh làm base: Suna (ELv2), LobeHub (cấm derivative), AutoGPT Platform (Polyform), n8n (SUL), Open WebUI (branding clause), Flowise (archived), Windmill (AGPL).

### Outcome packs (mỗi ~1–1.5 sessions, mỗi pack phải có golden-free validator)

Ưu tiên từ `03` + `04` — domain forwarder/logistics của chính founder (batch `real_anonymized/` đã có sẵn 7 loại chứng từ mà `classify.py` đã nhận):

1. **`dossier_check`** — completeness bộ chứng từ chi hộ/nhận hộ (invoice + debit + CI + PKL + HAWB + tờ khai HQ; cross-check MST/HAWB khớp nhau giữa chứng từ). Rẻ nhất vì classifier đã có.
2. **`bank_gl_recon`** — đối soát sao kê ngân hàng ↔ sổ (đã nằm spec 002 như outcome #2). Pain phổ cập nhất, validator deterministic.
3. **`payroll_bhxh`** — chấm công → lương → biểu BHXH (biểu thuế 5 bậc 2026, tỷ lệ 01/7/2025 — oracle chính thức). Chuỗi end-to-end dài nhất = "làm trọn quy trình".
4. **`three_way_match`** — PO ↔ phiếu nhập ↔ hóa đơn NCC (bắt gian lận mua hàng — kịch tính).
5. Hóa đơn điện tử đào sâu: schema TCT chuẩn + tra cứu MST thật (đối chứng bên ngoài cho sealed result).

### Error-recovery depth (phần "lỗi được fix" — rẻ nhất, thay đổi cảm giác nhiều nhất)

- Quarantine per-file: 1 XML/CSV hỏng không giết run — vào exceptions + báo "197/200 xử lý được".
- PDF không text-layer → ask-back có hướng ("gửi bản khác / bỏ qua file này").
- Async run thật (202 + persist-trước-dispatch) + `reconcile_on_boot` (NEXT.md §3 — chưa build).
- LLM call retry+backoff trước khi degrade.

## Kịch bản demo 5 phút (trong `04` §2)

Bối cảnh "cuối tháng của một forwarder" dùng batch `real_anonymized/`: workbench → intent "đối soát chứng từ tháng 9 lô Ningbo" → step timeline + classify 7 loại chứng từ → quarantine file hỏng + hỏi xử lý lệch → task 2 `dossier_check` → preview artifacts → approve → seal → prospect tự sửa 1 ô xlsx, upload /verify → FAIL chỉ rõ digest lệch. Beat phụ 30s: governance card (grant deny + budget ledger) — thứ không OSS nào có.

## Effort tổng [suy luận]

Workbench ~1.5–2 + packs ~4–6 + error-depth ~1 → **≈ 7–9 sessions** tới demo frontier-feel. Fork-path (c) ≈ 6–10+ sessions variance cao và không giải quyết gap thật.

## Rủi ro phản tác dụng (chi tiết `04` §4)

Fake breadth phá claim verify; hallucination nếu cho LLM chạm số liệu (Q16 chỉ waive intent text); over-engineering trước design partner; demo-day brittleness (seeded path, không freestyle); oversell "agent" — frame thẳng "governed execution"; progress giả nếu step timeline không emit events thật; verify-by-them phải phân biệt missing vs hash-lệch (đã sửa `2657881`).

## Mở — cần founder chốt

1. Chọn frontend path: **Chainlit** (nhanh, đủ frontier-feel) hay **clone shell OpenHands/deer-flow** (đẹp nhất, chậm hơn ~1 session)?
2. Duyệt thứ tự packs: dossier_check → bank_gl_recon → payroll_bhxh → 3-way-match? (bank_gl_recon cần mẫu sao kê + sổ thật của anh)
3. Pack nào cần data thật từ anh: mẫu sao kê ngân hàng (ẩn danh) + bảng chấm công mẫu.
