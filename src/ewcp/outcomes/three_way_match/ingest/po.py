"""PO ingest — đơn đặt hàng / hợp đồng mua.

Two input shapes per spec 003:
- xlsx/csv export (or the standard-column template): one row per PO line,
  doc fields repeated per row; rows group by `so_po` into PurchaseOrder.
- pdf/txt text layer (`parse_po_text`): internal PO prints are
  non-standard — best-effort label extraction (doc fields) + columnar
  line regex; unparseable lines land in `errors`, never silently dropped.
"""
from __future__ import annotations

import hashlib
import re
from decimal import Decimal, InvalidOperation
from pathlib import Path

from ewcp.outcomes.invoice_recon.ingest.pdf_parser import parse_vn_number
from ewcp.outcomes.invoice_recon.model import Party, norm_currency

from ..model import POLine, PurchaseOrder, norm_doc_no
from .table import (
    _HEADER_SCAN_ROWS,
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


class POParseError(ValueError):
    """Malformed PO file — carries filename (+ line) for the report."""


_PO_ALIASES = {
    "po_no": [
        "so_po", "số po", "po_no", "po", "số đơn đặt hàng",
        "so don dat hang", "số đơn hàng", "so_dh", "so dh",
        "purchase order", "order no", "order_no", "số đh",
    ],
    "date": [
        "ngay_po", "ngày po", "po_date", "ngay_dat_hang",
        "ngày đặt hàng", "ngay_don_hang", "ngày đơn hàng", "date",
        "ngay", "ngày",
    ],
    "seller_mst": [
        "mst_ncc", "mst ncc", "mst nhà cung cấp", "mst_nha_cung_cap",
        "ma_so_thue_ncc", "mã số thuế ncc", "mst người bán",
        "mst_nguoi_ban", "seller_mst", "vendor_mst",
    ],
    "seller_name": [
        "ten_ncc", "tên ncc", "nha_cung_cap", "nhà cung cấp",
        "ten nha cung cap", "tên nhà cung cấp", "supplier", "vendor",
        "ten_nguoi_ban", "tên người bán", "đơn vị bán", "don_vi_ban",
    ],
    "buyer_mst": [
        "mst_ben_mua", "mst bên mua", "mst_mua", "buyer_mst",
        "mst người mua", "mst_nguoi_mua", "mst bên mua hàng",
    ],
    "buyer_name": [
        "ten_ben_mua", "tên bên mua", "ten_ben_mua_hang", "buyer",
        "tên người mua", "ten_nguoi_mua", "bên mua", "ben_mua",
    ],
    "sku": [
        "ma_hang", "mã hàng", "ma_hang_hoa", "mã hàng hóa",
        "mã hàng hoá", "sku", "ma_vt", "mã vật tư", "ma_vat_tu",
        "item_code", "ma_san_pham", "mã sản phẩm",
    ],
    "description": [
        "ten_hang", "tên hàng", "ten_hang_hoa", "tên hàng hóa",
        "tên hàng hoá", "description", "dien_giai", "diễn giải",
        "hang_hoa", "hàng hóa", "hàng hoá", "ten_vat_tu", "tên vật tư",
    ],
    "unit": [
        "dvt", "đvt", "don_vi_tinh", "đơn vị tính", "unit", "uom",
        "đvtính",
    ],
    "qty": [
        "so_luong", "số lượng", "so_luong_dat", "số lượng đặt",
        "qty", "quantity", "sl", "số lượng đặt hàng", "sl_dat",
    ],
    "unit_price": [
        "don_gia", "đơn giá", "unit_price", "price", "don_gia_dat",
        "đơn giá đặt", "gia", "giá",
    ],
    "amount": [
        "thanh_tien", "thành tiền", "amount", "tien_hang",
        "tiền hàng", "gia_tri", "giá trị", "gia_tri_don_hang",
    ],
    "currency": [
        "tien_te", "tiền tệ", "currency", "loai_tien", "loại tiền",
        "loại tiền tệ", "ccy", "don_vi_tien_te", "đơn vị tiền tệ",
        "đồng tiền",
    ],
}
_PO_KNOWN = known_headers(_PO_ALIASES)
_PO_REQUIRED = {"po_no", "qty"}


def parse_po_file(path: Path | str) -> list[PurchaseOrder]:
    """xlsx/csv PO export -> one PurchaseOrder per distinct so_po."""
    path = Path(path)
    try:
        rows, sha = load_table(path)
    except TableParseError as exc:
        raise POParseError(str(exc)) from exc
    if not rows:
        raise POParseError(f"{path.name}: empty file / no header")
    header_idx = find_header(rows, _PO_KNOWN)
    if header_idx is None:
        raise POParseError(
            f"{path.name}: no recognizable header row in first "
            f"{_HEADER_SCAN_ROWS} rows (need >=2 known cols)"
        )
    headers = rows[header_idx]
    fmap = field_map(headers, _PO_ALIASES)
    missing = _PO_REQUIRED - set(fmap)
    if not (fmap.get("sku") or fmap.get("description")):
        missing.add("sku|description")
    if missing:
        raise POParseError(
            f"{path.name}: missing required columns {sorted(missing)}"
        )

    groups: dict[str, dict] = {}
    order: list[str] = []
    for line_no, raw, _first in data_rows(rows, header_idx):
        def g(key: str) -> str:
            col = fmap.get(key)
            return (raw.get(col) or "").strip() if col else ""

        po_no = g("po_no")
        if not po_no:
            raise POParseError(
                f"{path.name}:line {line_no}: data row without so_po"
            )
        key = norm_doc_no(po_no)
        try:
            qty = money(g("qty"), path.name, line_no, "qty")
            price = maybe_money(
                g("unit_price"), path.name, line_no, "unit_price"
            )
            amount_raw = g("amount")
            amount = (
                maybe_money(amount_raw, path.name, line_no, "amount")
                if fmap.get("amount")
                else None
            )
            if amount is None:
                amount = qty * price if price is not None else qty
            line = POLine(
                sku=g("sku"),
                description=g("description"),
                unit=g("unit"),
                qty_ordered=qty,
                unit_price=price,
                amount=amount,
                currency=g("currency"),
            )
        except TableParseError as exc:
            raise POParseError(str(exc)) from exc
        if key not in groups:
            groups[key] = {
                "po_no": po_no,
                "date": parse_date(g("date"), path.name, line_no),
                "seller": Party(mst=g("seller_mst"), name=g("seller_name")),
                "buyer": Party(mst=g("buyer_mst"), name=g("buyer_name")),
                "currency": norm_currency(g("currency") or "VND"),
                "lines": [],
            }
            order.append(key)
        grp = groups[key]
        if not grp["date"]:
            grp["date"] = parse_date(g("date"), path.name, line_no)
        grp["lines"].append(line)

    if not order:
        raise POParseError(f"{path.name}: no data rows")
    return [
        PurchaseOrder(
            source_file=path.name,
            source_sha256=sha,
            po_no=grp["po_no"],
            date=grp["date"],
            seller=grp["seller"],
            buyer=grp["buyer"],
            currency=grp["currency"],
            lines=tuple(grp["lines"]),
        )
        for grp in groups.values()
    ]


# -- pdf/txt text layer ---------------------------------------------------------

# tried in order — the first hit wins. A doc-type header alone
# ("PURCHASE ORDER") never becomes the number: the capture requires an
# alnum first char and pattern 2/3 demand an explicit no/số keyword.
_PO_NO_RES = (
    re.compile(
        r"(?:số|so)\s*(?:po|đh|đơn\s*đặt\s*hàng|don\s*dat\s*hang)"
        r"\s*[:.#]?\s*([A-Za-z0-9][\w\-/_.]*)",
        re.IGNORECASE,
    ),
    re.compile(
        r"(?:purchase\s*order|đơn\s*đặt\s*hàng|don\s*dat\s*hang|"
        r"phieu\s*dat\s*hang|hợp\s*đồng)\s*"
        r"(?:no\.?|number|số)\s*[:.]?\s*([A-Za-z0-9][\w\-/_.]*)",
        re.IGNORECASE,
    ),
    re.compile(
        r"\bpo\s*[:#]\s*([A-Za-z0-9][\w\-/_.]*)",
        re.IGNORECASE,
    ),
)
_PO_DATE_RE = re.compile(
    r"(?:ngày|ngay|date)\s*[:.]?\s*(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{4})"
    r"|(?:ngày|ngay|date)\s*[:.]?\s*(\d{4})-(\d{2})-(\d{2})",
    re.IGNORECASE,
)
_LABELED_MST_RE = re.compile(
    r"(?:mã số thuế|ma so thue|mst|tax\s*code)[^:\d]{0,20}[:.]?\s*"
    r"(\d{10,13})",
    re.IGNORECASE,
)
# columnar line: sku  description words  unit  qty  price  amount [ccy]
_PO_LINE_RE = re.compile(
    r"^([A-Za-z0-9][\w\-.]*)\s+"          # sku
    r"(.+?)\s+"                            # description (lazy)
    r"(\S+)\s+"                            # unit
    r"([\d.,]+)\s+([\d.,]+)\s+([\d.,]+)"  # qty price amount
    r"(?:\s+([A-Za-z]{3}))?\s*$",
)


def parse_po_text(
    text: str, source_file: str, sha256: str
) -> tuple[list[PurchaseOrder], list[str]]:
    """Best-effort PO from a text layer (pdf/txt). Returns (pos, errors).

    Non-standard internal PO prints can't be parsed reliably end-to-end —
    doc-level labels are extracted; a line must match the columnar regex
    (sku desc unit qty price amount) to become a POLine. A doc whose lines
    all fail is returned with zero lines plus one error naming it."""
    errors: list[str] = []
    if not text.strip():
        return [], [f"{source_file}: no text layer (scan?)"]

    po_no = ""
    for pat in _PO_NO_RES:
        m = pat.search(text)
        if m:
            po_no = m.group(1)
            break
    if not po_no:
        errors.append(f"{source_file}: missing PO number")
    date = ""
    m = _PO_DATE_RE.search(text)
    if m:
        g = m.groups()
        if g[3]:
            date = f"{g[3]}-{g[4]}-{g[5]}"
        else:
            date = f"{int(g[2]):04d}-{int(g[1]):02d}-{int(g[0]):02d}"
    msts = _LABELED_MST_RE.findall(text)
    seller_mst = msts[0] if msts else ""
    buyer_mst = msts[1] if len(msts) > 1 else ""
    if not seller_mst:
        errors.append(f"{source_file}: missing seller MST")

    lines: list[POLine] = []
    currency = "VND"
    for i, raw in enumerate(text.splitlines(), start=1):
        lm = _PO_LINE_RE.match(raw.strip())
        if not lm:
            continue
        try:
            qty = parse_vn_number(lm.group(4))
            price = parse_vn_number(lm.group(5))
            amount = parse_vn_number(lm.group(6))
        except InvalidOperation:
            errors.append(
                f"{source_file}:line {i}: unparseable PO line"
            )
            continue
        if lm.group(7):
            currency = norm_currency(lm.group(7))
        lines.append(
            POLine(
                sku=lm.group(1),
                description=lm.group(2).strip(),
                unit=lm.group(3),
                qty_ordered=qty,
                unit_price=price,
                amount=amount,
            )
        )
    if po_no and not lines:
        errors.append(
            f"{source_file}: no parseable line rows (use the standard "
            "xlsx/csv template)"
        )
    if not po_no:
        return [], errors
    return (
        [
            PurchaseOrder(
                source_file=source_file,
                source_sha256=sha256,
                po_no=po_no,
                date=date,
                seller=Party(mst=seller_mst),
                buyer=Party(mst=buyer_mst),
                lines=tuple(lines),
                currency=currency,
            )
        ],
        errors,
    )


def parse_po_doc(path: Path | str) -> tuple[list[PurchaseOrder], list[str]]:
    """Entry point used by the pipeline for .pdf/.txt POs: extract the
    text layer, then parse_po_text. sha256 binds the raw bytes."""
    path = Path(path)
    sha = hashlib.sha256(path.read_bytes()).hexdigest()
    if path.suffix.lower() == ".pdf":
        from pypdf import PdfReader

        text = "\n".join(
            pg.extract_text() or "" for pg in PdfReader(path).pages
        )
    else:
        text = path.read_text(errors="replace")
    return parse_po_text(text, path.name, sha)
