"""erp_payables_observe tests — bounded as_of single-supplier AP
observation inside erp_reads. HTTP mocked at httpx boundary (the wire
is asserted, never fabricated).
"""
from __future__ import annotations

import json
import urllib.parse
from pathlib import Path

import httpx
import pytest

from ewcp.erp_delegation import delegated_erp_call
from ewcp.kernel.errors import CapabilityDenied, VerificationFailed
from ewcp.kernel.evidence import CheckResult
from ewcp.kernel.gateway import CapabilityGateway, GrantIssuer
from ewcp.kernel.models import TaskMode, TaskRequest, TaskStatus
from ewcp.kernel.outcome import CheckContext, OutcomeRegistry
from ewcp.kernel.run import WorkRunEngine
from ewcp.kernel.strategy import (
    ExecutionContext,
    ExecutionStrategy,
    ExecutorRegistry,
)
from ewcp.outcomes.erp_reads import (
    ErpApiError,
    ErpClient,
    ErpReadsPipeline,
    ErpRequestError,
)
from ewcp.outcomes.erp_reads.pipeline import CAP_PAYABLES, _res
from ewcp.outcomes.erp_reads.source_refs import (
    parse_scope_ref,
    scope_binding,
    scope_ref,
)
from ewcp.outcomes.erp_reads.spec import SPEC, _extract_context, build_checks
from ewcp.runtime.deterministic import DeterministicExecutor

SITE = "https://erp.example"
_AP_ROW = {
    "posting_date": "2026-09-15", "party_type": "Supplier",
    "party": "EWCP Dev Supplier A1", "party_account": "Creditors",
    "voucher_type": "Purchase Invoice", "voucher_no": "ACC-PINV-2026-00001",
    "due_date": "2026-10-15", "invoiced": "1500000", "paid": "500000",
    "credit_note": "0", "outstanding": "1000000", "currency": "VND",
    "supplier_group": "Services", "bill_no": "INV-9", "age": 44,
}

# Sanitized snapshot of the real nonempty Accounts Payable envelope recorded
# from the local dev site (ap-local-integration/ap_probe_2026-10-29.json):
# one normalized dict invoice row plus the positional total row that
# frappe.desk.query_report.add_total_row appends. Labels/widths are omitted
# (parser-irrelevant); fieldname/fieldtype/options are exact.
_NATIVE_COLUMNS = [
    {"fieldname": "posting_date", "fieldtype": "Date", "options": None},
    {"fieldname": "party_type", "fieldtype": "Data", "options": None},
    {"fieldname": "party", "fieldtype": "Dynamic Link", "options": "party_type"},
    {"fieldname": "party_account", "fieldtype": "Link", "options": "Account"},
    {"fieldname": "cost_center", "fieldtype": "Data", "options": None},
    {"fieldname": "project", "fieldtype": "Link", "options": "Project"},
    {"fieldname": "voucher_type", "fieldtype": "Data", "options": None},
    {"fieldname": "voucher_no", "fieldtype": "Dynamic Link",
     "options": "voucher_type"},
    {"fieldname": "due_date", "fieldtype": "Date", "options": None},
    {"fieldname": "bill_no", "fieldtype": "Data", "options": None},
    {"fieldname": "bill_date", "fieldtype": "Date", "options": None},
    {"fieldname": "invoiced", "fieldtype": "Currency", "options": "currency"},
    {"fieldname": "paid", "fieldtype": "Currency", "options": "currency"},
    {"fieldname": "credit_note", "fieldtype": "Currency", "options": "currency"},
    {"fieldname": "outstanding", "fieldtype": "Currency", "options": "currency"},
    {"fieldname": "age", "fieldtype": "Int", "options": None},
    {"fieldname": "range0", "fieldtype": "Currency", "options": "currency"},
    {"fieldname": "range1", "fieldtype": "Currency", "options": "currency"},
    {"fieldname": "range2", "fieldtype": "Currency", "options": "currency"},
    {"fieldname": "range3", "fieldtype": "Currency", "options": "currency"},
    {"fieldname": "range4", "fieldtype": "Currency", "options": "currency"},
    {"fieldname": "range5", "fieldtype": "Currency", "options": "currency"},
    {"fieldname": "currency", "fieldtype": "Link", "options": "Currency"},
    {"fieldname": "supplier_group", "fieldtype": "Link",
     "options": "Supplier Group"},
]

