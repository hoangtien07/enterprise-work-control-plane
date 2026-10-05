"""congno_doi_chieu outcome pack — đối chiếu công nợ 2 chiều (ta ↔ đối tác).

Spec 004: ingest (2 statement slots xlsx/csv), deterministic 1:1 doc-key
match engine (8 statuses, mirror-sign convention), golden fixture,
golden-free validators with the spec's 9-mutation plan, and the governed
e2e lifecycle (intake -> run -> ask-back -> approve -> seal ->
outcome/verify).

AC8 DoD: the pack must ride the register() seam — no app.py/router.py
edits beyond registration (the e2e exercises the real create_app()).
"""
import json
import re
import shutil
from dataclasses import replace
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from ewcp.api.app import create_app
from ewcp.kernel.outcome import CheckContext

FIX = Path(__file__).parent.parent / "fixtures" / "congno"


# -- ingest: statement -----------------------------------------------------------

def test_parse_statement_csv():
    from ewcp.outcomes.congno_doi_chieu.ingest.statement import (
        parse_statement_file,
    )

    rows = parse_statement_file(FIX / "ours" / "congno_ta_2025-09.csv")
    assert len(rows) == 9
    by_no = [r for r in rows if r.doc_no == "HD-001"][0]
    assert by_no.source_file == "congno_ta_2025-09.csv"
    assert len(by_no.source_sha256) == 64
    assert by_no.doc_date == "2025-09-02"
    assert by_no.period == "2025-09"
    assert by_no.debit == Decimal("1000000")
    assert by_no.credit == Decimal("0")
    assert by_no.currency == "VND"
    # header sits under a 2-line title banner — still found by scan
    assert by_no.row_no == 4
    # the unnumbered row keeps its blank doc_no (match side flags it)
    assert any(not r.doc_no for r in rows)


def test_parse_statement_xlsx_and_mirror_credit():
    from ewcp.outcomes.congno_doi_chieu.ingest.statement import (
        parse_statement_file,
    )

    rows = parse_statement_file(
        FIX / "counterparty" / "congno_dt_bo_sung.xlsx"
    )
    (row,) = rows
    assert row.doc_no == "HD-009"
    assert row.credit == Decimal("900000")
    assert row.debit == Decimal("0")
    assert row.period == "2025-09"


def test_parse_statement_missing_doc_no_column():
    from ewcp.outcomes.congno_doi_chieu.ingest.statement import (
        StatementParseError,
        parse_statement_file,
    )

    with pytest.raises(StatementParseError):
        parse_statement_file(FIX / "corrupt" / "congno_bad.csv")


def test_parse_period_variants():
    from ewcp.outcomes.congno_doi_chieu.ingest.statement import parse_period

    assert parse_period("2025-9", "f", 1) == "2025-09"
    assert parse_period("09/2025", "f", 1) == "2025-09"
    assert parse_period("tháng 9 năm 2025", "f", 1) == "2025-09"
    assert parse_period("15/09/2025", "f", 1) == "2025-09"  # date -> month
    assert parse_period("", "f", 1) == ""


# -- pipeline ingest -------------------------------------------------------------

def _pipeline(tmp_path, ours_dir=None, cp_dir=None, **kw):
    from ewcp.outcomes.congno_doi_chieu.pipeline import CongnoPipeline

    kw.setdefault("partner_name", "Cong ty Doi Tac Mau")
    return CongnoPipeline(
        ours_dir if ours_dir is not None else FIX / "ours",
        cp_dir if cp_dir is not None else FIX / "counterparty",
        tmp_path / "out",
        **kw,
    )


def test_pipeline_ingest_loads_both_slots(tmp_path):
    p = _pipeline(tmp_path)
    p.ingest()
    assert p.ingest_errors == []
    assert len(p.ours) == 10          # 9 csv + 1 xlsx
    assert len(p.counterparty) == 8   # 7 csv + 1 xlsx
    # recorded input hashes cover every statement FILE
    assert len(p.input_hashes) == 2 + 2
    canon = p.canonicals()
    assert set(canon) == {"ours", "counterparty"}


def test_pipeline_quarantines_corrupt_file(tmp_path):
    work = tmp_path / "in"
    shutil.copytree(FIX / "ours", work / "ours")
    shutil.copy2(
        FIX / "corrupt" / "congno_bad.csv", work / "ours" / "congno_bad.csv"
    )
    p = _pipeline(tmp_path, ours_dir=work / "ours")
    p.ingest()
    assert any("congno_bad.csv" in e for e in p.ingest_errors)
    # the bad file is quarantined (name+sha), the good files still load
    assert {q["name"] for q in p.quarantined_files} == {"congno_bad.csv"}
    assert len(p.ours) == 10


