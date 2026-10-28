"""RB2 typed stored-read resolver + write-result guards (route-level)."""

from __future__ import annotations

import hashlib
import json
import time
from dataclasses import replace
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from ewcp.api.app import create_app
from ewcp.erp_delegation import current_delegated_erp_context
from ewcp.kernel.evidence import CheckResult, StateCheck, VerificationManifest
from ewcp.kernel.models import (
    Deliverable,
    TaskMode,
    TaskRequest,
    TaskStatus,
    WorkRun,
)
from ewcp.kernel.persistence import SqliteStore
from ewcp.outcomes.erp_reads import ErpClient

SITE = "https://erp.test"
TOKEN = "synthetic-current-token"
SUBJECT = "alice@example.test"
ACTOR = "user:product-user-a"
OTHER_ACTOR = "user:product-user-b"
TENANT = "tenant-a"
TENANT_KEY = "tenant-a-key"


def hdr(
    *,
    actor: str = ACTOR,
    token: str = TOKEN,
    subject: str = SUBJECT,
    site: str = SITE,
    kind: str = "oauth_bearer",
    key: str = TENANT_KEY,
):
    return {
        "X-Ewcp-Api-Key": key,
        "X-Ewcp-Actor": actor,
        "X-Ewcp-Delegated-Erp-Token": token,
        "X-Ewcp-Delegated-Erp-Subject": subject,
        "X-Ewcp-Delegated-Erp-Auth-Kind": kind,
        "X-Ewcp-Delegated-Erp-Site": site,
    }


AP_ROW = {
    "voucher_type": "Purchase Invoice",
    "voucher_no": "ACC-PINV-RB2-1",
    "party": "Supplier A1",
    "posting_date": "2026-10-28",
    "outstanding": 100.0,
    "currency": "USD",
}
AP_CTX = {"company": "Company A", "supplier": "Supplier A1", "report_date": "2026-10-29"}


