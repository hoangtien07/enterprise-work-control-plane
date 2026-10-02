"""Extract real PDF texts -> anonymize -> fixture .txt files.

Anonymization: deterministic substitution of MST, company names, person
names, amounts, invoice/doc numbers, dates, addresses, phones, bank
accounts, flight/HAWB/customs numbers. Structure and field labels kept
verbatim — parsers test against real layout, never real data.
"""
import glob
import json
import os
import re
import hashlib
from pypdf import PdfReader

SRC = sorted(glob.glob('<ZIP_EXTRACT_DIR>/*.pdf'))
OUT = '/home/ubuntu/repos/enterprise-work-control-plane/fixtures/recon/real_anonymized'
os.makedirs(OUT, exist_ok=True)

# --- deterministic fake generators -----------------------------------------
def fake_mst(real: str) -> str:
    d = int(hashlib.sha256(real.encode()).hexdigest(), 16)
    return f"09{d % 10**8:08d}"

def fake_money(real: str) -> str:
    # keep separator style, scramble digits but keep magnitude bucket
    h = int(hashlib.sha256(real.encode()).hexdigest(), 16) % 7 + 3
    digits = re.sub(r"\D", "", real)
    if not digits:
        return real
    val = int(digits)
    val = (val // 1000 * 1000) + (h * 137 % 900) * 1000
    return re.sub(r"[\d.,]+", lambda m: f"{val:,}".replace(",", m.group(0)[-3] if len(m.group(0)) > 1 else ","), real, count=1)

REAL = {
    # company names
    "CÔNG TY TNHH CÔNG NGHIỆP BẢO TIÊN": "CÔNG TY TNHH SẢN XUẤT MẪU X",
    "CONG TY TNHH CONG NGHIEP BAO TIEN": "CONG TY TNHH SAN XUAT MAU X",
    "BAOTIEN INDUSTRIAL CO.LTD": "MAUX INDUSTRIAL CO.LTD",
    "CÔNG TY TNHH TIẾP VẬN TOÀN CẦU HẢI ĐĂNG": "CÔNG TY TNHH VẬN TẢI MẪU A",
    "HAI DANG GLOBAL LOGISTICS COMPANY LIMITED": "MAU A LOGISTICS COMPANY LIMITED",
    "CÔNG TY CỔ PHẦN DỊCH VỤ HÀNG HÓA HÀNG KHÔNG VIỆT NAM": "CÔNG TY CP DỊCH VỤ MẪU B",
    "NINGBO MEIDE INDUSTRIAL TECHNOLOGY CO.,LTD": "SHANGHAI SAMPLE TECHNOLOGY CO.,LTD",
    "SHEN ZHEN HARVEST INT'L FREIGHT CO.,LTD": "SHENZHEN SAMPLE FREIGHT CO.,LTD",
    # people
    "Nguyễn Kim Khánh": "Nguyễn Văn Mẫu",
    "Ms.Xuan": "Ms.Sample",
    # identifiers
    "0201311125": "0912345601", "0109451201": "0912345602",
    "0106825508": "0912345603", "108190571640": "0912345604",
    "0037CCAA5BA7D94FF9B1CFDAC19F89309E": "0011AABB22CC33DD44EE55FF66778899AA",
    "HVWH26041037": "SAMP26040001", "11205218566": "99900001111",
    "112-05218566": "999-00001111", "HINV260502987": "HINV260500001",
    "CI-0420-BT": "CI-0000-SX", "CI-0420": "CI-0000", "CK287": "XX999",
    "ANA26040150": "SMP26040001", "05218566": "00001111",
    "63947": "70001", "00007870": "00007001",
    "1018172029": "9990000001", "1018172150": "9990000002",
    "02432076996": "0990000001", "989961256": "990000002",
    # addresses
    "Số 86 phố Trần Tử Bình, phường Nghĩa Đô, Thành phố Hà Nội, Việt Nam":
        "Số 1 phố Mẫu, phường Mẫu, Thành phố Mẫu, Việt Nam",
    "Cụm Công nghiệp Kênh Giang, Phường Lưu Kiếm, TP Hải Phòng, Việt Nam":
        "Khu CN Mẫu, Phường Mẫu, TP Mẫu, Việt Nam",
    "CUM CONG NGHIEP KENH GIANG, PHUONG LUU KIEM, THANH PHO HAI PHONG, VIET NAM":
        "KHU CN MAU, PHUONG MAU, TP MAU, VIET NAM",
    "Kenh Giang Industrial Zone , Luu Kiem ward, Hai Phong City, VietNam":
        "Mau Industrial Zone, Mau ward, Mau City, VietNam",
    "Rm 1001-5,No.218 Dieyuan Road,Shounan Street, Yinzhou Dist.,Ningbo City，China":
        "Rm 1,No.1 Sample Road,Sample Dist.,Shanghai City,China",
    "RM 1001-5,NO.218 DIEYUAN ROAD,SHOUNAN STREET,YINZHOU DIST.,NINGBO CITY,CHINA":
        "RM 1,NO.1 SAMPLE ROAD,SAMPLE DIST.,SHANGHAI CITY,CHINA",
    "Cảng hàng không Quốc tế Nội Bài, Xã Nội Bài, Thành phố Hà Nội, Việt Nam":
        "Sân bay Mẫu, Xã Mẫu, Thành phố Mẫu, Việt Nam",
    "PUDONG, CHINA": "SAMPLE PORT, CHINA",
    "Ningbo": "SamplePort",
    # catch-all variants (order matters — longer first)
    "NINGBO MEIDE INDUSTRIAL TECHNOLOGY CO.,LTD": "SHANGHAI SAMPLE TECHNOLOGY CO.,LTD",
    "BAOTIEN": "MAUX", "BAO TIEN": "MAU X", "Bảo Tiên": "Mẫu X",
    "HAI DANG": "MAU A", "Hải Đăng": "Mẫu A",
    "NINGBO": "SAMPLEPORT", "MEIDE": "SAMPLE", "Ningbo": "SamplePort",
    "Nguyễn Thị Trang": "Nguyễn Thị Mẫu",
    "0939444350": "0990000003", "0912780431": "0990000004",
    "PHÒNG 507, TẦNG 5, TÒA NHÀ THÀNH ĐẠT 3 ĐỊA CHỈ: SỐ 4 ĐƯỜNG LÊ THÁNH TÔNG, PHƯỜNG NGÔ QUYỀN, THÀNH":
        "PHÒNG 1, TẦNG 1, TÒA NHÀ MẪU, ĐỊA CHỈ: SỐ 1 ĐƯỜNG MẪU, PHƯỜNG MẪU, THÀNH",
    "0813178744": "0990000005", "02253916255": "0990000006",
    "122600042052151": "9990000003", "1202699900001111": "9990000004",
    "39402014040019973": "9990000005", "91440300550329695": "9990000006",
    "138538990": "9990000007", "138539060": "9990000008",
    "138539270": "9990000009", "377674896": "9990000010",
}

# amounts seen -> fake (keep same formatting style)
MONEY = {
    "638.280": "410.000", "638,280": "410,000", "591.000": "380.000",
    "47.280": "30.400", "324.000": "200.000", "324,000": "200,000",
    "962.280": "610.000", "962,280": "610,000", "938.280": "600.000",
    "938,280": "600,000", "300.000": "190.000", "300,000": "190,000",
    "24.000": "15.000", "24,000": "15,000",
    "36.50": "22.40", "12.29": "7.40", "24.21": "14.80", "11.38": "6.80",
    "0.91": "0.60", "35.59": "21.30", "$2,309.00": "$1,400.00",
    "2,309.00": "1,400.00",
    "900.00": "540.00", "426.00": "250.00", "180.00": "110.00",
    "803.00": "480.00", "18.0": "10.5", "4.26": "2.50", "1.8": "1.05",
    "73.0": "43.0",
}
DATES = {
    "28 tháng 04 năm 2026": "10 tháng 03 năm 2026",
    "02  tháng (month)  06  năm (year)  2026": "05  tháng (month)  03  năm (year)  2026",
    "25  tháng 04  năm 2026": "12  tháng 03  năm 2026",
    "2026-04-28": "2026-03-15", "2026-04-24": "2026-03-10",
    "24/04/2026": "15/03/2026", "2026-4-20": "2026-3-15",
    "2026-06-03": "2026-03-20",
    "Trần Tử Bình": "Mẫu",
}

def scrub(text: str) -> str:
    for k, v in {**REAL, **MONEY, **DATES}.items():
        text = text.replace(k, v)
    # generic: any remaining 10-11 digit MST-like run -> fake
    text = re.sub(r"\b01\d{8}\b", lambda m: fake_mst(m.group(0)), text)
    return text

manifest = []
for p in SRC:
    name = os.path.basename(p)
    if name.startswith("z777"):  # scanned, no text layer
        manifest.append({"file": name, "skipped": "no text layer (scan)"})
        continue
    reader = PdfReader(p)
    raw = "\n".join(pg.extract_text() or "" for pg in reader.pages)
    clean = scrub(raw)
    out_name = name.replace(".pdf", ".txt").replace(" ", "_")
    with open(os.path.join(OUT, out_name), "w") as f:
        f.write(clean)
    manifest.append({
        "file": name, "fixture": out_name, "pages": len(reader.pages),
        "sha256": hashlib.sha256(clean.encode()).hexdigest()[:16],
    })

with open(os.path.join(OUT, "_manifest.json"), "w") as f:
    json.dump(manifest, f, indent=2, ensure_ascii=False)

# leak check: flag only real tokens present in BOTH raw input and output
leak_tokens = ["0201311125", "0109451201", "0106825508", "108190571640",
               "BẢO TIÊN", "BAO TIEN", "BAOTIEN", "HẢI ĐĂNG", "HAI DANG",
               "Ningbo", "NINGBO", "MEIDE", "Kim Khánh", "CI-0420",
               "HVWH26041037", "638.280", "638,280", "05218566",
               "Nguyễn Thị Trang", "0939444350", "0912780431",
               "LÊ THÁNH TÔNG", "0813178744", "39402014040019973"]
leaks = []
for p in SRC:
    name = os.path.basename(p)
    if name.startswith("z777"):
        continue
    raw = "\n".join(pg.extract_text() or "" for pg in PdfReader(p).pages)
    out_name = name.replace(".pdf", ".txt").replace(" ", "_")
    out_path = os.path.join(OUT, out_name)
    if not os.path.exists(out_path):
        continue
    t = open(out_path).read()
    for tok in leak_tokens:
        if tok in raw and tok in t:
            leaks.append((out_name, tok))
print("leaks:", leaks or "NONE")
print("files:", len(os.listdir(OUT)))
