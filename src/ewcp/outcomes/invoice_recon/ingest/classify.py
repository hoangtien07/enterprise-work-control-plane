"""Doc-type classifier — what kind of document is this text?

Deterministic marker rules on extracted text. Only invoice-like docs
(VAT_INVOICE, DEBIT_NOTE) feed recon; the rest are supporting docs.
"""
from __future__ import annotations

from enum import Enum


class DocType(Enum):
    VAT_INVOICE = "vat_invoice"
    DEBIT_NOTE = "debit_note"
    ARRIVAL_NOTICE = "arrival_notice"
    BILL_OF_LADING = "bill_of_lading"
    COMMERCIAL_INVOICE = "commercial_invoice"
    PACKING_LIST = "packing_list"
    MANIFEST = "manifest"
    CUSTOMS_DECL = "customs_decl"
    UNKNOWN = "unknown"


def classify(text: str) -> DocType:
    t = text.upper()
    if "HÓA ĐƠN GIÁ TRỊ GIA TĂNG" in text or "VAT INVOICE" in t:
        return DocType.VAT_INVOICE
    if "DEBIT" in t or "PHÍ CHI HỘ" in t or "VND SHEET" in t:
        return DocType.DEBIT_NOTE
    if "TỜ KHAI" in t or ("HẢI QUAN" in t and "NGƯỜI NHẬP KHẩU" in t):
        return DocType.CUSTOMS_DECL
    # a document whose own title is the arrival notice stays an arrival
    # notice even when it cites the bill of lading it covers
    arrival_title = (
        "ARRIVAL NOTICE" in t
        or "GIẤY BÁO HÀNG ĐẾN" in text
        or "THÔNG BÁO HÀNG ĐẾN" in text
    )
    # sea-freight transport doc — checked before ARRIVAL (a B/L's own
    # boilerplate can mention arrival) and before MANIFEST (a
    # non-negotiable B/L also carries the "NOT NEGOTIABLE" marker)
    if not arrival_title and (
        "BILL OF LADING" in t
        or "SEA WAYBILL" in t
        or "VẬN ĐƠN ĐƯỜNG BIỂN" in text
        or ("VESSEL" in t and "PORT OF LOADING" in t)
    ):
        return DocType.BILL_OF_LADING
    if "D/O" in t or "LÔ HÀNG NHẬP" in t or "ARRIVAL" in t:
        return DocType.ARRIVAL_NOTICE
    if "AIR WAYBILL" in t or "HAWB" in t or "NOT NEGOTIABLE" in t:
        return DocType.MANIFEST
    if "PACKING" in t:
        return DocType.PACKING_LIST
    if "COMMERCIAL INVOICE" in t or "CI NO" in t:
        return DocType.COMMERCIAL_INVOICE
    return DocType.UNKNOWN
