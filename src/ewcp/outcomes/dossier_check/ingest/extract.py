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


def _manifest(text: str) -> dict[str, str]:
    f: dict[str, str] = {}
    if v := _m(_HAWB_LABELED_RE, text):
        f["hawb_no"] = v
    elif v := _m(_HAWB_RE, text):
        f["hawb_no"] = v
    # "7 89.0 K 100.0" — pieces + gross on the RCP row
    if m := re.search(r"(?m)^\s*(\d+)\s+([\d.]+)\s*K\b", text):
        f["pieces"], f["gross_kg"] = m.group(1), m.group(2)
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
    return f


def _commercial_invoice(text: str) -> dict[str, str]:
    f: dict[str, str] = {}
    if v := _m(_CI_LABELED_RE, text):
        f["ci_no"] = v
    elif v := _m(_CI_NO_RE, text):
        f["ci_no"] = v
    if m := re.search(r"Total:\s*(\d+)\s*\$?([\d,]+(?:\.\d+)?)", text):
        f["total_qty"], f["total_amount"] = m.group(1), m.group(2)
    if v := _m(re.compile(r"To:\s*\n\s*([^\n]+)"), text):
        f["buyer"] = v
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
