# Business-coverage benchmark — EWCP cho nghiệp vụ SME Việt Nam

Ngày: 2026-10-05. Repo benchmarked: `hoangtien07/enterprise-work-control-plane@main` (clone local `~/ewcp-bench`, HEAD `0b10a10`).

## 0. Verdict tóm tắt

**Giả thuyết của founder — "nghiệp vụ hiện tại quá mỏng khi cho user vào dùng" — ĐÚNG, với một nuance quan trọng.**

- Đúng ở nghĩa đen: EWCP có **2 outcome packs** (`OutcomeRegistry` đăng ký đúng 2 spec tại `src/ewcp/api/app.py:204-205`), phủ **2/~15** nghiệp vụ chứng từ-dày mà kế toán/ops SME VN chạy hàng tuần — cả hai ở độ sâu demo+, không phải production (audit ở §2). Một user trả tiền sẽ đụng trần ngay trong tuần đầu.
- Nuance: repo **tự thừa nhận điều này** — spec 002 ghi rõ "Demo KHÔNG chứng minh độ phủ nghiệp vụ (V1 chỉ 1 outcome)" (`docs/specs/002-demo-request-agent.md`), và council nội bộ (`docs/reviews/demo-council-2026-10/03-vn-domain-coverage.md`) đã đề xuất 5 pack tiếp theo. Vậy "mỏng" là **true cho real-user production, by-design cho eval demo**. Rủi ro thật không phải số lượng pack mà là: (a) đường lấy input thủ công (user tải file → zip → upload) đi ngược cách incumbents lấy dữ liệu trực tiếp từ nguồn; (b) một số chỗ sâu-nghiệp-vụ trong 2 pack hiện có sẽ fail ngay trên dữ liệu thật (§2).

## 1. Coverage map — ~15 nghiệp vụ chứng từ-dày chạy hàng tuần

Phỏng theo khung ERP chuẩn + council doc nội bộ (`docs/reviews/demo-council-2026-10/03-vn-domain-coverage.md` §2) + nghiệp vụ kế toán VN phổ biến. "EWCP có gì" = code thực đọc được, không đếm mục tiêu spec.

| # | Nghiệp vụ hàng tuần (kế toán/ops SME) | EWCP có gì? | Độ phủ |
|---|--------------------------------------|--------------|:---:|
| 1 | Đối soát hóa đơn **đầu vào** ↔ sổ mua vào | `invoice_recon` — 2-tier match, 6 trạng thái, exceptions report | ✅ demo+ |
| 2 | Kiểm hồ sơ chứng từ lô hàng XNK | `dossier_check` — 7 loại chứng từ, 6 check chéo | ⚠️ demo (chỉ air freight) |
| 3 | Đối chiếu sao kê ngân hàng ↔ sổ tiền gửi | — (spec 001 ghi rõ non-goal, "phase 2") | ❌ |
| 4 | Đối chiếu công nợ với KH/NCC (bảng đối chiếu 2 chiều) | — | ❌ |
| 5 | Kiểm điều kiện khấu trừ VAT đầu vào (≥5tr phải CK theo NĐ181/2025, MST hợp lệ, đúng kỳ, không trùng) | — (MST-risky là tier đã khai báo nhưng không implement, xem §2) | ❌ |
| 6 | Lập bảng kê → tờ khai GTGT/TNDN/TNCN kỳ | — | ❌ |
| 7 | Chấm công → bảng lương → BHXH (D02-TS) → PIT | — | ❌ |
| 8 | Đối chiếu sổ quỹ tiền mặt / phiếu thu-chi | — | ❌ |
| 9 | XNT + chênh lệch kiểm kê kho | — | ❌ |
| 10 | 3-way match mua hàng (PO – phiếu nhập – hóa đơn NCC) | — | ❌ |
| 11 | Đối chiếu chứng từ thanh toán/chi hộ (ủy nhiệm chi, debit note vs hóa đơn) | Partial — debit note được parse *như invoice* (`pdf_parser.py:170-205`), không phải đối chiếu chi hộ | ⚠️ |
| 12 | Soát hợp đồng (điều khoản bắt buộc HĐLĐ/NDA/thương mại) | — | ❌ |
| 13 | Check cân đối/cross-foot BCTC (B01/B02) cuối kỳ | — | ❌ |
| 14 | Đối soát hóa đơn **đầu ra** ↔ sổ bán ra | Engine đối xứng nhưng spec đóng đinh "đầu vào" (`spec.py:26`) | ⚠️ [suy luận: tái dùng được nhưng chưa có fixture/AC] |
| 15 | Check tờ khai hải quan chi tiết (mã HS, trị giá tính thuế, thuế NK/GTGT) | Tờ khai chỉ được extract 4 field (hawb, ci, gross, pieces — `dossier_check/ingest/extract.py:102-114`) | ⚠️ rất mỏng |
| 16 | Chốt ca POS / Z-report (retail SME) | — | ❌ |

