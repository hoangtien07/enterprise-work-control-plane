# Business-stack fork scout — module trên ERP OSS hay app độc lập?

Chuyên gia: domain/business-stack. Nhiệm vụ: survey ERP/doc-pipeline/VN
e-invoice OSS làm base hoặc dependency cho EWCP, và trả lời nghiêm túc câu
hỏi "wedge có nên là module trên ERP OSS không".

**Verdict một câu:** Giữ standalone. Không fork ERP nào làm base — lý do
quyết định là **installed base sai** (khách target dùng MISA/Fast/BRAVO,
không phải Odoo/ERPNext) chứ không chỉ license; nhưng có 3 donor đáng
clone pattern/code: **Odoo CE** (l10n_vn + account_reconcile_model, LGPL),
**invoice2data** (template-per-issuer, MIT), **splink** (fuzzy tier-2,
MIT). VN e-invoice OSS gần như trống — mảng này phải tự viết, và đó là
một phần moat thật.

---

## 1. Bảng license — verify trên repo thật, không đoán

| Repo | License (đã mở file) | Nguồn verify | Stack | Maturity thật |
|---|---|---|---|---|
| frappe/**frappe** (framework) | **MIT** | github.com/frappe/frappe/blob/develop/LICENSE + docs.frappe.io/legal | Python/JS, MariaDB+Redis | 10.9K★, từ 2011, Frappe Cloud production |
| frappe/**erpnext** | **GPL-3.0** | github.com/frappe/erpnext → license.txt (GPL v3 2007) | Python, ~340K+ LOC (13.7MB src) | 39.7K★, từ 2011, hàng nghìn site production |
| odoo/**odoo** (Community) | **LGPL-3.0** | github.com/odoo/odoo/blob/18.0/LICENSE (LGPLv3 verbatim) | Python/JS, ~1.5–2M LOC, Postgres | 54.8K★, 20+ năm, base production lớn nhất nhóm |
| OCA addons (l10n-*, server-tools) | **AGPL-3.0** | github.com/OCA/l10n-italy, OCA/server-tools license | Python | Active, cadence theo release Odoo |
| akaunting/akaunting | **BSL 1.1** — production grant: ≤2 user, ≤1 cty, ≤1000 HĐ, cấm white-label, **cấm "Accounting Service"** | github.com/akaunting/akaunting/LICENSE.txt + akaunting.com/license | PHP/Laravel | 10.2K★, từ 2017 |
| Dolibarr/dolibarr | **GPL-3.0+** | github.com/Dolibarr/dolibarr/COPYRIGHT | PHP | 7.7K★, từ 2004 lineage, module store (DoliStore) |
| metasfresh/metasfresh | **GPL-2.0+** (dự định lên GPL-3) | github.com/metasfresh/metasfresh/LICENSE.md + CONTRIBUTING.md | Java + React | 2.4K★, weekly release từ 2015 |
| nclamvn/**Viet-ERP** | MIT | repo LICENSE | TypeScript/Next.js, tuyên bố 1.4M LOC | 559★ nhưng tạo 2026-03-28, push dừng 2026-04-01 — [suy luận] code sinh hàng loạt, chưa có production user |
| docling-project/**docling** | MIT | repo + arXiv 2501.17887 | Python (core nhẹ, models nặng optional) | 68K★, IBM Research, từ 2024-07 — trẻ nhưng adopt cực nhanh |
| Unstructured-IO/**unstructured** | Apache-2.0 | repo LICENSE.md | Python (+heavy extras) | 15K★, release 0.27.10 2026-09 |
| PaddlePaddle/**PaddleOCR** | Apache-2.0 | repo LICENSE | Python/Paddle | 90K★, từ 2020, PP-OCRv5 (109 ngôn ngữ) |
| invoice-x/**invoice2data** | MIT | repo + pypi | Python | 2.2K★, từ 2015, v1.0.1 (2026-08) — sống lại |
| naiveHobo/**InvoiceNet** | MIT | repo LICENSE | Python/TF | 2.7K★ nhưng 2018, README tự nhận "slightly broken", không pretrained models — **chết** |
| dedupeio/**dedupe** | MIT | repo + pypi | Python | 4.5K★, DataMade, từ 2012 |
| J535D165/**recordlinkage** | BSD-3 | pypi | Python | 1K★, v0.16 2023-07 — hơi cũ |
| moj-analytical-services/**splink** | MIT | repo + IJPDS paper | Python (DuckDB/Spark) | 2.4K★, UK MoJ + NHS England dùng production thật — gov.uk/algorithmic-transparency-records/moj-splink-master-record |
| reconcile-py / recskit / opensyndicate/reconcile | MIT | pypi/github | Python | v0.1.0 năm 2026, 0★ — toys, chỉ chứng minh pattern |
| rezonia/**invoice-processor** | **KHÔNG CÓ LICENSE** (all-rights-reserved) | github API license:null | Go | 12★, tạo 2026-01, single author, đẻ 2 ngày rồi bỏ |
| xinvoice/**vn-tvan** | MIT | github API | TypeScript | 0★, 2026-03 |
| Các repo VN khác (hoadon*, tokhai, invoice-pipeline, addons-public…) | **Không license** hầu hết | github API | Python/C# | 0–26★, homework/RPA — hệ sinh thái nghèo |

---

## 2. Câu hỏi riêng của founder: "build trên ERPNext/Odoo làm app?"

Founder sẽ hỏi vì ERP cho sẵn UI + GL + workflow. Trả lời nghiêm túc theo
3 tầng: license, cover, market-fit.

### 2a. License virality — từng cái một

- **Odoo CE (LGPL-3): HỢP PHÁP RÕ RÀNG cho module proprietary.** Doc chính
  thức: *"You may develop Odoo modules based on the Software and
  distribute them under the license of your choice… (For example: LGPL,
  MIT, or proprietary licenses)"* —
  odoo.com/documentation/master/legal/licenses.html. Đây là điểm Odoo
  thiết kế có chủ đích (Odoo SA tự bán Enterprise modules trên cùng core).
  **Bẫy:** hệ sinh thái OCA là **AGPL-3.0** (server-tools/auditlog, l10n-*
  …) — nhét module OCA vào deployment ship cho khách = AGPL phát tán.
  Và app **Approvals là Enterprise-only** — không có trong Community
  (verify: `gh api odoo/odoo/contents/addons@18.0` không có `approvals*`;
  app store ghi "requires Enterprise"). Approvals bản chất là thứ moat
  của ta phải tự làm (HumanDecision) — vậy thực ra không thiếu.
- **ERPNext (GPL-3): module phụ thuộc ERPNext = nhiễm GPL khi SHIP.**
  Frappe forum + thực hành marketplace: app trên Frappe Cloud marketplace
  gần như toàn GPL (vd. cloud.frappe.io/marketplace — các app trả phí vẫn
  GPL-3). Phân biệt quan trọng: app **chỉ** dùng `frappe` framework (MIT)
  thì license tự chọn; app hook vào DocType/business logic của `erpnext`
  (GPL) = derivative [giả định pháp lý — FSF position, chưa có case law VN].
  Hệ quả: ship module ERPNext cho khách = khách nhận source GPL, được
  redistribute miễn phí → mất quyền bán license proprietary. Đó là vấn đề
  business-model, không phải "không ship được".
- **Akaunting (BSL 1.1): thiết kế để cấm chính mình.** Additional Use
  Grant cấm "Accounting Service" — dịch vụ kế toán cho bên thứ ba — đúng
  lõi business của EWCP. Loại ngay.
- **Dolibarr/Metasfresh (GPL-3/GPL-2):** module mới trong cùng process =
  derivative điển hình; cộng sai stack (PHP/Java). Loại.

### 2b. Cover gì sẵn — và cái giá "đi kèm"

| Nhu cầu | Odoo CE | ERPNext | EWCP hiện tại |
|---|---|---|---|
| UI | Web client đầy đủ | Frappe Desk đầy đủ | Thin UI (demo-council item 3) |
| Authn/SSO | `auth_ldap`, `auth_oauth` (Community, verify addons list) | OAuth/LDAP qua Frappe | Chưa có (P0 tenant-auth trong demo plan) |
| Multi-tenant | Multi-company; DB-per-tenant | Site-per-tenant (bench) | `tenant_id` field (Q4) |
| Approvals | **Enterprise-only** | Workflow engine MIT (`frappe/workflow`) | `HumanDecision` + AWAITING_APPROVAL (đang wire) |
| Audit log | mail tracking; OCA `auditlog` = **AGPL** | Activity/version log MIT | `run_events` journal (cụm B kernel) |
| Scheduling | `ir.cron` | RQ/cron | Không cần |
| Connectors/VN | **l10n_vn (VAS TT200 CoA) + l10n_vn_edi_viettel (SInvoice e-invoice) — LGPL, verify manifest `license: LGPL-3`** | **Không có gì VN**: 0/76 verified CoA là VN | `xml_parser.py` NĐ123 + `books.py` MISA-export |
| Ops on-prem | Postgres + Python + cron worker — nặng nhất nhóm nhưng ops rất phổ biến | MariaDB + Redis + bench — trung bình | uvicorn + SQLite + FileCAS (zero-service) |

### 2c. Market-fit — điểm giết chết phương án module

Khách target theo founder: VBSE dùng **BRAVO**, DN nhỏ dùng **MISA**.
Thị phần SMB VN [secondary source, vendor-adjacent]: MISA ~45%, Fast ~25%,
BRAVO ~10% (vietnamkb.com, vietify.com/blog/misa-vs-fast-vs-bravo-2026).
**Module Odoo/ERPNext chỉ có giá trị với khách đã chạy Odoo/ERPNext** —
mà 3 cái tên khách dùng không phải hai nền tảng đó. Module trên ERP =
đổi sản phẩm thành "Odoo/ERPNext implementation business" — đó là pivot
thị trường, không phải quyết định kỹ thuật.

Hệ quả: phương án "fork platform + ghép moat" **viable về license trên
Odoo CE** (LGPL + proprietary modules OK + sẵn VN e-invoice code) nhưng
**sai installed base**. Nếu founder chủ động pivot target sang DN VN đang
dùng Odoo (FDI, mid-market) thì Odoo-module là đường nhanh nhất để có
UI+GL+workflow — đó là quyết định của founder, evidence ủng hộ đứng yên.

---

## 3. Đánh giá chi tiết từng candidate

### 3.1 ERP bases

**Odoo CE — verdict: DONOR + phương án dự phòng chiến lược, không phải
base hôm nay.**
- Clone được gì: `addons/l10n_vn` (hệ tài khoản TT200 + bank VN + VietQR
  — dữ liệu domain thật, LGPL), `addons/l10n_vn_edi_viettel` (flow submit
  e-invoice lên SInvoice — reference implementation duy nhất của
  "governed write vào hệ hóa đơn VN" trong OSS permissive, khớp spike S5),
  `account_reconcile_model` (engine match rule: `matching_order`,
  `match_amount_min/max`, `past_months_limit`, text-location flags —
  semantics của tiered recon, verify tại
  addons/account/models/account_reconcile_model.py:194-323).
- Fork cost: học ORM/module system + Postgres ops [suy luận: 2–4 tuần
  ramp cho team Python].
- Không chọn làm base vì: installed base (§2c) + 17.5GB repo/monolith +
  vi phạm "zero-service" tinh thần (Postgres + cron workers bắt buộc).

**ERPNext — verdict: reject làm base; Frappe-only vẫn là phương án hợp
lệ cho thin-UI nếu cần framework sẵn.**
- GPL virality (§2a) + zero VN localization (0 VN CoA trong 76 verified,
  `erpnext/regional/` chỉ ~10 nước — verify trên repo) = trả giá license
  mà không được gì về domain.
- Frappe framework (MIT) cho sẵn desk UI + workflow + perms + scheduler —
  nếu ngày nào đó cần "có sẵn admin/UI/auth" thì build trên frappe-thuần
  là đường giữ license sạch. Nhưng hôm nay FastAPI+SQLite đã chạy, mua
  MariaDB/Redis/bench vào box khách = nghịch constraint Q5 [suy luận].

**Akaunting — reject.** BSL cấm đúng business của ta (§2a).

**Dolibarr — reject.** GPL-3+ + PHP; module ecosystem nghèo hơn Odoo.

**Metasfresh — reject.** GPL-2+ + Java (sai stack), 2.4K★, dự án nhỏ.

### 3.2 Invoice/doc pipeline OSS

**docling (MIT) — combine.** IBM Research, MIT, core deps nhẹ
(pydantic/docling-core), heavy models là optional extras. Fit: khi
`pdf_parser.py` (regex alias) fail trên layout chứng từ lạ — debit note,
CI/PKL, packing list — docling cho layout/table structure thay vì regex
đoán. Ràng buộc on-prem: model HF phải vendor kèm (không fetch lúc
runtime) [suy luận từ kiến trúc package]. Là optional backend sau
`parse_pdf_text`, không thay parser hiện tại.

**unstructured (Apache-2.0) — defer.** Cùng vai trò docling nhưng nặng
hơn, general-purpose hơn domain invoice. Nếu docling không đủ mới xét.

**PaddleOCR (Apache-2.0) — combine, pull-based.** Spec 001 ghi OCR là
non-goal — nhưng batch thật 2026-10-02 có 1/11 PDF không text layer
(fixtures/recon/real_anonymized + spec §Fixture status). Scan sẽ xuất
hiện lại ở khách VN [suy luận — hóa đơn scan lưu là phổ biến]. PP-OCRv5
support 109 ngôn ngữ gồm Latin/VN. Pull khi ingest gặp scan-rate đáng kể
trên design partner — đóng vai backend tùy chọn của invoice2data hoặc
trực tiếp.

**invoice2data (MIT) — combine, pattern donor tốt nhất cho ingest.**
Kiến trúc = template YAML/regex per issuer + pluggable text backends
(pdfium default, pdftotext, pdfplumber, OCR). Đây chính là vấn đề của ta:
mỗi nhà phát hành HĐĐT (Bkav, VNPT, Viettel/SInvoice, MISA meInvoice,
FPT, ATCSC…) có layout PDF khác nhau — `pdf_parser.py` hiện gom tất cả
vào alias-lists (src/ewcp/outcomes/invoice_recon/ingest/pdf_parser.py:51-92)
sẽ không scale theo số issuer. Clone **pattern template-per-issuer**
(hoặc dùng lib trực tiếp với template VN tự viết — templates sẵn có là
EU/US nên dù sao cũng phải viết VN templates). MIT, v1.0.1 2026-08 — sống.

**InvoiceNet — reject.** Tự nhận broken, không pretrained models, 2018.

**dedupe (MIT) — combine khi có nhu cầu entity-resolution.** Active-
learning dedup cho danh mục NCC (cùng NCC viết nhiều cách trong sổ) —
không phải recon hiện tại mà là data-quality cho ingest. Pull sau.

**recordlinkage (BSD-3) vs splink (MIT) — chọn splink.** splink:
Fellegi-Sunter probabilistic, explainable weights, NHS/MoJ production,
v5.0.0 2026-09 active, MIT. Fit: tier-2 candidate scoring của recon
(match.py hiện tier khóa deterministic — splink cho trường hợp key không
khớp chính xác: tên NCC lệch, số HĐ thiếu ký tự). recordlinkage stale
(2023-07). Spec hiện deterministic — giữ là pull-based khi recall thật
đòi [giả định: tier-1/2 deterministic đủ cho số lượng ~nghìn HĐ/kỳ].

**reconcile-py / recskit / opensyndicate/reconcile — reference only.**
Cả 3 đều v0.1.0, 0–vài ★, 2026 — chứng minh pattern "deterministic,
explainable recon" tồn tại trong OSS nhưng không đủ mature để dep vào.
Có giá trị: **đối chiếu design** — gates/grades của reconcile-py giống
hệt tiered matching của `recon/match.py` → đọc làm cross-check.

### 3.3 VN e-invoice — mảng OSS gần như trống (và đó là cơ hội)

- **Parser XML NĐ123 (DLHDon): không có OSS mature.** Code search
  `DLHDon` trên GitHub: toàn homework/RPA/C# deserialize (SISMAC, EIMS,
  API_TracuuHD — 0–vài ★, không license). `xml_parser.py` hiện tại
  (src/ewcp/outcomes/invoice_recon/ingest/xml_parser.py) đã parse đúng
  shape `DLHDon/TTChung/NBan/NMua/TToan` — **không cần donor, code này
  chính là phần của moat domain**.
- `rezonia/invoice-processor` (Go, 12★, **không license**): concept hay —
  provider adapters (TCT/VNPT/MISA/Viettel/FPT) + XMLDSig verify với VN
  CA trust store + hybrid extraction pipeline (template → OCR+LLM → LLM
  vision). **Không dùng được code** (no license = all rights reserved)
  nhưng **clone shape**: `provider adapter` + `signature verify` +
  `confidence-tiered extraction` là thiết kế đúng cho ingest VN nhiều
  issuer [suy luận từ README].
- `xinvoice/vn-tvan` (MIT, TS, 0★): JSON→XML cho TVAN/GDT message
  format — chiều NGƯỢC (submit hóa đơn lên GDT), chưa cần; biết là có.
- `yeshan-jun/xml-viewer-thue` (MIT, JS, 0★): viewer trình duyệt đọc XML
  hóa đơn/tờ khai — pattern hiển thị, không phải lib.
- **TCT tracuu endpoint** (`tracuuhoadon.gdt.gov.vn`): cộng đồng dùng để
  tra hóa đơn + MST (repo TranHoangAnhTuan, tool befaint — closed
  freeware). **Không có API contract chính thức** → đúng quyết định Q7
  của founder: RISKY_SUPPLIER ship với `UNVERIFIED_SOURCE` tier, ghi nợ,
  không fake verify. [vendor claim ngược: endpoint tồn tại thật nhưng
  SLA = 0].
- **MISA connector:** MISA có **Open API chính thức**
  (developer.misa.vn, actdocs.misa.vn ��� `actopen`: OAuth2 app_id +
  access_code + token, `get_dictionary`, `save` voucher, callback).
  Đây là **write-back surface hợp pháp duy nhất** cho "ghi ngược vào sổ
  khách" khi spec cho phép (hiện spec 001 non-goal) — không cần OSS
  connector, REST trực tiếp qua capability-gated egress sau. Fast: không
  có public API surface → ingest qua file export như `books.py` là đường
  thực tế [suy luận — Fast desktop không expose REST chuẩn].
- **Viet-ERP (nclamvn, MIT):** 1.4M LOC TS tuyên bố VAS/TT200/NĐ123 —
  nhưng tạo+pđầy trong ~4 ngày, 559★ [suy luận: code sinh AI, chưa
  production]. Chỉ đáng đọc domain-vocab, không dep.

---

## 4. Trả lời thẳng thách thức của founder

Founder thách: "governed-execution/verification có sẵn trong OSS nào
không" — trong phạm vi business-stack của report này:

- **Recon engine: có sẵn pattern, không có drop-in.** Odoo
  `account_reconcile_model` (LGPL) là implementation production-grade
  của tiered matching — nhưng nó reconcile bank-statement vs journal
  item trong ORM Odoo; không tách được thành lib (đúng câu hỏi fork-cost).
  Kết luận: **clone semantics, không clone code** — khớp Q12-resolved.
- **Invoice extraction: có sẵn** (invoice2data MIT, docling MIT,
  PaddleOCR Apache) — nhưng **không có template VN**; phần VN-specific
  (NĐ123 XML, layout 5 issuer VN, MST rules, tiền VN `parse_vn_number`)
  vẫn phải tự viết — và đã viết trong `ingest/`.
- **E-invoice VN: gần như trống OSS** → tự viết là moat, không phải
  lựa chọn.
- **ERP-module thay app:** license-viable chỉ trên Odoo CE, nhưng
  installed-base-viable với **không cái nào** — target chạy MISA/Fast/
  BRAVO. Đúng nghĩa "không vẽ lại bánh xe" = dùng MISA AMIS Open API +
  file export làm integration surface, chứ không phải thay bánh xe của
  khách bằng ERP khác.

---

## 5. clone_list / combine_list / reject_list

**clone_list** (repo → clone gì → vì sao):
1. `odoo/odoo` (LGPL) → `addons/l10n_vn` (VAS/TT200 CoA data),
   `l10n_vn_edi_viettel` (EDI flow), `account_reconcile_model` (rule
   semantics) → donor pattern+data duy nhất cho VN accounting trong OSS
   permissive; phục vụ spike S5.
2. `invoice-x/invoice2data` (MIT) → pattern template-per-issuer (YAML) +
   pluggable backend → scale ingest theo số issuer HĐĐT VN.
3. `moj-analytical-services/splink` (MIT) → Fellegi-Sunter scoring cho
   recon tier-2 khi deterministic miss → explainable, production-proven.
4. `docling-project/docling` (MIT) → layout/table extraction cho
   SUPPORTING_DOC + invoice layout lạ → optional backend, vendor models.
5. `PaddlePaddle/PaddleOCR` (Apache-2.0) → OCR backend khi khách upload
   scan (đã gặp 1/11 trong batch thật) → pull-based.
6. `rezonia/invoice-processor` (**no license — shape only**) → clone
   *kiến trúc* provider-adapter + XMLDSig verify VN CA + confidence
   pipeline → tự viết, không copy code.
7. `dedupeio/dedupe` (MIT) → supplier-entity dedup → pull khi ingest
   nhiều nguồn NCC.
8. `frappe/frappe` (MIT) → DocType/Workflow/perm model → reference cho
   thin-UI + admin nếu sau này cần framework sẵn mà vẫn license-sạch.

**combine_list**:
- `parse_pdf_text` (hiện tại) + invoice2data template system → ingest
  multi-issuer.
- Deterministic tiers (hiện tại) + splink scoring → tier-2 recall.
- pypdf text-layer (hiện tại) + docling + paddleocr (optional) → cover
  layout lạ + scan.
- MISA AMIS Open API (REST chính thức, non-OSS) + books.py CSV export →
  đường vào/ra sổ MISA duy nhất khả thi.
- Odoo CE + outcome-pack-như-module → **chỉ** nếu founder pivot target
  sang DN-dùng-Odoo (ghi rõ là decision surface, không tự chọn).

**reject_list**:
- `akaunting/akaunting` — BSL cấm "Accounting Service" = cấm business ta.
- `Dolibarr/dolibarr` — GPL-3+ + PHP.
- `metasfresh/metasfresh` — GPL-2+ + Java.
- `frappe/erpnext` làm base — GPL-3 + zero VN localization; Frappe-only
  giữ ở combine.
- `naiveHobo/InvoiceNet` — broken/dead, không models.
- `J535D165/recordlinkage` — stale 2023, splink strictly better.
- `Unstructured-IO/unstructured` — không sai nhưng redundant với docling,
  nặng hơn — defer.
- `rezonia/invoice-processor` code — không license = không dùng được.
- Mọi repo VN không license (tokhai, invoice-pipeline, addons-public,
  hoadon*) — xem để học format, không copy.
- OCA modules (auditlog, l10n-*) — AGPL-3: đọc tham khảo, cấm ship trong
  deployment proprietary.
- `nclamvn/Viet-ERP` — MIT nhưng unproven (1.4M LOC/4 ngày), reference
  vocab only.
- reconcile-py / recskit / opensyndicate/reconcile — v0.1.0 toys.

## 6. Risks

1. **GPL-derivative cho ERPNext module là judgment call pháp lý** —
   verdict conservative (coi như nhiễm khi hook erpnext) theo FSF
   position; nếu founder vẫn muốn ERPNext path → cần luật sư VN xác
   nhận, không phải quyết bằng forum.
2. **AGPL contamination qua OCA** nếu chọn đường Odoo — phải whitelist
   module LGPL-core only; `auditlog` kiểu OCA phải tự viết.
3. **TCT tracuu endpoint không chính thức** — đổi giao diện bất cứ lúc
   nào; đã giảm rủi ro bằng Q7 UNVERIFIED_SOURCE.
4. **MISA Open API phụ thuộc partner approval** (app_id do MISA cấp) —
   risk vendor-gate; file-export path (books.py) là fallback sẵn có.
5. **VN e-invoice format NĐ123 có thể đổi** (đã từng đổi 78/2021→123/
   2020→draft mới) — parser adapter-per-version nhẹ hơn một schema cứng.
6. **Docling/PaddleOCR nặng** cho box khách non-IT — vendor models +
   pin version bắt buộc; nếu không giữ spec non-goal OCR.
7. **Nghịch lý maturity:** founder muốn "ổn định, trưởng thành, copy
   thoải mái" — nhưng domain VN (NĐ123, MISA, TT200, tracuu) **không có
   phần mature nào để copy**; copy được là generic layers (extract, fuzzy
   match, template system), phần moat domain bắt buộc custom. Đây là
   điểm phải nói thẳng với founder — "ổn định" đạt được bằng dep MIT/
   Apache mature cho phần generic, không bằng fork ERP.
