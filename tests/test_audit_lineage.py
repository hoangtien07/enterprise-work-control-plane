"""R5-06 audit lineage — kernel mechanism slice (synthetic only).

Acceptance codified:
1. Trace parent→logical op→decision→effect/output revision→readback;
   audit payloads carry refs/digests/principals only — no prompts,
   intent text, source payloads or secrets.
2. Removed/altered receipt or a missing chain segment fails the
   integrity check (within the documented threat model — tail
   truncation needs an external head anchor).
3. Retention purges attest themselves (run_purged) and never take the
   spine rows; revoked sources surface as disposition refs, never
   derived content.
"""

import json
import sqlite3

import pytest
from fastapi.testclient import TestClient

from ewcp.api.app import create_app
from ewcp.kernel.evidence import (
    CheckResult,
    StateCheck,
    VerificationManifest,
)
from ewcp.kernel.outcome import OutcomeSpec

KEYS = {"key-a": "tenant-a", "key-b": "tenant-b"}
H_A = {"X-Ewcp-Api-Key": "key-a"}
H_B = {"X-Ewcp-Api-Key": "key-b"}
REQ = {"X-Ewcp-Actor": "user:req"}
APP = {"X-Ewcp-Actor": "user:app"}
# R2-10: erp_write_po execute requires the requester's server-bound
# delegated Frappe identity — synthetic here because the stub bridge
# never reaches Frappe
DELEGATED = {
    "X-Ewcp-Delegated-Erp-Token": "synthetic-jane-token",
    "X-Ewcp-Delegated-Erp-Subject": "jane@example.test",
}

SHA = "a" * 64


class StubBridge:
    def __init__(self):
        self.calls = []

    def create(self, payload, *, request_id):
        self.calls.append(("create", request_id))
        return {
            "po_name": "PO-0001",
            "docstatus": 0,
            "ewcp_idempotency_key": payload["idempotency_key"],
            "ewcp_payload_hash": payload["payload_hash"],
            "ewcp_workrun_id": (payload.get("source_refs") or {}).get(
                "workrun_id"
            ),
        }

    def lookup(self, key):
        return None


STUB = StubBridge()

WRITE_SPEC = OutcomeSpec(
    outcome_type="erp_write_po",
    description="governed draft-PO write probe",
    intent_template="write draft po",
    side_effect_class="external_write",
    write_client_factory=lambda spec: STUB,
)


def _pa(**over):
    pa = {
        "version": "2",
        "mandate": {"id": "mandate-test-01", "version": "7"},
        "action_type": "erp.draft_po",
        "capability_id": "pack:erp_write_po",
        "method": "create_draft_po",
        "tenant_id": "tenant-a",
        "company": "Cty A",
        "supplier": "NCC-01",
        "items": [{"item_code": "IT-1", "qty": "2", "rate": "1500000.00"}],
        "currency": "VND",
        "transaction_date": "2026-10-10",
        "source_refs": {
            "source_namespace": "erp.customer",
            "source_doc_ids": ["CUST-001"],
        },
        "requester": "user:req@tenant:tenant-a",
        "permission_policy": {
            "role": "EWCP Write",
            "user_permissions": {},
            "strict_user_permissions": True,
        },
        "idempotency_key": "po-req-0001",
        "expires_at": 1893456000,
    }
    pa.update(over)
    return pa


def _mandate_resolver(tenant, mandate_id, version):
    if (tenant, mandate_id, version) != (
        "tenant-a", "mandate-test-01", "7"
    ):
        return None
    return {
        "tenant_id": "tenant-a",
        "subject": "user:req@tenant:tenant-a",
        "action_types": ["erp.draft_po"],
        "capability_ids": ["pack:erp_write_po"],
        "companies": ["Cty A"],
        "suppliers": ["NCC-01"],
        "not_before": 0,
        "expires_at": 2_000_000_000,
        "revoked_at": None,
        "brief_revision": None,
    }


