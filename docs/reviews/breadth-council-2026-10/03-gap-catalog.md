# EWCP — Gap 'đủ dùng' & đề xuất catalog chiến lược

Ngày: 2026-10-05 · Base đọc: `enterprise-work-control-plane@9bf70c2` (main, sau PR #56) + `ewcp-product@origin/ewcp/main` (sau PR #12). Mọi claim về code có citation `file:line`; [suy luận] = suy luận của analyst.

## Audit hiện trạng

### User vào /ewcp thấy gì, chọn được gì?

Hai surface song song tồn tại — **pane /ewcp trong ewcp-product** (workbench chính) và **kernel static UI** (`src/ewcp/api/static/index.html`, standalone :8080, giữ vai trò demo/dev UI).

**Pane /ewcp** (`frontend/src/app/ewcp/page.tsx` + `frontend/src/ewcp/`):

| # | Surface | User chọn được gì | Evidence |
|---|---------|-------------------|----------|
| 1 | Credentials strip | apiKey (in-memory), tenant, người duyệt | `page.tsx` |
| 2 | History rail (`TaskList`) | Danh sách run của tenant, click để restore — status pill + outcome label VN | `task-list.tsx` |
| 3 | "+ Yêu cầu mới" | Reset về intake trống | `page.tsx` |
| 4 | Intent textarea (free-form VN) | Gõ bất kỳ yêu cầu nào | `task-thread.tsx` |
| 5 | 3 FileSlot cố định | `invoices_zip`, `books` (csv/xlsx), `dossier_zip` | `task-thread.tsx` |
| 6 | 3 nút "Dữ liệu mẫu" | đối soát / đối soát (file lỗi) / hồ sơ chứng từ — pull từ kernel `GET /demo/fixtures/{name}` (6 fixture names) | `api.ts` `DemoFixtureName`, `app.py:1744` |
| 7 | Clarify card (amber) | Hiển thị khi router không map được intent — **dead-end**, user chỉ sửa text gửi lại | `task-thread.tsx` |
| 8 | Status card | pill VN + `step_label` + counts + ingest_errors collapsible | `task-thread.tsx` |
| 9 | missing_input card | "Gửi file bổ sung" → `POST /tasks/{id}/inputs` | `task-thread.tsx` |
| 10 | `DecisionCard` ×N | option_choice / anomaly_confirm (và confirm_value khai báo) | `decision-card.tsx` |
| 11 | Approval gate | approve/reject/request_changes tại `candidate_complete`/`awaiting_approval`, inert khi còn câu hỏi mở | `task-thread.tsx` |
| 12 | Deliverables list | nút Tải từng file | `task-thread.tsx` |
| 13 | `StudioCard` | Rich view theo outcome: ReconStudio (bảng exception + chips) / DossierStudio (verdict + checklist ✓/!/✗ + chứng từ đã phân loại) | `studio-card.tsx` |
| 14 | `ManifestCard` | VERIFIED badge + manifest_hash + validator checks + decision | `manifest-card.tsx` |
| 15 | UNVERIFIED section | **Static badge demo** — lane khám phá được nhắc nhưng chưa có path thật | `page.tsx` + `unverified-badge.tsx` |
| 16 | `/ewcp/verify` | workrun_id → tải evidence export → upload evidence.json + artifacts → PASS/FAIL từng file | `verify-view.tsx` |

**Kernel API** (pane proxy qua `/api/ewcp/*` → extension forward → in-process mount, `ewcp_packs/plugin.py`): `POST /tasks` (Idempotency-Key, rate-limit) · `POST /tasks/{id}/inputs` · `GET /workruns` · `GET /workruns/{id}` · `POST /workruns/{id}/decisions` · `GET …/manifest|evidence|evidence.zip|outcome|deliverables/{did}` · `DELETE /workruns/{id}` · `POST /outcomes/invoice_recon/run` (direct-run, bypass router) · `POST /verify` · `GET /verify/{manifest_hash}` (permalink, public) · `GET /demo/fixtures/{name}`.

**Điểm mấu chốt của audit**: registry chỉ đăng ký đúng 2 spec (`app.py:209-210`); router hard-code 2 outcome (`runtime/router.py:24-28, 84-92`); **không có surface nào cho user thấy trước "hệ thống làm được gì"** — discoverability chỉ nằm ở placeholder text, câu clarify cứng, và 3 nút sample-data. Không `GET /outcomes`, không pack gallery, không starter intents.

## Gap

### A. Coverage — 2/16 nghiệp vụ hàng tuần

Bảng 16 nghiệp vụ của BenchD (`docs/reviews/frontier-benchmark-2026-10/business-coverage.md` §1) vẫn đúng về tổng quan. **Quan trọng: BenchD đo tại HEAD `0b10a10`; một số "fatal gap" nó ghi đã được fix — phải đọc lại code hiện tại, không nhắc lại gap cũ.**

Đã fix sau BenchD (verify trong code, không phải claim):
- XML parser TCT thật: `NLap`/`TDLap`, `NDHDon/NBan|NMua`, `DSHHDVu/HHDVu`, `MCCQT`, `DVTTe` currency (`xml_parser.py` header + :167-168).
- Books `.xlsx` + header tiếng Việt có dấu (`books.py:1-28,127-138` — openpyxl path).
- Buyer-MST check + lọc `ky` — `match.py:89-111,231-241` (`_inv_in_scope`).
- Bill of Lading / sea freight — `DocType.BILL_OF_LADING`, `TRANSPORT_DOCS`, `_bill_of_lading` extractor, fixture `dossier_sea/` (#46).
- `evidence.zip` + `GET /verify/{manifest_hash}` permalink (#51), `/demo/fixtures` (#54), Idempotency-Key (#49).

**Còn mở (verify hôm nay):**
- `UNVERIFIED_SOURCE` enum khai báo nhưng **không nơi nào emit** (`match.py:25` chỉ là định nghĩa) — tier RISKY_SUPPLIER/tra-TCT vẫn là debt.
- `currency` được parse nhưng `match.py` không đọc — hóa đơn USD có thể khớp dòng sổ VND trên số tiền [xác nhận: không reference nào tới `currency` trong match.py].
- Hóa đơn điều chỉnh/thay thế: không trường link-về-gốc trong model.
- dossier: tờ khai chỉ extract 4 field (hawb/ci/gross/pieces — `extract.py:102-114`); không mã HS, trị giá tính thuế, thuế NK/GTGT; không C/O, bảo hiểm, PO, ủy nhiệm chi (DocType = 9 loại); không check CI↔trị giá khai; 1 dossier = 1 shipment.
- OCR (non-goal đã ghi spec 001 — hợp lý nhưng user thật sẽ mang PDF scan).

### B. Free-form intent → ngõ cụt

Router `outcome_type=None` → trả `{"status":"clarify"}` (`app.py:1149-1155`). `TaskMode.EXPLORATORY` tồn tại trong enum (`models.py:25`) nhưng **không path nào instantiate** — `POST /tasks` luôn mint `GOVERNED_OUTCOME` (`app.py:1208`). Lane khám phá chỉ là badge tĩnh trên pane. Kế toán gõ "đối chiếu sao kê ngân hàng" nhận clarify text → tỷ lệ bounce cao ngay lần đầu [suy luận, dựa trên UX flow].

### C. Không có catalog/registry surface

`OutcomeSpec` đã khai báo sẵn `description` + `requires_inputs` (InputReq có `label_vn`, `accept`, `required` — `outcome.py:18-35`) nhưng không endpoint nào expose → pane phải hard-code 3 FileSlot và 3 nút mẫu. Khi pack #3,4,5 vào, FileSlot-grid sẽ vỡ layout và mỗi pack thêm một chỗ hard-code mới [suy luận].

### D. Đường input là gap cấu trúc lớn nhất

BenchD §3: incumbents (MISA AVA, e-invoice vendors) kéo dữ liệu trực tiếp từ portal; EWCP bắt user zip-upload. Catalog làm breadth nhìn thấy được nhưng **không** sửa được friction này — câu trả lời thật là email-ingest (founder Q6/M-1: "email là kênh file-ingest chính").

## Pack roadmap đề xuất (ranked, effort estimate)

Tiêu chí: giá trị nghiệp vụ × moat-fit (có oracle deterministic để seal có nghĩa) × mức tái dùng kernel (registry/ingest/quarantine/ask-back/manifest/export đã sẵn). Effort theo đơn vị repo đang dùng: ~1–1.5 Devin-session/pack (demo-council README); 1 pack = spec + ingest + domain checks + validators + decisions wiring + fixture + pane label/studio.

| # | Pack | Giá trị nghiệp vụ | Tái dùng kernel | Effort | Ghi chú |
|---|------|-------------------|-----------------|:---:|---------|
| 1 | **bank_recon** — sao kê NH ↔ sổ tiền gửi | Pain phổ cập nhất; cả BenchD §4 và demo-council §3 đều xếp #1 | Match-engine 2-tier + exceptions + ask-back gần nguyên vẹn | **~2 sessions** | Phần khó là *ingest* (format sao kê per-bank: VCB/TCB/MB xlsx/PDF — không chuẩn chung), không phải match. Scope: 2-3 format trước + synthetic fixture. [BenchD nói "thấp" — đánh giá lại: ingest per-bank không miễn phí] |
| 2 | **vat_deduction_check** — điều kiện khấu trừ VAT đầu vào | Rất cao & "hot": ngưỡng ≥5tr phải chứng từ không-tiền-mặt (NĐ181/2025, hiệu lực 07/2025) | ~100% invoice ingest + thêm slot input "chứng từ thanh toán" qua missing_input sẵn có | **~2–2.5** | Đòi MST checksum mod-11 + kỳ/dup/điều-chỉnh checks; **đây là chỗ trả nợ `UNVERIFIED_SOURCE`** — tra MST trên cổng TCT khi có net, degrade về tier chưa-xác-minh khi offline (khớp constraint on-prem) |
| 3 | **congno_doi_chieu** — đối chiếu công nợ 2 chiều | Cao với DN có chu kỳ đối chiếu KH/NCC | Cùng shape match + exceptions; 2 file input | **~1–1.5** | Rẻ nhất toàn roadmap; output "ai nợ ai + timing diff" seal được sạch |
| 4 | **three_way_match** — PO ↔ phiếu nhập ↔ HĐ NCC | Cao cho DN có mua hàng; kịch tính ("bắt gian lận") | 3 input slots + match 3 chiều | **~1.5–2** | Fixture synthetic dễ; validator = conservation + re-derive pattern có sẵn |
| 5 | **payroll_check** — chấm công→lương→BHXH→PIT | Wow end-to-end; oracle = biểu thuế/bảo hiểm chính thức 2025-2026 | Ít nhất — ruleset mới hoàn toàn (giảm trừ, lũy tiến, trần 20×, OT) | **~3** | demo-council xếp #2 nhưng **khuyến nghị để sau**: effort lớn nhất + incumbent (MISA payroll) mạnh nhất đúng mảng này — moat-verify mỏng hơn vì output "đúng công thức" mà MISA cũng đúng [suy luận] |

**Thay thế/linh hoạt:** `tokhai_gtgt` (bảng kê→tờ khai HTKK XML) — wow kế toán cao nhưng đúng-format-HTKK là chi phí thật, và nửa đầu nằm trong vat_deduction. `vanthu_nd30` (thể thức văn thư) — effort rẻ nhất toàn bảng council, validator gần free, giá trị "khác biệt VN"; không có giá trị nghiệp vụ lõi nên chỉ làm khi cần demo-breadth rẻ.

**Depth-track (song song, mỗi item ~0.5–1 session)** — rẻ hơn pack mới mà đóng đúng gap production BenchD:
1. dossier: mở rộng extract tờ khai (mã HS, trị giá tính thuế, thuế NK/GTGT) + thêm C/O + check CI↔trị giá khai — phục vụ trực tiếp wedge forwarder (domain của founder).
2. invoice_recon: currency-aware matching (USD invoice không được khớp sổ VND) + hóa đơn điều chỉnh link-gốc.
3. `UNVERIFIED_SOURCE` emission (kể cả tier "không tra được → ghi nợ rõ trong manifest" — đúng quyết định founder Q7).

## Catalog UX

Mục tiêu: user thấy breadth **không fake**. Nguyên tắc: registry là single source of truth — UI render từ spec, không hard-code.

1. **Kernel: `GET /outcomes`** (~0.5 session) — trả `[{outcome_type, description, requires_inputs[], example_intents[]}]`. Thêm field `example_intents: tuple[str,...]` vào `OutcomeSpec` (không phải ontology/manifest/gateway/strategy change → không cần ADR theo AGENTS.md rule 10). Mọi FileSlot/label VN/nút mẫu trên pane **generate từ response này**, xóa hard-code.
2. **Pack gallery trên /ewcp**: card per registered outcome — tên VN (`OUTCOME_LABEL`), description từ spec, input slots khai báo, 1–2 chip "starter intent" (click → fill intent box), nút dữ-liệu-mẫu khi có fixture, badge "Governed — niêm phong kiểm chứng". Intent box free-form vẫn trên cùng — gallery là fallback cho browse, không phải gate.
3. **"Sắp có" cards** cho pack đã công bố roadmap (vd bank_recon): greyed + disabled + nhãn "Sắp có — chưa mở". Quy tắc trung thực: không clickable, không quá 3 card, không có progress bar giả. (Risk: wall of grey = vaporware — giữ tối thiểu.)
4. **Clarify registry-driven**: câu "hệ thống hỗ trợ X, Y" build từ registry thay chuỗi cứng (`router.py:65-69`) — không bao giờ stale khi pack mới vào. Đồng thời LLM prompt đọc danh sách outcomes từ registry, bỏ hard-code `router.py:84-86`.
5. **History rail**: thêm filter chip theo `outcome_type` khi >2 loại run (đã có `outcomeLabel`).
6. **Assist lane "khám phá"** cho free-form intent ngoài catalog (chi tiết bên dưới) — nằm *dưới* gallery, chrome UNVERIFIED đối lập trực quan với badge Governed.

**Lane 'assist' (chưa governed) — đề xuất cụ thể:**

- **Trigger**: router `outcome_type=None` → response thêm `assist_available: true`; pane đổi clarify card thành 2 lựa chọn: [Hỏi lại] / [Chạy lane khám phá — UNVERIFIED].
- **Kernel**: `POST /tasks` chấp nhận `mode=exploratory` — `TaskMode.EXPLORATORY` đã có sẵn trong enum và `close()` từ chối seal nó *by design* (kernel hardening item 1: "EXPLORATORY close → raise") — tức kernel **đã đúng semantic**, chỉ cần executor path: run gọi `llm_gateway` dưới run-scoped `BudgetGuard` (đã có), sinh draft deliverable (markdown/docx), kết thúc ở terminal state **không phải verified** (cần thêm status hoặc mode-tagged terminal — đây là phần work chính, ~1.5–2 sessions gồm frontend).
- **Chrome**: UNVERIFIED badge dominant trên run card/studio/deliverable (component + quy tắc "không bao giờ promote" đã có sẵn — `unverified-badge.tsx` comment ghi binding condition Q24); file export watermark "CHƯA NIÊM PHONG"; không xuất hiện trên `/verify`.
- **Giá trị phụ rẻ nhất**: log unmapped intents (kể cả khi user không chạy assist) thành demand telemetry per-tenant — dữ liệu on-prem, làm input cho pack roadmap thay vì phỏng đoán.

## Trade-offs

1. **Breadth vs depth debt.** Mỗi pack demo-depth mới = một khoản depth-debt mới (BenchD chấm 2 pack hiện tại: demo 7/10 nhưng production 2.5–3.5/10). Khuyến nghị luân phiên: cứ 1 pack mới → 1 depth-item trên pack cũ. Nếu chỉ thêm breadth, catalog "đủ dùng" là ảo — user thật đụng production-gap trong tuần đầu đúng như BenchD cảnh báo.
2. **Assist lane = con dao hai lưỡi.** (a) Pro: bắt ~14 intent chưa cover thay vì dead-end; demand telemetry; demo "intake tổng quát" frontier-feel. (b) Con: draft không-oracle = chatbot có thêm bước — moat bằng không ở lane này; nếu viewer demo chạm lane này trước, "governed" positioning loãng; mỗi run tốn LLM budget. Mitigate bắt buộc: UNVERIFIED chrome dominant (đã là binding rule), không promotion path (deliverable muốn verify phải chạy lại governed lane), BudgetGuard cap riêng cho exploratory. **Sequencing**: build assist sau khi ≥3–4 pack governed có thật — lúc đó contrast "badge xám vs seal xanh" tự bán moat; build sớm khi chỉ có 2 pack thì assist chiếm spotlight.
3. **Registry surface trước mọi thứ.** `GET /outcomes` (~0.5 session) là điều kiện để gallery/slots/clarify không hard-code — rẻ nhất, unblock toàn bộ Catalog UX. Làm trước bank_recon.
4. **"Sắp có" cards**: honesty đòi chúng hiếm và disabled tuyệt đối — nếu đội roadmap đổi thường xuyên, bỏ hẳn tính năng này còn hơn để card sắp-có nằm lâu.
5. **bank_recon ingest là unknown lớn nhất roadmap** — sao kê VN không có chuẩn format chung (MT940/CAMT.053 adoption thấp [suy luận]); nếu 2-3 bank format đầu ăn nhiều effort hơn dự kiến, `congno_doi_chieu` rẻ hơn đổi lấy breadth sớm — quyết sau spike ingest 1 ngày.
6. **Catalog không sửa gap cấu trúc lớn nhất**: zip-upload vs incumbent direct-pull. Email-ingest (M-1) + đường verify public là moat thật; catalog chỉ làm breadth *nhìn thấy*. Đừng để catalog work trì hoãn email-ingest.