# -- match engine ----------------------------------------------------------------

def _match(tmp_path, **kw):
    p = _pipeline(tmp_path, **kw)
    p.ingest()
    p.analyze()
    return p


def test_match_golden_statuses(tmp_path):
    """AC2: every fixture row resolves to its golden status."""
    p = _match(tmp_path)
    expected = json.loads((FIX / "expected_statuses.json").read_text())
    got = {r.source: r.status.value for r in p.result.rows}
    assert got == expected
    assert p.result.verdict == "fail"  # fail-severity rows present


def test_match_row_amounts_and_refs(tmp_path):
    p = _match(tmp_path)
    rows = {r.source: r for r in p.result.rows}
    m = rows["doc:hd001"]
    assert m.our_amount == Decimal("1000000")
    assert m.cp_amount == Decimal("1000000")
    assert m.line_refs == (
        "ours:congno_ta_2025-09.csv:L4",
        "cp:congno_dt_2025-09.csv:L4",
    )
    assert "congno_ta_2025-09.csv" in m.sources
    assert "congno_dt_2025-09.csv" in m.sources
    # dup rows consume one line each and name their peers
    d = rows["dup:ours:congno_ta_2025-09.csv:L10"]
    assert "duplicate" in d.flags
    assert d.line_refs == ("ours:congno_ta_2025-09.csv:L10",)


def test_mirror_sign_convention(tmp_path):
    """AC3: ours debit ↔ cp credit pair as equal; the flip flag
    re-reads the same bytes under the same-direction convention."""
    ours = [_row(doc_no="HD-1", debit="1000000")]
    cp_mirror = [_row(doc_no="HD-1", credit="1000000")]
    from ewcp.outcomes.congno_doi_chieu.match.match import (
        MatchParams,
        run_match,
    )

    (row,) = run_match(ours, cp_mirror, MatchParams()).rows
    assert row.status.value == "MATCHED"
    # a counterparty statement already written in our direction needs
    # the flag — same bytes read under mirror would flip the sign
    (row2,) = run_match(
        ours, [_row(doc_no="HD-1", debit="1000000")], MatchParams()
    ).rows
    assert row2.status.value == "AMOUNT_DIFF"  # -1M vs +1M
    (row3,) = run_match(
        ours,
        [_row(doc_no="HD-1", debit="1000000")],
        MatchParams(cp_same_direction=True),
    ).rows
    assert row3.status.value == "MATCHED"


def _row(doc_no="", debit="0", credit="0", period="2025-09",
         currency="VND", doc_date="2025-09-01", row_no=2):
    from ewcp.outcomes.congno_doi_chieu.model import StatementRow

    return StatementRow(
        source_file="f.csv", source_sha256="a" * 64, row_no=row_no,
        doc_no=doc_no, doc_date=doc_date, period=period,
        debit=Decimal(debit), credit=Decimal(credit), currency=currency,
    )


def test_amount_tolerance(tmp_path):
    """Tolerance context flips the same data between AMOUNT_DIFF and
    MATCHED — 100k diff under a 200k tolerance."""
    from ewcp.outcomes.congno_doi_chieu.match.match import (
        MatchParams,
        run_match,
    )

    ours = [_row(doc_no="HD-1", debit="1000000")]
    cp = [_row(doc_no="HD-1", credit="1100000")]
    (r0,) = run_match(ours, cp, MatchParams()).rows
    assert r0.status.value == "AMOUNT_DIFF"
    (r1,) = run_match(
        ours, cp, MatchParams(amount_tolerance=Decimal("200000"))
    ).rows
    assert r1.status.value == "MATCHED"


def test_ky_out_of_period_flag(tmp_path):
    from ewcp.outcomes.congno_doi_chieu.match.match import (
        MatchParams,
        run_match,
    )

    ours = [_row(doc_no="HD-1", debit="1000000", period="2025-09")]
    cp = [_row(doc_no="HD-1", credit="1000000", period="2025-09")]
    (row,) = run_match(ours, cp, MatchParams(ky="2025-08")).rows
    assert row.status.value == "NEEDS_REVIEW"
    assert "out_of_period" in row.flags


