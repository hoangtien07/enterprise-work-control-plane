"""Generate the synthetic three_way_match fixtures (spec 003 fixture plan).

One-shot generator committed for provenance — the outputs live under
fixtures/three_way/ and are plain CSV/XLSX/XML, fully synthetic (MST,
names, amounts invented per structure). Re-run to regenerate:

    .venv/bin/python scripts/gen_three_way_fixtures.py
"""
from __future__ import annotations

import csv
import json
from pathlib import Path

from openpyxl import Workbook

FIX = Path(__file__).parent.parent / "fixtures" / "three_way"

ALPHA_MST = "0100000001"
BETA_MST = "0100000002"
ALPHA = "Cong ty TNHH Mau Alpha"
BETA = "Cong ty TNHH Mau Beta"
BUYER_MST = "0300000001"
BUYER = "Cong ty TNHH Mau Buyer"

PO_HEADER = [
    "so_po", "ngay_po", "mst_ncc", "ten_ncc", "mst_ben_mua", "ten_ben_mua",
    "ma_hang", "ten_hang", "dvt", "so_luong", "don_gia", "thanh_tien",
    "tien_te",
]
RCPT_HEADER = [
    "so_phieu", "ngay_nhap", "so_po", "ma_hang", "ten_hang", "dvt",
    "so_luong_nhan", "don_gia", "tien_te",
]


def _po_row(po, date, mst, seller, sku, desc, unit, qty, price, ccy="VND"):
    amt = qty * price
    return [po, date, mst, seller, BUYER_MST, BUYER, sku, desc, unit,
            qty, price, amt, ccy]


def _rcpt_row(rcpt, date, po, sku, desc, unit, qty, price, ccy="VND"):
    return [rcpt, date, po, sku, desc, unit, qty, price, ccy]


def _write_csv(path: Path, header, rows) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def _write_xlsx(path: Path, header, rows, sheet="data") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    wb = Workbook()
    ws = wb.active
    ws.title = sheet
    ws.append(header)
    for r in rows:
        ws.append(r)
    wb.save(path)


def _inv_xml(number, date, mst, seller, lines, mccqt="00AAA0000000000000000000000000000000000099"):
    """Legacy synthetic shape — same schema as fixtures/recon/invoices."""
    line_xml = "".join(
        f"""      <InvoiceLine>
        <Ten>{desc}</Ten>
        <SoLuong>{qty}</SoLuong>
        <DonGia>{price}</DonGia>
        <ThanhTien>{qty * price}</ThanhTien>
        <ThueSuat>0.1</ThueSuat>
        <TienThue>{int(qty * price * 0.1)}</TienThue>
      </InvoiceLine>\n"""
        for desc, qty, price in lines
    )
    subtotal = sum(q * p for _, q, p in lines)
    tax = int(subtotal * 0.1)
    total = subtotal + tax
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!-- SYNTHETIC fixture — approximates NĐ123 e-invoice shape; NOT from real data -->
<HDon>
  <DLHDon>
    <TTChung>
      <KHMSHDon>1C25TAA</KHMSHDon>
      <SHDon>{number}</SHDon>
      <NgayLap>{date}</NgayLap>
    </TTChung>
    <NBan>
      <Ten>{seller}</Ten>
      <MST>{mst}</MST>
    </NBan>
    <NMua>
      <Ten>{BUYER}</Ten>
      <MST>{BUYER_MST}</MST>
    </NMua>
    <LHHDon>
{line_xml}    </LHHDon>
    <TToan>
      <TgTCThue>{subtotal}</TgTCThue>
      <TgTThue>{tax}</TgTThue>
      <TgTTTBSo>{total}</TgTTTBSo>
    </TToan>
  </DLHDon>
  <MCCQT>{mccqt}</MCCQT>
