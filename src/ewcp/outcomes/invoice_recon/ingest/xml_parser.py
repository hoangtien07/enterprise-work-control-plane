"""XML e-invoice parser — two accepted shapes.

1. **Real TCT schema** — the file a user downloads from the tax portal or
   an e-invoice provider, per Quyết định 1450/QĐ-TCT (07/10/2021, Phần II:
   thành phần chứa dữ liệu hóa đơn) as amended by Quyết định 1510/QĐ-TCT
   (21/9/2022):

       TDiep/DLieu/HDon            (transport envelope — optional)
         HDon/DLHDon/TTChung        PBan THDon KHMSHDon KHHDon SHDon NLap …
         HDon/DLHDon/NDHDon         NBan NMua DSHHDVu/HHDVu TToan
         HDon/MCCQT                 mã của cơ quan thuế (đặt bên trong thẻ HDon)
         HDon/DSCKS                 digital signatures — ignored

   Date tag: QĐ1510 names it `NLap` ("Ngày lập"); pre-amendment emitters
   used `TDLap` ("thời điểm lập") — both accepted, NLap first.
   Line tags per decree: THHDVu/SLuong/DGia/ThTien/TSuat (+optional TThue);
   some emitters write the line name as `Ten` — accepted as fallback.

2. **Legacy fixture schema** — the synthetic shape the original test
   fixtures were written in (NBan/NMua/LHHDon/TToan directly under
   DLHDon, `NgayLap` date). Kept so committed fixtures + any historical
   exports keep parsing.

Detection: presence of `DLHDon/NDHDon` => TCT schema.
"""
from __future__ import annotations

import hashlib
import xml.etree.ElementTree as ET
from decimal import Decimal, InvalidOperation
from pathlib import Path

from ..model import Invoice, InvoiceLine, Party


class InvoiceParseError(ValueError):
    """Malformed invoice input — carries filename + field for the report."""


def _local(tag: str) -> str:
    """Element local name — provider files may carry a default namespace."""
    return tag.rsplit("}", 1)[-1]


def _find(el: ET.Element, path: str) -> ET.Element | None:
    """Namespace-tolerant `find` — matches children by local name only."""
    cur = el
    for part in path.split("/"):
        nxt = next((c for c in cur if _local(c.tag) == part), None)
        if nxt is None:
            return None
        cur = nxt
    return cur


def _findall(el: ET.Element, path: str) -> list[ET.Element]:
    parent_path, _, leaf = path.rpartition("/")
    parent = _find(el, parent_path) if parent_path else el
    if parent is None:
        return []
    return [c for c in parent if _local(c.tag) == leaf]


def _req(root: ET.Element, path: str, fname: str) -> str:
    el = _find(root, path)
    if el is None or el.text is None or not el.text.strip():
        raise InvoiceParseError(f"{fname}: missing required field {path}")
    return el.text.strip()


def _opt(root: ET.Element, path: str) -> str:
    el = _find(root, path)
    return el.text.strip() if el is not None and el.text else ""


def _money(raw: str, fname: str, path: str, default: str | None = None) -> Decimal:
    if not raw and default is not None:
        return Decimal(default)
    try:
        return Decimal(raw)
    except InvalidOperation as exc:
        raise InvoiceParseError(f"{fname}: unparseable amount at {path}") from exc


def _hdon(root: ET.Element, fname: str) -> ET.Element:
    """Locate the single HDon element — with or without the TDiep
    transport envelope. A batch file (several HDon) is rejected honestly
    rather than silently reading the first."""
    if _local(root.tag) == "TDiep":
        hdons = _findall(root, "DLieu/HDon")
        if not hdons:
            raise InvoiceParseError(f"{fname}: TDiep without DLieu/HDon")
        if len(hdons) > 1:
            raise InvoiceParseError(
                f"{fname}: {len(hdons)} invoices in one file — "
                "split before upload"
            )
        return hdons[0]
    if _local(root.tag) == "HDon":
        return root
    raise InvoiceParseError(f"{fname}: unrecognized XML root {_local(root.tag)!r}")


