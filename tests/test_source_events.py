"""R2-07 durable source-state event contract (kernel side).

Covers the mechanism layer: idempotent ingest on (tenant, event_id),
the durable replay feed (seq cursor), tombstone derivation
(latest-disposition-wins), the batch deny-use check, and the
fail-closed gate on governed writes at propose and execute. All
synthetic — no real source, no policy decision; retention durations
and audit exceptions remain owner decisions (R0-03 pending).
"""

import json

import pytest
from fastapi.testclient import TestClient

from ewcp.api.app import create_app
from ewcp.kernel.outcome import OutcomeSpec

KEYS = {"key-a": "tenant-a", "key-b": "tenant-b"}
H_A = {
    "X-Ewcp-Api-Key": "key-a",
    "X-Ewcp-Actor": "user:req",
    "X-Ewcp-Delegated-Erp-Token": "synthetic-jane-token",
    "X-Ewcp-Delegated-Erp-Subject": "jane@example.test",
}
H_B = {
    "X-Ewcp-Api-Key": "key-b",
    "X-Ewcp-Actor": "user:req-b",
    "X-Ewcp-Delegated-Erp-Token": "synthetic-john-token",
    "X-Ewcp-Delegated-Erp-Subject": "john@example.test",
}
REQ = {"X-Ewcp-Actor": "user:req"}
APP = {"X-Ewcp-Actor": "user:app"}

POLICY = {
    "policy_id": "pol-synth-01",
    "policy_version": "1",
    "reason_code": "source_revoked",
}


def _event(event_id, *, tenant="tenant-a", ns="erp.customer",
           nid="CUST-001", disposition="deny_reuse", policy=POLICY,
           emitted_at=1_800_000_000.0, **extra):
    ev = {
        "version": "1",
        "event_id": event_id,
        "tenant_id": tenant,
        "source": {"namespace": ns, "native_id": nid},
        "disposition": disposition,
        "policy": policy,
        "emitted_at": emitted_at,
    }
    ev.update(extra)
    return ev


def _post(client, event, headers=H_A):
    return client.post("/source-events", json=event, headers=headers)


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
        self.calls.append(("lookup", key))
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
        # contract v2 (R5-03): mandate reference is required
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
    """Synthetic trusted policy for the v2 mandate gate — same shape
    as test_governed_write's fixture."""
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


def _propose(client, pa=None, headers=None):
    h = dict(H_A)
    h.update(REQ)
    h.update(headers or {})
    return client.post(
        "/outcomes/erp_write_po/run",
        data={"proposed_action": json.dumps(pa or _pa())},
        headers=h,
    )


# --- ingest + identity -------------------------------------------------


def test_ingest_assigns_monotonic_seq(env):
    c = env["client"]
    r1 = _post(c, _event("e-1"))
    r2 = _post(c, _event("e-2"))
    assert r1.status_code == 201 and r2.status_code == 201
    s1 = r1.json()["event"]["seq"]
    s2 = r2.json()["event"]["seq"]
    assert s2 > s1
    assert r1.json()["replayed"] is False


def test_ingest_idempotent_replay(env):
    c = env["client"]
    _post(c, _event("e-1"))
    r = _post(c, _event("e-1"))
    assert r.status_code == 200
    assert r.headers["idempotent-replay"] == "true"
    assert r.json()["replayed"] is True
    feed = c.get("/source-events", headers=H_A).json()
    assert len(feed["events"]) == 1


def test_ingest_event_id_payload_drift_conflicts(env):
    c = env["client"]
    _post(c, _event("e-1", nid="CUST-001"))
    r = _post(c, _event("e-1", nid="CUST-999"))
    assert r.status_code == 409
    assert r.json()["error"] == "source_event_conflict"


def test_event_id_scoped_per_tenant(env):
    c = env["client"]
    _post(c, _event("e-1", tenant="tenant-a"))
    r = _post(c, _event("e-1", tenant="tenant-b"), headers=H_B)
    assert r.status_code == 201


def test_tenant_mismatch_denied(env):
    r = _post(env["client"], _event("e-1", tenant="tenant-b"), headers=H_A)
    assert r.status_code == 403
    assert r.json()["error"] == "tenant_mismatch"


