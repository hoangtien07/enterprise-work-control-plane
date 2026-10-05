"""Per-doc-type field extractors — deterministic regex pulls of the
cross-doc fields consistency checks compare.

Every extractor returns a flat dict[str, str]; missing fields are simply
absent (checks downgrade to WARN, never invent values). Patterns are
anchored on the field labels these documents actually carry — a layout
the extractor doesn't know yields absent fields, not wrong values.
"""
from __future__ import annotations

import re

from ewcp.outcomes.invoice_recon.ingest.classify import DocType

_HAWB_RE = re.compile(r"\b([A-Z]{3,4}\d{8})\b")
_HAWB_LABELED_RE = re.compile(r"HAWB\s*NO\.?:\s*([A-Z0-9]+)", re.IGNORECASE)
_HAWB_BEFORE_LABEL_RE = re.compile(
    r"([A-Z]{3,4}\d{8})\s*\n?\s*:\s*\n?\s*[^\n]*\(HAWB\s*No\.?\)",
    re.IGNORECASE,
)
_CI_NO_RE = re.compile(r"(CI-\d{4}-[A-Z0-9]+)", re.IGNORECASE)
_CI_LABELED_RE = re.compile(r"CI\s*No\.?:\s*(\S+)", re.IGNORECASE)


def _m(pattern: re.Pattern, text: str, group: int = 1) -> str | None:
    m = pattern.search(text)
    return m.group(group).strip() if m else None


_CONSIGNEE_RE = re.compile(r"^[A-Z][A-Z '&.,()/-]{4,}$")
_COMPANY_TAIL_RE = re.compile(
    r"\b(?:LIMITED|LTD\.?|COMPANY|CORPORATION|CORP\.?|CO\.?,?LTD|JSC|INC\.?)\b",
    re.IGNORECASE,
)

_VN_NUM_RE = re.compile(r"^\d{1,3}(?:\.\d{3})+(?:,\d+)?$")


def _dec_vn(raw: str) -> str:
    """Normalize a VN-layout number to a Decimal-parseable string.

    Tờ khai/CIF Vietnamese documents use '.' as the thousands
    separator (and ',' for decimals): '2.309' -> '2309',
    '36.400.000' -> '36400000'. Intl-style '1,400.00' -> '1400.00'.
    """
    s = raw.strip()
    if _VN_NUM_RE.match(s):
        return s.replace(".", "").replace(",", ".")
    return s.replace(",", "")


# 'Tổng trị giá hóa đơn A - EXW - USD - 2.309': valuation-method letter,
# incoterm, invoice currency, declared invoice value (VN thousands fmt)
_DECL_VALUE_RE = re.compile(
    r"Tổng trị giá hóa đơn\s+\S+\s*-\s*([A-Z]{3})\s*-\s*([A-Z]{3})"
    r"\s*-\s*([\d.,]+)"
)
_DECL_TAX_RE = re.compile(r"Tổng trị giá hóa đơn[^\n]*\n\s*([\d.,]+)")


def _manifest(text: str) -> dict[str, str]:
    f: dict[str, str] = {}
    if v := _m(_HAWB_LABELED_RE, text):
        f["hawb_no"] = v
    elif v := _m(_HAWB_RE, text):
        f["hawb_no"] = v
    # "7 89.0 K 100.0" — pieces + gross on the RCP row
    if m := re.search(r"(?m)^\s*(\d+)\s+([\d.]+)\s*K\b", text):
        f["pieces"], f["gross_kg"] = m.group(1), m.group(2)
    # who pays the freight — ' FREIGHT COLLECT'/'FREIGHT PREPAID' row
    if v := _m(re.compile(r"\bFREIGHT\s+(COLLECT|PREPAID)\b"), text):
        f["freight_term"] = v
    # consignee: first company-looking line after the
    # "Consignee's Name and Address" label (boilerplate sits between
    # the label and the value on the AWB form).
    if m := re.search(r"Consignee's Name and Address", text):
        for line in text[m.end() :].splitlines()[:12]:
            cand = line.strip()
            if _CONSIGNEE_RE.match(cand) and _COMPANY_TAIL_RE.search(
                cand
            ):
                f["consignee"] = cand
                break
    return f