# TTChung/TTHDLDon (tính chất hóa đơn) per QĐ1510: 1 mới tạo, 2 thay
# thế, 3 điều chỉnh, 4 bị thay thế, 5 bị điều chỉnh. An absent or
# unrecognized code behaves as an original — the document describes
# itself; only the named kinds drive group-aware matching.
_TTHDLDON_KINDS = {
    "1": "original",
    "2": "replacement",
    "3": "adjustment",
    "4": "replaced",
    "5": "adjusted",
}


def _related_ref(d: ET.Element) -> tuple[str, str, str]:
    """Extract (ref_number, ref_serial, ref_date) from TTChung/TTHDLQuan.

    The container tag is fixed by the decree but inner tag names vary
    by emitter (vendor files seen with KHMSHDCLQuan/KHHDCLQuan/
    SHDCLQuan/NLapCLQuan) [giả định: any inner leaf whose local name
    carries the SHD/KHH/KHMS/NLap prefix is the related field] — pick
    leaves by prefix instead of hard-coding one layout."""
    rel = _find(d, "TTChung/TTHDLQuan")
    if rel is None:
        return "", "", ""
    leaves: dict[str, str] = {}
    for el in rel.iter():
        if el is rel:
            continue
        text = (el.text or "").strip()
        if text:
            leaves.setdefault(_local(el.tag), text)

    def pick(*prefixes: str) -> str:
        for name, val in leaves.items():
            if any(name.startswith(p) for p in prefixes):
                return val
        return ""

    number = pick("SHD")
    # ký hiệu hóa đơn gốc = mẫu số + ký hiệu joined (same rule as the
    # invoice's own serial: KHMS-part + KHH-part)
    serial = (pick("KHMS") or "") + (pick("KHH") or "")
    date = pick("NLap", "NgayLap", "NLD")
    return number, serial, date


def _adj_info(d: ET.Element) -> tuple[str, str, str, str]:
    """(kind, ref_number, ref_serial, ref_date) — additive envelope
    fields, shared by both schemas (the container sits under TTChung
    in TCT and is tolerated in legacy too)."""
    kind = _TTHDLDON_KINDS.get(_opt(d, "TTChung/TTHDLDon"), "original")
    number, serial, date = _related_ref(d)
    return kind, number, serial, date


def _parse_tct(hdon: ET.Element, fname: str, sha: str) -> Invoice:
    d = _find(hdon, "DLHDon")
    if d is None:
        raise InvoiceParseError(f"{fname}: HDon without DLHDon body")

    number = _req(d, "TTChung/SHDon", fname)
    # QĐ1510 tag is NLap; pre-amendment emitters used TDLap
    date = _opt(d, "TTChung/NLap") or _req(d, "TTChung/TDLap", fname)
    # ký hiệu in books/PDF is the printed serial = mẫu số + ký hiệu joined
    # (KHMSHDon "1" + KHHDon "C25TAA" -> "1C25TAA")
    serial = _opt(d, "TTChung/KHMSHDon") + _opt(d, "TTChung/KHHDon")

    seller = Party(
        mst=_req(d, "NDHDon/NBan/MST", fname),
        name=_opt(d, "NDHDon/NBan/Ten"),
    )
    # NMua/MST is optional in the decree (retail invoices have no buyer
    # tax code) — absence is a recon flag, not a parse failure
    buyer = Party(
        mst=_opt(d, "NDHDon/NMua/MST"),
        name=_opt(d, "NDHDon/NMua/Ten")
        or _opt(d, "NDHDon/NMua/HVTNMHang"),
    )

    lines = []
    for el in _findall(d, "NDHDon/DSHHDVu/HHDVu"):
        line_tax = _opt(el, "TThue")
        lines.append(
            InvoiceLine(
                description=_opt(el, "THHDVu") or _opt(el, "Ten"),
                quantity=_money(_opt(el, "SLuong"), fname, "HHDVu/SLuong", "0"),
                unit_price=_money(_opt(el, "DGia"), fname, "HHDVu/DGia", "0"),
                amount=_money(_opt(el, "ThTien"), fname, "HHDVu/ThTien", "0"),
                tax_rate=_opt(el, "TSuat"),
                tax_amount=(
                    _money(line_tax, fname, "HHDVu/TThue")
                    if line_tax
                    else None
                ),
            )
        )

    return Invoice(
        source_file=fname,
        source_sha256=sha,
        doc_type="vat_invoice",
        serial=serial,
        number=number,
        date=date,
        seller=seller,
        buyer=buyer,
        lines=tuple(lines),
        subtotal=_money(
            _req(d, "NDHDon/TToan/TgTCThue", fname),
            fname,
            "TToan/TgTCThue",
        ),
        tax=_money(
            _req(d, "NDHDon/TToan/TgTThue", fname), fname, "TToan/TgTThue"
        ),
        total=_money(
            _req(d, "NDHDon/TToan/TgTTTBSo", fname), fname, "TToan/TgTTTBSo"
        ),
        currency=_opt(d, "TTChung/DVTTe") or "VND",
        mccqt=_opt(hdon, "MCCQT"),
        **_adj_kwargs(d),
    )