_NATIVE_TOTAL = ["", "", "", "", "", "", "", "", "", "", "", 100.0, "", "",
                 100.0, "", "", 100.0, "", "", "", "", "USD", ""]

_NATIVE_ROW = {
    "account_currency": "USD", "age": 0, "bill_date": "2026-10-20",
    "bill_no": "EWCP-AP-20261028-01", "cost_center": None,
    "credit_note": 0.0, "credit_note_in_account_currency": 0.0,
    "currency": "USD", "due_date": "2026-10-20",
    "invoice_grand_total": 100.0, "invoiced": 100.0,
    "invoiced_in_account_currency": 100.0, "name": "ACC-PINV-2026-00001",
    "outstanding": 100.0, "outstanding_in_account_currency": 100.0,
    "paid": 0.0, "paid_in_account_currency": 0.0,
    "party": "EWCP Dev Supplier A1", "party_account": "Creditors - EDA",
    "party_type": "Supplier", "posting_date": "2026-10-28",
    "project": None, "range0": 0.0, "range1": 100.0, "range2": 0.0,
    "range3": 0.0, "range4": 0.0, "range5": 0.0, "remarks": None,
    "supplier_group": "Services", "supplier_name": "EWCP Dev Supplier A1",
    "total_due": 100.0, "voucher_no": "ACC-PINV-2026-00001",
    "voucher_type": "Purchase Invoice",
}


class _ApSite:
    """Fake Frappe site emitting a real-shaped query_report envelope."""

    def __init__(self, status: int = 200, rows=None, msg=None):
        self.status = status
        self.rows = rows if rows is not None else [dict(_AP_ROW)]
        self.msg = msg
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.status >= 400:
            return httpx.Response(
                self.status,
                json={"errors": [{"type": "PermissionError",
                                  "message": "denied"}]},
            )
        if request.url.path.endswith("frappe.auth.get_logged_user"):
            return httpx.Response(
                200, json={"message": "ewcp-agent@ewcp.dev"})
        msg = self.msg if self.msg is not None else {
            "result": self.rows, "columns": [{}],
            "skip_total_row": 0, "add_total_row": True,
            "execution_time": 0.01,
        }
        return httpx.Response(200, json={"message": msg})

    def report_calls(self) -> list[httpx.Request]:
        return [r for r in self.requests if "query_report.run" in str(r.url)]


def _client(site) -> ErpClient:
    http = httpx.Client(
        base_url="http://erp.test",
        transport=httpx.MockTransport(site),
    )
    return ErpClient("http://erp.test", "k", "s", http=http)


def _ctx(**kw) -> dict:
    ctx = {
        "capability": CAP_PAYABLES,
        "purpose": "as_of",
        "company": "EWCP Dev Company A",
        "supplier": "EWCP Dev Supplier A1",
        "report_date": "2026-10-29",
    }
    ctx.update(kw)
    return ctx


def _pipe(tmp_path: Path, client: ErpClient, **ctx) -> ErpReadsPipeline:
    return ErpReadsPipeline(
        task=TaskRequest(intent="ap observe", context=_ctx(**ctx)),
        run_input=tmp_path / "in",
        out_parent=tmp_path / "out",
        run_id="r1",
        client=client,
    )


def _run(p: ErpReadsPipeline) -> None:
    with delegated_erp_call(request_base=SITE):
        p.run()


# -- pre-network validation (fail-closed, zero requests) ---------------------


@pytest.mark.parametrize(
    "ctx_kw",
    [{"supplier": ""}, {"company": ""}, {"report_date": ""},
     {"report_date": "not-a-date"}, {"report_date": "2026-13-99"},
     {"purpose": "period_transactions"}, {"purpose": ""}],
)
def test_payables_scope_rejected_before_network(tmp_path, ctx_kw):
    site = _ApSite()
    p = _pipe(tmp_path, _client(site), **ctx_kw)
    with pytest.raises(ErpRequestError):
        _run(p)
    assert site.requests == []  # never touched the wire


