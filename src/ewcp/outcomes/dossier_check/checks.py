"""Dossier consistency checks — cross-document assertions on a shipment.

These judge business consistency (missing docs, conflicting refs,
mismatched quantities). Fail-closed at the business level: a FAIL row
means the dossier cannot be sealed cleanly — the human must answer the
exception question, not the system.
"""
from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation

from ewcp.outcomes.invoice_recon.ingest.classify import DocType

from .model import CheckRow, CheckRowStatus, DossierResult, ShipmentDoc

# Docs a customs dossier must carry to be checkable end-to-end.
REQUIRED = (
    DocType.COMMERCIAL_INVOICE,
    DocType.PACKING_LIST,
    DocType.CUSTOMS_DECL,
)
# A shipment travels by air (manifest/AWB) or sea (bill of lading) —
# either transport doc satisfies the requirement.
TRANSPORT_DOCS = (DocType.MANIFEST, DocType.BILL_OF_LADING)
# Expected but not blocking: payment-support and advisory docs.
EXPECTED_SOFT = (DocType.DEBIT_NOTE, DocType.VAT_INVOICE)


def _dec(v: str | None) -> Decimal | None:
    if v is None:
        return None
    try:
        return Decimal(v.replace(",", ""))
    except InvalidOperation:
        return None


def _date_vn(v: str) -> str:
    """Date part of a VN-layout timestamp ('15/03/2026 14:20:10' or
    '15/03/2026') normalized to ISO for comparison; '' when absent."""
    m = re.match(r"\s*(\d{2})/(\d{2})/(\d{4})", v or "")
    return f"{m.group(3)}-{m.group(2)}-{m.group(1)}" if m else ""


_SUFFIX_STOP = {
    "co", "ltd", "tnhh", "company", "cong", "ty", "công",
    "limited", "jsc", "corp", "corporation", "of", "and", "inc",
}


def _core_name(name: str) -> str:
    """Joined significant tokens — 'MAUX INDUSTRIAL CO.LTD' and
    'Mau X Industrial Company Limited' both reduce to 'mauxindustrial',
    so trade-name spacing/suffix divergence doesn't false-FAIL."""
    toks = re.findall(r"[a-zA-ZÀ-ỹ0-9]+", name.lower())
    return "".join(t for t in toks if t not in _SUFFIX_STOP)