class Site:
    def __init__(self):
        self.permission = True
        self.revoked = False
        self.doc = {
            "name": "ACC-SINV-RB2-1",
            "company": "COMPANY-A",
            "grand_total": 123.45,
        }
        self.rows = [{"name": "C-1"}, {"name": "C-2"}]
        self.ap_rows = [dict(AP_ROW)]
        self.requests: list[tuple[str, str, str | None]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        auth = request.headers.get("authorization")
        self.requests.append((request.method, request.url.path, auth))
        if self.revoked or auth != f"Bearer {TOKEN}":
            return httpx.Response(401, json={"errors": [{"type": "AuthenticationError"}]})
        path = request.url.path
        if path.endswith("frappe.auth.get_logged_user"):
            return httpx.Response(200, json={"message": SUBJECT})
        if path.endswith("frappe.desk.query_report.run"):
            if not self.permission:
                return httpx.Response(403, json={"errors": [{"type": "PermissionError"}]})
            return httpx.Response(
                200,
                json={
                    "message": {
                        "result": [dict(row) for row in self.ap_rows],
                        "columns": [],
                        "add_total_row": False,
                    }
                },
            )
        if "/api/v2/document/" in path:
            if not self.permission:
                return httpx.Response(403, json={"errors": [{"type": "PermissionError"}]})
            tail = path.split("/api/v2/document/", 1)[1].strip("/")
            if "/" in tail and tail.rsplit("/", 1)[-1] == self.doc["name"]:
                return httpx.Response(200, json={"data": dict(self.doc)})
            return httpx.Response(
                200, json={"data": [dict(r) for r in self.rows], "has_next_page": False}
            )
        return httpx.Response(404, json={"errors": [{"type": "NotFound"}]})


@pytest.fixture()
def stack(tmp_path, monkeypatch):
    monkeypatch.setenv("EWCP_ERP_BASE_URL", SITE)
    site = Site()
    constructed = {"count": 0}

    def delegated_client(cls, environ=None, **kwargs):
        ctx = current_delegated_erp_context()
        assert ctx is not None
        constructed["count"] += 1
        return ErpClient(
            SITE,
            delegated_token=ctx.access_token,
            http=httpx.Client(
                base_url=SITE, transport=httpx.MockTransport(site)
            ),
        )

    monkeypatch.setattr(ErpClient, "from_env", classmethod(delegated_client))
    app = create_app(
        store_dir=tmp_path / "store",
        work_dir=tmp_path / "work",
        tenant_keys={TENANT_KEY: TENANT, "tenant-b-key": "tenant-b"},
    )
    with TestClient(app) as client:
        yield client, site, constructed, tmp_path


def _invoke(client, site, *, capability="erp_read_doc", **extra):
    data = {
        "tenant_id": TENANT,
        "contract_version": "1",
        "invocation_id": f"inv-{time.time_ns()}",
        "capability": capability,
    }
    if capability == "erp_read_doc":
        data.update(doctype="Sales Invoice", name=site.doc["name"],
                    fields="name,company,grand_total")
    else:
        data.update(doctype="Customer", fields="name")
    data.update(extra)
    response = client.post(
        "/outcomes/erp_reads/run", data=data, headers=hdr()
    )
    assert response.status_code == 200, response.text
    return response.json()


def _stored_run(tmp_path, view) -> tuple[SqliteStore, WorkRun]:
    store = SqliteStore(tmp_path / "store" / "runs.db")
    run = store.load_run(view["workrun_id"])
    run.task = replace(run.task, context={**run.task.context, "thread_id": "thread-rb2"})
    store.save_run(run)
    return store, run


def _manifest(store: SqliteStore, run: WorkRun) -> VerificationManifest:
    manifest = VerificationManifest.create(
        run.workrun_id,
        [StateCheck("rb2_check", CheckResult.PASS)],
        tuple(run.deliverables),
    )
    store.save_manifest(manifest)
    return manifest


def _result_paths(wid: str, manifest: VerificationManifest, deliverable_id: str):
    return [
        f"/workruns/{wid}/outcome",
        f"/workruns/{wid}/manifest",
        f"/workruns/{wid}/evidence",
        f"/workruns/{wid}/evidence.zip",
        f"/workruns/{wid}/deliverables/{deliverable_id}",
        f"/workruns/{wid}",
        "/tasks/thread-rb2",
        f"/audit/trace/{wid}",
        f"/verify/{manifest.manifest_hash}?full=true",
    ]


def test_doc_current_permission_serves_and_scopes(monkeypatch, stack):
    client, site, constructed, tmp_path = stack
    view = _invoke(client, site)
    store, run = _stored_run(tmp_path, view)
    manifest = _manifest(store, run)
    wid = run.workrun_id
    d_id = next(d.deliverable_id for d in run.deliverables if d.deliverable_id == "erp-read-result")

    for path in _result_paths(wid, manifest, d_id):
        response = client.get(path, headers=hdr())
        assert response.status_code == 200, (path, response.text)

    outcome = client.get(f"/workruns/{wid}/outcome", headers=hdr()).json()
    assert outcome["result"]["document"]["name"] == site.doc["name"]

    # Wrong actor / tenant are hidden before any credential work.
    for path in (f"/workruns/{wid}/outcome", f"/workruns/{wid}", "/tasks/thread-rb2"):
        assert client.get(path, headers=hdr(actor=OTHER_ACTOR)).status_code == 404
        assert client.get(path, headers=hdr(key="tenant-b-key")).status_code == 404

    # Duplicate delegated headers deny (raw list, never first/last-wins).
    dup = [
        ("X-Ewcp-Api-Key", TENANT_KEY),
        ("X-Ewcp-Actor", ACTOR),
        ("X-Ewcp-Delegated-Erp-Token", TOKEN),
        ("X-Ewcp-Delegated-Erp-Token", TOKEN),
        ("X-Ewcp-Delegated-Erp-Subject", SUBJECT),
        ("X-Ewcp-Delegated-Erp-Auth-Kind", "oauth_bearer"),
        ("X-Ewcp-Delegated-Erp-Site", SITE),
    ]
    assert client.get(f"/workruns/{wid}/outcome", headers=dup).status_code == 403

    cases = [
        (hdr(site="https://other.example"), 403),
        (hdr(kind="bogus"), 403),
        (
            {k: v for k, v in hdr().items() if k != "X-Ewcp-Delegated-Erp-Token"},
            403,
        ),
        (
            {k: v for k, v in hdr().items() if k != "X-Ewcp-Actor"},
            404,
        ),
    ]
    for headers, expected in cases:
        assert (
            client.get(f"/workruns/{wid}/outcome", headers=headers).status_code
            == expected
        )

    site.revoked = True
    assert client.get(f"/workruns/{wid}/outcome", headers=hdr()).status_code == 403
    site.revoked = False
    site.permission = False
    assert client.get(f"/workruns/{wid}/outcome", headers=hdr()).status_code == 403
    site.permission = True

    site.doc["grand_total"] = 999
    assert client.get(f"/workruns/{wid}/outcome", headers=hdr()).status_code == 403
    site.doc["grand_total"] = 123.45

    # Field-mask/context change is a full-scope mismatch.
    changed = store.load_run(wid)
    changed.task = replace(
        changed.task,
        context={**changed.task.context, "fields": ["name"]},
    )
    store.save_run(changed)
    assert client.get(f"/workruns/{wid}/outcome", headers=hdr()).status_code == 403
    changed.task = replace(
        changed.task,
        context={**changed.task.context, "fields": ["name", "company", "grand_total"]},
    )
    store.save_run(changed)


def test_list_current_permission_serves(monkeypatch, stack):
    client, site, constructed, tmp_path = stack
    view = _invoke(client, site, capability="erp_read_list")
    store, run = _stored_run(tmp_path, view)
    _manifest(store, run)
    wid = run.workrun_id
    response = client.get(f"/workruns/{wid}/outcome", headers=hdr())
    assert response.status_code == 200, response.text
    rows = response.json()["result"]["rows"]
    assert [row["name"] for row in rows] == ["C-1", "C-2"]


def test_tampered_artifacts_principal_and_legacy_deny(stack):
    client, site, constructed, tmp_path = stack
    view = _invoke(client, site)
    store, run = _stored_run(tmp_path, view)
    wid = run.workrun_id
    result = next(d for d in run.deliverables if d.deliverable_id == "erp-read-result")
    evidence = next(d for d in run.deliverables if d.deliverable_id == "erp-read-evidence")
    result_bytes = Path(result.uri).read_bytes()
    evidence_bytes = Path(evidence.uri).read_bytes()

    # SHA mismatch
    Path(result.uri).write_text("{}", encoding="utf-8")
    assert client.get(f"/workruns/{wid}/outcome", headers=hdr()).status_code == 403
    Path(result.uri).write_bytes(result_bytes)

    # Replace with a valid digest but a changed principal.
    data = json.loads(evidence_bytes)
    data["principal"] = "mallory@example.test"
    raw = json.dumps(data).encode()
    Path(evidence.uri).write_bytes(raw)
    attempt = run.attempts[-1]
    for index, item in enumerate(attempt.deliverables):
        if item.deliverable_id == "erp-read-evidence":
            attempt.deliverables[index] = replace(
                item, sha256=hashlib.sha256(raw).hexdigest()
            )
    store.save_run(run)
    assert client.get(f"/workruns/{wid}/outcome", headers=hdr()).status_code == 403

    # Legitimate evidence restored, then legacy/no-schema evidence denies.
    Path(evidence.uri).write_bytes(evidence_bytes)
    data = json.loads(evidence_bytes)
    data.pop("source_ref_schema", None)
    raw = json.dumps(data).encode()
    Path(evidence.uri).write_bytes(raw)
    attempt = run.attempts[-1]
    for index, item in enumerate(attempt.deliverables):
        if item.deliverable_id == "erp-read-evidence":
            attempt.deliverables[index] = replace(
                item, sha256=hashlib.sha256(raw).hexdigest()
            )
    store.save_run(run)
    assert client.get(f"/workruns/{wid}/outcome", headers=hdr()).status_code == 403


def test_route_tombstones_deny_before_network_and_allow_reuse_lifts(stack):
    client, site, constructed, tmp_path = stack
    view = _invoke(client, site)
    store, run = _stored_run(tmp_path, view)
    wid = run.workrun_id
    before = len(site.requests)

    # Locate the stored doc ref from evidence.
    evidence_d = next(d for d in run.deliverables if d.deliverable_id == "erp-read-evidence")
    evidence = json.loads(__import__("pathlib").Path(evidence_d.uri).read_text())
    ref = evidence["source_refs"][0]

    def add_event(event_id: str, disposition: str, target: dict):
        store._conn.execute(
            "INSERT INTO source_events"
            " (tenant_id,event_id,namespace,native_id,disposition,"
            " payload_json,fingerprint,recorded_at)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (TENANT, event_id, target["namespace"], target["native_id"],
             disposition, "{}", event_id, time.time()),
        )
        store._conn.commit()

    add_event("ev-deny", "deny_reuse", ref)
    assert client.get(f"/workruns/{wid}/outcome", headers=hdr()).status_code == 403
    assert len(site.requests) == before  # zero ERP/whoami on a tombstone deny

    add_event("ev-hold", "hold", ref)
    assert client.get(f"/workruns/{wid}/outcome", headers=hdr()).status_code == 403

    add_event("ev-allow", "allow_reuse", ref)
    assert client.get(f"/workruns/{wid}/outcome", headers=hdr()).status_code == 200

    # Cross-tenant tombstone is inert.
    add_event("ev-other", "deny_reuse", ref)
    store._conn.execute("UPDATE source_events SET tenant_id='tenant-b' WHERE event_id='ev-other'")
    store._conn.commit()
    assert client.get(f"/workruns/{wid}/outcome", headers=hdr()).status_code == 200