def test_unnumbered_rows_needs_review(tmp_path):
    from ewcp.outcomes.congno_doi_chieu.match.match import (
        MatchParams,
        run_match,
    )

    ours = [_row(doc_no="", debit="1000000")]
    cp = [_row(doc_no="HD-9", credit="1000000")]
    res = run_match(ours, cp, MatchParams())
    by_src = {r.source: r for r in res.rows}
    assert any(
        s.startswith("nr:ours:") for s in by_src
    )
    assert by_src["cp:hd9"].status.value == "MISSING_OURS"


# -- export ------------------------------------------------------------------------

def _clean_pipeline(tmp_path):
    return _pipeline(
        tmp_path,
        ours_dir=FIX / "clean" / "ours",
        cp_dir=FIX / "clean" / "counterparty",
    )


def test_export_writes_three_deliverables(tmp_path):
    p = _clean_pipeline(tmp_path)
    p.ingest(); p.analyze(); p.export()
    assert {d.kind for d in p.deliverables} == {
        "doi_chieu_xlsx", "congno_json", "ingest_report",
    }
    xlsx = Path(p.deliverables[0].uri)
    wb = load_workbook(xlsx)
    assert wb.sheetnames == ["doi_chieu", "chenh_lech"]
    ws = wb["doi_chieu"]
    assert ws.max_row - 1 == len(p.result.rows)  # header + one row each
    # result json carries verdict + rows + two-side totals + input hashes
    js = json.loads((p.out_dir / "congno_result.json").read_text())
    assert js["verdict"] == "pass"
    assert len(js["rows"]) == len(p.result.rows)
    assert "ours" in js["totals"] and "counterparty" in js["totals"]
    assert "net_diff" in js
    recorded = js["inputs"]["documents"]
    assert {d["file"] for d in recorded} == set(p.input_hashes)
    assert {d["slot"] for d in recorded} == {
        "our_statement", "counterparty_statement",
    }
    for d in recorded:
        assert len(d["sha256"]) == 64


# -- validators (build_checks) -----------------------------------------------------

def _canon_and_ctx(p, tmp_path, extra_ctx=None):
    ctx = CheckContext(
        task_context={
            "partner_name": "Cong ty Doi Tac Mau",
            "ky": "",
            "amount_tolerance": 0.0,
            "counterparty_same_direction": False,
            **(extra_ctx or {}),
        },
        input_paths={
            "our_statement": Path(p.ours_dir),
            "counterparty_statement": Path(p.cp_dir),
        },
        out_dir=p.out_dir,
    )
    return p.canonicals(), ctx


def _check_names(checks):
    return {c.name: c for c in checks}


def test_validators_pass_on_clean_run(tmp_path):
    from ewcp.outcomes.congno_doi_chieu.spec import build_checks

    p = _clean_pipeline(tmp_path)
    p.ingest(); p.analyze(); p.export()
    canon, ctx = _canon_and_ctx(p, tmp_path)
    checks = _check_names(
        build_checks(canon, p.result, p.deliverables, ctx)
    )
    assert set(checks) >= {
        "input_partition", "amount_conservation", "verdict_recompute",
        "traceability", "congno_outcome", "deliverable_integrity",
    }
    assert all(c.result.value == "pass" for c in checks.values())


def _fail_map(checks):
    return {c.name for c in checks if c.result.value == "fail"}


def test_mutation_drop_ours_row(tmp_path):
    """Spec mutation 1: remove an ours row -> partition FAIL."""
    from ewcp.outcomes.congno_doi_chieu.spec import build_checks

    p = _clean_pipeline(tmp_path)
    p.ingest(); p.analyze(); p.export()
    canon, ctx = _canon_and_ctx(p, tmp_path)
    canon["ours"] = canon["ours"][:-1]
    fails = _fail_map(build_checks(canon, p.result, p.deliverables, ctx))
    assert "input_partition" in fails


def test_mutation_bump_ours_debit(tmp_path):
    """Spec mutation 2: our amount +1 -> conservation + recompute FAIL."""
    from ewcp.outcomes.congno_doi_chieu.spec import build_checks

    p = _clean_pipeline(tmp_path)
    p.ingest(); p.analyze(); p.export()
    canon, ctx = _canon_and_ctx(p, tmp_path)
    r0 = canon["ours"][0]
    canon["ours"] = [
        replace(r0, debit=r0.debit + 1)
        if r is r0 else r
        for r in canon["ours"]
    ]
    fails = _fail_map(build_checks(canon, p.result, p.deliverables, ctx))
    assert "amount_conservation" in fails or "verdict_recompute" in fails


