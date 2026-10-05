# Spec 003 — three_way_match: đối chiếu 3 chiều PO ↔ phiếu nhận hàng ↔ hóa đơn NCC

- Trạng thái: **SPEC SPIKE** (2026-10-05) — Rule-of-Three guard của P0 pack
  contract (`docs/reviews/breadth-council-2026-10/ROUND2.md` P0, guard từ
  `06-verify-ordering.md`). Spec này validate contract bằng shape thứ 3;
  implement chỉ sau khi pack contract refactor (P0) + founder duyệt spec.
- Default ngã đã ghi: pack #3 = `three_way_match` khi Q29/Q30 không có trả lời
  (ROUND2 G0). Fixture synthetic được founder cho phép (`04-red-team.md`).
- Vai trò: pack governed-outcome thứ 3 — chứng minh contract dispatch theo spec
  (không sửa `app.py`/`router.py` ngoài `register()`), đồng thời phủ nghiệp
  vụ mua hàng phổ biến nhất ở SME VN.
- executor_kind: toàn bộ `DETERMINISTIC`. Không LLM trong pack này (router vẫn
  qua LLMGateway seam ở tầng intake, như spec 002).

## Mục tiêu

Kế toán mua hàng của SME VN upload một **đợt mua hàng** (một hoặc nhiều PO
cùng NCC, kèm phiếu nhập kho và hóa đơn GTGT đầu vào đã nhận) → nhận
`matching.xlsx` nêu từng dòng PO ở trạng thái nào theo 3 chiều — đặt bao
nhiêu, nhận bao nhiêu, bị tính tiền bao nhiêu — cùng danh sách ngoại lệ cần
xử lý trước khi duyệt thanh toán. Giá trị nghiệp vụ: chặn trả tiền sai
(NCC giao thiếu mà hóa đơn đủ, đơn giá vượt PO, hóa đơn không có PO) thay vì
phát hiện khi quyết toán.

Phạm vi một run = **snapshot một đợt mua hàng**: các chứng từ hiện có tại thời
điểm upload. Không theo lifecycle xuyên kỳ (PO còn giao dở tháng sau → rerun
với bộ chứng từ mới, attempt mới link cùng task — cơ chế rerun đã có).

## Outcome contract (EWCP)

```python
OutcomeSpec(
    outcome_type="three_way_match",
    required_checks=(
        "input_partition",
        "line_conservation",
        "verdict_recompute",
        "traceability",
    ),
    description=(
        "Đối chiếu 3 chiều một đợt mua hàng: PO x phiếu nhập x hóa đơn "
        "NCC -> trạng thái từng dòng PO -> exceptions + matching.xlsx "
        "+ manifest."
    ),
    requires_inputs=(
        InputReq("po_files", ".pdf,.xlsx,.csv",
                 "Đơn đặt hàng / hợp đồng mua (pdf hoặc excel)"),
        InputReq("invoices_zip", ".zip",
                 "Zip chứa hóa đơn GTGT nhà cung cấp (xml)"),
        InputReq("receipts", ".xlsx,.csv",
                 "Phiếu nhập kho / biên bản giao nhận (excel/csv)",
                 required=False),
    ),
)
```

- `input_partition`: mọi dòng PO / dòng phiếu nhập / dòng hóa đơn được phủ
  đúng một lần — là primary row của riêng nó, hoặc consumed trong một
  match-row duy nhất. Không dòng input nào rơi khỏi báo cáo.
- `line_conservation`: bất biến per PO line — `invoiced_qty ≤ received_qty`
  (± ngưỡng) và `received_qty` vs `ordered_qty` phải khớp trong ngưỡng hoặc
  bị flag `PARTIAL_RECEIPT`/`OVER_RECEIPT`; đồng thời bảo toàn tổng tiền:
  Σ invoiced per PO = Σ matched + Σ exception.
- `verdict_recompute`: re-run match engine trên canonical inputs phải tái
  tạo đúng row-statuses + verdict của report (pattern dossier_check).
- `traceability`: mọi match-row truy vết về file gốc (số PO / số phiếu / số
  HĐ + sha256 input); hash recorded trong deliverable sealed, không tin
  bytes hiện tại khi rebuild (lesson dossier).
- Close path: `HumanDecision` approval bắt buộc — kế toán duyệt exceptions
  trước khi seal. Verdict `fail` (có FAIL check) không seal được trừ khi
  đã disposition (cơ chế `disposed` của dossier_check).