def test_write_status_redacted_and_result_denied(tmp_path, stack):
    client, site, constructed, tmp_path = stack
    store = SqliteStore(tmp_path / "store" / "runs.db")
    run = WorkRun(
        TaskRequest(
            intent="write",
            mode=TaskMode.GOVERNED_OUTCOME,
            outcome_type="erp_write_po",
            tenant_id=TENANT,
            context={
                "thread_id": "thread-write",
                "proposed_action": {
                    "requester": f"{ACTOR}@tenant:{TENANT}",
                    "payload": {"supplier": "SUPPLIER-A", "grand_total": 400},
                    "write": {"state": "created", "po_name": "PO-SYNTH-1"},
                },
            },
        ),
        workrun_id="wr-write-rb2",
    )
    run.start_attempt()
    store.save_run(run)

    owner = client.get("/workruns/wr-write-rb2", headers=hdr())
    assert owner.status_code == 200
    body = owner.text
    assert "PO-SYNTH-1" not in body and "SUPPLIER-A" not in body
    assert owner.json()["proposed_action"] == {
        "status": None, "result_redacted": True,
    }
    assert owner.json()["deliverables"] == [] and owner.json()["attempts"] == []

    assert client.get("/workruns/wr-write-rb2", headers=hdr(actor=OTHER_ACTOR)).status_code == 404
    for path in (
        "/workruns/wr-write-rb2/outcome",
        "/workruns/wr-write-rb2/manifest",
        "/workruns/wr-write-rb2/evidence",
        "/workruns/wr-write-rb2/evidence.zip",
        "/workruns/wr-write-rb2/deliverables/erp-write-result",
    ):
        assert client.get(path, headers=hdr()).status_code == 403

    # Pending/pre-execute proposal remains visible only to the requester.
    pending = WorkRun(
        TaskRequest(
            intent="write pending",
            mode=TaskMode.GOVERNED_OUTCOME,
            outcome_type="erp_write_po",
            tenant_id=TENANT,
            context={"thread_id": "thread-write-pending",
                     "proposed_action": {
                         "requester": f"{ACTOR}@tenant:{TENANT}",
                         "payload": {"supplier": "SUPPLIER-A"},
                     }},
        ),
        workrun_id="wr-write-pending",
    )
    pending.mark_awaiting_approval()
    store.save_run(pending)
    view = client.get("/workruns/wr-write-pending", headers=hdr())
    assert view.status_code == 200
    pa = view.json()["proposed_action"]
    assert pa is not None and "result_redacted" not in pa
    assert client.get("/workruns/wr-write-pending", headers=hdr(actor=OTHER_ACTOR)).status_code == 404