def test_mutation_shift_period(tmp_path):
    """Spec mutation 3: period edit -> TIMING_DIFF re-derived -> FAIL."""
    from ewcp.outcomes.congno_doi_chieu.spec import build_checks

    p = _clean_pipeline(tmp_path)
    p.ingest(); p.analyze(); p.export()
    canon, ctx = _canon_and_ctx(p, tmp_path)
    r0 = canon["counterparty"][0]
    canon["counterparty"] = [
        replace(r0, period="2025-08")
        if r is r0 else r
        for r in canon["counterparty"]
    ]
    fails = _fail_map(build_checks(canon, p.result, p.deliverables, ctx))
    assert {"amount_conservation", "verdict_recompute"} & fails


def test_mutation_duplicate_result_row(tmp_path):
    """Spec mutation 4: duplicated result row -> partition FAIL."""
    from ewcp.outcomes.congno_doi_chieu.spec import build_checks

    p = _clean_pipeline(tmp_path)
    p.ingest(); p.analyze(); p.export()
    canon, ctx = _canon_and_ctx(p, tmp_path)
    dup_result = replace(p.result, rows=p.result.rows + (p.result.rows[0],))
    fails = _fail_map(build_checks(canon, dup_result, p.deliverables, ctx))
    assert "input_partition" in fails


def test_mutation_flip_status_on_disk(tmp_path):
    """Spec mutation 5: edited congno_result.json -> integrity FAIL."""
    from ewcp.outcomes.congno_doi_chieu.spec import build_checks

    p = _clean_pipeline(tmp_path)
    p.ingest(); p.analyze(); p.export()
    canon, ctx = _canon_and_ctx(p, tmp_path)
    js_path = p.out_dir / "congno_result.json"
    data = json.loads(js_path.read_text())
    data["rows"][0]["status"] = "AMOUNT_DIFF"
    js_path.write_text(json.dumps(data, ensure_ascii=False, indent=2))
    fails = _fail_map(build_checks(canon, p.result, p.deliverables, ctx))
    assert "deliverable_integrity" in fails


def test_mutation_edit_input_byte(tmp_path):
    """Spec mutation 6: input edited post-ingest -> traceability FAIL."""
    from ewcp.outcomes.congno_doi_chieu.spec import build_checks

    work = tmp_path / "in"
    shutil.copytree(FIX / "clean" / "ours", work / "ours")
    shutil.copytree(FIX / "clean" / "counterparty", work / "cp")
    p = _pipeline(tmp_path, ours_dir=work / "ours", cp_dir=work / "cp")
    p.ingest(); p.analyze(); p.export()
    canon, ctx = _canon_and_ctx(p, tmp_path)
    # touch one input byte after the run
    f = next((work / "ours").iterdir())
    f.write_bytes(f.read_bytes() + b"x")
    fails = _fail_map(build_checks(canon, p.result, p.deliverables, ctx))
    assert "traceability" in fails


def test_mutation_drop_xlsx_row(tmp_path):
    """Spec mutation 7: drop a doi_chieu.xlsx row -> integrity FAIL."""
    from ewcp.outcomes.congno_doi_chieu.spec import build_checks

    p = _clean_pipeline(tmp_path)
    p.ingest(); p.analyze(); p.export()
    canon, ctx = _canon_and_ctx(p, tmp_path)
    xlsx = next(d for d in p.deliverables if d.kind == "doi_chieu_xlsx")
    wb = load_workbook(xlsx.uri)
    ws = wb["doi_chieu"]
    ws.delete_rows(2, 1)
    wb.save(xlsx.uri)
    fails = _fail_map(build_checks(canon, p.result, p.deliverables, ctx))
    assert "deliverable_integrity" in fails


def test_mutation_cp_currency_change(tmp_path):
    """Spec mutation 8: currency edit -> CURRENCY_MISMATCH re-derived."""
    from ewcp.outcomes.congno_doi_chieu.spec import build_checks

    p = _clean_pipeline(tmp_path)
    p.ingest(); p.analyze(); p.export()
    canon, ctx = _canon_and_ctx(p, tmp_path)
    canon["counterparty"] = [
        replace(r, currency="USD") for r in canon["counterparty"]
    ]
    fails = _fail_map(build_checks(canon, p.result, p.deliverables, ctx))
    assert {"amount_conservation", "verdict_recompute"} & fails