def test_payables_requested_fields_allowlist(tmp_path):
    site = _ApSite()
    p = _pipe(tmp_path, _client(site), requested_fields=["bill_no"])
    with pytest.raises(ErpRequestError):
        _run(p)
    assert site.requests == []


# -- wire contract ------------------------------------------------------------


def test_payables_fixed_filters_on_wire(tmp_path):
    site = _ApSite()
    _run(_pipe(tmp_path, _client(site)))
    rep_req = [r for r in site.requests if "query_report.run" in str(r.url)][0]
    q = urllib.parse.parse_qs(rep_req.url.query.decode())
    assert q["report_name"] == ["Accounts Payable"]
    sent = json.loads(q["filters"][0])
    assert sent == {
        "company": "EWCP Dev Company A",
        "report_date": "2026-10-29",
        "party_type": "Supplier",
        "party": ["EWCP Dev Supplier A1"],
    }


def test_payables_caller_cannot_widen_filters(tmp_path):
    """Caller-supplied filters/report/user never reach the wire."""
    site = _ApSite()
    _run(_pipe(tmp_path, _client(site),
               report="General Ledger", filters={"party": []},
               name="attacker"))
    rep_req = [r for r in site.requests if "query_report.run" in str(r.url)][0]
    sent = json.loads(
        urllib.parse.parse_qs(rep_req.url.query.decode())["filters"][0])
    assert sent["party"] == ["EWCP Dev Supplier A1"]
    assert urllib.parse.parse_qs(rep_req.url.query.decode())[
        "report_name"] == ["Accounts Payable"]


# -- projection / evidence axes ------------------------------------------------


def test_payables_projection_evidence_axes(tmp_path):
    _run(_pipe(tmp_path, _client(_ApSite())))
    ev = json.loads(
        (tmp_path / "out" / "r1" / "evidence.json").read_text())
    res = json.loads(
        (tmp_path / "out" / "r1" / "erp_read_result.json").read_text())
    row = res["report_result"][0]
    assert "bill_no" not in row and "age" not in row
    assert row["outstanding"] == "1000000"
    assert ev["coverage"] == "declared"
    assert ev["temporal_consistency"] == "unknown"
    assert ev.get("data_revision") in (None, "unknown")
    assert ev["purpose"] == "as_of"
    assert ev["source_doc_ids"] == ["ACC-PINV-2026-00001"]


def test_payables_total_row_dropped_only_by_marker(tmp_path):
    """Total row dropped iff envelope add_total_row AND last row is the
    source-marked subtotal ({party:'Total',bold:1} with no voucher id).
    A real final data row is never dropped."""
    total = {"party": "Total", "bold": 1, "outstanding": "1000000"}
    p = _pipe(tmp_path, _client(_ApSite(rows=[dict(_AP_ROW), total])))
    _run(p)
    res = json.loads(
        (tmp_path / "out" / "r1" / "erp_read_result.json").read_text())
    assert [r.get("voucher_no") for r in res["report_result"]] == [
        "ACC-PINV-2026-00001"]

    tmp2 = tmp_path / "keep"
    real_last = dict(_AP_ROW, voucher_no="ACC-PINV-2026-00002")
    p2 = _pipe(tmp2, _client(_ApSite(rows=[dict(_AP_ROW), real_last])))
    _run(p2)
    res2 = json.loads(
        (tmp2 / "out" / "r1" / "erp_read_result.json").read_text())
    assert len(res2["report_result"]) == 2


def test_payables_empty_is_observation_not_verified(tmp_path):
    _run(_pipe(tmp_path, _client(_ApSite(rows=[]))))
    res = json.loads(
        (tmp_path / "out" / "r1" / "erp_read_result.json").read_text())
    ev = json.loads(
        (tmp_path / "out" / "r1" / "evidence.json").read_text())
    assert res["report_result"] == []
    assert ev["coverage"] in ("declared", "unknown")


# -- typed failures -------------------------------------------------------------


def test_payables_malformed_envelope(tmp_path):
    site = _ApSite(msg={"status": "ok"})  # no message.result list
    p = _pipe(tmp_path, _client(site))
    with pytest.raises(ErpApiError) as ei:
        _run(p)
    assert ei.value.error_class in ("malformed_response", "unsupported")