def test_full_verify_purged_personal_run_denies(stack):
    client, site, constructed, tmp_path = stack
    view = _invoke(client, site)
    store, run = _stored_run(tmp_path, view)
    manifest = _manifest(store, run)
    store.delete_run(run.workrun_id)
    full = client.get(
        f"/verify/{manifest.manifest_hash}", params={"full": "true"}, headers=hdr()
    )
    assert full.status_code == 403
    redacted = client.get(f"/verify/{manifest.manifest_hash}", headers=hdr())
    assert redacted.status_code == 200
    assert "manifest" in redacted.json()


# -- AP (erp_payables_observe) personal readback ------------------------------


def _ap_invoke(client, site, **extra):
    data = {
        "tenant_id": TENANT,
        "contract_version": "1",
        "invocation_id": f"inv-ap-{time.time_ns()}",
        "capability": "erp_payables_observe",
        "company": AP_CTX["company"],
        "supplier": AP_CTX["supplier"],
        "report_date": AP_CTX["report_date"],
        "purpose": "as_of",
    }
    data.update(extra)
    response = client.post("/outcomes/erp_reads/run", data=data, headers=hdr())
    assert response.status_code == 200, response.text
    return response.json()


def test_ap_current_report_serves_owner_and_denies_others(stack):
    client, site, _constructed, tmp_path = stack
    view = _ap_invoke(client, site)
    store, run = _stored_run(tmp_path, view)
    manifest = _manifest(store, run)
    wid = run.workrun_id
    d_id = next(d.deliverable_id for d in run.deliverables if d.deliverable_id == "erp-read-result")

    for path in _result_paths(wid, manifest, d_id):
        response = client.get(path, headers=hdr())
        assert response.status_code == 200, (path, response.text)

    outcome = client.get(f"/workruns/{wid}/outcome", headers=hdr()).json()
    rows = outcome["result"]["report_result"]
    assert len(rows) == 1 and rows[0]["voucher_no"] == AP_ROW["voucher_no"]
    assert rows[0]["outstanding"] == 100.0

    # Owner/tenant scoping is unchanged for the AP branch.
    for path in (f"/workruns/{wid}/outcome", f"/workruns/{wid}"):
        assert client.get(path, headers=hdr(actor=OTHER_ACTOR)).status_code == 404
        assert client.get(path, headers=hdr(key="tenant-b-key")).status_code == 404


