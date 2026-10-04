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
    DocType.MANIFEST,
    DocType.CUSTOMS_DECL,
)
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
    qty_problems: list[str] = []
    ci, pkl = first(DocType.COMMERCIAL_INVOICE), first(DocType.PACKING_LIST)
    ci_qty = _dec(ci.fields.get("total_qty")) if ci else None
    pkl_qty = _dec(pkl.fields.get("total_qty")) if pkl else None
    if ci_qty is not None and pkl_qty is not None and ci_qty != pkl_qty:
        qty_problems.append(f"CI {ci_qty} != PKL {pkl_qty} (số lượng)")
    man = first(DocType.MANIFEST)
    man_pieces = _dec(man.fields.get("pieces")) if man else None
    pkl_boxes = _dec(pkl.fields.get("box_count")) if pkl else None
    if man_pieces is not None and pkl_boxes is not None:
        if man_pieces != pkl_boxes:
            qty_problems.append(
                f"manifest {man_pieces} kiện != PKL {pkl_boxes} thùng"
            )
    cus = first(DocType.CUSTOMS_DECL)
    cus_pieces = _dec(cus.fields.get("pieces")) if cus else None
    if man_pieces is not None and cus_pieces is not None:
        if man_pieces != cus_pieces:
            qty_problems.append(
                f"manifest {man_pieces} kiện != tờ khai {cus_pieces}"
            )
    deb = first(DocType.DEBIT_NOTE)
    deb_pkgs = _dec(deb.fields.get("packages")) if deb else None
    if deb_pkgs is not None and man_pieces is not None:
        if deb_pkgs != man_pieces:
            qty_problems.append(
                f"debit {deb_pkgs} gói != manifest {man_pieces} kiện"
            )
    qty_refs = [
        d.source_file
        for d in (ci, pkl, man, cus, deb)
        if d is not None
    ]
    rows.append(
        CheckRow(
            "quantity_consistency",
            CheckRowStatus.FAIL if qty_problems else CheckRowStatus.PASS,
            "; ".join(qty_problems) or "số lượng/kiện nhất quán",
            tuple(qty_refs),
        )
    )

    # -- weight_consistency: manifest gross <-> customs <-> debit -----------
    wt_problems: list[str] = []
    man_gross = _dec(man.fields.get("gross_kg")) if man else None
    cus_gross = _dec(cus.fields.get("gross_kgm")) if cus else None
    deb_kgs = _dec(deb.fields.get("kgs")) if deb else None
    if man_gross is not None and cus_gross is not None:
        if man_gross != cus_gross:
            wt_problems.append(
                f"manifest {man_gross}kg != tờ khai {cus_gross}kg"
            )
    if man_gross is not None and deb_kgs is not None:
        if man_gross != deb_kgs:
            wt_problems.append(
                f"manifest {man_gross}kg != debit {deb_kgs}kg"
            )
    wt_refs = [
        d.source_file for d in (man, cus, deb) if d is not None
    ]
    rows.append(
        CheckRow(
            "weight_consistency",
            CheckRowStatus.FAIL if wt_problems else CheckRowStatus.PASS,
            "; ".join(wt_problems) or "trọng lượng nhất quán",
            tuple(wt_refs),
        )
    )

    # -- party_consistency: CI buyer tokens must appear in manifest text ----
    # Trade names differ legitimately (short vs registered form); we only
    # require that *significant* buyer tokens survive in the consignee doc.
    if ci and man and ci.fields.get("buyer"):
        buyer_core = _core_name(ci.fields["buyer"])
        consignee_core = _core_name(man.fields.get("consignee", ""))
        match = (
            bool(buyer_core)
            and bool(consignee_core)
            and (buyer_core in consignee_core
                 or consignee_core in buyer_core)
        )
        rows.append(
            CheckRow(
                "party_consistency",
                CheckRowStatus.FAIL
                if not match
                else CheckRowStatus.PASS,
                (
                    f"buyer '{ci.fields['buyer']}' không khớp consignee "
                    f"'{man.fields.get('consignee', '')}'"
                    if not match
                    else "buyer/consignee khớp"
                ),
                (ci.source_file, man.source_file),
            )
        )
    else:
        rows.append(
            CheckRow(
                "party_consistency",
                CheckRowStatus.WARN,
                "thiếu CI buyer hoặc manifest — không đối chiếu được",
                tuple(
                    d.source_file for d in (ci, man) if d is not None
                ),
            )
        )

    verdict = "fail" if any(
        r.status is CheckRowStatus.FAIL for r in rows
    ) else "pass"
    return DossierResult(rows=rows, verdict=verdict)

