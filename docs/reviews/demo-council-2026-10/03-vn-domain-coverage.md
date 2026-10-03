# Báo cáo: Phủ sóng nghiệp vụ cho demo execution agent tại Việt Nam

Mục tiêu: chọn các domain nghiệp vụ khiến demo trông "rộng + sâu" với khách đánh giá SMB/doanh nghiệp VN, đồng thời mỗi domain phải có **output kiểm chứng được** (validator-friendly — phù hợp mô hình VerificationManifest/sealed result của OCP/EWCP) và **dữ liệu mẫu kiếm được**.

## 1. Taxonomy nghiệp vụ từ các nền tảng trưởng thành

Quét qua 5 nguồn cho thấy các ERP/automation trưởng thành hội tụ quanh ~10 cụm nghiệp vụ:

- **Odoo** (~46 core apps, odoo.com/page/all-apps): Website/eCommerce; Sales (CRM, Sales, POS, Subscriptions, Rental); Finance (Accounting, Invoicing, Expenses, Documents, Sign); Inventory&Mfg (Inventory, Manufacturing, PLM, Purchase, Maintenance, Quality); HR (Employees, Recruitment, Time Off, Appraisals, Fleet); Marketing (automation/email/SMS/social/events/survey); Services (Project, Timesheet, Field Service, Helpdesk, Planning, Appointments).
- **ERPNext** (docs.erpnext.com): Accounts, Selling, Buying, Stock, CRM, HR & Payroll (leave, attendance, salary, recruitment), Projects, Manufacturing, Quality, Asset, Support, Subcontracting.
- **n8n templates** (~8.700 templates, 25 category theo awesome-n8n-templates): nghiêng nặng về AI (RAG, summarization, chatbot, wiki nội bộ), phần nghiệp vụ nằm ở Sales, Marketing, Finance/Accounting, HR, Support, IT/SecOps, Docs, Analytics.
- **Camunda blueprints** (marketplace.camunda.com): process application gồm BPMN + DMN + form — onboarding khách hàng, xử lý tranh chấp thẻ, phê duyệt chi phí, order fulfillment; ít về mặt số nhưng rất mạnh về "quy trình có gate phê duyệt".
- **Zoho Creator** (~500 prebuilt apps): asset mgmt, MRP, vendor mgmt, logistics, leave/attendance, visitor mgmt, order mgmt, inventory, helpdesk, property/construction/education — chứng tỏ SMB cần nhiều "app nghiệp vụ nhỏ" hơn là một ERP monolith.

Suy ra: khung phủ sóng "rộng" cho demo = **Kế toán–Tài chính–Thuế · Mua hàng–Kho–Bán hàng · Nhân sự–Tiền lương · Hành chính–Pháp chế–Văn thư · Ngành đặc thù (đấu thầu, hải quan, chứng khoán, bán lẻ)**.

## 2. Bảng nghiệp vụ (validator → dữ liệu mẫu → điểm wow)

Điểm wow (1–5): mức ấn tượng với người đánh giá DN Việt = pain phổ biến × mức "đúng chuẩn VN" × tính trực quan của kết quả.