def test_ap_fresh_value_drift_denies(stack):
    client, site, _constructed, tmp_path = stack
    view = _ap_invoke(client, site)
    store, run = _stored_run(tmp_path, view)
    _manifest(store, run)
    wid = run.workrun_id
    assert client.get(f"/workruns/{wid}/outcome", headers=hdr()).status_code == 200

    site.ap_rows[0]["outstanding"] = 999.0
    assert client.get(f"/workruns/{wid}/outcome", headers=hdr()).status_code == 403


def test_ap_changed_native_identity_denies(stack):
    client, site, _constructed, tmp_path = stack
    view = _ap_invoke(client, site)
    store, run = _stored_run(tmp_path, view)
    _manifest(store, run)
    wid = run.workrun_id

    site.ap_rows[0]["voucher_no"] = "ACC-PINV-RB2-OTHER"
    assert client.get(f"/workruns/{wid}/outcome", headers=hdr()).status_code == 403


def test_ap_zero_row_view_reauthorizes_honestly(stack):
    client, site, _constructed, tmp_path = stack
    site.ap_rows = []
    view = _ap_invoke(client, site)
    store, run = _stored_run(tmp_path, view)
    _manifest(store, run)
    wid = run.workrun_id

    response = client.get(f"/workruns/{wid}/outcome", headers=hdr())
    assert response.status_code == 200
    assert response.json()["result"]["report_result"] == []