def test_unauthenticated_cannot_publish_or_read(env):
    c = env["client"]
    assert _post(c, _event("e-1"), headers={}).status_code == 401
    assert c.get("/source-events", headers={}).status_code == 401
    assert c.get("/source-tombstones", headers={}).status_code == 401


def test_schema_validation_fail_closed(env):
    c = env["client"]
    cases = [
        ({"version": "1"}, "schema_invalid"),
        ({**_event("e-1"), "version": "2"}, "unsupported_version"),
        ({**_event("e-1"), "disposition": "explode"}, "schema_invalid"),
        (
            {**_event("e-1"), "source": {"namespace": "x"}},
            "schema_invalid",
        ),
        (
            _event("e-1", policy={"policy_id": "p"}),
            "schema_invalid",
        ),
        (_event("e-1", emitted_at="soon"), "schema_invalid"),
        ({**_event("e-1"), "surprise": 1}, "schema_invalid"),
    ]
    for body, code in cases:
        r = _post(c, body)
        assert r.status_code in (409, 422), r.text
        assert r.json()["error"] == code, r.text


# --- replay feed + cursor ----------------------------------------------


def test_feed_cursor_paginates_in_order(env):
    c = env["client"]
    for i in range(5):
        _post(c, _event(f"e-{i}", nid=f"CUST-{i:03d}"))
    page1 = c.get(
        "/source-events?since_seq=0&limit=2", headers=H_A
    ).json()
    assert len(page1["events"]) == 2
    assert page1["has_more"] is True
    page2 = c.get(
        f"/source-events?since_seq={page1['next_since_seq']}&limit=2",
        headers=H_A,
    ).json()
    seqs = [e["seq"] for e in page1["events"] + page2["events"]]
    assert seqs == sorted(seqs) and len(set(seqs)) == 4


def test_feed_is_tenant_isolated(env):
    c = env["client"]
    _post(c, _event("e-a", tenant="tenant-a"))
    _post(c, _event("e-b", tenant="tenant-b"), headers=H_B)
    feed_b = c.get("/source-events", headers=H_B).json()
    assert [e["event_id"] for e in feed_b["events"]] == ["e-b"]


def test_events_survive_restart(env):
    # a second app instance on the same store dir sees the durable log
    c = env["client"]
    _post(c, _event("e-1"))
    from ewcp.api.app import create_app as _create

    app2 = _create(
        store_dir=env["dir"] / "store",
        work_dir=env["dir"] / "work",
        tenant_keys=dict(KEYS),
        scheduler_poll_s=0,
        retention_sweep_s=0,
    )
    c2 = TestClient(app2)
    feed = c2.get("/source-events", headers=H_A).json()
    assert [e["event_id"] for e in feed["events"]] == ["e-1"]


# --- tombstone view + batch check ---------------------------------------


def test_tombstone_latest_disposition_wins(env):
    c = env["client"]
    _post(c, _event("e-1", disposition="deny_reuse"))
    tombs = c.get("/source-tombstones", headers=H_A).json()["tombstones"]
    assert [t["source"]["native_id"] for t in tombs] == ["CUST-001"]
    # an explicit allow lifts the denial (latest event wins)
    _post(c, _event("e-2", disposition="allow_reuse"))
    tombs = c.get("/source-tombstones", headers=H_A).json()["tombstones"]
    assert tombs == []
    # a later deny re-applies it
    _post(c, _event("e-3", disposition="purge_content_retain_audit"))
    tombs = c.get("/source-tombstones", headers=H_A).json()["tombstones"]
    assert len(tombs) == 1
    assert tombs[0]["disposition"] == "purge_content_retain_audit"


def test_hold_is_not_a_tombstone(env):
    c = env["client"]
    _post(c, _event("e-1", disposition="hold"))
    tombs = c.get("/source-tombstones", headers=H_A).json()["tombstones"]
    assert tombs == []