## Phạm vi

### In scope

- **Input types** (3 slot, multi-file mỗi slot):
  - `po_files` — PDF text-layer (PO/hợp đồng in từ MISA/Word, tái dùng
    `pdf_parser`) hoặc xlsx/csv export. Format PO nội bộ không chuẩn →
    template cột chuẩn OCP cho khách không có export.
  - `invoices_zip` — XML hóa đơn điện tử QĐ1450/QĐ1510, **tái dùng
    `invoice_recon.ingest.xml_parser` nguyên trạng** (đã parse `Invoice`
    đầy đủ lines, MST bán/mua, currency, MCCQT).
  - `receipts` — xlsx/csv phiếu nhập kho (MISA export hoặc template chuẩn):
    số phiếu, ngày, tham chiếu PO, mã/tên hàng, ĐVT, số lượng nhận, đơn
    giá ghi nhận, kho.
  - `receipts` optional: thiếu phiếu nhận vẫn chạy được — mọi dòng thành
    `NO_RECEIPT` (invoice-without-receipt = mẫu gian lận kinh điển, phải
    bắt chứ không block run).
- **Canonical model** (per pack, parser produce these and nothing else):
  ```python
  POLine(sku, description, unit, qty_ordered, unit_price, amount, currency)
  PurchaseOrder(source_file, source_sha256, po_no, date, seller: Party,
                buyer: Party, lines: tuple[POLine], currency)
  ReceiptLine(sku, description, unit, qty_received, unit_price|None)
  GoodsReceipt(source_file, source_sha256, receipt_no, date,
               po_ref, lines: tuple[ReceiptLine])
  # Invoice + InvoiceLine: reuse invoice_recon.model nguyên trạng.
  ```
  Join key: `po_no`/`po_ref` cho doc-level; `(sku | normalized description,
  unit)` cho line-level (hóa đơn GTGT VN hiếm khi mang PO-line-id — match
  line là heuristic deterministic, không fuzzy-LLM).
- **Match checks** (business checks, `CheckRowStatus` PASS/WARN/FAIL):
  1. `doc_completeness`: mọi invoice/receipt/PO phải link được vào đợt;
     invoice không PO → `NO_PO` (FAIL per row, không fail toàn run);
     PO không có cả phiếu nhận lẫn hóa đơn → `DORMANT_PO` (WARN).
  2. `quantity_3way` per PO line: `ordered vs received` (PARTIAL/OVER),
     `received vs invoiced` (OVER_BILLED khi invoiced > received quá
     ngưỡng). Ngưỡng: `qty_tolerance_pct` (default 0).
  3. `price_3way` per line: `PO unit_price vs invoice unit_price` trong
     `price_tolerance_pct` (default 0 — SME VN muốn bắt cứng); receipt
     price chỉ cross-check khi có.
  4. `terms_check`: ngày hóa đơn vs ngày nhận (invoice trước khi nhận
     hàng >N ngày → WARN), payment terms text trên PO vs invoice khi
     parse được → `TERMS_MISMATCH`.
  5. `currency_check`: cả 3 doc phải cùng `currency`; khác →
     `CURRENCY_MISMATCH` (không auto-convert — ROUND2 P0.5 xếp
     currency-blind match là bug correctness).
  6. `duplicate_check`: cùng (MST NCC, số HĐ) hoặc cùng (số phiếu, PO)
     xuất hiện ≥2 → `DUPLICATE`.
- **Decisions vocabulary** (xem §Decision slugs).
- **Deliverables:** `matching.xlsx` (bảng per-PO-line 3 chiều + status),
  `three_way_result.json` (canonical result — sealed deliverable, mang
  recorded input hashes), `exceptions_report` trong cùng xlsx (sheet 2),
  manifest.
- **Tenant map:** `tenant_id` = DN/DVKT; `TaskRequest.context`:
  `mst_doanh_nghiep` (bắt buộc — buyer MST sanity), `ky` optional (PO
  range), `qty_tolerance_pct`, `price_tolerance_pct` optional.

### Non-goals

- Không auto quy đổi ngoại tệ (khác currency = flag, không convert — rate
  là decision của con người).
- Không match lifecycle xuyên run (PO ledger dài hạn); một run = snapshot.
- Không ghi ngược vào MISA/ERP; không OCR (PO scan ảnh → ingest_error).
- Không đề xuất định khoản; không LLM trong pipeline.
- Không thanh toán — pack dừng ở "được phép trả hay chưa", không chi tiền.