@pytest.fixture()
def env(tmp_path):
    STUB.calls.clear()
    app = create_app(
        store_dir=tmp_path / "store",
        work_dir=tmp_path / "work",
        tenant_keys=dict(KEYS),
        extra_specs=[WRITE_SPEC],
        external_write_allowlist={"erp_write_po"},
        mandate_resolver=_mandate_resolver,
        scheduler_poll_s=0,
        retention_sweep_s=0,
    )
    return {"client": TestClient(app), "dir": tmp_path}


def _raw_db(env):
    return sqlite3.connect(env["dir"] / "store" / "runs.db")


def _propose(c, pa=None):
    return c.post(
        "/outcomes/erp_write_po/run",
        data={"proposed_action": json.dumps(pa or _pa())},
        headers={**H_A, **REQ},
    )


def _approve_and_execute(c, wid):
    # R2-10 owner binding: the run status view and the write dispatch
    # are bound to the requester recorded in proposed_action
    run = c.get(f"/workruns/{wid}", headers={**H_A, **REQ}).json()
    did = next(
        d["decision_id"]
        for d in run["pending_questions"]
        if d.get("payload_hash")
    )
    r = c.post(
        f"/workruns/{wid}/decisions",
        json={"decision_id": did, "answer": "approve"},
        headers={**H_A, **APP},
    )
    assert r.status_code == 200, r.text
    r = c.post(
        f"/workruns/{wid}/execute",
        headers={**H_A, **REQ, **DELEGATED},
    )
    assert r.status_code == 200, r.text
    return r


def _events(c, headers=H_A, **params):
    q = "&".join(f"{k}={v}" for k, v in params.items())
    return c.get(f"/audit/events?{q}", headers=headers)


def _integrity(c, headers=H_A, **params):
    q = "&".join(f"{k}={v}" for k, v in params.items())
    return c.get(f"/audit/integrity?{q}", headers=headers)


# --- 1. trace assembles the lineage -----------------------------------


def test_trace_full_lineage_governed_write(env):
    c = env["client"]
    wid = _propose(c).json()["workrun_id"]
    _approve_and_execute(c, wid)

    # R2-10: the audit trace is a result route for personal ERP runs —
    # the API hides it (404 without the bound actor, 403 even for the
    # owner); the retained store-level trace carries the same lineage.
    hidden = c.get(f"/audit/trace/{wid}", headers=H_A)
    assert hidden.status_code == 404, hidden.text
    denied = c.get(f"/audit/trace/{wid}", headers={**H_A, **REQ})
    assert denied.status_code == 403, denied.text
    assert denied.json()["error"] == "personal_erp_result_unavailable"
    from ewcp.kernel.persistence import SqliteStore

    store = SqliteStore(env["dir"] / "store" / "runs.db")
    body = store.audit_trace("tenant-a", wid)
    store.close()
    assert body is not None
    seg = body["segments"]

    # parent — run identity via digest, never task text
    assert seg["parent"]["workrun_id"] == wid
    assert seg["parent"]["task_digest"]
    assert seg["parent"]["purged"] is False

    # decision — the bound approval + its actor
    decs = [
        d for d in seg["decision"] if d.get("kind") == "approval"
    ]
    assert decs and decs[0]["decided_by"]
    assert decs[0]["payload_hash"]

    # effect — dispatch receipt exists after execute
    assert seg["effect"]["proposed_action"] is True
    assert seg["effect"]["dispatch_receipt"] is True

    # audit segment lists chained event refs for the run
    kinds = [e["kind"] for e in seg["audit"]["events"]]
    assert "run_saved" in kinds and "decision_recorded" in kinds


