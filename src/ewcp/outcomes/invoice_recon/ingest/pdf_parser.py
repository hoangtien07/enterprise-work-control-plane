"""PDF text-layer parser — e-invoice display version + debit note.

Input is already-extracted text (pypdf). Real layouts differ by issuer
(Bkav, ATCSC, invoice custom templates) so field extraction goes through
label alias lists, not fixed positions. Anything unparseable lands in
`errors` — never silently dropped.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

from ..model import Invoice, Party
from .classify import DocType, classify


@dataclass
class ParsedDoc:
    doc_type: DocType
    invoice: Invoice | None
    errors: list[str] = field(default_factory=list)


def parse_vn_number(raw: str) -> Decimal:
    """VN/EN amount formats: '591.000,00' | '638,280' | '1,234.50' | '1000000'."""
    s = raw.strip().replace(" ", "")
    if not s:
        raise InvalidOperation("empty amount")
    has_dot, has_comma = "." in s, "," in s
    if has_dot and has_comma:
        if s.rfind(",") > s.rfind("."):  # 591.000,00
            s = s.replace(".", "").replace(",", ".")
        else:  # 1,234.50
            s = s.replace(",", "")
    elif has_comma:
        s = s.replace(",", "") if re.fullmatch(r"\d{1,3}(,\d{3})+", s) else s.replace(",", ".")
    elif has_dot and re.fullmatch(r"\d{1,3}(\.\d{3})+", s):
        s = s.replace(".", "")
    return Decimal(s)


def _search(patterns: list[str], text: str, flags: int = 0) -> str:
    for p in patterns:
        m = re.search(p, text, flags)
        if m:
            return m.group(1).strip()
    return ""


_SERIAL_PATTERNS = [
    r"Ký hiệu\s*\(Serial[^)]*\)\s*[:.]?\s*([A-Za-z0-9]+)",
    r"Ký hiệu\s*[:.]?\s*([A-Za-z0-9]+)",
    r"Mẫu số[^:\d\n]*[:.]?\s*([A-Za-z0-9]+)",
    r"Serial\s*(?:No\.?)?\s*[:.]?\s*([A-Za-z0-9]+)",
]
_NUMBER_PATTERNS = [
    r"Số\s*\((?:Invoice\s+)?No\.?\)\s*[:.]?\s*([A-Za-z0-9]+)",
    r"Số\s+hoá\s+đơn\s*[:.]?\s*([A-Za-z0-9]+)",
    r"Số\s*[:.]?\s*([0-9]{4,})",
    r"Invoice\s*[:.]?\s*([A-Za-z0-9\-]+)",
]
_DATE_PATTERNS = [
    r"[Nn]gày(?:\s*\((?:day|date)\))?\s*(\d{1,2})\s*tháng(?:\s*\(month\))?\s*(\d{1,2})\s*năm(?:\s*\(year\))?\s*(\d{4})",
    r"[Nn]gày\s*[:.]?\s*(\d{2})/(\d{2})/(\d{4})",
    r"Date\s*[:.]?\s*(\d{4})-(\d{2})-(\d{2})",
]
_SUBTOTAL_PATTERNS = [
    r"Cộng tiền hàng[^:\d\n]*[:.]?\s*([-\d.,]+)",
    r"Tiền hàng[^:\d\n]*[:.]?\s*([-\d.,]+)",
    r"Sub\s*Total[^:\d\n]*[:.]?\s*([-\d.,]+)",
]
_TAX_PATTERNS = [
    r"[Tt]iền thuế\s*GTGT[^:\d\n]*[:.]?\s*([-\d.,]+)",
    r"[Tt]iền thuế[^:\d\n]*[:.]?\s*([-\d.,]+)",
    r"VAT\s*amount[^:\d\n]*[:.]?\s*([-\d.,]+)",
    r"VAT\s*\(VND\)[^:\d\n]*[:.]?\s*([-\d.,]+)",
]
_TOTAL_PATTERNS = [
    r"Tổng tiền thanh toán[^:\d\n]*[:.]?\s*([-\d.,]+)",
    r"Tổng cộng tiền thanh toán[^:\d\n]*[:.]?\s*([-\d.,]+)",
    r"Grand\s*[Tt]otal[^:\d\n]*[:.]?\s*([-\d.,]+)",
    r"Total[^:\d\n]*[:.]?\s*\(?\s*VND\)?\s*[:.]?\s*([-\d.,]+)",
]
_SELLER_NAME_PATTERNS = [
    r"Đơn vị bán\s*\(Seller\)\s*:?\s*(.+)",
    r"Tên\s+đơn\s+vị\s+([^\n]+)",
]
_BUYER_NAME_PATTERNS = [
    r"Tên đơn vị\s*\(Co\.?\s*name\)\s*:?\s*(.+)",
    r"Họ tên người mua\s*\(Buyer\)\s*:?\s*(.+)",
]

_MST_RE = re.compile(r"\b\d{10,13}\b")
_LABELED_MST_RE = re.compile(
    r"(?:Mã số thuế|MST|Tax\s*Code)[^:\d]{0,20}[:.]?\s*(\d{10,13})"
)


def _party_msts(text: str) -> tuple[str, str]:
    """Seller/buyer MSTs: prefer labeled 'Mã số thuế' fields; else first two
    MST-ish runs (phones/banks filtered by the labeled pass when present)."""
    labeled = _LABELED_MST_RE.findall(text)
    if len(labeled) >= 2:
        return labeled[0], labeled[1]
    msts = _MST_RE.findall(text)
    return (msts[0] if msts else ""), (msts[1] if len(msts) > 1 else "")


def _vn_date(groups) -> str:
    d, m, y = groups
    return f"{int(y):04d}-{int(m):02d}-{int(d):02d}"


def _parse_vat_invoice(text: str, source_file: str, sha: str, errors: list[str]) -> Invoice:
    serial = _search(_SERIAL_PATTERNS, text)
    number = _search(_NUMBER_PATTERNS, text)
    date = ""
    for p in _DATE_PATTERNS:
        m = re.search(p, text)
        if m:
            if p.startswith("Date"):
                date = f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
            else:
                date = _vn_date(m.groups())
            break

    seller_mst, buyer_mst = _party_msts(text)
    seller_name = _search(_SELLER_NAME_PATTERNS, text)
    buyer_name = _search(_BUYER_NAME_PATTERNS, text)

    def amount(patterns: list[str], label: str) -> Decimal:
        raw = _search(patterns, text)
        if not raw:
            errors.append(f"{source_file}: missing {label}")
            return Decimal("0")
        try:
            return parse_vn_number(raw)
        except InvalidOperation:
            errors.append(f"{source_file}: unparseable {label}: {raw!r}")
            return Decimal("0")

    subtotal = amount(_SUBTOTAL_PATTERNS, "subtotal")
    tax = amount(_TAX_PATTERNS, "tax")
    total = amount(_TOTAL_PATTERNS, "total")
    if not serial:
        errors.append(f"{source_file}: missing serial")
    if not number:
        errors.append(f"{source_file}: missing invoice number")
    if not date:
        errors.append(f"{source_file}: missing date")
    if not seller_mst:
        errors.append(f"{source_file}: missing seller MST")

    return Invoice(
        source_file=source_file,
        source_sha256=sha,
        doc_type=DocType.VAT_INVOICE.value,
        serial=serial,
        number=number,
        date=date,
        seller=Party(mst=seller_mst, name=seller_name),
        buyer=Party(mst=buyer_mst, name=buyer_name),
        subtotal=subtotal,
        tax=tax,
        total=total,
    )


def _parse_debit_note(text: str, source_file: str, sha: str, errors: list[str]) -> Invoice:
    number = _search([r"Invoice\s*[:.]?\s*([A-Za-z0-9\-]+)"], text)
    date = ""
    m = re.search(r"Print Date\s*[:.]?\s*(\d{4})-(\d{2})-(\d{2})", text)
    if m:
        date = f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
    msts = _MST_RE.findall(text)
    # Debit-note extraction scrambles label/value order — the grand total is
    # the max parseable amount (VND grand total >= every component), skipping
    # long bare-digit runs that are IDs/phones, not money.
    amounts = []
    for m in re.finditer(r"(?<![\d.,])([\d][\d.,]*)(?![\d.,])", text):
        raw = m.group(1)
        if re.fullmatch(r"\d{9,}", raw):  # id/phone-ish, not an amount
            continue
        try:
            amounts.append(parse_vn_number(raw))
        except InvalidOperation:
            continue
    total = max(amounts) if amounts else Decimal("0")
    tax = Decimal("0")
    if not amounts:
        errors.append(f"{source_file}: no parseable debit-note amount")
    if not number:
        errors.append(f"{source_file}: missing debit note number")
    return Invoice(
        source_file=source_file,
        source_sha256=sha,
        doc_type=DocType.DEBIT_NOTE.value,
        number=number,
        date=date,
        seller=Party(mst=msts[0] if msts else ""),
        buyer=Party(mst=msts[1] if len(msts) > 1 else ""),
        tax=tax,
        total=total,
    )


def parse_pdf_text(text: str, source_file: str, sha256: str) -> ParsedDoc:
    """Parse extracted PDF text into a canonical invoice (when invoice-like)."""
    if not text.strip():
        return ParsedDoc(DocType.UNKNOWN, None,
                         errors=[f"{source_file}: no text layer (scan?)"])
    doc_type = classify(text)
    errors: list[str] = []
    if doc_type is DocType.VAT_INVOICE:
        return ParsedDoc(doc_type, _parse_vat_invoice(text, source_file, sha256, errors), errors)
    if doc_type is DocType.DEBIT_NOTE:
        return ParsedDoc(doc_type, _parse_debit_note(text, source_file, sha256, errors), errors)
    return ParsedDoc(doc_type, None, errors)