## Row status vocabulary (deliverable)

Per PO-line / per-doc, enum pack-owned:

`MATCHED` · `PARTIAL_RECEIPT` (received < ordered trong ngưỡng) ·
`OVER_RECEIPT` · `OVER_BILLED` (invoiced_qty > received_qty) ·
`PRICE_VARIANCE` · `AMOUNT_VARIANCE` · `TERMS_MISMATCH` · `NO_PO`
(invoice/receipt không tham chiếu PO nào trong đợt) · `NO_RECEIPT` ·
`CURRENCY_MISMATCH` · `DUPLICATE` · `DORMANT_PO` · `NEEDS_REVIEW`.

## Decision slugs (pack contract mới — ROUND2 P0)

Options là **slug + label_vn**, không phải literal tiếng Việt; kernel
dispatch theo slug, label chỉ để render. Spec khai báo các decision của
pack:

```python
decision_specs=(
    DecisionSpec(
        trigger="exceptions_present",  # ≥1 dòng FAIL/WARN cần xử lý
        kind="option_choice",
        options=(
            Option("accept_variance",   "chấp nhận lệch và trình duyệt"),
            Option("hold_payment",      "tạm giữ thanh toán các dòng lệch"),
            Option("fix_inputs_rerun",  "sửa chứng từ rồi chạy lại"),
        ),
    ),
    DecisionSpec(
        trigger="no_po_invoices",
        kind="option_choice",
        options=(
            Option("provide_po_rerun",    "bổ sung PO rồi chạy lại"),
            Option("flag_no_po_proceed",  "ghi nhận không-PO, trình duyệt"),
        ),
    ),
    DecisionSpec(
        trigger="anomaly_present",  # NEEDS_REVIEW / giá trị bất thường
        kind="anomaly_confirm",
        options=(
            Option("confirm_accurate",      "xác nhận đúng"),
            Option("flag_manual_review",    "đánh dấu xem xét thủ công"),
        ),
    ),
    DecisionSpec(
        trigger="ingest_errors",
        kind="option_choice",
        options=(
            Option("continue_skip_errors", "tiếp tục bỏ qua file lỗi"),
            Option("stop_fix_rerun",       "dừng lại sửa file rồi chạy lại"),
        ),
    ),
)
```

Effect vocabulary (kernel-level enum, pack chỉ được chọn):
`hold_exception` (ghi context, không rerun — tương đương disposition của
dossier: run vẫn seal được kèm flag), `mark_excluded_rerun` (bỏ nguồn lệch
rồi rerun — tương đương "bỏ qua dòng lệch"), `await_input_rerun` (pause →
upload bổ sung → rerun), `disposition_only` (ghi nhận trạng thái human,
không đổi run).

## Validators + mutation-test plan

`build_checks` golden-free (không re-judge nghiệp vụ — chỉ conservation +
recompute + traceability), signature mục tiêu:

```python
def build_checks(
    pos: list[PurchaseOrder],
    receipts: list[GoodsReceipt],
    invoices: list[Invoice],
    result: MatchResult,
    deliverables: tuple[Deliverable, ...] = (),
    recorded: dict[str, str] | None = None,   # file->sha256 từ deliverable
    disposed: bool = False,
) -> list[StateCheck]
```

- `input_partition` — mọi line input (po:, rcpt:, inv:) xuất hiện đúng một
  lần trong rows (primary hoặc consumed). `0 comparisons` = WARN pattern:
  phải có ít nhất 1 match-row cho mỗi PO line.
- `line_conservation` — re-derive từ canonical: với mọi PO line, số lượng
  invoiced gộp ≤ received gộp (+tolerance); mọi row `MATCHED` phải thật sự
  bằng nhau về qty+price; mọi row `OVER_BILLED` phải thật sự vượt.
  Conservation tiền: Σ invoice amount trên các row phủ PO = Σ matched +
  Σ flagged.
- `verdict_recompute` — re-run engine trên canonical inputs, so sánh
  `(line_ref, status)` toàn bộ.
- `traceability` — mọi ref resolve được + sha256 recorded hợp lệ; khi
  `source_dir` có, re-hash bytes phải khớp recorded.
- `deliverable_integrity` — re-hash file trên đĩa, so statuses json-vs-
  memory (pattern hai pack cũ).