def test_release_events_enter_chain(env):
    c = env["client"]
    c.put(
        f"/artifacts/{SHA}/release-policy",
        json={"required_checks": ["x"], "policy_version": "v1"},
        headers=H_A,
    )
    c.post(
        f"/artifacts/{SHA}/checks",
        json={"name": "x", "passed": True, "verifier": "ci"},
        headers=H_A,
    )
    c.post(f"/artifacts/{SHA}/release", headers={**H_A, **APP})

    kinds = [e["kind"] for e in _events(c).json()["events"]]
    assert kinds == [
        "release_policy_declared",
        "release_check_recorded",
        "release_granted",
    ]
    rel = c.get(f"/audit/trace/{SHA}", headers=H_A)
    assert rel.status_code == 404  # artifacts aren't workruns

    rel_view = c.get(f"/artifacts/{SHA}/release", headers=H_A).json()
    assert rel_view["status"] == "released"

    assert _integrity(c).json()["ok"] is True


# --- 2. tamper/incompleteness detection --------------------------------


def test_integrity_clean_chain(env):
    c = env["client"]
    _propose(c)
    r = _integrity(c)
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is True
    assert body["checked_events"] >= 1
    assert body["head"]["seq"] >= 1 and body["head"]["event_hash"]


def test_integrity_empty_chain_ok(env):
    assert _integrity(env["client"]).json()["ok"] is True


def test_integrity_detects_deleted_receipt(env):
    c = env["client"]
    wid = _propose(c).json()["workrun_id"]
    did = c.get(f"/workruns/{wid}", headers={**H_A, **REQ}).json()[
        "pending_questions"
    ][0]["decision_id"]
    db = _raw_db(env)
    db.execute("DELETE FROM decisions WHERE decision_id=?", (did,))
    db.commit()
    db.close()
    body = _integrity(c).json()
    assert body["ok"] is False
    assert any(f["kind"] == "missing_subject" for f in body["failures"])


def test_integrity_detects_altered_receipt(env):
    c = env["client"]
    wid = _propose(c).json()["workrun_id"]
    did = c.get(f"/workruns/{wid}", headers={**H_A, **REQ}).json()[
        "pending_questions"
    ][0]["decision_id"]
    db = _raw_db(env)
    db.execute(
        "UPDATE decisions SET payload_hash='forged' WHERE decision_id=?",
        (did,),
    )
    db.commit()
    db.close()
    body = _integrity(c).json()
    assert body["ok"] is False
    assert any(f["kind"] == "altered_subject" for f in body["failures"])


def test_integrity_detects_missing_segment(env):
    c = env["client"]
    _propose(c)
    _propose(c)
    db = _raw_db(env)
    db.execute("DELETE FROM audit_events WHERE seq=2")
    db.commit()
    db.close()
    body = _integrity(c).json()
    assert body["ok"] is False
    assert any(f["kind"] == "missing_segment" for f in body["failures"])


def test_integrity_detects_altered_event(env):
    c = env["client"]
    _propose(c)
    db = _raw_db(env)
    db.execute(
        "UPDATE audit_events SET payload_json='{}' WHERE seq=1"
    )
    db.commit()
    db.close()
    body = _integrity(c).json()
    assert body["ok"] is False
    assert any(f["kind"] == "altered_event" for f in body["failures"])


def test_integrity_detects_relinked_chain(env):
    c = env["client"]
    _propose(c)
    _propose(c)
    db = _raw_db(env)
    db.execute(
        "UPDATE audit_events SET prev_hash='deadbeef' WHERE seq=2"
    )
    db.commit()
    db.close()
    body = _integrity(c).json()
    assert body["ok"] is False
    assert any(f["kind"] == "broken_chain" for f in body["failures"])


def test_integrity_detects_unattested_removal(env):
    """A workrun row that vanishes without a purge event is silent
    data loss — the check must fail, not wave it through."""
    c = env["client"]
    wid = _propose(c).json()["workrun_id"]
    db = _raw_db(env)
    db.execute("DELETE FROM workruns WHERE workrun_id=?", (wid,))
    db.commit()
    db.close()
    body = _integrity(c).json()
    assert body["ok"] is False
    assert any(
        f["kind"] == "unattested_removal" for f in body["failures"]
    )


# --- 3. retention + revocation interplay --------------------------------