def test_mutation_edit_net_diff_on_disk(tmp_path):
    """Spec mutation 9: edited totals in json -> integrity FAIL."""
    from ewcp.outcomes.congno_doi_chieu.spec import build_checks

    p = _clean_pipeline(tmp_path)
    p.ingest(); p.analyze(); p.export()
    canon, ctx = _canon_and_ctx(p, tmp_path)
    js_path = p.out_dir / "congno_result.json"
    data = json.loads(js_path.read_text())
    data["net_diff"] = "999999999"
    js_path.write_text(json.dumps(data, ensure_ascii=False, indent=2))
    fails = _fail_map(build_checks(canon, p.result, p.deliverables, ctx))
    assert "deliverable_integrity" in fails


def test_congno_outcome_blocks_undisposed_fail(tmp_path):
    """verdict=fail must not seal unless a human disposition exists."""
    from ewcp.outcomes.congno_doi_chieu.spec import build_checks

    p = _match(tmp_path)  # full fixture -> verdict "fail"
    canon, ctx = _canon_and_ctx(p, tmp_path)
    checks = _check_names(build_checks(canon, p.result, (), ctx))
    assert checks["congno_outcome"].result.value == "fail"
    ctx_disposed = CheckContext(
        task_context={**ctx.task_context, "congno_disposed": True},
        input_paths=ctx.input_paths, out_dir=ctx.out_dir,
    )
    checks2 = _check_names(build_checks(canon, p.result, (), ctx_disposed))
    assert checks2["congno_outcome"].result.value == "pass"


# -- e2e governed lifecycle (TestClient) --------------------------------------------

def _uploads(ours_dir=FIX / "ours", cp_dir=FIX / "counterparty"):
    files = [
        ("our_statement", (p.name, p.read_bytes(), "application/octet-stream"))
        for p in sorted(ours_dir.iterdir())
    ]
    files += [
        (
            "counterparty_statement",
            (p.name, p.read_bytes(), "application/octet-stream"),
        )
        for p in sorted(cp_dir.iterdir())
    ]
    return files


def _post_congno(client, files, **data):
    form = {
        "intent": "đối chiếu công nợ với đối tác kỳ 2025-09",
        "tenant_id": "demo",
        "partner_name": "Cong ty Doi Tac Mau",
    }
    form.update(data)
    return client.post("/tasks", data=form, files=files)


@pytest.fixture()
def client(tmp_path):
    app = create_app(store_dir=tmp_path / "store", work_dir=tmp_path / "work")
    return TestClient(app)