def test_payables_prepared_pending_not_success(tmp_path):
    site = _ApSite(msg={"status": "queued", "queue_position": 1})
    with pytest.raises(ErpApiError) as ei:
        _run(_pipe(tmp_path, _client(site)))
    assert ei.value.error_class == "unsupported"


def test_payables_denied_403_typed(tmp_path):
    with pytest.raises(ErpApiError) as ei:
        _run(_pipe(tmp_path, _client(_ApSite(status=403))))
    assert ei.value.error_class == "permission_denied"


# -- seal-time contract check ----------------------------------------------------


def test_payables_contract_check_passes_and_mutates(tmp_path):
    p = _pipe(tmp_path, _client(_ApSite()))
    _run(p)
    out_dir = tmp_path / "out" / "r1"
    ctx = CheckContext(out_dir=out_dir, task_context=_ctx())
    checks = {c.name: c for c in build_checks(
        {}, None, (), context=ctx)}
    assert "ap_observation_contract" in checks
    assert checks["ap_observation_contract"].result == CheckResult.PASS

    # mutation witness: inflating coverage to verified fails the check
    ev = json.loads((out_dir / "evidence.json").read_text())
    ev["coverage"] = "verified"
    (out_dir / "evidence.json").write_text(json.dumps(ev))
    checks2 = {c.name: c for c in build_checks(
        {}, None, (), context=ctx)}
    assert checks2["ap_observation_contract"].result == CheckResult.FAIL


def test_payables_grant_scope(tmp_path):
    p = _pipe(tmp_path, _client(_ApSite()))
    steps = {s.name: s for s in p.steps()}
    assert steps["fetch"].requires == (
        "read", "erp/erp_payables_observe/Accounts Payable")


# -- F1: authority/provenance pinned to the actual Accounts Payable read ------


def test_payables_grant_and_provenance_ignore_caller_labels(tmp_path):
    """Caller legacy report/doctype/filters cannot relabel the authority
    the kernel mints, the evidence report, or the scope-ref target."""
    site = _ApSite()
    p = _pipe(tmp_path, _client(site), report="General Ledger",
              doctype="Supplier", name="attacker",
              filters={"party": []}, limit=500)
    _run(p)
    ev = json.loads((tmp_path / "out" / "r1" / "evidence.json").read_text())
    fetch = {s.name: s for s in p.steps()}["fetch"]
    assert fetch.requires == (
        "read", "erp/erp_payables_observe/Accounts Payable")
    assert ev["report"] == "Accounts Payable"
    assert ev["doctype"] == ""
    target = parse_scope_ref(ev["source_scope_ref"]["native_id"])[1]
    assert target == "Accounts Payable"
    q = urllib.parse.parse_qs(site.report_calls()[0].url.query.decode())
    assert q["report_name"] == ["Accounts Payable"]


def test_payables_extracted_supplier_intent_keeps_fixed_scope(tmp_path):
    """Legitimate intent extraction still infers doctype=Supplier — the
    payables capability must normalize it away, not break the intent."""
    ctx = _extract_context("erp payables supplier EWCP Dev Supplier A1")
    assert ctx["capability"] == CAP_PAYABLES
    assert ctx.get("doctype") == "Supplier"
    ctx.update(purpose="as_of", company="EWCP Dev Company A",
               supplier="EWCP Dev Supplier A1", report_date="2026-10-29")
    p = ErpReadsPipeline(
        task=TaskRequest(intent="erp payables supplier", context=ctx),
        run_input=tmp_path / "in",
        out_parent=tmp_path / "out",
        run_id="r1",
        client=_client(_ApSite()),
    )
    _run(p)
    fetch = {s.name: s for s in p.steps()}["fetch"]
    assert fetch.requires == (
        "read", "erp/erp_payables_observe/Accounts Payable")


# -- F2: AP scope binding is the canonical producing query --------------------


