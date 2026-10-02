# Real anonymized fixtures — batch chứng từ thật (đã ẩn danh)

Nguồn: founder attachment `108190571640 Ningbo.zip` (2026-10-02) — hồ sơ
thanh toán/chứng từ của một lô hàng nhập: hóa đơn GTGT PDF (bản thể hiện
HĐĐT), debit note, commercial invoice + packing list ngoại tệ, HAWB
manifest, tờ khai hải quan, hồ sơ thanh toán vận chuyển + chi hộ.

- **10/11 PDF có text layer** → extract được không cần OCR (`*.txt` ở đây).
- `z777…pdf` = scan, không text layer → bỏ qua (đúng non-goal "không OCR").

## Ẩn danh

`scripts/anonymize_real_docs.py` (path hiện hard-code thư mục extract —
set `SRC` trước khi chạy lại): thay MST/tên tổ chức/người/địa chỉ/số tài
khoản/số chứng từ/ngày/số tiền bằng giá trị mẫu deterministic; giữ nguyên
layout + field labels (thứ parser cần). Leak-check cuối script fail nếu
token thật nào xuất hiện trong cả raw input lẫn output.

`_manifest.json` maps tên file gốc → fixture + sha256 prefix của bản ẩn
danh (traceability, không phải data).

## Loại chứng từ (dùng cho doc-type classifier)

| file | loại | vào recon? |
|---|---|---|
| `00007870.txt` | Hóa đơn GTGT (dịch vụ vận tải) | có |
| `63947.txt` | Hóa đơn GTGT (dịch vụ hàng không) | có |
| `DEBIT.txt` | Debit note (phí dịch vụ + chi hộ, ref HĐ) | có (như invoice) |
| `Hồ_Sơ_TT_…txt` | Hồ sơ thanh toán (17 trang, chứa bản sao DEBIT) | trừ DEBIT trong |
| `ANA26040150.txt` | Arrival notice | supporting doc |
| `CI_空运.txt` | Commercial invoice ngoại tệ (USD, NCC TQ) | supporting doc* |
| `PKL_空运.txt` | Packing list | supporting doc |
| `HVWH26041037_HAWB_MANIFEST.txt` | Air waybill manifest | supporting doc |
| `ToKhaiHQ7N_…txt` | Tờ khai hải quan | supporting doc |

\* CI ngoại tệ có thể đưa vào recon sau — cần rule tỷ giá; M-0 giữ
supporting.