| # | Nghiệp vụ | Output kiểm chứng được (validator) | Dữ liệu mẫu public? | Wow scenario | Wow |
|---|-----------|-----------------------------------|--------------------|--------------|:---:|
| 1 | **Đối soát ngân hàng** | Tỷ lệ khớp giao dịch vs golden set; danh sách chênh lệch/giao dịch treo/trùng — deterministic 100% | Sao kê Excel/PDF mọi nhà băng (VCB, TCB, MB...); converter sang MT940/CAMT.053 tồn tại sẵn; synthetic dễ | 500 giao dịch sao kê vs sổ kế toán → đối soát xong trong phút, flag đúng giao dịch lệch/trùng đã seed | 5 |
| 2 | **Hóa đơn điện tử** (NĐ123/2020 Đ.12, TT78/2021, QĐ1450/QĐ-TCT; sửa đổi NĐ70/2025, NĐ254/2026, TT32/2025) | XML đúng format TCT + checksum MST + số học tiền/thuế; đối chiếu MST người bán trên tracuunnt.gdt.gov.vn | Spec XML công bố bởi Cục Thuế; file XML mẫu lấy từ demo/vendor; ảnh hóa đơn: corpus MC-OCR 2021 (Kaggle, tiếng Việt) | Ảnh/PDF hóa đơn → XML hợp lệ + cảnh báo "MST người bán đã ngừng hoạt động" qua tra cứu thật | 5 |
| 3 | **Kê khai thuế TCT** (tờ khai 01/GTGT, 03/TNDN, 02/QTT-TNCN, lệ phí môn bài) | XML tờ khai HTKK: công thức chỉ tiêu, cộng ngang/dọc, kỳ kê khai — check được offline | Mẫu tờ khai + spec công khai trên gdt.gov.vn; repo mirror github.com/thuedientu/htkk | Bảng kê hóa đơn mua vào/bán ra → tờ khai 01/GTGT hoàn chỉnh sẵn nộp thuedientu/dichvucong.gdt.gov.vn | 4 |
| 4 | **Chứng từ → BCTC** (TT99/2025/TT-BTC thay TT200 từ 01/01/2026; mẫu B01-DN, B02-DN) | Bút toán kép cân Nợ=Có; B01: TS = NP + VCSH; cross-foot mã số — validator mạnh | Corpus BCTC thật: TiniX AI trên HuggingFace ~18.231 BCTC VN 2015–2025 (PDF + OCR); GL synthetic | Chứng từ/sổ chi tiết → bút toán + B01/B02 cân đúng; hoặc phát hiện sai trong BCTC thật đã công bố | 5 |
| 5 | **Chấm công → tính lương → BHXH** (PIT: Luật TNCN 2025 — 5 bậc 5–35%, giảm trừ 15,5tr/6,2tr, NĐ253/2026; BHXH: Luật BHXH 2024 từ 01/7/2025; mẫu D02-TS, TK1-TS, TK3-TS) | Toàn bộ số học deterministic: khấu trừ 10,5% NLĐ, trần đóng = 20× mức tham chiếu, lũy tiến từng phần; form Excel/Word theo mẫu | Bảng chấm công synthetic; tỷ lệ & biểu thuế công khai; mẫu biểu BHXH public | Chấm công → bảng lương + phiếu lương từng người + file D02-TS — một WorkRun đóng trọn quy trình payroll | 5 |
| 6 | **3-way match mua hàng** (PO – phiếu nhập kho – hóa đơn NCC) | Match accuracy trên bộ giao dịch đã seed lệch/trùng/vượt PO — seeded anomaly = golden rõ ràng | Synthetic dễ; mô tả nghiệp vụ chuẩn từ Odoo Purchase/ERPNext Buying | Phát hiện hóa đơn trùng, giá vượt PO, nhập thiếu — "agent bắt được gian lận mua hàng" | 4 |
| 7 | **Kho: kiểm kê & XNT** | Cân kho (tồn đầu + nhập − xuất = tồn cuối); báo cáo chênh lệch kiểm kê, dead stock/ABC | Synthetic; template XNT phổ biến | Phát hiện lệch kho + gợi ý điều chuyển/đặt hàng lại | 4 |
| 8 | **Hợp đồng lao động / pháp chế** (Đ.21 BLLĐ 2019 + TT10/2020 + NĐ145/2020) | Checklist điều khoản bắt buộc có/không; flag điều khoản trái luật (ví dụ bồi thường vượt trần) — semi-deterministic | Mẫu HĐLĐ công khai; tự tạo bản thiếu điều khoản để đo recall | Review 30 HĐLĐ/NDA → danh sách thiếu điều khoản bắt buộc + điều khoản rủi ro | 4 |
| 9 | **Đấu thầu: phân tích HSMT** (Luật Đấu thầu 2023, NĐ24/2024, TT06/2024/TT-BKHĐT) | Ma trận tuân thủ: trích xuất yêu cầu → checklist có/đạt/không đạt; so trên mẫu công khai | **Thật & phong phú**: HSMT/E-HSMT download công khai trên muasamcong.mpi.gov.vn | Đọc HSMT 200 trang → bảng yêu cầu năng lực/kinh nghiệm/hồ sơ + điểm rủi ro loại thầu — cực wow cho DN xây dựng/cung cấp | 4 |
| 10 | **Khấu hao TSCĐ / quản lý tài sản** (khung TT45/2013) | Lịch khấu hao theo khung năm khấu hao; phân bổ theo tháng — deterministic | Synthetic sổ TSCĐ | Nguyên giá + ngày đưa vào sử dụng → lịch khấu hao + bút toán phân bổ, kiểm soát sai khung | 3 |
| 11 | **Tra cứu MST & rà soát đối tác** | Kết quả lookup trên tracuunnt.gdt.gov.vn / dangkykinhdoanh.gov.vn là deterministic (tồn tại, trạng thái, địa chỉ) | Cổng tra cứu quốc gia public (thông tin cơ bản miễn phí) | Rà soát 200 NCC/khách hàng → flag MST ngừng hoạt động, sai tên, trùng địa chỉ trước khi ký HĐ | 3 |
| 12 | **Văn thư / thể thức hành chính** (NĐ30/2020) | Cực mạnh & deterministic: font Times New Roman, cỡ chữ, lề 30–35mm trái, Quốc hiệu–Tiêu ngữ, vị trí ô, số ký hiệu — đo được trên docx | Phụ lục I NĐ30 công khai; mẫu công văn/quyết định dồi dào | Soạn công văn/quyết định đúng thể thức + auto-check vi phạm trình bày — "khác biệt VN" rõ | 3 |
| 13 | **Báo cáo quản trị / dòng tiền** | Nhất quán số liệu với sổ cái; dự báo dòng tiền có ground truth yếu hơn | Synthetic GL; BCTC public | Báo cáo tuần cho Sếp: doanh thu, công nợ quá hạn, dòng tiền — wow quản trị nhưng validator mềm | 3 |
| 14 | **CRM / pipeline bán hàng** | Báo cáo funnel, conversion rate — check được số học; forecast yếu | HubSpot/public CRM sample data | Lead → báo giá → đơn hàng → hóa đơn một mạch; phân tích pipeline | 3 |
| 15 | **XNK – Hải quan** (VNACCS; chỉ tiêu tờ khai Phụ lục II TT38/2015 sđb TT39/2018) | Mã HS tra trên biểu thuế public (vntr.moit.gov.vn); tính thuế NK + GTGT hàng nhập | Biểu thuế tra cứu công khai; mẫu chỉ tiêu tờ khai public | Mô tả hàng hóa → gợi ý mã HS + ước tính thuế; kiểm tra chỉ tiêu tờ khai | 3 |
| 16 | **Chứng khoán back-office** (VSDC QĐ48/2024, QĐ109/2022: bù trừ đa phương, T+2 cổ phiếu/T+1 TPDN, đối chiếu T+1) | Đối chiếu khớp lệnh vs thông báo bù trừ; tính tiền/CK phải trả — deterministic | Market data public; file đối chiếu synthetic theo format CTCK | End-of-day recon: phát hiện lệch tiền/CK trước giờ xác nhận 14h30 T+1 — wow cho CTCK ngân hàng nhưng audience hẹp | 3 |
| 17 | **POS / chốt ca bán lẻ–F&B** | Z-report math: doanh thu theo kênh, tiền mặt cặn, chênh lệch — deterministic | Synthetic dễ | Chốt ca tự động + phát hiện lệch tiền/thu ngân — đúng pain hàng triệu tiểu thương | 3 |
| 18 | **Sản xuất – MRP/BOM** | BOM explosion, danh sách thiếu nguyên liệu — deterministic | Synthetic BOM | Đơn hàng → nhu cầu vật tư + cảnh báo thiếu hụt | 3 |
| 19 | **Tuyển dụng – sàng lọc CV** | Yếu: không có ground truth; chỉ check được reproducibility/format JD | Public resume dataset (Kaggle), JD công khai | 200 CV → shortlist kèm lý do — wow trực quan nhưng validator yếu + rủi ro bias | 2 |
| 20 | **Helpdesk / hỗ trợ – phân loại ticket** | Routing/classification accuracy trên corpus đã gán nhãn | Public IT ticket datasets | Auto-triage ticket → đúng phòng ban + draft trả lời — generic, không riêng VN | 2 |