- `dossier_outcome`-analog `match_outcome` — verdict `fail` chỉ seal khi
  `disposed` (human chọn `accept_variance`/`flag_no_po_proceed`).

Mutation-test plan (validator phải FAIL trên mỗi biến thể):
1. Xóa 1 receipt line khỏi input → partition/conservation FAIL.
2. Tăng qty trên 1 invoice line quá ngưỡng → OVER_BILLED FAIL.
3. Đổi `currency` 1 doc USD→VND (hoặc ngược) → CURRENCY_MISMATCH FAIL.
4. Nhân đôi 1 invoice line trong result → partition FAIL.
5. Đổi status 1 row FAIL→PASS trong `three_way_result.json` →
   deliverable_integrity / verdict_recompute FAIL.
6. Sửa 1 byte file input sau ingest → traceability FAIL (recorded hash).
7. Drop 1 dòng khỏi `matching.xlsx` → deliverable_integrity FAIL.

## Acceptance criteria

- AC1: ingest đọc được ≥1 bộ synthetic (≥2 PO, ≥2 phiếu nhận gồm partial,
  ≥3 invoice XML QĐ1450) → canonical model; parse lỗi → quarantine +
  `ingest_errors`, không nuốt OSError.
- AC2: match trên fixture đã gán đáp án: 100% case rõ gán đúng status;
  không emit `MATCHED` khi qty/price/currency mâu thuẫn.
- AC3: partial receipt (ordered 100, received 60+40 hai phiếu) →
  `PARTIAL_RECEIPT` rồi `MATCHED` sau phiếu thứ hai — trong cùng snapshot
  nếu cả hai phiếu cùng upload.
- AC4: invoice không PO → row `NO_PO` + decision `no_po_invoices` post-run
  với đúng 2 option slugs; `flag_no_po_proceed` → seal được, manifest ghi
  disposition.
- AC5: 7 mutation trên đều FAIL validator tương ứng (test per-mutation).
- AC6: rerun sau `fix_inputs_rerun` link attempt trong cùng task; quyết
  định của attempt cũ không rò sang (context flag attempt-scoped).
- AC7: một WorkRun end-to-end qua engine, manifest có người duyệt
  (`decided_by` người thật), `/verify` trên manifest+xlsx → PASS; sửa 1
  ô xlsx → FAIL.
- AC8: **0 dòng sửa `app.py`/`router.py`/decision dispatch ngoài
  `register()`** — DoD của Rule-of-Three; nếu phải sửa, ghi chỗ sửa vào
  §Contract gaps trước khi merge.

## Metric backtest (khi có design partner)

- Tỷ lệ dòng auto-MATCHED chắc chắn; số ngoại lệ / 100 dòng PO.
- Tỷ lệ invoice NO_PO trên data thật (baseline gian lận/quy trình lỏng).
- False positive rate của `terms_check` và `currency_check`.

## Module layout (EWCP)

```
src/ewcp/outcomes/three_way_match/
    ingest/   parser PO pdf/xlsx, parser receipt xlsx/csv,
              po-ref extractor; reuse invoice_recon.ingest.xml_parser
    match/    join keys + 6 checks + MatchResult/row statuses
    export/   matching.xlsx (2 sheets) + three_way_result.json
    spec.py   OutcomeSpec + decision_specs + build_checks
fixtures/three_way/   synthetic PO/receipt/invoice + golden statuses
```

Kernel chỉ thấy `OutcomeSpec` qua `OutcomeRegistry` — pack không nằm trong
kernel (invariant).

## Fixture plan (synthetic — founder đã cho phép)

- `fixtures/three_way/`: synthetic hoàn toàn — MST/tên/số tiền bịa theo
  cấu trúc. Cần tối thiểu: 2 NCC, 3 PO (1 đủ khớp, 1 partial 2-phiếu,
  1 dormant), 4 phiếu nhận, 3 invoice XML (1 khớp, 1 OVER_BILLED, 1 NO_PO),
  1 case CURRENCY_MISMATCH.
- Golden file `expected_statuses.json` per case.
- XML dùng đúng shape QĐ1450 parser hiện có parse được (đã có fixture
  synthetic NĐ123 ở `fixtures/recon/` để mẫu).
- Khi có data thật: anonymize bằng `scripts/anonymize_real_docs.py`
  pattern, thêm `real_anonymized/` — không commit data khách thật.

## Contract gaps (Rule-of-Three — phần spec này kiểm chứng)

