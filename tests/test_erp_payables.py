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
from ewcp.kernel.evidence import CheckResult
from ewcp.kernel.models import TaskRequest
from ewcp.kernel.outcome import CheckContext
from ewcp.outcomes.erp_reads import (
    ErpApiError,
    ErpClient,
    ErpReadsPipeline,
    ErpRequestError,
)
from ewcp.outcomes.erp_reads.pipeline import CAP_PAYABLES
from ewcp.outcomes.erp_reads.spec import build_checks

SITE = "https://erp.example"
_AP_ROW = {
    "posting_date": "2026-09-15", "party_type": "Supplier",
    "party": "EWCP Dev Supplier A1", "party_account": "Creditors",
    "voucher_type": "Purchase Invoice", "voucher_no": "ACC-PINV-2026-00001",
    "due_date": "2026-10-15", "invoiced": "1500000", "paid": "500000",
    "credit_note": "0", "outstanding": "1000000", "currency": "VND",
    "supplier_group": "Services", "bill_no": "INV-9", "age": 44,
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
