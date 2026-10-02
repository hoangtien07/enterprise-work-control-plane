# Founder decisions — 2026-10-01 (grill session sau council)

Quyết định của founder Phạm Hoàng Tiến, ghi theo phiên grill
Q1–Q11 (`SYNTHESIS.md` §5 + 1 câu thêm). Mỗi mục: quyết định +
hệ quả. Thay đổi các mục này = decision mới, sửa ở đây.

## Kernel semantics (áp dụng ngay ở M-0.5)

- **Q3 — `VERIFIED` là TERMINAL & monotonic.** Không retry sau seal;
  làm lại → `WorkRun` mới. Retry nội bộ chỉ trước `seal()`.
  Hệ quả: `start_attempt()` sau VERIFIED → raise; FAILED/CANCELLED
  sticky; pinning test bắt buộc.
- **Q8 — Budget fail-closed.** `spent >= cap` → deny trước call
  (không phải post-spend report). Provider không trả usage → deny
  (không charge estimate trần). Luôn record spend vào ledger persisted.
- **Q9 — Grant policy.** `wildcard "*"` chỉ hợp lệ cho verbs read-only
  (không bao giờ cho side-effecting); `expires_at = inf` cấm; issuer
  duy nhất = kernel-side GrantIssuer mint theo TaskMode + bind
  `workrun_id` — executor/step/user code không tự mint.

## Product shape

- **Q2 — Invoice-recon là outcome wedge đầu** (validator nội sinh:
  tổng/đối soát verify được không cần người chấm). Odoo chỉ là spike
  S5 song song, không phải outcome đầu.
- **Q4 — `tenant_id` là field explicit trên `TaskRequest`** — partition
  key cho keyed locks, grant scoping, audit; không giấu trong context.
- **Q5 — Deployment = managed deploy + handover.** Founder team deploy
  hộ khách vào infra của khách (cloud hoặc on-prem), bàn giao sau khi
  cấu hình xong; **business data do khách quản lý** — không rời tenant.
  **Nhưng**: correction/telemetry data (Q&A hỏi đáp, HumanDecision,
  ValidationResult) **được egress về founder** để cải thiện sản phẩm —
  đây là data flywheel (beliefs BELIEF-020/021).
  Hệ quả kiến trúc: cần `DataExportPolicy` seam — telemetry egress là
  capability có consent flag per tenant + anonymization trước khi egress;
  business data không bao giờ đi cùng đường này. Nợ: consent/UX + 
  privacy review khi có tenant thật đầu tiên.
- **Q6 — HumanDecision channel**: seam pluggable; V1 deliverer =
  in-app/console + email. **Slack cấm** — thị trường VN không dùng
  (founder). Không implement Slack deliverer.
- **Q7 — RISKY_SUPPLIER**: ship M-1 với `UNVERIFIED_SOURCE` tier —
  ghi nợ rõ trong manifest, không fake verify. Re-grade khi có feed
  TCT verify được.

## Dữ liệu & quy trình

- **Q11 — Invoice-recon data THẬT** từ nhiều nguồn qua người làm kế
  toán của founder (không synthetic). Validator đầu tiên là thật.
  Nghĩa vụ: sample phải **ẩn danh** trước khi vào repo/fixtures
  (theo AGENTS.md — không commit dữ liệu khách thật).
- **Q1 — Lab PRs #46–51 đã merge** vào `dev` (2026-10-01). Citation
  trail trong `docs/brain/` + `EVIDENCE_MAP.md` giờ verifiable thật —
  các entry `repo@branch` resolve tới `agent-runtime-lab@dev`.
- **Q10 — Brain có meta-metric**: mỗi lần touch `docs/brain/` phải
  audit ≥1 falsifier kích hoạt hoặc mâu thuẫn bị bắt, ghi vào PR
  (counter trong PR description). Mục tiêu chống inventory-v2 (T22).

## Founder answers 2026-10-02 (trả lời batch câu hỏi M-0.5 → M-1)

Verbatim founder (ruasky): "1. Clone features tôi đang hiểu là phải
code lại từ đầu. Tại sao không phải là chọn repo base? / 2. Data test
trong đính kèm / 3. Làm invoice trước rồi build sản phẩm cụ thể mới
tích hợp thêm tính năng cho vbse / 4. Cứ làm đi không hỏi /
5. M1 thiết kế"

- **Q12-resolved (base strategy)**: clone features = copy pattern đã
  proven implement trên kiến trúc riêng + commodity components qua
  library — không adopt/fork base repo. Founder đã hiểu khác niệm này
  (code lại từ đầu ≠ clone features); giải thích đã gửi, không còn
  tranh luận. Kernel + governed layer vẫn custom.
- **Invoice-first → VBSE sau**: build invoice_recon outcome pack trước;
  tính năng VBSE (đối soát back-office, báo cáo) tích hợp sau khi sản
  phẩm cụ thể chạy được — không làm VBSE ngay.
- **VBSE = autonomous**: "cứ làm đi không hỏi" cho VBSE work items.
- **M-1 được duyệt**: DataExportPolicy thiết kế ở M-1 (không chốt trước).
- **Data test = batch PDF thật** (đính kèm `108190571640 Ningbo.zip`):
  11 file = hóa đơn GTGT PDF (bản thể hiện HĐĐT), debit note, CI/PKL
  ngoại tệ, HAWB manifest, tờ khai HQ, hồ sơ thanh toán — **không có
  XML**. Hệ quả: spec 001 ingest phải thêm path PDF text-layer (đã
  amend); OCR scan vẫn non-goal. Đã ẩn danh →
  `fixtures/recon/real_anonymized/`.

## Trạng thái

Tất cả 11 câu: QUYẾT ĐỊNH. Batch 2026-10-02: 5 mục trên QUYẾT ĐỊNH.
Mục còn mở nằm trong `docs/NEXT.md` (execution queue), không nằm ở đây.