## 3. Khuyến nghị: 5 pack đầu tiên

Tiêu chí xếp hạng: điểm wow ÷ effort (data có sẵn + validator dễ build + độ rộng audience).

| Thứ tự | Pack | Wow | Effort | Lý do chọn |
|:---:|------|:---:|:---:|------------|
| 1 | **Đối soát ngân hàng** | 5 | Thấp | Pain phổ cập nhất (mọi DN đều đối soát thủ công); validator deterministic hoàn hảo; data synthetic + format thật dễ có; demo "2 phút thay 2 ngày" |
| 2 | **Chấm công → lương → BHXH** | 5 | Trung bình | Chuỗi end-to-end dài nhất, cho thấy agent "làm trọn quy trình"; toàn bộ số học có oracle chính thức (biểu thuế 5 bậc 2026, tỷ lệ bảo hiểm 01/7/2025) — và là tin tức nóng, evaluator sẽ check "mới nhất chưa" |
| 3 | **Hóa đơn điện tử** | 5 | Trung bình | Domain "riêng VN" mạnh nhất; validator hai lớp: schema XML (QĐ1450) + tra cứu MST thật trên cổng TCT → sealed result có đối chứng bên ngoài, không chỉ self-check |
| 4 | **Chứng từ → BCTC (B01/B02, TT99/2025)** | 5 | Trung–cao | Wow cao nhất với CFO/kế toán trưởng; corpus BCTC thật (TiniX, 18k file) làm regression corpus sẵn có; nên tách thành 2 pack: "sổ sách & cân đối" trước, "BCTC đầy đủ" sau |
| 5 | **3-way match mua hàng** | 4 | Thấp–trung | Effort thấp, kết quả kịch tính ("bắt gian lận/sai sót tiền thật"); bù phủ sóng mảng mua hàng–kho mà 4 pack trên chưa chạm |

