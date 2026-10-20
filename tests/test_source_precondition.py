"""R5-04 K slice: source-native revision precondition on governed writes.

`source_refs.source_revision` is hashed into the approved payload; at
execute the dispatch must confirm the bound source still carries that
revision before ANY create attempt — drift is a deterministic
`precondition_conflict` (zero effect), an indeterminate read is
`unknown`, a bridge without `source_state` fails closed. Synthetic
stubs only — no real source authority.
"""

from ewcp.kernel.write_dispatch import (
    BridgeTimeout,
    WriteBridgeError,
    WriteRejected,
    WRITE_CREATED,
    WRITE_PRECONDITION_CONFLICT,
    WRITE_UNKNOWN,
    execute_governed_write,
)


class Stub:
    """Scriptable write client; `source_state` is present unless
    `has_source_state=False` removes the attribute."""

    def __init__(self):
        self.calls = []
        self.revision = "rev-1"
        self.state_error = None
        self.create_plan = []
        self.lookup_rows = {}

    def create(self, payload, *, request_id):
        self.calls.append(("create", request_id))
        act = (
            self.create_plan.pop(0)
            if self.create_plan
            else {
                "po_name": "PO-1",
                "docstatus": 0,
                "ewcp_idempotency_key": payload["idempotency_key"],
                "ewcp_payload_hash": payload["payload_hash"],
            }
        )
        if isinstance(act, Exception):
            raise act
        return act

    def lookup(self, key):
        self.calls.append(("lookup", key))
        return self.lookup_rows.get(key)

    def source_state(self, refs):
        self.calls.append(("precondition", refs))
        if self.state_error is not None:
            raise self.state_error
        return {"revision": self.revision}


PA = {
    "action_type": "erp.draft_po",
    "capability_id": "pack:erp_write_po",
    "method": "create_draft_po",
    "tenant_id": "tenant-a",
    "source_refs": {
        "source_doc_ids": ["CUST-001"],
        "source_namespace": "Customer",
        "source_revision": "rev-1",
    },
    "idempotency_key": "po-1",
    "payload_hash": "h-1",
}


def test_revision_match_proceeds_to_create():
    c = Stub()
    out = execute_governed_write(c, PA)
    assert out.state == WRITE_CREATED
    kinds = [e["kind"] for e in out.events]
    assert kinds[:2] == ["precondition", "create"]


def test_revision_drift_is_conflict_with_zero_creates():
    c = Stub()
    c.revision = "rev-2"  # source moved since approval
    out = execute_governed_write(c, PA)
    assert out.state == WRITE_PRECONDITION_CONFLICT
    assert out.error == "source_revision_conflict"
    assert out.observed == {"revision": "rev-2"}
    assert not any(e["kind"] == "create" for e in out.events)


def test_undeclared_revision_skips_check():
    c = Stub()
    pa = {**PA, "source_refs": {"source_doc_ids": ["CUST-001"]}}
    out = execute_governed_write(c, pa)
    assert out.state == WRITE_CREATED
    assert not any(e["kind"] == "precondition" for e in out.events)


def test_unsupported_bridge_fails_closed_not_silent():
    c = Stub()
    c.source_state = None  # client cannot check at all
    out = execute_governed_write(c, PA)
    assert out.state == WRITE_PRECONDITION_CONFLICT
    assert out.error == "precondition_unsupported"
    assert not any(e["kind"] == "create" for e in out.events)


def test_unreachable_check_is_unknown_no_effect():
    c = Stub()
    c.state_error = WriteBridgeError("offline")
    out = execute_governed_write(c, PA)
    assert out.state == WRITE_UNKNOWN
    assert out.error == "precondition_unreachable"
    assert not any(e["kind"] == "create" for e in out.events)


def test_checker_contract_violation_is_unknown_not_500():
    """A source_state raising a non-WriteBridgeError must not propagate
    as an HTTP 500 — the check is indeterminate."""
    c = Stub()
    c.state_error = RuntimeError("checker exploded")
    out = execute_governed_write(c, PA)
    assert out.state == WRITE_UNKNOWN
    assert out.error == "precondition_unreachable"
    assert out.events[0]["error"] == "RuntimeError"


def test_missing_source_doc_is_unconditional_conflict():
    """A bound doc that is GONE conflicts regardless of the declared
    revision — the structured `missing` field cannot be forged as a
    revision string."""
    c = Stub()

    def gone(refs):
        return {"revision": "rev-1", "missing": ["CUST-001"]}

    c.source_state = gone
    # declared revision EQUALS the returned aggregate — still conflicts
    out = execute_governed_write(c, PA)
    assert out.state == WRITE_PRECONDITION_CONFLICT
    assert out.error == "source_missing"
    assert not any(e["kind"] == "create" for e in out.events)


def test_drift_during_reconcile_blocks_second_attempt():
    """attempt1 timeout -> lookup empty -> source moved -> attempt2
    must NOT fire: exactly one create, deterministic conflict."""
    c = Stub()
    c.create_plan = [BridgeTimeout("t/o"), {"po_name": "PO-1"}]

    orig_state = c.source_state
    seen = {"n": 0}

    def drifting(refs):
        seen["n"] += 1
        if seen["n"] > 1:
            return {"revision": "rev-2"}
        return orig_state(refs)

    c.source_state = drifting
    out = execute_governed_write(c, PA)
    assert out.state == WRITE_PRECONDITION_CONFLICT
    creates = [e for e in out.events if e["kind"] == "create"]
    assert len(creates) == 1