Spec format hiện tại (`OutcomeSpec` = `outcome_type` + `required_checks`
+ `description` + `requires_inputs`; `InputReq` = name/accept/label_vn/
required) **không đủ** mô tả three_way_match mà không sửa ngoài
`register()`. Các gap cụ thể:

| # | Gap | Vì sao three_way_match bộc lộ |
|---|-----|------------------------------|
| G1 | **Không khai báo pipeline entrypoint.** `OutcomeSpec` không có field `pipeline`/`entrypoint`; `_pipeline_for`, `_rebuild_pipeline`, `_grant` trong `app.py` hardcode ctor per-pack (chữ ký khác nhau: recon cần `invoices_dir+books_file+context`, dossier cần `dossier_dir`). | Pack #3 cần **3 đường input** (po/, invoices/, receipts.csv) — ctor shape thứ 3 không map được vào nhánh if/else hiện có. Cần convention ctor thống nhất, vd `(input_dir, out_parent, run_id, context)` + spec field chỉ class. |
| G2 | **`build_checks` chữ ký per-pack.** invoice: `(invoices, books, result, deliverables)`; dossier: `(docs, result, deliverables, source_dir, recorded, disposed)`. Kernel không thể gọi generic. | three_way_match cần `(pos, receipts, invoices, result, …)` — 3 canonical sets. Contract cần signature chuẩn `(inputs: Mapping[str, Sequence], result, deliverables, **ctx)` hoặc tương đương. |
| G3 | **Decision options là literal tiếng Việt, không phải slug.** `HumanDecision.options` giữ string VN; 7 nhánh `body.answer == "…"` trong `app.py` + dispatch tương tự pane/frontend. | Pack #3 có **4 decision specs** với effects khác nhau (hold — không rerun, provide_po — rerun sau upload, accept — disposition). Spec cần `decision_specs` + `Option(slug, label_vn)` + effect enum kernel-level; `HumanDecision` cần `option_slug`/prompt-template có tham số (đếm n_exc hiện f-string trong app.py — prompt template phải khai báo ở spec, render ở app). |
| G4 | **Router không đọc registry.** Keywords regex + prompt LLM + whitelist `{invoice_recon, dossier_check}` hardcode trong `router.py` — pack mới không route được dù `app.py` sạch. | `three_way_match` cần `router_keywords`/hint cho LLM ("đối chiếu", "ba chiều", "PO", "phiếu nhập", "nhà cung cấp") + `context_extractors` gợi ý (PO no., MST). Spec cần field metadata router per-pack. |
| G5 | **`requires_inputs` thiếu semantics.** `InputReq` có `required` nhưng không khai báo **hành vi khi thiếu optional slot** (hỏi lại? chạy với flag?), `multiple` cho nhiều file/slot rõ ràng, hay mapping slot→parser. | `receipts` là optional nhưng thiếu nó **không** nghĩa là missing_input ask-back — nghĩa là chạy và flag `NO_RECEIPT`. Khác biệt semantics này không field nào diễn tả: cần `on_missing: ask|flag` per InputReq. |
| G6 | **`TaskRequest.context` free-form.** `ky`/`mst_doanh_nghiep`/`exclude_sources`/`dossier_disposed` đang là key lỏng; router extract + UI render + validator re-check đều đoán key. | three_way_match thêm `qty_tolerance_pct`, `price_tolerance_pct` — **tham số nghiệp vụ per-run** đầu tiên thay đổi kết quả match. Cần `context_schema` khai báo trên spec (tên, kiểu, default, label_vn để UI render input số). |
| G7 | **Grant scopes per-pack** (`_grant` 707-723). | Deterministic pack không cần LLM scope — nhưng `hold_payment` là effect mới, cần grant-type "ghi exception context" khai báo được. Spec có thể cần `grants`/`scopes` declared. |
| G8 | **Run-scope = snapshot** chưa có chỗ khai báo. | PO ledger xuyên kỳ là non-goal — nhưng spec format không có `run_scope` để ghi; để doc-only gánh. Chấp nhận được ở spike này; nếu pack sau cần state xuyên run → gap thật. |

**Không phải gap:** deliverable `kind` là string pack-owned (thêm
`three_way_json`/`matching_xlsx` tự do); row status enum pack-owned;
check names trong `required_checks` pack-owned; `currency` đã có trên
`Invoice` (nhưng chưa enforce — spec này bắt buộc `currency_check` ở
business layer, phủ đúng P0.5 cho pack mới).