**Ghi chú xếp hạng:**
- **Đấu thầu (#9)** là ứng viên thay thế cho pack 5 nếu audience demo nghiêng về xây dựng/cung cấp dịch vụ cho nhà nước — HSMT thật tải miễn phí, wow factor rất cao, nhưng evaluator SMB phổ thông ít cảm nhận.
- **Văn thư NĐ30 (#12)**: effort thấp nhất toàn bảng, validator gần như "free" — đáng làm như pack phụ thứ 6 nếu muốn khoe "khác biệt VN" với cơ quan/trường học.
- **Tránh làm sớm**: sàng lọc CV (#19) và helpdesk triage (#20) — validator yếu, không riêng VN, dễ bị bắt bẻ về bias/ground truth khi demo với khách khó tính.

## 4. Caveats / rủi ro cần kiểm chứng trước khi build

- [vendor claim] Bài chukysoeasy khẳng định "từ 01/01/2026 chỉ chấp nhận tờ khai XML" và hồ sơ từ 01/07/2025 nộp qua dichvucong.gdt.gov.vn — cần đối chiếu văn bản gdt.gov.vn chính thức trước khi viết validator cho pack thuế.
- Format XML hóa đơn: spec đầy đủ trong QĐ1450/QĐ-TCT và cập nhật TT32/2025; cần tải file chuẩn từ Cục Thuế chứ không dựa vào blog kế toán.
- Corpus TiniX 194GB — chỉ cần subset vài trăm file; kiểm tra license/nhiễu OCR trước khi chốt làm golden.
- BHXH: mẫu D02-TS (không phải D02-LT cũ) theo quy định nộp qua VssID/dịch vụ e-BHXH; tỷ lệ đóng thay đổi 01/7/2025 — pin version biểu tính trong pack.
- Chứng khoán back-office: chu kỳ thanh toán đang chuyển (T+2 → có lộ trình rút ngắn), validator phải tham chiếu QĐ48/2024 hiện hành.

## 5. Kết luận ngắn

Với evaluator VN, "rộng" đến từ khung ERP chuẩn (Odoo/ERPNext coverage), nhưng "sâu" và "wow" chỉ đến từ **nghiệp vụ đặc thù VN có oracle kiểm chứng ngoài đời**: sao kê ngân hàng khớp hay không khớp, tờ khai/ XML hóa đơn có pass format TCT không, bảng lương có đúng biểu 2026 không, B01 có cân không. Năm pack đề xuất (đối soát ngân hàng → payroll/BHXH → hóa đơn điện tử → BCTC → 3-way match) phủ Finance–HR–Procurement, đều có sealed output, và mỗi pack đều demo được dưới 5 phút.
