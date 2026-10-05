"""Receipt ingest — phiếu nhập kho / biên bản giao nhận (xlsx/csv).

One row per received line; doc fields (số phiếu, ngày nhập, tham chiếu
PO) repeat per row and group into GoodsReceipt by (receipt_no, po_ref).
"""
from __future__ import annotations

from pathlib import Path

from ewcp.outcomes.invoice_recon.model import norm_currency

from ..model import GoodsReceipt, ReceiptLine, norm_doc_no
from .table import (
    TableParseError,
    data_rows,
    field_map,
    find_header,
    known_headers,
    load_table,
    maybe_money,
    money,
    parse_date,
)


class ReceiptParseError(ValueError):
    """Malformed receipts file — carries filename (+ line)."""


_RCPT_ALIASES = {
    "receipt_no": [
        "so_phieu", "số phiếu", "so_phieu_nhap", "số phiếu nhập",
        "phieu_nhap", "phiếu nhập", "receipt_no", "grn", "so_pn",
        "số pn", "ma_phieu", "mã phiếu", "phieu", "phiếu",
    ],
    "date": [
        "ngay_nhap", "ngày nhập", "ngay_lap", "ngày lập", "date",
        "ngay", "ngày", "ngay_nhap_kho", "ngày nhập kho",
    ],
    "po_ref": [
        "so_po", "số po", "po", "po_ref", "po_no", "theo_po",
        "đơn đặt hàng", "don_dat_hang", "số đơn hàng", "so_dh",
        "tham_chieu_po", "tham chiếu po", "purchase order",
    ],
    "sku": [
        "ma_hang", "mã hàng", "ma_hang_hoa", "mã hàng hóa",
        "mã hàng hoá", "sku", "ma_vt", "mã vật tư", "ma_vat_tu",
        "item_code",
    ],
    "description": [
        "ten_hang", "tên hàng", "ten_hang_hoa", "tên hàng hóa",
        "tên hàng hoá", "description", "dien_giai", "diễn giải",
        "hang_hoa", "hàng hóa", "ten_vat_tu", "tên vật tư",
    ],
    "unit": [
        "dvt", "đvt", "don_vi_tinh", "đơn vị tính", "unit", "uom",
    ],
    "qty_received": [
        "so_luong_nhan", "số lượng nhận", "qty_received",
        "so_luong_thuc_nhan", "số lượng thực nhận", "thuc_nhan",
        "thực nhận", "so_luong", "số lượng", "qty", "quantity",
        "sl_nhan", "sl",
    ],
    "unit_price": [
        "don_gia", "đơn giá", "unit_price", "price", "don_gia_nhap",
        "đơn giá nhập", "gia_nhap", "giá nhập",
    ],
    "currency": [
        "tien_te", "tiền tệ", "currency", "loai_tien", "loại tiền",
        "ccy", "don_vi_tien_te", "đơn vị tiền tệ",
    ],
}
_RCPT_KNOWN = known_headers(_RCPT_ALIASES)
_RCPT_REQUIRED = {"receipt_no", "po_ref", "qty_received"}


def parse_receipt_file(path: Path | str) -> list[GoodsReceipt]:
    """xlsx/csv receipts export -> GoodsReceipt grouped by
    (receipt_no, po_ref)."""
    path = Path(path)
    try:
        rows, sha = load_table(path)
    except TableParseError as exc:
        raise ReceiptParseError(str(exc)) from exc
    if not rows:
        raise ReceiptParseError(f"{path.name}: empty file / no header")
    header_idx = find_header(rows, _RCPT_KNOWN)
    if header_idx is None:
        raise ReceiptParseError(
            f"{path.name}: no recognizable header row in first "
            f"10 rows (need >=2 known cols)"
        )
    headers = rows[header_idx]
    fmap = field_map(headers, _RCPT_ALIASES)
    missing = _RCPT_REQUIRED - set(fmap)
    if not (fmap.get("sku") or fmap.get("description")):
        missing.add("sku|description")
    if missing:
        raise ReceiptParseError(
            f"{path.name}: missing required columns {sorted(missing)}"
        )

    groups: dict[tuple[str, str], dict] = {}
    order: list[tuple[str, str]] = []
    for line_no, raw, _first in data_rows(rows, header_idx):
        def g(key: str) -> str:
            col = fmap.get(key)
            return (raw.get(col) or "").strip() if col else ""

        receipt_no = g("receipt_no")
        po_ref = g("po_ref")
        if not receipt_no or not po_ref:
            raise ReceiptParseError(
                f"{path.name}:line {line_no}: data row missing "
                "so_phieu/so_po"
            )
        try:
            line = ReceiptLine(
                sku=g("sku"),
                description=g("description"),
                unit=g("unit"),
                qty_received=money(
                    g("qty_received"), path.name, line_no, "qty_received"
                ),
                unit_price=maybe_money(
                    g("unit_price"), path.name, line_no, "unit_price"
                ),
            )
        except TableParseError as exc:
            raise ReceiptParseError(str(exc)) from exc
        key = (norm_doc_no(receipt_no), norm_doc_no(po_ref))
        if key not in groups:
            groups[key] = {
                "receipt_no": receipt_no,
                "po_ref": po_ref,
                "date": parse_date(g("date"), path.name, line_no),
                "currency": norm_currency(g("currency") or "VND"),
                "lines": [],
            }
            order.append(key)
        grp = groups[key]
        if not grp["date"]:
            grp["date"] = parse_date(g("date"), path.name, line_no)
        grp["lines"].append(line)

    if not order:
        raise ReceiptParseError(f"{path.name}: no data rows")
    return [
        GoodsReceipt(
            source_file=path.name,
            source_sha256=sha,
            receipt_no=grp["receipt_no"],
            date=grp["date"],
            po_ref=grp["po_ref"],
            currency=grp["currency"],
            lines=tuple(grp["lines"]),
        )
        for grp in groups.values()
    ]