def test_retention_purge_attested_and_spine_survives(env):
    c = env["client"]
    wid = _propose(c).json()["workrun_id"]
    _approve_and_execute(c, wid)
    # store-level delete — the API route also removes the run's work
    # dir, which fights tmp_path teardown on Windows; the audited
    # transition is identical either way
    from ewcp.kernel.persistence import SqliteStore

    store = SqliteStore(env["dir"] / "store" / "runs.db")
    store.delete_run(wid)

    kinds = [e["kind"] for e in _events(c).json()["events"]]
    assert "run_purged" in kinds

    # the purge is consistent — content rows gone, spine + chain intact
    body = _integrity(c).json()
    assert body["ok"] is True, body["failures"]

    # R2-10: a purged personal-ERP trace loses its owner binding, so
    # the API hides it outright — the retained spine still attests the
    # purge for audit review (same deny boundary as test_erp_reads).
    tr = c.get(f"/audit/trace/{wid}", headers={**H_A, **REQ})
    assert tr.status_code == 404, tr.text
    assert tr.json()["error"] == "workrun_not_found"
    trace = store.audit_trace("tenant-a", wid)
    store.close()
    assert trace["purged"] is True
    assert trace["segments"]["parent"]["purged"] is True


def test_source_revocation_in_audit_no_derived_leak(env):
    c = env["client"]
    c.post(
        "/source-events",
        json={
            "version": "1",
            "event_id": "rev-1",
            "tenant_id": "tenant-a",
            "source": {"namespace": "erp.customer", "native_id": "CUST-001"},
            "disposition": "deny_reuse",
            "policy": {
                "policy_id": "pol-1",
                "policy_version": "1",
                "reason_code": "source_revoked",
            },
            "emitted_at": 1_800_000_000.0,
        },
        headers=H_A,
    )
    feed = _events(c).json()["events"]
    ev = next(e for e in feed if e["kind"] == "source_event_ingested")
    # identity + disposition refs only — never the source payload
    assert ev["payload"]["namespace"] == "erp.customer"
    assert ev["payload"]["disposition"] == "deny_reuse"
    assert ev["payload"]["fingerprint"]
    assert "payload" not in ev["payload"]
    assert "policy" not in ev["payload"]


def test_purge_disposition_appears_in_trace_revocations(env):
    """purge_content_retain_audit is the retain-audit disposition —
    the trace must surface it, never silently drop it (review r1 F1).
    For personal ERP runs the API trace route is R2-10-denied, so the
    disposition is asserted on the retained store-level trace."""
    c = env["client"]
    wid = _propose(c).json()["workrun_id"]
    c.post(
        "/source-events",
        json={
            "version": "1",
            "event_id": "rev-purge",
            "tenant_id": "tenant-a",
            "source": {"namespace": "erp.customer", "native_id": "CUST-001"},
            "disposition": "purge_content_retain_audit",
            "policy": {
                "policy_id": "pol-1",
                "policy_version": "1",
                "reason_code": "source_revoked",
            },
            "emitted_at": 1_800_000_000.0,
        },
        headers=H_A,
    )
    # R2-10: the API trace is a result route for personal ERP runs —
    # 404 without the bound actor, 403 even for the owner. The retained
    # store-level trace still surfaces the disposition.
    hidden = c.get(f"/audit/trace/{wid}", headers=H_A)
    assert hidden.status_code == 404, hidden.text
    denied = c.get(f"/audit/trace/{wid}", headers={**H_A, **REQ})
    assert denied.status_code == 403, denied.text
    assert denied.json()["error"] == "personal_erp_result_unavailable"
    from ewcp.kernel.persistence import SqliteStore

    store = SqliteStore(env["dir"] / "store" / "runs.db")
    tr = store.audit_trace("tenant-a", wid)
    store.close()
    revs = tr["revocations"]
    assert revs and revs[0]["disposition"] == (
        "purge_content_retain_audit"
    )
    assert revs[0]["native_id"] == "CUST-001"