def check_dossier(docs: list[ShipmentDoc]) -> DossierResult:
    rows: list[CheckRow] = []
    by_type: dict[DocType, list[ShipmentDoc]] = {}
    for d in docs:
        by_type.setdefault(d.doc_type, []).append(d)  # type: ignore[arg-type]

    def first(dt: DocType) -> ShipmentDoc | None:
        found = by_type.get(dt)
        return found[0] if found else None

    # -- completeness ------------------------------------------------------
    missing_req = [d.value for d in REQUIRED if not by_type.get(d)]
    if not any(by_type.get(d) for d in TRANSPORT_DOCS):
        missing_req.append("vận đơn(manifest/bill_of_lading)")
    missing_soft = [d.value for d in EXPECTED_SOFT if not by_type.get(d)]
    unknown = [d.source_file for d in docs if d.doc_type is DocType.UNKNOWN]
    detail_parts: list[str] = []
    if missing_req:
        detail_parts.append(f"thiếu bắt buộc: {', '.join(missing_req)}")
    if missing_soft:
        detail_parts.append(f"thiếu phụ trợ: {', '.join(missing_soft)}")
    if unknown:
        detail_parts.append(f"không nhận dạng được: {', '.join(unknown)}")
    status = (
        CheckRowStatus.FAIL
        if missing_req
        else CheckRowStatus.WARN
        if unknown
        else CheckRowStatus.PASS
    )
    rows.append(
        CheckRow(
            "completeness",
            status,
            "; ".join(detail_parts) or "đủ chứng từ bắt buộc",
            tuple(d.source_file for d in docs),
        )
    )

    # -- hawb_binding: every doc that carries a hawb_no must agree ----------
    hawb_docs = [d for d in docs if "hawb_no" in d.fields]
    hawb_values = {d.fields["hawb_no"] for d in hawb_docs}
    if len(hawb_values) == 1 and len(hawb_docs) >= 2:
        rows.append(
            CheckRow(
                "hawb_binding",
                CheckRowStatus.PASS,
                f"HAWB {next(iter(hawb_values))} nhất quán trên "
                f"{len(hawb_docs)} chứng từ",
                tuple(d.source_file for d in hawb_docs),
            )
        )
    elif len(hawb_values) > 1:
        rows.append(
            CheckRow(
                "hawb_binding",
                CheckRowStatus.FAIL,
                f"HAWB mâu thuẫn: {sorted(hawb_values)}",
                tuple(d.source_file for d in hawb_docs),
            )
        )
    else:
        rows.append(
            CheckRow(
                "hawb_binding",
                CheckRowStatus.WARN,
                f"chỉ {len(hawb_docs)} chứng từ có HAWB — không đối "
                "chiếu chéo được",
                tuple(d.source_file for d in hawb_docs),
            )
        )

    # -- ci_binding: CI number CI <-> PKL <-> customs -----------------------
    ci_docs = [
        d
        for d in docs
        if "ci_no" in d.fields
        and d.doc_type
        in {DocType.COMMERCIAL_INVOICE, DocType.PACKING_LIST,
            DocType.CUSTOMS_DECL}
    ]
    ci_values = {d.fields["ci_no"].upper() for d in ci_docs}
    if len(ci_values) == 1 and len(ci_docs) >= 2:
        rows.append(
            CheckRow(
                "ci_binding",
                CheckRowStatus.PASS,
                f"CI {next(iter(ci_values))} nhất quán trên "
                f"{len(ci_docs)} chứng từ",
                tuple(d.source_file for d in ci_docs),
            )
        )
    elif len(ci_values) > 1:
        rows.append(
            CheckRow(
                "ci_binding",
                CheckRowStatus.FAIL,
                f"Số CI mâu thuẫn: {sorted(ci_values)}",
                tuple(d.source_file for d in ci_docs),
            )
        )
    else:
        rows.append(
            CheckRow(
                "ci_binding",
                CheckRowStatus.WARN,
                "không đủ chứng từ mang số CI để đối chiếu chéo",
                tuple(d.source_file for d in ci_docs),
            )
        )

    # -- quantity_consistency: CI total <-> PKL total; pieces across docs ---
    # every doc of each type is compared — a second packing list or
    # manifest disagreeing with the first must not slip through
    qty_problems: list[str] = []
    qty_compared = 0
    cis = by_type.get(DocType.COMMERCIAL_INVOICE, [])
    pkls = by_type.get(DocType.PACKING_LIST, [])
    mans = by_type.get(DocType.MANIFEST, []) + by_type.get(
        DocType.BILL_OF_LADING, []
    )
    cuss = by_type.get(DocType.CUSTOMS_DECL, [])
    debs = by_type.get(DocType.DEBIT_NOTE, [])

    def _pairs(list_a, list_b, field_a, field_b, label):
        """Compare field values across every A×B doc pair."""
        problems = []
        compared = 0
        for a in list_a:
            va = _dec(a.fields.get(field_a))
            if va is None:
                continue
            for b in list_b:
                vb = _dec(b.fields.get(field_b))
                if vb is None:
                    continue
                compared += 1
                if va != vb:
                    problems.append(
                        f"{label}: {a.source_file} {va} "
                        f"!= {b.source_file} {vb}"
                    )
        return problems, compared

    probs, n = _pairs(cis, pkls, "total_qty", "total_qty", "số lượng")
    qty_problems += probs
    qty_compared += n
    probs, n = _pairs(mans, pkls, "pieces", "box_count", "kiện/thùng")
    qty_problems += probs
    qty_compared += n
    probs, n = _pairs(mans, cuss, "pieces", "pieces", "kiện")
    qty_problems += probs
    qty_compared += n
    probs, n = _pairs(mans, debs, "pieces", "packages", "kiện/gói")
    qty_problems += probs
    qty_compared += n
    qty_refs = [
        d.source_file
        for d in cis + pkls + mans + cuss + debs
    ]
    if qty_compared == 0:
        qty_status = CheckRowStatus.WARN
        qty_detail = "không đo được đủ số liệu để đối chiếu chéo"
    else:
        qty_status = (
            CheckRowStatus.FAIL if qty_problems else CheckRowStatus.PASS
        )
        qty_detail = "; ".join(qty_problems) or "số lượng/kiện nhất quán"
    rows.append(
        CheckRow(
            "quantity_consistency",
            qty_status,
            qty_detail,
            tuple(qty_refs),
        )
    )

    # -- weight_consistency: manifest gross <-> customs <-> debit -----------
    wt_problems: list[str] = []
    wt_compared = 0
    probs, n = _pairs(mans, cuss, "gross_kg", "gross_kgm", "kg")
    wt_problems += probs
    wt_compared += n
    probs, n = _pairs(mans, debs, "gross_kg", "kgs", "kg")
    wt_problems += probs
    wt_compared += n
    wt_refs = [
        d.source_file for d in mans + cuss + debs
    ]
    if wt_compared == 0:
        wt_status = CheckRowStatus.WARN
        wt_detail = "không đo được đủ số liệu để đối chiếu chéo"
    else:
        wt_status = (
            CheckRowStatus.FAIL if wt_problems else CheckRowStatus.PASS
        )
        wt_detail = "; ".join(wt_problems) or "trọng lượng nhất quán"
    rows.append(
        CheckRow(
            "weight_consistency",
            wt_status,
            wt_detail,
            tuple(wt_refs),
        )
    )

    # -- party_consistency: CI buyer tokens must appear in manifest text ----
    # Trade names differ legitimately (short vs registered form); we only
    # require that *significant* buyer tokens survive in the consignee doc.
    # A dossier is one shipment: every CI buyer must agree with EVERY
    # manifest's consignee — first-match logic let a conflicting second
    # manifest (or a buyer-less CI) slip through.
    party_problems: list[str] = []
    party_refs: list[str] = []
    party_compared = 0
    unmeasured: list[str] = []
    ci_buyers = [
        (d, _core_name(d.fields.get("buyer", ""))) for d in cis
    ]
    man_consignees = [
        (d, _core_name(d.fields.get("consignee", ""))) for d in mans
    ]
    for cidoc, buyer_core in ci_buyers:
        if not buyer_core:
            if any(c for _, c in man_consignees):
                unmeasured.append(cidoc.source_file)
            continue
        for m, consignee_core in man_consignees:
            if not consignee_core:
                continue
            party_compared += 1
            party_refs += [cidoc.source_file, m.source_file]
            if not (
                buyer_core in consignee_core
                or consignee_core in buyer_core
            ):
                party_problems.append(
                    f"buyer '{cidoc.fields.get('buyer')}' "
                    f"({cidoc.source_file}) không khớp consignee "
                    f"'{m.fields.get('consignee', '')}' "
                    f"({m.source_file})"
                )
    for m, consignee_core in man_consignees:
        if not consignee_core and any(b for _, b in ci_buyers):
            unmeasured.append(m.source_file)
    if party_problems:
        rows.append(
            CheckRow(
                "party_consistency",
                CheckRowStatus.FAIL,
                "; ".join(party_problems),
                tuple(dict.fromkeys(party_refs)),
            )
        )
    elif party_compared == 0:
        rows.append(
            CheckRow(
                "party_consistency",
                CheckRowStatus.WARN,
                "không đo được đủ số liệu để đối chiếu chéo",
                tuple(
                    d.source_file for d in cis + mans
                ),
            )
        )
    elif unmeasured:
        # some docs had no buyer/consignee to compare — part of the
        # dossier is unverified; WARN, not a clean PASS
        rows.append(
            CheckRow(
                "party_consistency",
                CheckRowStatus.WARN,
                "buyer/consignee khớp; không đo được: "
                + ", ".join(sorted(unmeasured)),
                tuple(dict.fromkeys(party_refs + unmeasured)),
            )
        )
    else:
        rows.append(
            CheckRow(
                "party_consistency",
                CheckRowStatus.PASS,
                "buyer/consignee khớp",
                tuple(dict.fromkeys(party_refs)),
            )
        )

    # -- incoterm_freight: điều kiện giao hàng <-> chứng từ cước ---------
    # Incoterms split by who pays main freight: buyer-pays terms (EXW/
    # FCA/FAS/FOB) pair with freight COLLECT, seller-pays terms with
    # PREPAID. A seller term with COLLECT contradicts the declared duty
    # allocation — FAIL; buyer term with PREPAID only WARNs (shipper
    # prepaying on the buyer's behalf is common [suy luận: không phải
    # sai số học, là bất thường]).
    _BUYER_PAYS = {"EXW", "FCA", "FAS", "FOB"}
    _SELLER_PAYS = {
        "CFR", "CIF", "CPT", "CIP", "DAP", "DPU", "DDP", "DAT",
    }
    inco_fail: list[str] = []
    inco_warn: list[str] = []
    inco_refs: list[str] = []
    inco_compared = 0
    decl_terms = [
        (d, d.fields["incoterm"].upper())
        for d in cuss
        if "incoterm" in d.fields
    ]
    ci_terms = [
        (d, d.fields["incoterm"].upper())
        for d in cis
        if "incoterm" in d.fields
    ]
    freight_docs = [
        (d, d.fields["freight_term"].upper())
        for d in by_type.get(DocType.MANIFEST, [])
        + by_type.get(DocType.BILL_OF_LADING, [])
        if "freight_term" in d.fields
    ]
    for ddoc, dterm in decl_terms:
        for cidoc, cterm in ci_terms:
            inco_compared += 1
            inco_refs += [ddoc.source_file, cidoc.source_file]
            if dterm != cterm:
                inco_fail.append(
                    f"incoterm mâu thuẫn: {ddoc.source_file} khai "
                    f"{dterm} nhưng {cidoc.source_file} ghi {cterm}"
                )
    for doc, term in (*decl_terms, *ci_terms):
        for mdoc, fterm in freight_docs:
            inco_compared += 1
            inco_refs += [doc.source_file, mdoc.source_file]
            if term in _SELLER_PAYS and fterm == "COLLECT":
                inco_fail.append(
                    f"{doc.source_file}: điều kiện {term} (người bán "
                    f"trả cước) nhưng {mdoc.source_file} ghi "
                    "freight COLLECT"
                )
            elif term in _BUYER_PAYS and fterm == "PREPAID":
                inco_warn.append(
                    f"{doc.source_file}: điều kiện {term} (người mua "
                    f"trả cước) nhưng {mdoc.source_file} ghi "
                    "freight PREPAID"
                )
    if inco_fail:
        inco_status = CheckRowStatus.FAIL
        inco_detail = "; ".join(inco_fail)
    elif inco_compared == 0:
        inco_status = CheckRowStatus.WARN
        inco_detail = "không đo được đủ số liệu để đối chiếu chéo"
    elif inco_warn:
        inco_status = CheckRowStatus.WARN
        inco_detail = "; ".join(inco_warn)
    else:
        inco_status = CheckRowStatus.PASS
        inco_detail = "điều kiện giao hàng nhất quán với cước"
    rows.append(
        CheckRow(
            "incoterm_freight",
            inco_status,
            inco_detail,
            tuple(dict.fromkeys(inco_refs)),
        )
    )

    # -- customs_value: trị giá hóa đơn khai <-> CI total -------------------
    # The declaration's 'Tổng trị giá hóa đơn' is the invoice value the
    # shipment was cleared on; a CI claiming a materially different
    # amount means a mis-declaration or a substituted invoice — 2% band.
    _CUSTOMS_VALUE_TOL = Decimal("0.02")
    val_fail: list[str] = []
    val_warn: list[str] = []
    val_refs: list[str] = []
    val_compared = 0
    for cus in cuss:
        dv = _dec(cus.fields.get("decl_value"))
        dc = (cus.fields.get("decl_currency") or "").upper()
        tv = _dec(cus.fields.get("tax_value"))
        for ci in cis:
            cv = _dec(ci.fields.get("total_amount"))
            cc = (ci.fields.get("total_currency") or "").upper()
            if dv is None or cv is None:
                continue
            val_compared += 1
            val_refs += [cus.source_file, ci.source_file]
            if dc and cc and dc != cc:
                val_warn.append(
                    f"{cus.source_file} khai {dv} {dc} vs "
                    f"{ci.source_file} CI {cv} {cc} — khác loại tiền, "
                    "không so số được"
                )
                continue
            if cv and abs(dv - cv) > abs(cv) * _CUSTOMS_VALUE_TOL:
                val_fail.append(
                    f"{cus.source_file}: tổng trị giá hóa đơn khai "
                    f"{dv} {dc or '?'} != {ci.source_file} CI total "
                    f"{cv} {cc or '?'} (vượt dung sai 2%)"
                )
        # internal invariant: VND trị giá tính thuế must not sit below
        # a declared invoice value quoted in VND [giả định: trị giá
        # tính thuế = trị giá HĐ + điều chỉnh, nên >= trị giá HĐ]
        if dc == "VND" and dv is not None and tv is not None:
            val_refs.append(cus.source_file)
            if tv < dv * (Decimal("1") - _CUSTOMS_VALUE_TOL):
                val_warn.append(
                    f"{cus.source_file}: trị giá tính thuế {tv} VND < "
                    f"trị giá hóa đơn khai {dv} VND"
                )
    if val_fail:
        val_status = CheckRowStatus.FAIL
        val_detail = "; ".join(val_fail)
    elif val_compared == 0:
        val_status = CheckRowStatus.WARN
        val_detail = "không đo được đủ số liệu để đối chiếu chéo"
    elif val_warn:
        val_status = CheckRowStatus.WARN
        val_detail = "; ".join(val_warn)
    else:
        val_status = CheckRowStatus.PASS
        val_detail = "trị giá hóa đơn khai nhất quán với CI"
    rows.append(
        CheckRow(
            "customs_value",
            val_status,
            val_detail,
            tuple(dict.fromkeys(val_refs)),
        )
    )

    # -- clearance_arrival: ngày thông quan <-> ngày hàng đến ----------------
    # Clearance cannot precede physical arrival; the tờ khai's declared
    # arrival must equal the arrival notice's ETA.
    arr_fail: list[str] = []
    arr_refs: list[str] = []
    arr_compared = 0
    notices = by_type.get(DocType.ARRIVAL_NOTICE, [])
    for cus in cuss:
        cleared = _date_vn(cus.fields.get("cleared_at", ""))
        arrived = _date_vn(cus.fields.get("arrival_date", ""))
        if cleared and arrived:
            arr_compared += 1
            arr_refs.append(cus.source_file)
            if cleared < arrived:
                arr_fail.append(
                    f"{cus.source_file}: thông quan "
                    f"{cus.fields['cleared_at']} trước ngày hàng đến "
                    f"{cus.fields['arrival_date']} — trình tự không thể"
                )
        for n in notices:
            eta = _date_vn(n.fields.get("arrival_date", ""))
            if arrived and eta:
                arr_compared += 1
                arr_refs += [cus.source_file, n.source_file]
                if arrived != eta:
                    arr_fail.append(
                        f"ngày hàng đến: {cus.source_file} khai "
                        f"{cus.fields['arrival_date']} != "
                        f"{n.source_file} ETA "
                        f"{n.fields['arrival_date']}"
                    )
    if arr_fail:
        arr_status = CheckRowStatus.FAIL
        arr_detail = "; ".join(arr_fail)
    elif arr_compared == 0:
        arr_status = CheckRowStatus.WARN
        arr_detail = "không đo được đủ số liệu để đối chiếu chéo"
    else:
        arr_status = CheckRowStatus.PASS
        arr_detail = "ngày thông quan nhất quán với ngày hàng đến"
    rows.append(
        CheckRow(
            "clearance_arrival",
            arr_status,
            arr_detail,
            tuple(dict.fromkeys(arr_refs)),
        )
    )

    verdict = "fail" if any(
        r.status is CheckRowStatus.FAIL for r in rows
    ) else "pass"
    return DossierResult(rows=rows, verdict=verdict)

