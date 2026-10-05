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

    verdict = "fail" if any(
        r.status is CheckRowStatus.FAIL for r in rows
    ) else "pass"
    return DossierResult(rows=rows, verdict=verdict)

