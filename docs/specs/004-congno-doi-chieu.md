# Spec 004 — congno_doi_chieu: đối chiếu công nợ 2 chiều (ta ↔ đối tác)

- Trạng thái: **SPEC → IMPLEMENT** (2026-10-05) — pack governed-outcome
  thứ 4, đi theo pack contract (P0, spec 003 §Contract gaps đã đóng ở
  PR #61/#63). Mục tiêu giống pack #3: `OutcomeSpec` + `register()` là
  toàn bộ tích hợp — **0 dòng sửa** `app.py`/`router.py`/decision
  dispatch ngoài `register()`.
- Vai trò: phủ nghiệp vụ kế toán SME VN phổ biến thứ hai sau mua hàng —
  **đối chiếu công nợ định kỳ** với một đối tác (khách hàng / NCC).
- executor_kind: toàn bộ `DETERMINISTIC`. Không LLM trong pack.

## Mục tiêu

Kế toán upload **hai bảng đối chiếu công nợ cùng một kỳ**: bảng của ta
(sổ công nợ phải thu/phải trả với đối tác, export MISA/Fast/template)
và bảng của đối tác (bảng đối chiếu họ gửi — từ sổ của họ) → nhận
`doi_chieu.xlsx` nêu từng chứng từ ở trạng thái nào + số dư chênh lệch
hai phía ("ai nợ ai, bao nhiêu"), để hai bên chốt số dư hoặc xử lý lệch
trước khi ký biên bản đối chiếu.

Phạm vi một run = **snapshot một kỳ đối chiếu với một đối tác**. Số dư
đầu kỳ/lũy kế xuyên kỳ là non-goal — mỗi run so khớp *phát sinh trong
kỳ* đã upload.

## Spec choices (ghi trước, không để code quyết ngầm)

1. **Chiều gương (mirror) là default.** Sổ của đối tác ghi từ góc nhìn
   của họ: "phát sinh có" của họ (tăng phải trả — họ nợ ta) là "phát
   sinh nợ" của ta (tăng phải thu — họ nợ ta). 131 ta ↔ 331 họ.
   `signed_ours = no − co`; `signed_cp = co − no`; dương = đối tác nợ
   ta. Export của đối tác nào đã chuẩn hóa cùng chiều (một số công ty
   viết biên bản theo chiều của ta) → context bool
   `counterparty_same_direction` (default `false`).
2. **Khóa đối chiếu = số chứng từ/hóa đơn chuẩn hóa** — `norm_num`
   (alnum-lower, bỏ số 0 đầu: 'HĐ-001' ~ 'hd 001' ~ 'HD_0001'). Không
   fuzzy-match theo diễn giải: hai bảng có thể gọi tên một chứng từ
   khác nhau, số CT là thứ duy nhất hai phía cùng cam kết ghi.
3. **Kỳ ghi nhận** per row = cột `ky/tháng/ngày hạch toán` khi có,
   ngược lại = tháng của `ngày chứng từ`. TIMING_DIFF = cùng chứng từ,
   cùng số tiền, khác kỳ ghi nhận (một bên ghi T9, bên kia T10 — lệch
   phổ biến nhất của đối chiếu công nợ thật).
4. **DUPLICATE theo phía**: một số CT xuất hiện >1 dòng *trên cùng một
   bảng* → mọi dòng của nhóm đó = DUPLICATE (không ai đoán dòng nào
   đúng — pattern dup-group của three_way_match). Thanh toán nhiều lần
   dùng chung số CT là non-goal (đổi số CT phụ hoặc gộp trước khi
   upload — ghi §Non-goals).
5. **Match 1:1**, không n-m aggregation: một phiếu chi trả dứt nhiều
   hóa đơn là bài toán khác — row mờ (0 hoặc >1 ứng viên) rơi vào
   NEEDS_REVIEW, không đoán.
6. **Currency-aware**: `norm_currency` của invoice_recon (VNĐ/Đồng →
   VND) — khác tiền tệ = `CURRENCY_MISMATCH`, không quy đổi.
7. **Số dư hai phía đi trong result**: `totals.ours/counterparty` mang
   Σnợ/Σcó/net + `net_diff` (dương = ta ghi nhiều hơn đối tác) — câu
   trả lời "ai nợ ai" nằm trong deliverable sealed, không phải tính lại.

## Outcome contract (EWCP)

```python
OutcomeSpec(
    outcome_type="congno_doi_chieu",
    required_checks=(
        "input_partition",
        "amount_conservation",
        "verdict_recompute",
        "traceability",
    ),
    description=(
        "Đối chiếu công nợ 2 chiều một kỳ: bảng của ta x bảng đối tác "
        "-> trạng thái từng chứng từ + số dư chênh lệch -> "
        "doi_chieu.xlsx + congno_result.json + manifest."
    ),
    requires_inputs=(
        InputReq("our_statement", ".xlsx,.csv",
                 "Bảng đối chiếu công nợ của ta (xlsx/csv)",
                 multiple=True),
        InputReq("counterparty_statement", ".xlsx,.csv",
                 "Bảng đối chiếu công nợ của đối tác (xlsx/csv)",
                 multiple=True),
    ),
)
```

- `input_partition`: mọi dòng của hai bảng được phủ đúng một lần —
  primary row của riêng nó hoặc consumed trong một pair-row duy nhất.
- `amount_conservation`: re-derive mọi pair-row từ canonical (status/
  flags/severity + hai signed amount) và Σ phát sinh/số dư hai phía —
  conservation tiền theo phía, không tin report.
- `verdict_recompute`: re-run engine trên canonical inputs phải tái tạo
  đúng `(source, status)` multiset + verdict.
- `traceability`: mọi row truy vết file gốc + sha256 recorded trong
  deliverable sealed; bytes hiện tại bị sửa sau ingest → FAIL.
- `congno_outcome` (analog `match_outcome`): verdict `fail` chỉ seal
  khi đã disposition (`congno_disposed` trong context).
- `deliverable_integrity`: re-hash artifacts + json-rows ≡ memory-rows.

## Phạm vi

### In scope

- **Input types** (2 slot bắt buộc, `multiple` — export tách nhiều file
  vẫn vào một bên):
  - `our_statement` — xlsx/csv sổ công nợ của ta với đối tác.
  - `counterparty_statement` — xlsx/csv bảng đối chiếu của đối tác.
  - Template cột (alias table, không bắt một tên duy nhất):
    `số chứng từ` (bắt buộc), `ngày`, `diễn giải`, `nợ`, `có`,
    `kỳ/tháng/ngày hạch toán` (optional), `tiền tệ` (optional, default
    VND). Ít nhất một trong `nợ`/`có` phải có.
- **Canonical model:**
  ```python
  StatementRow(source_file, source_sha256, row_no, doc_no, doc_date,
               period, description, debit, credit, currency)
  ```
  Canonical line-id: `{side}:{file}:L{row_no}`, side ∈ {ours, cp}.
- **Match checks:**
  1. `doc_pair`: group per-side theo `norm_num(doc_no)` — 1:1 pairs so
     sánh; ours-only → `MISSING_COUNTERPARTY`; cp-only →
     `MISSING_OURS`; >1 một phía → `DUPLICATE` mọi member.
  2. `currency_check`: norm_currency hai phía phải bằng → else
     `CURRENCY_MISMATCH` (fail).
  3. `amount_check`: |signed_ours − signed_cp| > `amount_tolerance`
     (default 0 — bắt cứng) → `AMOUNT_DIFF` (fail).
  4. `period_check`: kỳ ghi nhận hai phía khác nhau → `TIMING_DIFF`
     (warn — lệch kỳ là tín hiệu, không phải sai số).
  5. `unnumbered`: dòng thiếu số CT → `NEEDS_REVIEW` (không join được).
  6. `out_of_period`: context `ky` có mà period của dòng ≠ ky → flag,
     một mình nó → `NEEDS_REVIEW` (pattern `ky_out_of_range`).
  Precedence row status: `CURRENCY_MISMATCH` > `AMOUNT_DIFF` >
  `TIMING_DIFF` > `NEEDS_REVIEW` > `MATCHED` — sai tiền/quên ghi nhận
  nặng hơn lệch kỳ.
- **Severity:** MATCHED → info; TIMING_DIFF, NEEDS_REVIEW → warn;
  AMOUNT_DIFF, MISSING_*, DUPLICATE, CURRENCY_MISMATCH → fail.
- **Deliverables:** `congno_result.json` (canonical sealed: verdict,
  params, partner, totals hai phía + net_diff, rows, recorded input
  hashes) + `doi_chieu.xlsx` (sheet `doi_chieu` mọi row, sheet
  `chenh_lech` exceptions) + `ingest_report.json` + manifest.
- **Tenant map:** `tenant_id` = DN; context: `partner_name` (optional),
  `ky` (optional "YYYY-MM"), `amount_tolerance` (float, default 0),
  `counterparty_same_direction` (bool, default false),
  `mst_doi_tac` (optional — extract từ intent khi có MST).

### Non-goals

- Không quy đổi ngoại tệ; không match n-m (1 phiếu trả nhiều HĐ); không
  lũy kế số dư đầu/cuối kỳ (mỗi run = phát sinh đã upload); không ghi
  ngược vào MISA; không OCR; không chuẩn hóa tên đối tác giữa hai bảng
  (partner identity là context do kế toán khai, không suy ra từ file).
- Không extract `partner_name` từ intent tự do — regex đoán tên công ty
  ghi rác vào context đã seal còn hơn là hỏi thiếu; khai qua form field.

## Row status vocabulary (deliverable)

`MATCHED` · `AMOUNT_DIFF` · `TIMING_DIFF` · `MISSING_COUNTERPARTY` ·
`MISSING_OURS` · `DUPLICATE` · `CURRENCY_MISMATCH` · `NEEDS_REVIEW`.

## Decision slugs

```python
# exceptions_present — ≥1 dòng warn/fail (lệch mọi loại)
DecisionOption("accept_difference",
               "chấp nhận chênh lệch và trình duyệt",
               action="set_context",
               context_patch={"congno_disposed": True,
                              "congno_disposition": "accept_difference"})
DecisionOption("hold_balance",
               "tạm giữ — chưa xác nhận số dư",
               action="set_context",
               context_patch={"congno_disposed": True,
                              "congno_disposition": "hold_balance"})
DecisionOption("fix_statement_rerun",
               "sửa bảng đối chiếu rồi chạy lại",
               action="await_input",
               follow_up_prompt="Upload bảng đối chiếu đã sửa "
                                "(our_statement / counterparty_statement)")
# anomaly_present — NEEDS_REVIEW / unnumbered
DecisionOption("confirm_accurate", "xác nhận đúng")
DecisionOption("flag_manual_review", "đánh dấu xem xét thủ công")
```

`missing_input` đến free từ kernel (hai slot đều required — thiếu một
phía không đối chiếu được).

## Validators + mutation-test plan

`build_checks(canonicals={"ours","counterparty"}, result, deliverables,
context)` — golden-free, re-derive không re-judge:

- `input_partition` — mọi canonical line `ours:`/`cp:` covered đúng một
  lần; input rỗng không seal được.
- `amount_conservation` — params của result ≡ bound context; mọi
  pair-row: status/flags/severity + signed amounts re-derived từ
  canonical pair nó consumed; `totals` re-derived: Σnợ/Σcó/net per
  phía + net_diff.
- `verdict_recompute` — re-run `run_match(ours, cp, params)`, so
  `(source, status)` multiset + verdict.
- `traceability` — recorded `(slot,file)->sha256` từ
  congno_result.json; re-hash live bytes khi slot dir có.
- `congno_outcome` — `verdict != "fail" or congno_disposed`.
- `deliverable_integrity` — re-hash + json rows ≡ memory rows + xlsx
  đủ rows.

Mutation plan (validator phải FAIL trên mỗi biến thể):
1. Xóa 1 dòng ours khỏi canonical → input_partition FAIL.
2. Tăng `debit` 1 dòng ours trong cặp MATCHED → amount_conservation
   FAIL (MATCHED mà số lệch) + verdict_recompute FAIL.
3. Đổi `period` 1 dòng trong cặp MATCHED → TIMING_DIFF re-derived →
   conservation/recompute FAIL.
4. Nhân đôi 1 result row → input_partition FAIL.
5. Đổi status 1 row trong `congno_result.json` →
   deliverable_integrity FAIL.
6. Sửa 1 byte file input sau ingest → traceability FAIL.
7. Xóa 1 dòng `doi_chieu.xlsx` → deliverable_integrity FAIL.
8. Đổi `currency` 1 dòng cp → CURRENCY_MISMATCH re-derived →
   conservation/recompute FAIL.
9. Đổi `totals.net_diff` trong json → deliverable_integrity FAIL
   (disk vs memory totals).

## Acceptance criteria

- AC1: ingest đọc được ≥1 bộ synthetic hai phía (xlsx + csv) →
  canonical; parse lỗi → quarantine + ingest_errors, không nuốt
  OSError.
- AC2: match trên fixture gán đáp án: 100% case rõ đúng status; không
  emit MATCHED khi amount/currency mâu thuẫn.
- AC3: mirror-sign đúng: nợ-ta ↔ có-họ khớp; `counterparty_same_
  direction=true` lật convention.
- AC4: ≥1 warn/fail → decision exceptions với 3 slugs; `accept_
  difference`/`hold_balance` → seal được, manifest ghi disposition.
- AC5: ≥8 mutation đều FAIL validator tương ứng.
- AC6: `fix_statement_rerun` → awaiting_input → resupply → attempt mới
  cùng task, disposition cũ không rò (reset_context_keys).
- AC7: một WorkRun end-to-end qua engine, manifest có người duyệt,
  `/verify` trên manifest+xlsx → PASS; sửa 1 ô xlsx → FAIL.
- AC8: **0 dòng sửa `app.py`/`router.py`/decision dispatch ngoài
  `register()`** — DoD pack contract.

## Module layout (EWCP)

```
src/ewcp/outcomes/congno_doi_chieu/
    ingest/   table.py (xlsx/csv loader, pack-local) + statement.py
    match/    CongnoStatus + MatchParams + run_match
    export/   doi_chieu.xlsx (2 sheets) + congno_result.json
    spec.py   OutcomeSpec + ask_back + build_checks
    pipeline.py
fixtures/congno/   ours/ counterparty/ clean/ corrupt/ expected_statuses.json
```

## Fixture plan (synthetic — đã có precedent founder duyệt)

- `fixtures/congno/`: synthetic hoàn toàn — MST/tên/số tiền bịa. Tối
  thiểu phủ: MATCHED (HĐ + phiếu thu/chi hai chiều), AMOUNT_DIFF,
  TIMING_DIFF (khác kỳ), MISSING_COUNTERPARTY, MISSING_OURS,
  DUPLICATE (một phía 2 dòng cùng số CT), CURRENCY_MISMATCH,
  NEEDS_REVIEW (dòng không số CT). `clean/` = subset toàn MATCHED cho
  seal-pass e2e; `corrupt/` cho quarantine.
- Golden `expected_statuses.json` per case.