def test_stable_revision_allows_retry_create():
    c = Stub()
    c.create_plan = [BridgeTimeout("t/o")]
    out = execute_governed_write(c, PA)
    assert out.state == WRITE_CREATED
    creates = [e for e in out.events if e["kind"] == "create"]
    assert len(creates) == 2


def test_source_state_receives_source_refs():
    c = Stub()
    execute_governed_write(c, PA)
    pre = [call for call in c.calls if call[0] == "precondition"]
    assert pre and pre[0][1] == PA["source_refs"]


def test_rejected_still_maps_through():
    c = Stub()
    c.create_plan = [WriteRejected("permission_denied", "no")]
    out = execute_governed_write(c, PA)
    assert out.state == "rejected"
    assert out.error == "permission_denied"


# --- schema: source_revision rides the hashed subtree -------------------


def test_source_revision_is_validated_and_hashed():
    from ewcp.kernel.proposed_action import (
        canonical_payload,
        payload_hash_of,
        validate_proposed_action,
    )

    base = {
        "version": "2",
        "action_type": "erp.draft_po",
        "capability_id": "pack:erp_write_po",
        "method": "create_draft_po",
        "tenant_id": "tenant-a",
        "company": "C",
        "supplier": "S",
        "items": [{"item_code": "I", "qty": "1", "rate": "1.00"}],
        "currency": "VND",
        "transaction_date": "2026-10-18",
        "source_refs": {
            "source_doc_ids": ["d1"],
            "source_namespace": "Customer",
            "source_revision": "rev-1",
        },
        "requester": "user:req@tenant:tenant-a",
        "mandate": {"id": "m-1", "version": "1"},
        "permission_policy": {"role": "EWCP Write", "user_permissions": {}, "strict_user_permissions": True},
        "idempotency_key": "k1",
        "expires_at": 1893456000,
    }
    pa = validate_proposed_action(
        base,
        capability_id="pack:erp_write_po",
        tenant_id="tenant-a",
        requester="user:req@tenant:tenant-a",
        now=1800000000.0,
    )
    assert pa["source_refs"]["source_revision"] == "rev-1"
    h1 = payload_hash_of(canonical_payload(pa))
    pa2 = validate_proposed_action(
        {**base, "source_refs": {
            "source_doc_ids": ["d1"], "source_namespace": "Customer",
            "source_revision": "rev-2"}},
        capability_id="pack:erp_write_po",
        tenant_id="tenant-a",
        requester="user:req@tenant:tenant-a",
        now=1800000000.0,
    )
    assert payload_hash_of(canonical_payload(pa2)) != h1
    import pytest

    # explicit null / blank revision is rejected, never silently skipped
    for bad in (None, "  "):
        with pytest.raises(Exception):
            validate_proposed_action(
                {**base, "source_refs": {
                    "source_doc_ids": ["d1"], "source_namespace": "Customer",
                    "source_revision": bad}},
                capability_id="pack:erp_write_po",
                tenant_id="tenant-a",
                requester="user:req@tenant:tenant-a",
                now=1800000000.0,
            )
    # revision without the identity it binds -> schema_invalid
    for refs in (
        {"source_doc_ids": ["d1"], "source_revision": "rev-1"},
        {"source_namespace": "Customer", "source_revision": "rev-1"},
    ):
        with pytest.raises(Exception):
            validate_proposed_action(
                {**base, "source_refs": refs},
                capability_id="pack:erp_write_po",
                tenant_id="tenant-a",
                requester="user:req@tenant:tenant-a",
                now=1800000000.0,
            )
    # explicit null source_doc_ids is invalid — never silently dropped
    with pytest.raises(Exception):
        validate_proposed_action(
            {**base, "source_refs": {
                "source_doc_ids": None, "source_namespace": "Customer",
                "source_revision": "rev-1"}},
            capability_id="pack:erp_write_po",
            tenant_id="tenant-a",
            requester="user:req@tenant:tenant-a",
            now=1800000000.0,
        )


def test_production_client_source_state_via_mock():
    """ErpWriteClient.source_state against httpx.MockTransport — the
    production precondition oracle reads each bound doc's `modified`."""
    import httpx
    import json as _json
    from ewcp.outcomes.erp_writes.client import ErpWriteClient

    def handler(request):
        if request.url.path == "/api/resource/Customer/CUST-001":
            return httpx.Response(
                200, json={"data": {"modified": "2026-10-17 10:00:00"}}
            )
        return httpx.Response(404, json={})

    c = ErpWriteClient(
        "https://erp.test", "k", "s",
        http=httpx.Client(
            base_url="https://erp.test",
            transport=httpx.MockTransport(handler),
        ),
    )
    state = c.source_state(
        {"source_namespace": "Customer", "source_doc_ids": ["CUST-001"]}
    )
    assert state == {"revision": '[["CUST-001","2026-10-17 10:00:00"]]'}
    # missing doc -> structured `missing` field (unconditional conflict
    # at the kernel — never an in-band revision marker)
    state2 = c.source_state(
        {"source_namespace": "Customer", "source_doc_ids": ["GONE"]}
    )
    assert state2 == {"revision": "[]", "missing": ["GONE"]}
    import pytest

    with pytest.raises(Exception):
        c.source_state({"source_doc_ids": ["x"]})