def test_scope_binding_ap_binds_canonical_query_only():
    base = _ctx()
    cap, target, params = scope_binding(base)
    assert cap == CAP_PAYABLES
    assert target == "Accounts Payable"
    assert params == {
        "company": "EWCP Dev Company A",
        "supplier": "EWCP Dev Supplier A1",
        "report_date": "2026-10-29",
        "purpose": "as_of",
        "requested_fields": [],
    }
    digest = scope_ref(SITE, cap, target, params)["native_id"]

    hostile = dict(base, report="General Ledger", doctype="Supplier",
                   filters={"party": []}, fields=["bill_no"], limit=999,
                   name="attacker")
    cap2, target2, params2 = scope_binding(hostile)
    assert (cap2, target2, params2) == (cap, target, params)
    assert scope_ref(SITE, cap2, target2, params2)["native_id"] == digest

    ordered = dict(base, requested_fields=["party", "voucher_no"])
    reordered = dict(base, requested_fields='["voucher_no", "party"]')
    cap3, target3, params3 = scope_binding(ordered)
    cap4, target4, params4 = scope_binding(reordered)
    assert params3 == params4
    assert scope_ref(SITE, cap3, target3, params3)["native_id"] == scope_ref(
        SITE, cap4, target4, params4)["native_id"]

    other = dict(base, supplier="Other Supplier")
    cap5, target5, params5 = scope_binding(other)
    assert target5 == "Accounts Payable"
    assert scope_ref(SITE, cap5, target5, params5)["native_id"] != digest

    later = dict(base, report_date="2026-10-30")
    cap6, target6, params6 = scope_binding(later)
    assert scope_ref(SITE, cap6, target6, params6)["native_id"] != digest


def test_payables_scope_ref_follows_supplier_and_date(tmp_path):
    def run_scope(supplier, day, root):
        p = _pipe(root, _client(_ApSite()), supplier=supplier,
                  report_date=day)
        _run(p)
        ev = json.loads((root / "out" / "r1" / "evidence.json").read_text())
        return ev["source_scope_ref"]["native_id"]

    a = run_scope("S1", "2026-10-29", tmp_path / "a")
    same = run_scope("S1", "2026-10-29", tmp_path / "b")
    other_supplier = run_scope("S2", "2026-10-29", tmp_path / "c")
    other_date = run_scope("S1", "2026-10-30", tmp_path / "d")
    assert a == same
    assert a != other_supplier
    assert a != other_date


# -- F3: voucher lineage survives output projection ---------------------------


def test_payables_voucher_lineage_survives_projection(tmp_path):
    p = _pipe(tmp_path, _client(_ApSite()),
              requested_fields=["outstanding", "currency"])
    _run(p)
    res = json.loads(
        (tmp_path / "out" / "r1" / "erp_read_result.json").read_text())
    ev = json.loads((tmp_path / "out" / "r1" / "evidence.json").read_text())
    assert sorted(res["report_result"][0]) == ["currency", "outstanding"]
    assert ev["source_doc_ids"] == ["ACC-PINV-2026-00001"]


# -- F4: unflagged total-marker variant is recorded, never blindly dropped ---


def test_payables_unflagged_total_marker_recorded_not_dropped(tmp_path):
    total = {"party": "Total", "bold": 1, "outstanding": "1000000"}
    msg = {"result": [dict(_AP_ROW), total], "columns": [{}],
           "skip_total_row": 0}
    p = _pipe(tmp_path, _client(_ApSite(msg=msg)))
    _run(p)
    res = json.loads(
        (tmp_path / "out" / "r1" / "erp_read_result.json").read_text())
    ev = json.loads((tmp_path / "out" / "r1" / "evidence.json").read_text())
    assert len(res["report_result"]) == 2  # never blindly dropped
    assert ev["total_row_flag_absent"] is True
    assert ev["total_rows_dropped"] == 0


# -- F5: non-dict rows are typed malformed, never silently dropped -----------


def test_payables_non_dict_row_is_typed_malformed(tmp_path):
    site = _ApSite(rows=[["pos", "ACC-PINV-1"], dict(_AP_ROW)])
    p = _pipe(tmp_path, _client(site))
    with pytest.raises(ErpApiError) as ei:
        _run(p)
    assert ei.value.error_class == "malformed_response"
    assert not (tmp_path / "out" / "r1" / "erp_read_result.json").exists()


# -- native positional total row (frappe query_report.add_total_row) ---------


def _native_msg(**over):
    msg = {
        "result": [dict(_NATIVE_ROW), list(_NATIVE_TOTAL)],
        "columns": [dict(c) for c in _NATIVE_COLUMNS],
        "skip_total_row": 0,
        "add_total_row": True,
        "execution_time": 0.01,
    }
    msg.update(over)
    return msg