def _adj_kwargs(d: ET.Element) -> dict:
    kind, ref_number, ref_serial, ref_date = _adj_info(d)
    return {
        "kind": kind,
        "ref_number": ref_number,
        "ref_serial": ref_serial,
        "ref_date": ref_date,
    }


def _parse_legacy(hdon: ET.Element, fname: str, sha: str) -> Invoice:
    d = _find(hdon, "DLHDon")
    if d is None:
        raise InvoiceParseError(f"{fname}: missing DLHDon body")

    number = _req(d, "TTChung/SHDon", fname)
    date = _req(d, "TTChung/NgayLap", fname)
    seller = Party(
        mst=_req(d, "NBan/MST", fname), name=_opt(d, "NBan/Ten")
    )
    buyer = Party(mst=_opt(d, "NMua/MST"), name=_opt(d, "NMua/Ten"))

    lines = []
    for el in _findall(d, "LHHDon/InvoiceLine"):
        lines.append(
            InvoiceLine(
                description=_opt(el, "Ten"),
                quantity=_money(
                    _opt(el, "SoLuong"), fname, "InvoiceLine/SoLuong", "0"
                ),
                unit_price=_money(
                    _opt(el, "DonGia"), fname, "InvoiceLine/DonGia", "0"
                ),
                amount=_money(
                    _opt(el, "ThanhTien"), fname, "InvoiceLine/ThanhTien", "0"
                ),
                tax_rate=_opt(el, "ThueSuat"),
                tax_amount=_money(
                    _opt(el, "TienThue"), fname, "InvoiceLine/TienThue", "0"
                ),
            )
        )

    return Invoice(
        source_file=fname,
        source_sha256=sha,
        doc_type="vat_invoice",
        serial=_opt(d, "TTChung/KHMSHDon"),
        number=number,
        date=date,
        seller=seller,
        buyer=buyer,
        lines=tuple(lines),
        subtotal=_money(
            _req(d, "TToan/TgTCThue", fname), fname, "TToan/TgTCThue"
        ),
        tax=_money(_req(d, "TToan/TgTThue", fname), fname, "TToan/TgTThue"),
        total=_money(
            _req(d, "TToan/TgTTTBSo", fname), fname, "TToan/TgTTTBSo"
        ),
        mccqt=_opt(hdon, "MCCQT"),
        **_adj_kwargs(d),
    )


def parse_invoice_xml(path: Path | str) -> Invoice:
    path = Path(path)
    fname = path.name
    try:
        root = ET.parse(path).getroot()
    except ET.ParseError as exc:
        raise InvoiceParseError(f"{fname}: XML parse error: {exc}") from exc

    sha = hashlib.sha256(path.read_bytes()).hexdigest()
    hdon = _hdon(root, fname)
    if _find(hdon, "DLHDon/NDHDon") is not None:
        return _parse_tct(hdon, fname, sha)
    return _parse_legacy(hdon, fname, sha)