def test_hold_does_not_lift_standing_denial(env):
    """Reviewer regression: a `hold` after `deny_reuse` must NOT clear
    the tombstone — denial ends only on explicit `allow_reuse`."""
    c = env["client"]
    _post(c, _event("e-1", disposition="deny_reuse"))
    _post(c, _event("e-2", disposition="hold"))
    tombs = c.get("/source-tombstones", headers=H_A).json()["tombstones"]
    assert [t["source"]["native_id"] for t in tombs] == ["CUST-001"]
    # the deny-use gate still blocks the write
    assert _propose(c).status_code == 409
    # and only allow_reuse lifts it
    _post(c, _event("e-3", disposition="allow_reuse"))
    assert (
        c.get("/source-tombstones", headers=H_A).json()["tombstones"]
        == []
    )
    assert _propose(c).status_code == 200


def test_batch_check_answers_per_identity(env):
    c = env["client"]
    _post(c, _event("e-1", nid="CUST-001", disposition="deny_reuse"))
    _post(c, _event("e-2", nid="CUST-002", disposition="allow_reuse"))
    r = c.post(
        "/source-tombstones/check",
        json={
            "sources": [
                {"namespace": "erp.customer", "native_id": "CUST-001"},
                {"namespace": "erp.customer", "native_id": "CUST-002"},
                {"namespace": "erp.customer", "native_id": "CUST-404"},
            ]
        },
        headers=H_A,
    )
    assert r.status_code == 200
    res = r.json()["results"]
    assert [x["denied"] for x in res] == [True, False, False]
    assert res[0]["event_id"] == "e-1"
    assert res[2]["disposition"] is None


def test_batch_check_is_tenant_isolated(env):
    c = env["client"]
    _post(c, _event("e-1", tenant="tenant-a", disposition="deny_reuse"))
    r = c.post(
        "/source-tombstones/check",
        json={
            "sources": [
                {"namespace": "erp.customer", "native_id": "CUST-001"}
            ]
        },
        headers=H_B,
    )
    assert r.json()["results"][0]["denied"] is False


def test_batch_check_schema_fail_closed(env):
    c = env["client"]
    for body in (
        {},
        {"sources": "nope"},
        {"sources": [{"namespace": "x"}]},
        {"sources": [{"namespace": "x", "native_id": "y", "extra": 1}]},
    ):
        r = c.post("/source-tombstones/check", json=body, headers=H_A)
        assert r.status_code == 422, r.text
        assert r.json()["error"] == "schema_invalid"


def test_batch_check_rejects_noncanonical_identity(env):
    """Round-2 review F-1: non-canonical (unstripped/empty) identity
    must be REJECTED, never answered denied=false — tombstones only
    exist in stripped form, so a non-canonical query is always a miss
    and answering it would fail open."""
    c = env["client"]
    _post(c, _event("e-1", disposition="deny_reuse"))
    for body in (
        {"sources": [{"namespace": " erp.customer", "native_id": "CUST-001"}]},
        {"sources": [{"namespace": "erp.customer", "native_id": "CUST-001 "}]},
        {"sources": [{"namespace": "", "native_id": "x"}]},
        {"sources": [{"namespace": "x", "native_id": ""}]},
    ):
        r = c.post("/source-tombstones/check", json=body, headers=H_A)
        assert r.status_code == 422, r.text
        assert r.json()["error"] == "schema_invalid"


def test_feed_bad_params_contract_envelope(env):
    c = env["client"]
    for url in (
        "/source-events?since_seq=abc",
        "/source-events?limit=xyz",
        "/source-events?since_seq=-1",
        "/source-events?limit=0",
        "/source-events?limit=501",
    ):
        r = c.get(url, headers=H_A)
        assert r.status_code == 422, (url, r.text)
        assert r.json()["error"] == "schema_invalid", (url, r.text)


# --- deny-use on governed writes ---------------------------------------


def test_write_to_tombstoned_source_denied_at_propose(env):
    c = env["client"]
    _post(c, _event("e-1", disposition="deny_reuse"))
    r = _propose(c)
    assert r.status_code == 409
    assert r.json()["error"] == "source_invalidated"


def test_write_allowed_before_tombstone_then_denied_at_execute(env):
    c = env["client"]
    r = _propose(c)
    assert r.status_code == 200, r.text
    wid = r.json()["workrun_id"]
    run = c.get(f"/workruns/{wid}", headers=H_A).json()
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
    assert r.status_code == 200
    # invalidation lands between approval and execute — execute must
    # re-check and refuse BEFORE the bridge runs
    _post(c, _event("e-tomb", disposition="deny_reuse"))
    r = c.post(f"/workruns/{wid}/execute", headers=H_A)
    assert r.status_code == 409
    assert "source_invalidated" in r.text
    assert not any(call[0] == "create" for call in STUB.calls)


