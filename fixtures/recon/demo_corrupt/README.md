# fixtures/recon/demo_corrupt — demo "hệ thống tự xử lý lỗi"

Bộ dữ liệu này giống `fixtures/recon` (5 hóa đơn + sổ MISA) **cộng 1 file
hóa đơn cố ý hỏng** (`invoices/inv_corrupt_006.xml` — cắt giữa chừng,
không parse được).

Dùng để demo error-depth: 1 file hỏng trong zip **không giết run** —
kernel quarantine nó vào `ingest_errors` và hỏi lại người dùng
(`option_choice`: tiếp tục bỏ qua file hỏng / bổ sung bản đúng).

## Cách dựng zip demo

```bash
cd fixtures/recon/demo_corrupt
zip -j /tmp/invoices_corrupt.zip invoices/*.xml
```

- Upload `/tmp/invoices_corrupt.zip` làm "Zip hóa đơn" + `misa_export.csv`
  làm "Sổ kế toán" → run đi tiếp, card hỏi phương án cho file lỗi.
- Chọn "tiếp tục" → run hoàn tất với `ingest_errors` ghi file hỏng —
  kết quả niêm phong vẫn trung thực (file hỏng được khai báo, không giả
  vờ đọc được).