def test_ap_tampered_result_deliverable_denies(stack):
    client, site, _constructed, tmp_path = stack
    view = _ap_invoke(client, site)
    store, run = _stored_run(tmp_path, view)
    _manifest(store, run)
    wid = run.workrun_id
    result = next(d for d in run.deliverables if d.deliverable_id == "erp-read-result")
    Path(result.uri).write_text('{"report_result": [], "row_count": 0}', encoding="utf-8")
    assert client.get(f"/workruns/{wid}/outcome", headers=hdr()).status_code == 403


def test_ap_permission_revocation_denies(stack):
    client, site, _constructed, tmp_path = stack
    view = _ap_invoke(client, site)
    store, run = _stored_run(tmp_path, view)
    _manifest(store, run)
    wid = run.workrun_id

    site.permission = False
    assert client.get(f"/workruns/{wid}/outcome", headers=hdr()).status_code == 403


# -- F1/F2/F3: producer↔readback consistency ---------------------------------

MARKER_ROW = {"party": "Total", "bold": 1, "outstanding": "1000000"}


def _ap_evidence_of(run):
    ref = next(d for d in run.deliverables if d.deliverable_id == "erp-read-evidence")
    return json.loads(Path(ref.uri).read_text())


def test_ap_unflagged_marker_keeps_row_with_partial_lineage(stack):
    client, site, _constructed, tmp_path = stack
    site.ap_rows = [dict(AP_ROW), dict(MARKER_ROW)]
    view = _ap_invoke(client, site)
    store, run = _stored_run(tmp_path, view)
    _manifest(store, run)
    wid = run.workrun_id

    evidence = _ap_evidence_of(run)
    assert evidence["source_doc_ids"] == [AP_ROW["voucher_no"]]
    assert len(evidence["source_refs"]) == 1
    assert evidence["identityless_rows"] == 1
    assert evidence["source_refs_complete"] is False

    response = client.get(f"/workruns/{wid}/outcome", headers=hdr())
    assert response.status_code == 200, response.text
    rows = response.json()["result"]["report_result"]
    assert len(rows) == 2 and rows[1]["party"] == "Total"

    # The retained marker row's own value is still bound by the fresh view.
    site.ap_rows[1]["outstanding"] = "999999"
    assert client.get(f"/workruns/{wid}/outcome", headers=hdr()).status_code == 403


def test_ap_duplicate_voucher_rows_serve_and_drift_denies(stack):
    client, site, _constructed, tmp_path = stack
    site.ap_rows = [dict(AP_ROW), dict(AP_ROW, outstanding=40.0)]
    view = _ap_invoke(client, site)
    store, run = _stored_run(tmp_path, view)
    _manifest(store, run)
    wid = run.workrun_id

    evidence = _ap_evidence_of(run)
    assert evidence["source_doc_ids"] == [AP_ROW["voucher_no"], AP_ROW["voucher_no"]]
    assert len(evidence["source_refs"]) == 2
    assert evidence["source_refs_complete"] is True

    response = client.get(f"/workruns/{wid}/outcome", headers=hdr())
    assert response.status_code == 200, response.text
    assert len(response.json()["result"]["report_result"]) == 2

    # Multiplicity drift: one of the two rows disappears.
    site.ap_rows = [dict(AP_ROW)]
    assert client.get(f"/workruns/{wid}/outcome", headers=hdr()).status_code == 403

    # Value drift on the repeated identity.
    site.ap_rows = [dict(AP_ROW), dict(AP_ROW, outstanding=41.0)]
    assert client.get(f"/workruns/{wid}/outcome", headers=hdr()).status_code == 403


def test_ap_legacy_doctype_context_produces_and_reads_consistently(stack):
    client, site, _constructed, tmp_path = stack
    view = _ap_invoke(client, site, doctype="Purchase Invoice")
    store, run = _stored_run(tmp_path, view)
    _manifest(store, run)
    wid = run.workrun_id

    # The legacy label never reaches the canonical evidence ...
    evidence = _ap_evidence_of(run)
    assert evidence["doctype"] == ""
    assert evidence["report"] == "Accounts Payable"
    # ... and the run it produced stays readable.
    response = client.get(f"/workruns/{wid}/outcome", headers=hdr())
    assert response.status_code == 200, response.text
    assert len(response.json()["result"]["report_result"]) == 1
