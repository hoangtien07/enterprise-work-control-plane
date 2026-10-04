# fixtures/recon — synthetic, anonymized by construction

Tất cả MST, tên công ty, số tiền, số hóa đơn đều **bịa** — không lấy từ dữ
liệu khách thật (AGENTS.md: fixture phải ẩn danh trước khi vào repo).

Layout:
- `invoices/*.xml` — hóa đơn điện tử xấp xỉ format NĐ123 (chưa validate trên
  file thật — debt: format đúng của cổng thuế/TCT cần file thật ẩn danh).
- `books/misa_export.csv` — mô phỏng sổ mua vào export MISA (CSV thay Excel để
  diff được; parser thật đọc .xlsx).
- `golden.json` — đáp án trạng thái kỳ vọng per dòng cho mutation/AC tests.

Cases phủ: MATCHED, MISSING_BOOK (có hóa đơn, chưa hạch toán),
MISSING_INVOICE (bút toán không hóa đơn), DUPLICATE (2 bút toán cùng khóa),
AMOUNT_MISMATCH (lệch tiền), NEEDS_REVIEW (candidate match — tiền khớp, ngày
lệch trong cửa sổ).
