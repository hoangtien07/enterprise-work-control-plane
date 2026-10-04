# Spec 001 — MVP-0: Đối soát hóa đơn đầu vào (deterministic, miễn phí)

- Trạng thái: ĐÃ CHỐT scope (2026-09-25, port từ agent-runtime-lab spec 001 —
  nội dung giữ nguyên, vocabulary map sang EWCP 2026-10-01).
- Chiến lược: `docs/strategy/DEVELOPMENT_STRATEGY.md`.
- Vai trò: outcome pack đầu tiên của OutcomeRegistry — chứng minh governed
  outcome trên nghiệp vụ thật; công cụ mồi câu GTM + nền dữ liệu cho MVP-1.
- executor_kind: toàn bộ `DETERMINISTIC`. Không LLM trong MVP-0.

## Mục tiêu

Công ty dịch vụ kế toán upload dữ liệu của một doanh nghiệp, một kỳ → nhận file
Excel liệt kê các chênh lệch cần xử lý. Thời gian xử lý < vài phút cho vài nghìn
hóa đơn.

## Outcome contract (EWCP)

```python
OutcomeSpec(
    outcome_type="invoice_recon",
    required_checks=("input_partition", "totals_match", "traceability"),
    description="Đối soát hóa đơn đầu vào 1 kỳ: canonical input -> trạng thái
                 từng dòng -> exceptions + reconciliation.xlsx + manifest.",
)
```

- `input_partition`: mọi invoice/book line vào đúng 1 nhóm trạng thái — không
  dòng nào bị rơi (golden-free validator).
- `totals_match`: tổng hóa đơn đầu vào = tổng matched + tổng exceptions.
- `traceability`: mọi dòng `reconciliation.xlsx` truy vết về file/XML gốc
  (số HĐ + sha256 input).
- Manifest phải ghi `validator_ref` + `evidence_hash` per check (đã có trong
  StateCheck); `RISKY_SUPPLIER` ship như `UNVERIFIED_SOURCE` tier — ghi nợ rõ
  trong manifest (founder Q7).
- Close path: `HumanDecision` bắt buộc — kế toán duyệt exceptions trước khi
  manifest seal (decision_authority; in-app + email deliverer ở M-1, Q6).

## Phạm vi

### In scope

- **Ingest:**
  - Zip XML hóa đơn điện tử (định dạng NĐ123 — parse `InvoiceLine`, MST bán/mua,
    số/ký hiệu/ngày hóa đơn, tiền hàng, thuế suất, tiền thuế, tổng).
  - Bảng kê hóa đơn xuất từ cổng thuế (Excel) — format đúng của cổng cần xác minh
    khi có file thật.
  - Sổ mua vào/bán ra export từ **MISA** (một format duy nhất) + template Excel
    chuẩn của OCP cho khách không dùng MISA.
- **Recon:** match theo bậc thang khóa:
  1. (MST NCC, ký hiệu + số HĐ) — exact.
  2. (MST NCC, số tiền, ngày ±N) — candidate, đánh confidence.
  3. Không khớp → vào danh sách ngoại lệ.
- **Phát hiện:** hóa đơn có trong dữ liệu thuế nhưng chưa hạch toán; bút toán
  không có hóa đơn; trùng (cùng khóa match ≥2 bút toán); lệch tiền/thuế; MST NCC
  ngừng hoạt động (tra nguồn công khai TCT — cần xác minh API/đầu vào).
- **Deliverables:**
  - `reconciliation.xlsx` — bảng match với trạng thái: `MATCHED / MISSING_BOOK /
    MISSING_INVOICE / DUPLICATE / AMOUNT_MISMATCH / RISKY_SUPPLIER /
    NEEDS_REVIEW`.
  - `exceptions_report` — danh sách việc kế toán phải làm, có giải thích.
  - Manifest (hash input, version rule/validator, người duyệt).
- **Tenant map (EWCP):** `tenant_id` = công ty DVKT; TaskRequest.context:
  `mst_doanh_nghiep` + `ky` (YYYY-MM). Batch nhiều khách = nhiều WorkRun,
  CAS + entities partition theo `tenant_id` (item 9).

### Non-goals (ghi rõ để không scope creep)

- Không đối soát ngân hàng (phase 2, bắt đầu 3–5 NH phổ biến, chỉ file Excel).
- Không tự động đăng nhập/tải từ cổng thuế, không lưu credential khách.
- Không ghi ngược vào MISA; không OCR PDF.
- Không LLM, không gợi ý định khoản (đó là MVP-1, file import MISA sinh sau).
- Hỗ trợ MISA trước; Fast và ERP khác sau.

## Acceptance criteria

1. `ingest` đọc được ≥ 1 zip XML thật (ẩn danh) + 1 export MISA mẫu → canonical
   model; round-trip test có fixture.
2. `recon` trên fixture đã gán đáp án: 100% trường hợp rõ (không mơ hồ) được gán
   đúng trạng thái; không produce `MATCHED` khi dữ liệu mâu thuẫn.
3. Mọi dòng trong `reconciliation.xlsx` truy vết được về file/XML gốc (tham chiếu
   số HĐ + hash file input).
4. Validators golden-free: tổng hóa đơn đầu vào = tổng đã match + tổng ngoại lệ;
   không dòng nào bị "rơi" khỏi báo cáo.
5. Mutation test: sửa/xóa hóa đơn, đổi số tiền, nhân đôi dòng trong fixture →
   validator phải FAIL.
6. Một WorkRun end-to-end qua engine (không bypass), manifest có người duyệt
   (`HumanDecision` status=DECIDED, `decided_by` là người thật).

## Metric backtest (khi có dữ liệu design partner)

- Tỷ lệ auto-match chắc chắn (đo thật, không giả định).
- Số ngoại lệ / 100 hóa đơn (đây là workload mới của kế toán — phải thấp).
- False positive MST ngừng hoạt động.

## Module layout (EWCP)

```
src/ewcp/outcomes/invoice_recon/
    ingest/   parser XML HĐĐT, parser MISA export, template chuẩn
    recon/    match engine + trạng thái + ngoại lệ
    export/   sinh Excel kết quả
    spec.py   OutcomeSpec + validators + deliverable roles
fixtures/recon/   fixture ẩn danh/synthetic + golden trạng thái kỳ vọng
```

Domain pack này **không** nằm trong kernel — kernel chỉ thấy `OutcomeSpec`
qua `OutcomeRegistry` (invariant: kernel domain-agnostic).

## Fixture status

- `fixtures/recon/` hiện là **synthetic** (MST/tên/số tiền bịa — ẩn danh theo
  cấu trúc). Format XML xấp xỉ NĐ123 — **phải validate lại trên file thật**.
- Data thật: founder lấy qua nguồn kế toán (Q11), anonymize (xáo MST/tên/số
  tiền) trước khi commit — AC1 chỉ pass khi có ≥1 zip thật ẩn danh.