</HDon>
"""


def _inv_xml_tct(number, date, mst, seller, lines, ccy="VND"):
    """TCT (QĐ1450) shape — exercises the second xml_parser branch."""
    line_xml = "".join(
        f"""        <HHDVu>
          <THHDVu>{desc}</THHDVu>
          <SLuong>{qty}</SLuong>
          <DGia>{price}</DGia>
          <ThTien>{qty * price}</ThTien>
          <TSuat>0.1</TSuat>
          <TThue>{int(qty * price * 0.1)}</TThue>
        </HHDVu>\n"""
        for desc, qty, price in lines
    )
    subtotal = sum(q * p for _, q, p in lines)
    tax = int(subtotal * 0.1)
    total = subtotal + tax
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!-- SYNTHETIC fixture — TCT/QĐ1450 e-invoice shape; NOT from real data -->
<HDon>
  <DLHDon>
    <TTChung>
      <KHMSHDon>1</KHMSHDon>
      <KHHDon>C25TAA</KHHDon>
      <SHDon>{number}</SHDon>
      <NLap>{date}</NLap>
      <DVTTe>{ccy}</DVTTe>
    </TTChung>
    <NDHDon>
      <NBan>
        <Ten>{seller}</Ten>
        <MST>{mst}</MST>
      </NBan>
      <NMua>
        <Ten>{BUYER}</Ten>
        <MST>{BUYER_MST}</MST>
      </NMua>
      <DSHHDVu>
{line_xml}      </DSHHDVu>
      <TToan>
        <TgTCThue>{subtotal}</TgTCThue>
        <TgTThue>{tax}</TgTThue>
        <TgTTTBSo>{total}</TgTTTBSo>
      </TToan>
    </NDHDon>
  </DLHDon>
  <MCCQT>00AAA0000000000000000000000000000000000077</MCCQT>
</HDon>
"""


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def main() -> None:
    # -- PO files ------------------------------------------------------------
    # one csv holding most POs + one xlsx holding PO-010 (two formats)
    po_rows = [
        _po_row("PO-001", "2025-09-01", ALPHA_MST, ALPHA,
                "SKU-A", "Hang hoa mau A", "cai", 10, 100000),
        _po_row("PO-002", "2025-09-02", ALPHA_MST, ALPHA,
                "SKU-B", "Vat tu B", "cai", 100, 50000),
        _po_row("PO-003", "2025-09-03", ALPHA_MST, ALPHA,
                "SKU-C", "Vat tu C", "cai", 20, 30000),
        _po_row("PO-004", "2025-09-05", BETA_MST, BETA,
                "SKU-D", "Vat tu D", "cai", 5, 200, "USD"),
        _po_row("PO-005", "2025-09-04", BETA_MST, BETA,
                "SKU-E", "Vat tu E", "cai", 100, 80000),
        _po_row("PO-006", "2025-09-05", BETA_MST, BETA,
                "SKU-F", "Vat tu F", "cai", 50, 10000),
        _po_row("PO-007", "2025-09-06", BETA_MST, BETA,
                "SKU-G", "Vat tu G", "cai", 10, 100000),
        _po_row("PO-008", "2025-09-07", BETA_MST, BETA,
                "SKU-J", "Vat tu J", "cai", 10, 5000),
        _po_row("PO-011", "2025-09-08", BETA_MST, BETA,
                "SKU-K", "Vat tu K", "cai", 10, 7000),
        _po_row("PO-012", "2025-09-09", BETA_MST, BETA,
                "SKU-L", "Vat tu L", "cai", 5, 15000),
    ]
    _write_csv(FIX / "po" / "po_batch.csv", PO_HEADER, po_rows)
    _write_xlsx(
        FIX / "po" / "po_010.xlsx", PO_HEADER,
        [_po_row("PO-010", "2025-09-10", ALPHA_MST, ALPHA,
                 "SKU-H", "Vat tu H", "cai", 10, 20000)],
    )

    # -- receipts ------------------------------------------------------------
    _write_csv(
        FIX / "receipts" / "receipts_main.csv", RCPT_HEADER,
        [
            _rcpt_row("PNK-001", "2025-09-06", "PO-001",
                      "SKU-A", "Hang hoa mau A", "cai", 10, 100000),
            _rcpt_row("PNK-002", "2025-09-08", "PO-002",
                      "SKU-B", "Vat tu B", "cai", 60, 50000),
            _rcpt_row("PNK-003", "2025-09-10", "PO-002",
                      "SKU-B", "Vat tu B", "cai", 40, 50000),
            _rcpt_row("PNK-004", "2025-09-12", "PO-004",
                      "SKU-D", "Vat tu D", "cai", 5, 200, "USD"),
            _rcpt_row("PNK-005", "2025-09-09", "PO-005",
                      "SKU-E", "Vat tu E", "cai", 60, 80000),
            _rcpt_row("PNK-006", "2025-09-07", "PO-006",
                      "SKU-F", "Vat tu F", "cai", 50, 10000),
            _rcpt_row("PNK-007", "2025-09-15", "PO-007",
                      "SKU-G", "Vat tu G", "cai", 10, 100000),
            _rcpt_row("PNK-008", "2025-09-20", "PO-008",
                      "SKU-J", "Vat tu J", "cai", 10, 5000),
            _rcpt_row("PNK-011", "2025-09-11", "PO-011",
                      "SKU-K", "Vat tu K", "cai", 12, 7000),
            # receipt referencing a PO that is not in the batch -> NO_PO
            _rcpt_row("PNK-013", "2025-09-12", "PO-999",
                      "SKU-X", "Vat tu khong PO", "cai", 3, 9000),
        ],
    )
    _write_xlsx(
        FIX / "receipts" / "receipts_010.xlsx", RCPT_HEADER,
        [_rcpt_row("PNK-010", "2025-09-14", "PO-010",
                   "SKU-H", "Vat tu H", "cai", 10, 20000)],
    )

    # -- invoices -------------------------------------------------------------
    inv = FIX / "invoices"
    _write(inv / "inv_001.xml", _inv_xml(
        "0000101", "2025-09-06", ALPHA_MST, ALPHA,
        [("Hang hoa mau A", 10, 100000)]))
    _write(inv / "inv_002.xml", _inv_xml(
        "0000102", "2025-09-11", ALPHA_MST, ALPHA,
        [("Vat tu B", 100, 50000)]))
    # TCT schema + VND currency against a USD PO -> CURRENCY_MISMATCH
    _write(inv / "inv_004.xml", _inv_xml_tct(
        "0000204", "2025-09-13", BETA_MST, BETA,
        [("Vat tu D", 5, 200)], ccy="VND"))
    _write(inv / "inv_005.xml", _inv_xml(
        "0000205", "2025-09-10", BETA_MST, BETA,
        [("Vat tu E", 60, 80000)]))
    _write(inv / "inv_006.xml", _inv_xml(
        "0000206", "2025-09-08", BETA_MST, BETA,
        [("Vat tu F", 70, 10000)]))
    _write(inv / "inv_007.xml", _inv_xml(
        "0000207", "2025-09-16", BETA_MST, BETA,
        [("Vat tu G", 10, 105000)]))
    _write(inv / "inv_008.xml", _inv_xml(
        "0000208", "2025-09-10", BETA_MST, BETA,
        [("Dich vu khong PO", 1, 500000)]))
    for name in ("inv_009.xml", "inv_009b.xml"):
        _write(inv / name, _inv_xml(
            "0000209", "2025-09-09", BETA_MST, BETA,
            [("Vat tu dup", 2, 30000)]))
    _write(inv / "inv_010.xml", _inv_xml(
        "0000110", "2025-09-15", ALPHA_MST, ALPHA,
        [("Vat tu H", 10, 20000), ("Dich vu Z", 1, 1000)]))
    _write(inv / "inv_011.xml", _inv_xml(
        "0000211", "2025-09-01", BETA_MST, BETA,
        [("Vat tu J", 10, 5000)]))
    _write(inv / "inv_012.xml", _inv_xml(
        "0000212", "2025-09-10", BETA_MST, BETA,
        [("Vat tu L", 5, 15000)]))

    # -- clean batch (happy path: every line matched) -------------------------
    _write_csv(FIX / "clean" / "po" / "po_clean.csv", PO_HEADER, [
        _po_row("PO-100", "2025-09-01", ALPHA_MST, ALPHA,
                "SKU-M", "Vat tu M", "cai", 4, 25000),
        _po_row("PO-100", "2025-09-01", ALPHA_MST, ALPHA,
                "SKU-N", "Vat tu N", "cai", 2, 40000),
    ])
    _write_csv(FIX / "clean" / "receipts" / "rcpt_clean.csv", RCPT_HEADER, [
        _rcpt_row("PNK-100", "2025-09-03", "PO-100",
                  "SKU-M", "Vat tu M", "cai", 4, 25000),
        _rcpt_row("PNK-100", "2025-09-03", "PO-100",
                  "SKU-N", "Vat tu N", "cai", 2, 40000),
    ])
    _write(FIX / "clean" / "invoices" / "inv_100.xml", _inv_xml(
        "0000100", "2025-09-04", ALPHA_MST, ALPHA,
        [("Vat tu M", 4, 25000), ("Vat tu N", 2, 40000)]))

    # -- corrupt PO (ingest quarantine case) ----------------------------------
    (FIX / "corrupt_po").mkdir(parents=True, exist_ok=True)
    (FIX / "corrupt_po" / "po_bad.csv").write_text(
        "this is not a purchase order\njust some random text\n",
        encoding="utf-8",
    )

    # -- golden ---------------------------------------------------------------
    _write(FIX / "expected_statuses.json", json.dumps({
        "po:PO-001:L1": "MATCHED",
        "po:PO-002:L1": "MATCHED",
        "po:PO-004:L1": "CURRENCY_MISMATCH",
        "po:PO-005:L1": "PARTIAL_RECEIPT",
        "po:PO-006:L1": "OVER_BILLED",
        "po:PO-007:L1": "PRICE_VARIANCE",
        "po:PO-008:L1": "TERMS_MISMATCH",
        "po:PO-010:L1": "MATCHED",
        "po:PO-011:L1": "OVER_RECEIPT",
        "po:PO-012:L1": "NO_RECEIPT",
        "inv:inv_008.xml": "NO_PO",
        "inv:inv_009.xml": "DUPLICATE",
        "inv:inv_009b.xml": "DUPLICATE",
        "inv:inv_010.xml:L2": "NEEDS_REVIEW",
        "rcpt:receipts_main.csv:PNK-013": "NO_PO",
        "po:po_batch.csv:PO-003": "DORMANT_PO",
    }, ensure_ascii=False, indent=2) + "\n")

    print("wrote", FIX)


if __name__ == "__main__":
    main()