**Kết quả: 2/16 phủ ở mức demo+, 3/16 phủ rất mỏng, 11/16 không có gì.** Router (`src/ewcp/runtime/router.py:24-28,84-92`) hard-code đúng 2 lớp intent; mọi yêu cầu ngoài 2 pack → clarify question. Người dùng thật gõ "đối chiếu sao kê ngân hàng" hay "kiểm tra điều kiện khấu trừ" sẽ nhận "Chưa xác định được loại việc" ngay lần đầu.

## 2. Depth audit từng pack

### 2.1 `invoice_recon` — grade: **demo+ (demo 7/10, production 3.5/10)**

**Có (đo được trong code):**
- Ingest: XML (`.xml`) + PDF/txt qua text-layer (`pipeline.py:103-161`); per-file quarantine — 1 file hỏng không giết run, sealed `ingest_report.json` khai báo cả file bị loại (`pipeline.py:216-229`, PR#42). Đây là hành vi production-grade.
- VN number parsing đúng chuẩn (dot/comma heuristics, `pdf_parser.py:25-40`).
- Recon 2 tier đúng spec (`recon/match.py:69-168`): exact `(seller MST, serial, số HĐ chuẩn hóa)` → candidate `(MST + total + |Δdate|≤3)`; trạng thái đủ: MATCHED/MISSING_BOOK/MISSING_INVOICE/DUPLICATE/AMOUNT_MISMATCH/NEEDS_REVIEW.
- Validators golden-free mạnh: `input_partition`, `totals_match` (conservation + re-derive), `traceability` (sha256 binding), `deliverable_integrity` (`spec.py:48-201`). Đây là thứ competitors không làm.
- Ask-back chain thật trong API: ingest-error option_choice, exception option_choice (giữ/bỏ qua/sửa sổ chạy lại), anomaly_confirm, supersede stale decisions khi re-run (`api/app.py:500-593`).
- Fixtures: synthetic + **`real_anonymized` — 10/11 PDF chứng từ thật đã ẩn danh** (batch Ningbo/Shanghai→Hanoi) + `demo_corrupt` cho quarantine demo. Fixture debt được ghi thẳng trong `fixtures/recon/README.md`.

**Thiếu so với nghiệp vụ thật end-to-end:**

| Khoảng trống | Evidence | Mức độ ảnh hưởng khi user thật dùng |
|---|---|---|
| **XML parser sai schema thật**: dùng `NgayLap`, `LHHDon/InvoiceLine` (`Ten/SoLuong/DonGia/ThanhTien/ThueSuat/TienThue`), `NBan`/`TToan` trực tiếp dưới `DLHDon` (`ingest/xml_parser.py:36-74`). Schema thật QĐ1450/QĐ-TCT: `NLap`, `NDHDon/NBan`, `DSHHDVu/HHDVu` (`THHDVu/SLuong/DGia/ThTien/TSuat`), `NDHDon/TToan` — tag khác hẳn | `xml_parser.py` vs [QĐ1450/QĐ-TCT](https://thuvienphapluat.vn/van-ban/Thue-Phi-Le-Phi/Quyet-dinh-1450-QD-TCT-2021-thanh-phan-chua-du-lieu-nghiep-vu-hoa-don-dien-tu-490526.aspx); fixtures README tự ghi "xấp xỉ NĐ123, chưa validate trên file thật" | **Fatal**: mọi file XML tải từ cổng thuế/provider đều quarantine → user tưởng hệ thống hỏng |
| Sổ kế toán chỉ đọc **CSV**; alias header chỉ ASCII không dấu (`_FIELD_ALIASES` + `_normalize` chỉ `strip().lower()` — `ingest/books.py:24-48`). MISA export thật là `.xlsx`, header tiếng Việt **có dấu** ("Mã số thuế", "Số hóa đơn", "Ngày hóa đơn") + 5-6 dòng tiêu đề trước header | `books.py`; fixture `misa_export.csv` là synthetic snake_case | **Fatal**: MISA export nguyên gốc → `BooksParseError missing required columns` → mọi hóa đơn thành MISSING_BOOK. May là fail-loud chứ không lặng |
| Không check **buyer MST = MST doanh nghiệp**: router thu `mst_doanh_nghiep` vào context (`router.py:57-59,114-115`) nhưng recon/match bỏ qua — hóa đơn của công ty khác vẫn MATCHED nếu seller+serial+number+tiền khớp | `match.py:53-58` (key chỉ có seller MST); `NMua/MST` được parse (`xml_parser.py:44`) nhưng không dùng | **Cao**: kế toán hay gặp "hóa đơn kẹp của đơn vị khác" — case điển hình phải flag |
| Không lọc **kỳ**: `ky` được thu vào context (`app.py:763,1157`) nhưng pipeline không dùng — hóa đơn tháng khác vẫn reconcile như thường | `match.py` không đọc `ky` | Trung-cao |
| `UNVERIFIED_SOURCE` (tier RISKY_SUPPLIER tra MST trên TCT) **khai báo nhưng không bao giờ được sinh ra** — enum có (`match.py:24`), export/API list có (`xlsx.py:95`, `app.py:492`), `reconcile()` không tạo | `match.py` | Trung — spec ghi rõ là debt, nhưng UI hiển thị status này là mờ ám [suy luận: không sản sinh = không sai, chỉ là tính năng chưa làm] |
| Không xử lý **hóa đơn điều chỉnh/thay thế** (link về hóa đơn gốc, dấu âm, ký hiệu mới) | model không có trường `adjusted_invoice_ref`/loại HĐ | Cao ở DN có nhiều điều chỉnh |
| Không check MST checksum (mod-11 check digit) hay **MCCQT** ("Mã của Cơ quan thuế" — có mặt trong fixture thật `real_anonymized/00007870.txt` nhưng parser bỏ qua) | `pdf_parser.py` | Trung |
| Không ngoại tệ: `Invoice.currency` luôn `"VND"`; CI USD thật được đỗ làm "supporting doc" (`real_anonymized/README.md` — "cần rule tỷ giá") | `model.py:43` | Trung (nghiệp vụ XNK thì cao) |
| Không partial payment, không bảng kê (hóa đơn gộp ≤200k), không duplicate detection **giữa các kỳ** (chỉ trong 1 input set), không check thuế suất hợp lệ/cộng line-tax vs header-tax | `match.py` | Trung-thấp từng cái |
| Không OCR — PDF scan bị skip (`pipeline.py` non-goal đã ghi). Fixture thật có đúng 1 file scan → bỏ, đúng thiết kế nhưng user thật sẽ gặp nhiều | spec 001 non-goals | Trung — non-goal hợp lý nhưng phải nói rõ trong UX |

**Dirtiness trong fixtures**: tốt cho quy mô hiện tại — corrupt-file quarantine (`demo_corrupt`), non-invoice docs trong zip (skipped-file list sealed), real anonymized PDF với layout Bkav thật. Chưa có fixture cho: XML TCT thật, MISA xlsx thật, hóa đơn điều chỉnh, ngoại tệ, hóa đơn sai buyer MST — tức các gap trên chưa bị test bắt.

### 2.2 `dossier_check` — grade: **demo (demo 7/10, production 2.5/10)**

**Có:**
- Classifier 7 loại chứng từ + UNKNOWN (`ingest/classify.py` — dùng chung DocType giữa 2 pack), mọi file đều hash + khai báo, UNKNOWN vẫn vào `doc_partition` check — không rơi file nào.
- 6 check chéo (`checks.py:51-337`): completeness (bắt buộc vs phụ trợ), `hawb_binding`, `ci_binding`, `quantity_consistency` (all-pairs CI↔PKL↔manifest↔tờ khai↔debit), `weight_consistency`, `party_consistency` (token-core matching `MAUX INDUSTRIAL CO.LTD` ≡ `Mau X Industrial Company Limited` — `checks.py:43-48`, khá thông minh cho trade-name divergence).
- Outcome gate đúng chuẩn governed: verdict `fail` **không được seal** trừ khi human disposition "vẫn trình duyệt kèm cảnh báo" — và disposition bind vào attempt, re-run phải xin lại (`spec.py:148-161`, `api/app.py:525-534`). Fail-soft đúng nghĩa.
- Ask-back đầy đủ: FAIL→option_choice (trình duyệt kèm cảnh báo / bổ sung chứng từ chạy lại), WARN→anomaly_confirm, unreadable→option_choice (`app.py:595-633`).
- Validators: `doc_partition`, `verdict_recompute` (re-chạy engine so với report), `traceability` re-hash input trên disk, `deliverable_integrity` (`spec.py:53-211`).

**Thiếu so với nghiệp vụ chứng từ thật:**

| Khoảng trống | Evidence | Ảnh hưởng |
|---|---|---|
| **Chỉ hàng không**: doc types là VAT invoice, debit note, arrival notice, CI, PKL, HAWB/AWB manifest, tờ khai — **không có Bill of Lading** (đường biển chiếm đa số XNK VN [suy luận, phổ biến]). B/L chứa "NON-NEGOTIABLE" → sẽ classify nhầm thành MANIFEST (`classify.py:32`) | `classify.py`, `extract.py` | **Cao**: dossier đường biển (majority case) check sai loại |
| Không có **C/O** (Form E/D/AJ/EUR1 — bắt buộc khi hưởng ưu đãi thuế), **bảo hiểm**, health/quarantine cert, **đơn hàng/PO**, chứng từ thanh toán (ủy nhiệm chi, L/C doc) | `DocType` enum | Cao cho hồ sơ nhập khẩu đủ bộ |
| Tờ khai hải quan chỉ extract 4 field (`extract.py:102-114`): không mã HS, không trị giá tính thuế, không thuế NK/GTGT, không ngày đăng ký/ngày đến — tức **không check được nội dung khai báo**, chỉ check khớp số vận đơn/cân | `extract.py` | **Cao**: check giá trị nhất của tờ khai (trị giá + thuế) không có |
| Không check **CI value ↔ trị giá khai báo hải quan** (under/over-invoicing — pain thật của hải quan & DN), không incoterms, không payment term, không date logic (tờ khai phải đăng ký trước/trong 30 ngày hàng đến — NĐ08/2015), không container/seal, không marks&numbers | `checks.py` — 6 check không có cái nào đụng tiền/ngày | Cao |
| Extractor regex **calibrated cho đúng 1 bộ hồ sơ thật** (batch Shanghai→Hanoi, 10 file): CI total pattern `Total:\s*(\d+)\s*\$?`, PKL `TOTAL: qty nw gw boxes`, tờ khai `##<code>##<kgm>` VNACCS. Layout forwarder khác → fields absent → WARN (fail-soft, không sai nhưng coverage trần) | `extract.py:70-114` vs toàn bộ fixture chỉ 1 dossier | Cao — generalization chưa chứng minh |
| 1 dossier = 1 shipment (không multi-B/L, consolidation nhiều HAWB trên 1 MAWB, partial shipment) | `checks.py` group theo doc type, giả định 1 set | Trung |

**Dirtiness**: real anonymized dossier thật là điểm cộng lớn (10 file thật đã ẩn danh, có leak-check script). Nhưng chỉ **1 dossier** — chưa có fixture cho sea freight, dossier thiếu chứng từ, dossier multi-shipment, C/O.

### 2.3 Chung: engine/governance vs nội dung nghiệp vụ

Điều EWCP làm tốt hơn mọi incumbent ở dưới: **sealed evidence** (manifest + input sha256 + validator_ref), **/verify public** (đối phương tự kiểm chứng), **ask-back có state** (supersede, disposition-bind-attempt), **quarantine khai báo trong seal**. Đây là lớp kiểm chứng — không phải lớp nghiệp vụ. Hai pack hiện có đủ chứng minh lifecycle; chưa đủ chứng minh domain.

## 3. Competitor coverage — MISA / Fast / KiotViet / Base

[vendor claim] = từ tài liệu/help site hãng, chưa verify độc lập.

| Đối thủ | AI/agent features liên quan | Coverage nghiệp vụ | So với EWCP |
|---|---|---|---|
| **MISA AMIS + AVA** | Tự động đọc & **hạch toán** hóa đơn đầu vào *và đầu ra* — hóa đơn được **lấy trực tiếp từ meInvoice**, không phải user upload; tự động thêm NCC/hàng hóa vào danh mục ([helpact.misa.vn AVA](https://helpact.misa.vn/kb/tu-dong-hach-toan-hoa-don-dau-vao-voi-tro-ly-tri-tue-nhan-tao-ava/)). **Đối chiếu ngân hàng với AVA** (R72+): đọc file sao kê, auto-match vs sổ tiền gửi, tab khớp/chưa khớp + lập chứng từ nhanh ([helpact.misa.vn](https://helpact.misa.vn/kb/tu-dong-doi-chieu-sao-ke-ngan-hang-voi-tro-ly-so-misa-ava/)) [vendor claim] | ~full suite: tờ khai, BCTC, công nợ, lương, kho, bán hàng — và **sổ sách nằm trong MISA** nên "recon" của họ là nội bộ | EWCP không cạnh tranh nghiệp vụ-kế-toán được: MISA đã cover workflow #1,3,4,6,7,9,13 trong bảng §1 với dữ liệu in-system |
| **Fast Accounting / Fast AI** | Auto **định khoản & hạch toán hóa đơn đầu vào**, đọc + phân tích BCTC (cảnh báo tài chính, so kỳ), FaceID [vendor claim: [fast.com.vn](https://fast.com.vn/phan-mem-erp-fast-business-online-fast-ai/)] | Full accounting suite tương tự MISA | Tương tự — EWCP là subset rất nhỏ về "việc" |
| **KiotViet (KiCi, Knote)** | KiCi: assistant truy vấn số liệu kinh doanh bằng ngôn ngữ tự nhiên (read-only, có chart + gợi ý hành động — [kiotviet.vn](https://www.kiotviet.vn/huong-dan-su-dung-kiotviet/retail-thiet-lap/tro-ly-kici/)); Knote: voice-to-order cho hộ kinh doanh [vendor claim] | Retail ops: bán hàng, kho, đơn — **không** làm đối chiếu chứng từ kế toán | Không cạnh tranh trực tiếp; nhưng đặt than "AI cho SME" — user sẽ so UX conversational |
| **Base.vn Agent Base** | Agent thao tác trên dữ liệu nội bộ Base (workflow, phê duyệt, báo cáo, HR) — LLM + dữ liệu vận hành [vendor claim: [chungta.vn](https://chungta.vn/made-by-fpt/agent-base-cong-su-ai-giup-doanh-nghiep-tang-toc-van-hanh-trong-ky-nguyen-ai-first-1140927.html)] | Ops/HR/workflow — không đụng chứng từ kế toán | Positioning gần nhất về "agent làm việc", nhưng khác domain |
| **E-invoice vendors** (MISA meInvoice, Viettel S-Invoice, Bkav eHoadon, VNPT Invoice, Thái Sơn) | Phát hành + tra cứu + **tải XML hóa đơn** + tích hợp TCT | Sở hữu *nguồn dữ liệu đầu vào* của pack #1 | **Điểm chiến lược nhất**: EWCP bắt user tự zip file lên; incumbents kéo thẳng từ portal/API. Đường input này là chỗ mỏng nhất của toàn hệ thống [suy luận] |

**Credible vs laughable — bản đồ vị thế:**

- **Laughable** nếu pitch "AI kế toán / tự động nghiệp vụ" cho user đã dùng MISA/Fast: họ có auto-hạch toán từ nguồn gốc, bank recon, tờ khai, công nợ, lương — EWCP có 1 recon CSV-only và 1 dossier air-only. Thua rõ.
- **Credible** nếu pitch đúng moat: **lớp kiểm chứng độc lập có seal/verify** — (a) cho **DVKT** (dịch vụ kế toán) xử lý recon *cross-client, cross-ERP-export* nơi không có "in-system truth" và **khách hàng của họ cần bằng chứng**; (b) cho chứng từ XNK/logistics — không incumbent mainstream nào làm cross-doc consistency (MISA không đọc HAWB manifest); (c) public `/verify` là thứ chưa ai có ở VN — "không cần tin phần mềm" là câu bán đúng.
- **Kẽ hở chiến lược**: cả incumbent lẫn EWCP đều bỏ mảng **kiểm chứng độc lập** — nhưng EWCP phải fix đường input (kéo từ e-invoice provider/sao kê trực tiếp, hoặc chấp nhận đúng phân khúc "độc lập vì file-export-only") trước khi nói "cho user vào dùng" [suy luận].

## 4. Pack roadmap — 5 pack tiếp theo

Tiêu chí: **demo impact** (pain phổ biến × wow) × **evidence-moat fit** (output có oracle deterministic để seal/verify thật sự có nghĩa) × **build effort** (tái dùng ingest/match/export có sẵn). Hạng mục trùng hướng với council nội bộ (`03-vn-domain-coverage.md` §3) nhưng có reorder + lý do khác ở một số hạng.

| Rank | Pack | Input | Checks cốt lõi | Ask-back moments | Demo × Moat × Effort |
|:---:|---|---|---|---|---|
| **1** | **bank_recon** — đối chiếu sao kê NH ↔ sổ tiền gửi | Zip sao kê (Excel/CSV: VCB, TCB, MB, ACB, VPB — 2-3 format đầu) + sổ tiền gửi CSV | Match tiers: (số tiền+ngày+ref) exact → (tiền+ngày±1+fuzzy nội dung) candidate; số dư đầu/cuối continuity; chưa khớp 2 phía; phí NH/thu nhỏ tự động nhận dạng | "N giao dịch sao kê không rõ chứng từ — gán loại?" (option_choice); "số dư đầu kỳ lệch — xác nhận?" (anomaly_confirm) | 5 × 5 × thấp (tái dùng match engine gần như nguyên vẹn) |
| **2** | **vat_deduction_check** — kiểm tra điều kiện khấu trừ VAT đầu vào | Zip hóa đơn (tái dùng ingest pack #1) + tùy chọn sao kê/ủy nhiệm chi + `ky` | MST checksum (mod-11) + format; **hóa đơn ≥5tr phải có chứng từ thanh toán không tiền mặt** (Đ.26 NĐ181/2025/NĐ-CP + Đ.14 Luật GTGT 2024 — ngưỡng mới từ 01/07/2025, tụt từ 20tr); đúng kỳ kê khai; không trùng kê khai; điều chỉnh link gốc; MST ngừng HĐ (tra TCT — nâng `UNVERIFIED_SOURCE` từ stub thành thật) | "HĐ ≥5tr không thấy UNC — giữ khấu trừ hay treo?" (option_choice); "MST không tra được — tiếp tục?" | 5 × 5 × trung (cần MST lookup + rules; parse layer tái dùng) |
| **3** | **congno_doi_chieu** — bảng đối chiếu công nợ 2 chiều | Bảng đối chiếu phía mình + phía đối tác (CSV/xlsx) | Line-item match (số HĐ/PO + số tiền); lệch số; timing-diff (hàng/thanh toán đang đi đường); aging recompute từ hạn thanh toán; cuối kỳ balance cân | "Dòng lệch X — chấp nhận số của ai?" (option_choice); "giao dịch chỉ có ở 1 phía — đánh dấu in-transit?" | 4 × 4 × thấp (cùng pattern match+exceptions) |
| **4** | **payroll_check** — recompute bảng lương + BHXH + PIT | Bảng chấm công + bảng lương Excel + tham số hợp đồng (vùng, giảm trừ) | Oracle = công thức luật: BHXH/BHYT/BHTN 10.5% + 8% trần 20×; PIT lũy tiến 2026 (5 bậc, giảm trừ 15.5tr/6.2tr); OT theo hệ số; net = gross − khấu trừ; kiểm số người phụ thuộc | "Nhân viên X giảm trừ bất thường — xác nhận?" (anomaly_confirm); "chấm công thiếu ngày — dừng hay giả định đủ?" | 4-5 × 4 × trung-cao (rules nhiều, fixture synthetic dễ) |
| **5** | **three_way_match** — PO ↔ phiếu nhập kho ↔ hóa đơn NCC | 3 file: PO list + GRN + hóa đơn NCC (synthetic trước, template sau) | Qty 3-way (nhận ≥ đã giao?), giá đơn vị PO vs HĐ (vượt PO?), hóa đơn trùng, nhập thiếu, NCC khác PO | "Giá HĐ vượt PO 8% — chấp nhận trình duyệt?" (disposition); "PO thiếu số — hỏi lại?" | 4 × 4 × thấp-trung |

**Ứng viên thay thế**: `tờ_khai_gtgt` (bảng kê → tờ khai 01/GTGT chuẩn HTKK XML) — wow cao với kế toán nhưng effort trung-cao (đúng format HTKK từ TCT) và nửa đầu của nó nằm trong `vat_deduction_check` rồi. `hsmt_dauthau` — wow cực cao cho DN xây dựng nhưng output là ma trận đánh giá có yếu tố judgment → seal yếu hơn.

### Không nên build (seal/verify không thêm giá trị)

Seal/verify chỉ có nghĩa khi **end-state đo được khách quan** — output có oracle (số cân được, partition kiểm được, format chuẩn kiểm được). Loại sau thì seal chỉ là trang trí:

- **Sàng lọc CV / shortlist ứng viên** — không ground truth, không verify được "đúng người"; rủi ro bias. (Council cũng flag.)
- **Soát hợp đồng/HĐLĐ** (dạng "đọc và nhận xét") — kết quả là judgment; có thể làm checklist điều khoản sau nhưng ưu tiên thấp vì phần verify chỉ được "có/không clause", phần giá trị ("clause này rủi ro") không seal được.
- **Phân tích HSMT đấu thầu** — wow nhưng compliance matrix nửa deterministic nửa judgment; audience hẹp (xây dựng).
- **Trợ lý BI "chat với số liệu" / báo cáo quản trị** — answer = narrative, verify không ý nghĩa; và KiCi/KiotViet đã chiếm UX này rẻ hơn.
- **Helpdesk/triage ticket, marketing content** — generic, không riêng VN, không oracle.
- **POS chốt ca** — math recompute được nhưng audience chủ yếu là KiotViet territory và verify thêm ít giá trị (internal ops, không đối tượng cần chứng minh).

## 5. Caveats của benchmark này

- Competitor claims lấy từ help/marketing site hãng — [vendor claim], chưa hands-on verify; có thể bị hype.
- "Top ~15 workflows" là enumeration của tôi dựa trên nghiệp vụ VN phổ biến + khung council repo — có thể thiếu workflow ngành-đặc-thù (xây dựng, sản xuất, giáo dục) [suy luận].
- Grade demo-vs-production là đánh giá định tính từ đọc code, không chạy load test hay field test với user thật.
- Format MISA export mô tả ở §2.1 (xlsx + header có dấu + preamble rows) là [suy luận] từ kiến thức MISA phổ biến + fixture README ghi "parser thật đọc .xlsx" — cần 1 file export thật để chốt mức độ fail chính xác.

## 6. Khuyến nghị hành động (ngoài roadmap)

1. **Fix XML parser theo schema QĐ1450 thật trước khi mời user** — 1 zip XML thật từ TCT là đủ test; hiện tại path XML demo-only. (`xml_parser.py`)
2. **Books: đọc `.xlsx` + alias header có dấu + skip preamble rows** — đây là input chính của kế toán, không phải CSV snake_case. (`books.py`)
3. **Wire `mst_doanh_nghiep` → check buyer MST; `ky` → filter/cảnh báo ngoài kỳ** — context đã thu mà chưa dùng.
4. **Rõ ràng hóa `UNVERIFIED_SOURCE`**: implement tra MST trên tracuunnt.gdt.gov.vn (spec Q7) hoặc xóa khỏi status list — hiện UI dư một status không bao giờ xuất hiện.
5. **Quyết định chiến lược đường input**: chấp nhận "file-export-only, pitch là lớp kiểm chứng độc lập" hay đầu tư connector e-invoice/sao kê. Câu trả lời quyết định "mỏng" là bug tạm thời hay khuyết điểm positioning [suy luận].
