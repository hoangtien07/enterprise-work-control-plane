"""XML e-invoice parser (NĐ123 shape: HDon/DLHDon)."""
from __future__ import annotations

import hashlib
import xml.etree.ElementTree as ET
from decimal import Decimal
from pathlib import Path

from ..model import Invoice, InvoiceLine, Party


class InvoiceParseError(ValueError):
    """Malformed invoice input — carries filename + field for the report."""


def _req(root: ET.Element, path: str, fname: str) -> str:
    el = root.find(path)
    if el is None or el.text is None or not el.text.strip():
        raise InvoiceParseError(f"{fname}: missing required field {path}")
    return el.text.strip()


def _opt(root: ET.Element, path: str) -> str:
    el = root.find(path)
    return el.text.strip() if el is not None and el.text else ""


def parse_invoice_xml(path: Path | str) -> Invoice:
    path = Path(path)
    fname = path.name
    try:
        root = ET.parse(path).getroot()
    except ET.ParseError as exc:
        raise InvoiceParseError(f"{fname}: XML parse error: {exc}") from exc

    d = root.find("DLHDon")
    if d is None:
        raise InvoiceParseError(f"{fname}: missing DLHDon body")

    number = _req(d, "TTChung/SHDon", fname)
    date = _req(d, "TTChung/NgayLap", fname)
    seller_mst = _req(d, "NBan/MST", fname)
    seller = Party(mst=seller_mst, name=_opt(d, "NBan/Ten"))
    buyer = Party(mst=_opt(d, "NMua/MST"), name=_opt(d, "NMua/Ten"))

    lines = []
    for el in d.findall("LHHDon/InvoiceLine"):
        lines.append(
            InvoiceLine(
                description=_opt(el, "Ten"),
                quantity=Decimal(_opt(el, "SoLuong") or "0"),
                unit_price=Decimal(_opt(el, "DonGia") or "0"),
                amount=Decimal(_opt(el, "ThanhTien") or "0"),
                tax_rate=_opt(el, "ThueSuat"),
                tax_amount=Decimal(_opt(el, "TienThue") or "0"),
            )
        )

    def money(tag: str) -> Decimal:
        return Decimal(_req(d, f"TToan/{tag}", fname))

    return Invoice(
        source_file=fname,
        source_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        doc_type="vat_invoice",
        serial=_opt(d, "TTChung/KHMSHDon"),
        number=number,
        date=date,
        seller=seller,
        buyer=buyer,
        lines=tuple(lines),
        subtotal=money("TgTCThue"),
        tax=money("TgTThue"),
        total=money("TgTTTBSo"),
    )