def _mut_mid_list(msg):
    msg["result"] = [dict(_NATIVE_ROW), list(_NATIVE_TOTAL), dict(_NATIVE_ROW)]
    return msg


def _mut_short_total(msg):
    msg["result"] = [dict(_NATIVE_ROW), list(_NATIVE_TOTAL)[:-1]]
    return msg


def _mut_identity_cell(msg):
    total = list(_NATIVE_TOTAL)
    total[2] = "EWCP Dev Supplier A1"  # party column
    msg["result"] = [dict(_NATIVE_ROW), total]
    return msg


def _mut_duplicate_columns(msg):
    msg["columns"][1]["fieldname"] = "posting_date"
    return msg


def _mut_missing_fieldname(msg):
    del msg["columns"][0]["fieldname"]
    return msg


def _mut_flag_off(msg):
    msg["add_total_row"] = False
    return msg


def _mut_skip_flag(msg):
    msg["skip_total_row"] = 1
    return msg


def _mut_non_numeric_amount(msg):
    total = list(_NATIVE_TOTAL)
    total[11] = "abc"  # invoiced (Currency)
    msg["result"] = [dict(_NATIVE_ROW), total]
    return msg


def _mut_currency_mismatch(msg):
    total = list(_NATIVE_TOTAL)
    total[22] = "EUR"  # currency (Link/Currency) must copy the first row
    msg["result"] = [dict(_NATIVE_ROW), total]
    return msg


def _mut_only_total(msg):
    msg["result"] = [list(_NATIVE_TOTAL)]
    return msg


def _mut_no_columns(msg):
    msg["columns"] = None
    return msg


def test_payables_native_positional_total_row_exact_envelope(tmp_path):
    """The exact preserved nonempty envelope: one invoice + trailing
    positional total. The total is dropped and counted; the invoice is
    observed with canonical provenance and honest axes."""
    site = _ApSite(msg=_native_msg())
    p = _pipe(tmp_path, _client(site))
    _run(p)
    res = json.loads(
        (tmp_path / "out" / "r1" / "erp_read_result.json").read_text())
    ev = json.loads((tmp_path / "out" / "r1" / "evidence.json").read_text())
    assert res["row_count"] == 1
    row = res["report_result"][0]
    assert row["voucher_no"] == "ACC-PINV-2026-00001"
    assert row["outstanding"] == 100.0
    assert row["currency"] == "USD"
    assert "remarks" not in row and "name" not in row
    assert ev["total_rows_dropped"] == 1
    assert ev["total_row_kind"] == "positional"
    assert ev["source_doc_ids"] == ["ACC-PINV-2026-00001"]
    assert ev["report"] == "Accounts Payable"
    assert ev["doctype"] == ""
    assert ev["coverage"] == "declared"
    assert ev["temporal_consistency"] == "unknown"
    assert ev["data_revision"] is None


@pytest.mark.parametrize("mutate", [
    _mut_mid_list,
    _mut_short_total,
    _mut_identity_cell,
    _mut_duplicate_columns,
    _mut_missing_fieldname,
    _mut_flag_off,
    _mut_skip_flag,
    _mut_non_numeric_amount,
    _mut_currency_mismatch,
    _mut_only_total,
    _mut_no_columns,
], ids=[
    "mid_list", "short_total", "identity_cell", "duplicate_columns",
    "missing_fieldname", "flag_off", "skip_flag", "non_numeric_amount",
    "currency_mismatch", "only_total", "no_columns",
])
def test_payables_native_positional_total_rejects_malformed(tmp_path, mutate):
    site = _ApSite(msg=mutate(_native_msg()))
    p = _pipe(tmp_path, _client(site))
    with pytest.raises(ErpApiError) as ei:
        _run(p)
    assert ei.value.error_class == "malformed_response"
    assert not (tmp_path / "out" / "r1" / "erp_read_result.json").exists()


# -- durable governed-path regressions (real engine + gateway) ----------------


def _governed_task(context: dict) -> TaskRequest:
    return TaskRequest(
        intent="ap observe",
        mode=TaskMode.GOVERNED_OUTCOME,
        outcome_type="erp_reads",
        tenant_id="tenant-a",
        context=context,
    )