# --- payload discipline: no secrets/PII ----------------------------------


def test_audit_payloads_carry_no_prompt_or_intent_text(env):
    c = env["client"]
    wid = _propose(c).json()["workrun_id"]
    _approve_and_execute(c, wid)
    feed = _events(c).json()["events"]
    blob = json.dumps(feed)
    # approval prompt content and task intent must never be logged
    assert "write draft po" not in blob
    assert "Supplier" not in blob or "supplier" not in blob.lower()
    for e in feed:
        payload_text = json.dumps(e["payload"])
        assert "NCC-01" not in payload_text  # business terms stay out
        assert "prompt" not in e["payload"]
        assert "intent" not in e["payload"]
        assert "options" not in e["payload"]


# --- wire contract: auth, tenant isolation, schema ------------------------


def test_unauthenticated_denied(env):
    c = env["client"]
    assert c.get("/audit/events").status_code == 401
    assert c.get("/audit/integrity").status_code == 401
    assert c.get("/audit/trace/x").status_code == 401


def test_tenant_isolation(env):
    c = env["client"]
    wid = _propose(c).json()["workrun_id"]
    feed_b = _events(c, headers=H_B).json()["events"]
    assert all(e["tenant_id"] == "tenant-b" for e in feed_b)
    assert not any(
        e.get("parent_id") == wid or e.get("subject_id") == wid
        for e in feed_b
    )
    assert c.get(f"/audit/trace/{wid}", headers=H_B).status_code == 404


def test_schema_validation(env):
    c = env["client"]
    for url in (
        "/audit/events?since_seq=abc",
        "/audit/events?limit=xyz",
        "/audit/events?since_seq=-1",
        "/audit/events?limit=0",
        "/audit/events?limit=501",
        "/audit/integrity?limit=0",
    ):
        r = c.get(url, headers=H_A)
        assert r.status_code == 422, (url, r.text)
        assert r.json()["error"] == "schema_invalid", (url, r.text)


def test_integrity_corrupt_payload_reports_altered_event(env):
    """A non-JSON payload_json row must surface as altered_event via
    the _corrupt sentinel — never an unhandled 500 (review r2 nit)."""
    c = env["client"]
    _propose(c)
    db = _raw_db(env)
    db.execute(
        "UPDATE audit_events SET payload_json='not-json' WHERE seq=1"
    )
    db.commit()
    db.close()
    r = _integrity(c)
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is False
    assert any(f["kind"] == "altered_event" for f in body["failures"])


def test_integrity_midchain_window_anchors(env):
    """since_seq>0 verifies a window anchored on the stored
    predecessor — and catches its absence."""
    c = env["client"]
    _propose(c)
    _propose(c)
    body = _integrity(c, since_seq=1).json()
    assert body["ok"] is True, body["failures"]
    assert body["checked_events"] >= 1
    # predecessor row removed → window can no longer anchor
    db = _raw_db(env)
    db.execute("DELETE FROM audit_events WHERE seq=1")
    db.commit()
    db.close()
    body = _integrity(c, since_seq=1).json()
    assert body["ok"] is False
    assert any(f["kind"] == "missing_segment" for f in body["failures"])


def test_event_hash_is_recomputable(env):
    """Unit-level: stored event_hash must equal the canonical recompute
    — the link the integrity check relies on."""
    c = env["client"]
    _propose(c)
    ev = _events(c).json()["events"][0]
    from ewcp.kernel import audit as audit_mod

    recomputed = audit_mod.compute_event_hash(
        tenant_id=ev["tenant_id"],
        seq=ev["seq"],
        kind=ev["kind"],
        subject_type=ev["subject_type"],
        subject_id=ev["subject_id"],
        parent_id=ev["parent_id"],
        payload=ev["payload"],
        prev_hash=ev["prev_hash"],
    )
    assert recomputed == ev["event_hash"]
    assert ev["prev_hash"] == "genesis"