def _decide(client, wid, decision_id, answer):
    resp = client.post(
        f"/workruns/{wid}/decisions",
        json={"decided_by": "kt@x.vn", "answer": answer,
              "decision_id": decision_id},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_e2e_full_lifecycle(client):
    """intake -> run -> ask-back x2 -> approve -> seal -> outcome."""
    resp = _post_congno(client, _uploads())
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["outcome_type"] == "congno_doi_chieu"
    assert body["status"] == "candidate_complete"
    wid = body["workrun_id"]

    # pack ask-backs: exceptions + anomaly — dispatched by slug
    assert len(body["pending_questions"]) == 2
    exc_q = next(q for q in body["pending_questions"]
                 if q["kind"] == "option_choice")
    anom_q = next(q for q in body["pending_questions"]
                  if q["kind"] == "anomaly_confirm")
    exc_ids = {o["id"] for o in exc_q["options_v2"]}
    assert exc_ids == {"accept_difference", "hold_balance",
                       "fix_statement_rerun"}
    anom_ids = {o["id"] for o in anom_q["options_v2"]}
    assert anom_ids == {"confirm_accurate", "flag_manual_review"}

    for q, slug in (
        (exc_q, "accept_difference"),
        (anom_q, "confirm_accurate"),
    ):
        body = _decide(client, wid, q["decision_id"], slug)

    # approve seals: all spec checks + approval present in the manifest
    resp = client.post(
        f"/workruns/{wid}/decisions",
        json={"decided_by": "kt@x.vn", "answer": "approve"},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "verified"
    man = client.get(f"/workruns/{wid}/manifest").json()
    names = {c["name"] for c in man["checks"]}
    assert {
        "input_partition", "amount_conservation", "verdict_recompute",
        "traceability", "congno_outcome", "deliverable_integrity",
        "human_approval",
    } <= names
    assert all(c["result"] == "pass" for c in man["checks"])
    assert man["deliverables"]

    # /outcome serves the sealed congno_result.json
    resp = client.get(f"/workruns/{wid}/outcome")
    assert resp.status_code == 200
    result = resp.json()["result"]
    # uploaded files land as NNNN-{basename} — strip the prefix from the
    # file-name component of row sources before comparing to golden
    # (only dup/amb/nr sources embed a filename, after the side tag)
    def _norm(s):
        return re.sub(
            r"^((?:dup|amb|nr):(?:ours|cp):)\d{4}-", r"\1", s
        )

    got = {_norm(r["source"]): r["status"] for r in result["rows"]}
    expected = json.loads((FIX / "expected_statuses.json").read_text())
    for src, st in expected.items():
        assert got[src] == st, f"{src}: {got.get(src)} != {st}"
    assert result["verdict"] == "fail"  # sealed as dispositioned-fail
    # the "ai nợ ai" answer rides inside the sealed result
    assert Decimal(result["net_diff"]) == (
        Decimal(result["totals"]["ours"]["net"])
        - Decimal(result["totals"]["counterparty"]["net"])
    )


def test_e2e_counts_are_pack_owned(client):
    """Run view `counts` carries THIS pack's spec.summarize keys —
    not zero-filled recon/dossier counters."""
    resp = _post_congno(client, _uploads())
    assert resp.status_code == 200, resp.text
    wid = resp.json()["workrun_id"]

    counts = client.get(f"/workruns/{wid}").json()["counts"]
    assert counts["rows_ours"] > 0
    assert counts["rows_cp"] > 0
    for v in counts.values():
        assert type(v) is int
    assert "book_rows" not in counts
    assert "docs" not in counts
    assert "pos" not in counts


def test_e2e_fix_statement_rerun_resets_disposition(client):
    """AC6: fix_statement_rerun pauses -> resupply -> same run resumes;
    the first attempt's disposition does not leak into the new attempt."""
    resp = _post_congno(client, _uploads())
    body = resp.json()
    wid = body["workrun_id"]
    exc_q = next(q for q in body["pending_questions"]
                 if q["kind"] == "option_choice")
    body = _decide(client, wid, exc_q["decision_id"], "fix_statement_rerun")
    assert body["status"] == "awaiting_input"
    assert any(q["kind"] == "missing_input"
               for q in body["pending_questions"])

    # resupply the same batch -> attempt resumes on the same workrun
    resp = client.post(f"/tasks/{wid}/inputs", files=_uploads())
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["workrun_id"] == wid
    assert body["status"] == "candidate_complete"
    assert len(body["pending_questions"]) == 2


def test_e2e_missing_statement_asks_for_input(client):
    """Both slots required — one side missing -> missing_input ask."""
    files = [u for u in _uploads() if u[0] != "counterparty_statement"]
    resp = _post_congno(client, files)
    body = resp.json()
    assert body["status"] == "awaiting_input"
    q = body["pending_questions"][0]
    assert q["kind"] == "missing_input"


def test_e2e_verify_pass_then_tamper_fail(client):
    """AC7: /verify on manifest + doi_chieu.xlsx -> PASS; one edited
    byte of the xlsx -> FAIL."""
    resp = _post_congno(
        client,
        _uploads(ours_dir=FIX / "clean" / "ours",
                 cp_dir=FIX / "clean" / "counterparty"),
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "candidate_complete"
    wid = body["workrun_id"]
    resp = client.post(
        f"/workruns/{wid}/decisions",
        json={"decided_by": "kt@x.vn", "answer": "approve"},
    )
    assert resp.json()["status"] == "verified"

    ev = client.get(f"/workruns/{wid}/evidence").json()
    dl = client.get(f"/workruns/{wid}").json()["deliverables"]

    def verify_files(tamper=False):
        files = []
        for d in dl:
            content = client.get(
                f"/workruns/{wid}/deliverables/{d['deliverable_id']}"
            ).content
            name = Path(d["uri"]).name
            if tamper and name == "doi_chieu.xlsx":
                content += b"!"
            files.append(("files", (name, content)))
        return client.post(
            "/verify",
            files=[("evidence_json", ("evidence.json", json.dumps(ev)))]
            + files,
        )

    resp = verify_files()
    assert resp.status_code == 200, resp.text
    assert resp.json()["verdict"] == "PASS"
    assert resp.json()["manifest_ok"] is True

    resp = verify_files(tamper=True)
    assert resp.status_code == 200
    assert resp.json()["verdict"] == "FAIL"
    assert any(a["ok"] is False for a in resp.json()["artifacts"])