def _arrival(text: str) -> dict[str, str]:
    f: dict[str, str] = {}
    # value sits a few lines above the "Vận đơn phụ (HAWB No.)" label
    if v := _m(_HAWB_BEFORE_LABEL_RE, text):
        f["hawb_no"] = v
    elif v := _m(_HAWB_RE, text):
        f["hawb_no"] = v
    # '15/03/2026\n :\n Ngày đến (ETA)' — ETA above its own label
    if v := _m(
        re.compile(r"(\d{2}/\d{2}/\d{4})\s*:?\s*Ngày đến\s*\(ETA\)"),
        text,
    ):
        f["arrival_date"] = v
    return f


def _commercial_invoice(text: str) -> dict[str, str]:
    f: dict[str, str] = {}
    if v := _m(_CI_LABELED_RE, text):
        f["ci_no"] = v
    elif v := _m(_CI_NO_RE, text):
        f["ci_no"] = v
    if m := re.search(r"Total:\s*(\d+)\s*\$?([\d,]+(?:\.\d+)?)", text):
        f["total_qty"], f["total_amount"] = (
            m.group(1),
            m.group(2).replace(",", ""),
        )
    if v := _m(re.compile(r"To:\s*\n\s*([^\n]+)"), text):
        f["buyer"] = v
    # 'PRICE Term:  EXW.' / 'INCOTERM: FOB'
    if v := _m(
        re.compile(
            r"(?:PRICE\s*Term|INCOTERM)\s*:?\.?\s*([A-Z]{3})\b",
            re.IGNORECASE,
        ),
        text,
    ):
        f["incoterm"] = v.upper()
    # currency marker on the Total line: '$1,400.00' | 'USD 1,400.00'
    if m := re.search(
        r"Total:\s*\d[\d.,]*\s*(\$|€|£|USD\b|EUR\b|VND\b|JPY\b|CNY\b)",
        text,
    ):
        f["total_currency"] = {
            "$": "USD",
            "€": "EUR",
            "£": "GBP",
        }.get(m.group(1), m.group(1).upper())
    return f


def _packing_list(text: str) -> dict[str, str]:
    f: dict[str, str] = {}
    if v := _m(_CI_LABELED_RE, text):
        f["ci_no"] = v
    elif v := _m(_CI_NO_RE, text):
        f["ci_no"] = v
    # "TOTAL: 261 127 130 7" — qty / NW / GW / box count
    if m := re.search(
        r"TOTAL:\s*(\d+)\s+([\d.]+)\s+([\d.]+)\s+(\d+)", text
    ):
        (
            f["total_qty"],
            f["nw_kg"],
            f["gw_kg"],
            f["box_count"],
        ) = m.groups()
    return f


def _customs_decl(text: str) -> dict[str, str]:
    f: dict[str, str] = {}
    if v := _m(_HAWB_RE, text):
        f["hawb_no"] = v
    if v := _m(_CI_NO_RE, text):
        f["ci_no"] = v
    # gross weight is embedded as "##<packing-code>##<kgm>"
    if m := re.search(r"##\d+##(\d+)", text):
        f["gross_kgm"] = m.group(1)
    # pieces sits on the line right above the gross token
    if m := re.search(r"(?m)^\s*(\d{1,4})\s*\n\s*##\d+##\d+", text):
        f["pieces"] = m.group(1)
    # số tờ khai — the '*NNNN*' barcode token is the most reliable
    # anchor on the flattened VN declaration layout
    if v := _m(re.compile(r"\*(\d{6,15})\*"), text):
        f["decl_no"] = v
    elif v := _m(
        re.compile(r"Số tờ khai[^\n]{0,20}?(\d{6,15})\b", re.IGNORECASE),
        text,
    ):
        f["decl_no"] = v
    # ngày thông quan: timestamp under the 'Trưởng Hải quan' signature
    if v := _m(
        re.compile(
            r"Trưởng Hải quan[^\n]*\n\s*"
            r"(\d{2}/\d{2}/\d{4}(?:\s+\d{1,2}:\d{2}(?::\d{2})?)?)"
        ),
        text,
    ):
        f["cleared_at"] = " ".join(v.split())
    # ngày hàng đến: the dd/mm/yyyy two lines above the
    # '##pk##gross' token
    if v := _m(
        re.compile(
            r"(?m)^\s*(\d{2}/\d{2}/\d{4})\s*\n\s*\d{1,5}\s*\n\s*##\d+##"
        ),
        text,
    ):
        f["arrival_date"] = v
    # phương tiện vận chuyển: flight/vessel token like 'CK0287/24APR'
    if v := _m(
        re.compile(r"(?m)^\s*([A-Z]{1,4}\d{2,4}/\d{2}[A-Z]{3})\s*$"),
        text,
    ):
        f["transport_means"] = v
    if m := _DECL_VALUE_RE.search(text):
        f["incoterm"], f["decl_currency"], f["decl_value"] = (
            m.group(1),
            m.group(2),
            _dec_vn(m.group(3)),
        )
    # VND trị giá tính thuế on the next line
    if v := _m(_DECL_TAX_RE, text):
        f["tax_value"] = _dec_vn(v)
    return f