def test_undeclared_namespace_fails_closed_when_tombstones_exist(env):
    c = env["client"]
    _post(c, _event("e-1", disposition="deny_reuse", nid="CUST-001"))
    pa = _pa()
    del pa["source_refs"]["source_namespace"]
    r = _propose(c, pa)
    assert r.status_code == 422
    assert r.json()["error"] == "source_namespace_required"


def test_undeclared_namespace_fine_when_no_tombstones(env):
    c = env["client"]
    pa = _pa()
    del pa["source_refs"]["source_namespace"]
    r = _propose(c, pa)
    assert r.status_code == 200, r.text


def test_other_namespace_same_native_id_not_denied(env):
    c = env["client"]
    _post(
        c,
        _event("e-1", ns="erp.supplier", nid="CUST-001",
               disposition="deny_reuse"),
    )
    r = _propose(c)  # declares erp.customer
    assert r.status_code == 200, r.text


def test_whitespace_cannot_evasion_denial(env):
    """Review regression: padded namespace/native_id must hit the SAME
    tombstone — identity components are stored stripped."""
    c = env["client"]
    _post(c, _event("e-1", ns="erp.customer ", nid=" CUST-001",
                    disposition="deny_reuse"))
    pa = _pa()
    pa["source_refs"]["source_namespace"] = "erp.customer"
    pa["source_refs"]["source_doc_ids"] = ["CUST-001"]
    r = _propose(c, pa)
    assert r.status_code == 409
    # and the reverse direction — padded declaration hits clean tombstone
    pa["source_refs"]["source_doc_ids"] = ["CUST-001 "]
    assert _propose(c, pa).status_code == 409


def test_source_doc_ids_null_and_empty_rejected(env):
    c = env["client"]
    pa = _pa()
    pa["source_refs"]["source_doc_ids"] = None
    assert _propose(c, pa).status_code == 422
    pa["source_refs"]["source_doc_ids"] = []
    assert _propose(c, pa).status_code == 422
    pa["source_refs"]["source_doc_ids"] = ["ok", "  "]
    assert _propose(c, pa).status_code == 422
    pa["source_refs"]["source_namespace"] = None
    pa["source_refs"]["source_doc_ids"] = ["CUST-001"]
    assert _propose(c, pa).status_code == 422


def test_allow_reuse_then_hold_stays_lifted(env):
    """hold after allow_reuse must NOT resurrect a denial."""
    c = env["client"]
    _post(c, _event("e-1", disposition="deny_reuse"))
    _post(c, _event("e-2", disposition="allow_reuse"))
    _post(c, _event("e-3", disposition="hold"))
    assert (
        c.get("/source-tombstones", headers=H_A).json()["tombstones"] == []
    )
    assert _propose(c).status_code == 200


def test_execute_time_namespace_required_when_tombstone_mid_flight(env):
    c = env["client"]
    pa = _pa()
    del pa["source_refs"]["source_namespace"]
    r = _propose(c, pa)
    assert r.status_code == 200, r.text
    wid = r.json()["workrun_id"]
    run = c.get(f"/workruns/{wid}", headers=H_A).json()
    did = next(
        d["decision_id"]
        for d in run["pending_questions"]
        if d.get("payload_hash")
    )
    assert (
        c.post(
            f"/workruns/{wid}/decisions",
            json={"decision_id": did, "answer": "approve"},
            headers={**H_A, **APP},
        ).status_code
        == 200
    )
    _post(c, _event("e-mid", disposition="deny_reuse"))
    r = c.post(f"/workruns/{wid}/execute", headers=H_A)
    assert r.status_code == 422
    assert "source_namespace_required" in r.text


def test_allow_reuse_after_tombstone_restores_write_path(env):
    c = env["client"]
    _post(c, _event("e-1", disposition="deny_reuse"))
    assert _propose(c).status_code == 409
    _post(c, _event("e-2", disposition="allow_reuse"))
    r = _propose(c)
    assert r.status_code == 200, r.text