def _governed_pipe(tmp_path: Path, site: _ApSite, **ctx_kw) -> ErpReadsPipeline:
    return ErpReadsPipeline(
        task=_governed_task(_ctx(**ctx_kw)),
        run_input=tmp_path / "in",
        out_parent=tmp_path / "out",
        run_id="r1",
        client=_client(site),
    )


def _governed_engine(p: ErpReadsPipeline) -> WorkRunEngine:
    executor = DeterministicExecutor(
        steps=p.steps(), gateway=CapabilityGateway())
    registry = ExecutorRegistry()
    registry.register(ExecutionStrategy.DETERMINISTIC, executor)
    outcomes = OutcomeRegistry()
    outcomes.register(SPEC)
    return WorkRunEngine(registry, outcomes=outcomes)


def _checks(p: ErpReadsPipeline):
    return build_checks(
        p.canonicals(), p.result, (),
        CheckContext(out_dir=p.out_dir, task_context=p.task.context))


def test_payables_governed_dispatch_seals_through_real_path(tmp_path):
    site = _ApSite()
    p = _governed_pipe(tmp_path, site)
    engine = _governed_engine(p)
    with delegated_erp_call(request_base=SITE):
        run = engine.run(p.task, ExecutionStrategy.DETERMINISTIC)
    assert run.status is TaskStatus.CANDIDATE_COMPLETE
    granted = [e for e in run.receipt.events if e["type"] == "grant_issued"]
    assert granted and granted[0]["scopes"] == 2
    assert len(site.report_calls()) == 1
    manifest = engine.close(run, _checks(p))
    assert "ap_observation_contract" in {c.name for c in manifest.checks}
    assert run.status is TaskStatus.VERIFIED


def test_payables_native_total_governed_seal(tmp_path):
    """Same exact preserved envelope through the real engine: one 100 USD
    invoice sealed, positional total counted, canonical labels."""
    site = _ApSite(msg=_native_msg())
    p = _governed_pipe(tmp_path, site)
    engine = _governed_engine(p)
    with delegated_erp_call(request_base=SITE):
        run = engine.run(p.task, ExecutionStrategy.DETERMINISTIC)
    assert run.status is TaskStatus.CANDIDATE_COMPLETE
    manifest = engine.close(run, _checks(p))
    assert "ap_observation_contract" in {c.name for c in manifest.checks}
    assert run.status is TaskStatus.VERIFIED
    res = json.loads((p.out_dir / "erp_read_result.json").read_text())
    ev = json.loads((p.out_dir / "evidence.json").read_text())
    assert res["row_count"] == 1
    assert res["report_result"][0]["outstanding"] == 100.0
    assert ev["total_rows_dropped"] == 1
    assert ev["total_row_kind"] == "positional"
    assert ev["source_doc_ids"] == ["ACC-PINV-2026-00001"]
    assert ev["coverage"] == "declared"


def test_payables_missing_grant_denies_before_network(tmp_path):
    site = _ApSite()
    p = _governed_pipe(tmp_path, site)
    grant = GrantIssuer().issue(
        "wr-review",
        {("write", _res(p.out_dir))},
        60,
        attempt_id="att-1",
        tenant_id="tenant-a",
    )
    executor = DeterministicExecutor(p.steps(), CapabilityGateway())
    ctx = ExecutionContext(
        workrun_id="wr-review",
        attempt_id="att-1",
        tenant_id="tenant-a",
        seq=1,
        grant=grant,
    )
    with delegated_erp_call(request_base=SITE):
        with pytest.raises(CapabilityDenied):
            executor.execute(ctx, p.task, lambda **kw: None)
    assert site.requests == []
    assert p.result is None


def test_payables_seal_rejects_mutated_coverage_through_close(tmp_path):
    site = _ApSite()
    p = _governed_pipe(tmp_path, site)
    engine = _governed_engine(p)
    with delegated_erp_call(request_base=SITE):
        run = engine.run(p.task, ExecutionStrategy.DETERMINISTIC)
    ev_path = p.out_dir / "evidence.json"
    ev = json.loads(ev_path.read_text())
    ev["coverage"] = "verified"
    ev_path.write_text(json.dumps(ev))
    with pytest.raises(VerificationFailed):
        engine.close(run, _checks(p))