_BL_LABELED_RE = re.compile(
    r"(?:[HM]?B/?L|BILL\s+OF\s+LADING)\s*NO\.?:\s*([A-Z0-9-]+)",
    re.IGNORECASE,
)
# shipment totals are labeled ("No. of Packages: N", "Total ... Packages: N");
# a loose "Packages: N" line can be a goods-description line item
_PIECES_LABELED_RE = re.compile(
    r"(?:No\.?\s*of|\bTotal\b)\s*[^\n:]{0,30}?Packages?\s*:?\s*(\d+)",
    re.IGNORECASE,
)
_PIECES_LOOSE_RE = re.compile(
    r"Packages?\s*:?\s*(\d+)", re.IGNORECASE
)


def _bill_of_lading(text: str) -> dict[str, str]:
    f: dict[str, str] = {}
    # the transport-doc number feeds the same cross-doc binding field
    # as an airwaybill's HAWB — one shipment carries exactly one
    if v := _m(_BL_LABELED_RE, text):
        f["hawb_no"] = v
    elif v := _m(_HAWB_RE, text):
        f["hawb_no"] = v
    if m := _PIECES_LABELED_RE.search(text):
        f["pieces"] = m.group(1)
    elif m := _PIECES_LOOSE_RE.search(text):
        f["pieces"] = m.group(1)
    if m := re.search(
        r"Gross\s*Weight\s*:?\s*([\d.,]+)\s*KGS?", text, re.IGNORECASE
    ):
        f["gross_kg"] = m.group(1)
    # 'Freight: PREPAID' / 'Freight Collect' row
    if v := _m(
        re.compile(
            r"\bFreight\s*(?:Terms?|Payment)?\s*:?\s*(PREPAID|COLLECT)\b",
            re.IGNORECASE,
        ),
        text,
    ):
        f["freight_term"] = v.upper()
    # first company-looking line after the Consignee label
    if m := re.search(r"Consignee\b", text):
        for line in text[m.end() :].splitlines()[:8]:
            cand = line.strip().lstrip(":").strip()
            if _CONSIGNEE_RE.match(cand) and _COMPANY_TAIL_RE.search(
                cand
            ):
                f["consignee"] = cand
                break
    return f


def _debit_note(text: str) -> dict[str, str]:
    f: dict[str, str] = {}
    if m := re.search(r"(\d+)\s*PACKAGE", text, re.IGNORECASE):
        f["packages"] = m.group(1)
    if m := re.search(r"([\d.]+)\s*KGS", text, re.IGNORECASE):
        f["kgs"] = m.group(1)
    if m := re.search(r"Amount\s*\(VND\):\s*\n?\s*([\d,]+)", text):
        f["total_vnd"] = m.group(1)
    return f


_EXTRACTORS = {
    DocType.MANIFEST: _manifest,
    DocType.BILL_OF_LADING: _bill_of_lading,
    DocType.ARRIVAL_NOTICE: _arrival,
    DocType.COMMERCIAL_INVOICE: _commercial_invoice,
    DocType.PACKING_LIST: _packing_list,
    DocType.CUSTOMS_DECL: _customs_decl,
    DocType.DEBIT_NOTE: _debit_note,
}


def extract_fields(text: str, doc_type: DocType) -> dict[str, str]:
    ex = _EXTRACTORS.get(doc_type)
    return ex(text) if ex else {}
