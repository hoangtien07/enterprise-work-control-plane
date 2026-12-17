"""WP-A5b wave 1 — kernel-side governed-write contract (plan §8 red matrix).

An `external_write` outcome cannot be invoked without the deployment
allowlist; a proposed write parks AWAITING_APPROVAL behind a
payload-bound decision; `execute` re-verifies the binding (approval for
H invalid for H′); the bridge boundary reconciles timeouts by
idempotency-key lookup — never a blind retry; `UNKNOWN` is a reconcile
outcome label, not a run state.
"""

import hashlib
import json
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from ewcp.api.app import create_app
from ewcp.kernel.errors import KernelError
from ewcp.kernel.outcome import OutcomeRegistry, OutcomeSpec
from ewcp.kernel.persistence import SqliteStore
from ewcp.kernel.proposed_action import (
    canonical_json,
    canonical_payload,
    payload_hash_of,
)
from ewcp.kernel.write_dispatch import (
    BridgeTimeout,
    WriteRejected,
)
from ewcp.kernel import write_token as wt

KEYS = {"key-a": "tenant-a", "key-b": "tenant-b"}
H_A = {"X-Ewcp-Api-Key": "key-a"}
H_B = {"X-Ewcp-Api-Key": "key-b"}
# requester/approver principals — _actor() binds
# `X-Ewcp-Actor: user:<name>` under the tenant key
REQ = {"X-Ewcp-Actor": "user:req"}
APP = {"X-Ewcp-Actor": "user:app"}


class StubClient:
    """In-process bridge stub the test spec supplies via
    write_client_factory — scriptable create/lookup behavior with a
    call log so tests prove reconcile ordering (never a blind retry)."""

    # governed doctype the write-guard token binding reads at flag
    # resolution (mirrors ErpWriteClient.doctype)
    doctype = "Purchase Order"

    def __init__(self):
        self.calls = []          # ("create", request_id) / ("lookup", key)
        self.create_plan = []    # outcomes consumed in order: resp dict | exception
        self.lookup_plan = []    # same — consumed before lookup_rows
        self.lookup_rows = {}    # key -> row | None

    def create(self, payload, *, request_id):
        self.calls.append(("create", request_id))
        self.last_payload = payload
        act = self.create_plan.pop(0) if self.create_plan else {
            "po_name": "PO-0001",
            "docstatus": 0,
            "ewcp_idempotency_key": payload["idempotency_key"],
            "ewcp_payload_hash": payload["payload_hash"],
            # a bridge that echoes the W3 stamp back on its create
            # read-back — the dispatch then needs no extra lookup
            "ewcp_workrun_id": (payload.get("source_refs") or {}).get(
                "workrun_id"
            ),
        }
        if isinstance(act, Exception):
            raise act
        return act

    def lookup(self, key):
        self.calls.append(("lookup", key))
        if self.lookup_plan:
            act = self.lookup_plan.pop(0)
            if isinstance(act, Exception):
                raise act
            return act
        return self.lookup_rows.get(key)


STUB = StubClient()

WRITE_SPEC = OutcomeSpec(
    outcome_type="erp_write_po",
    description="governed draft-PO write probe",
    intent_template="write draft po",
    side_effect_class="external_write",
    write_client_factory=lambda spec: STUB,
)


def _pa(**over):
    pa = {
        "version": "1",
        "action_type": "erp.draft_po",
        "capability_id": "pack:erp_write_po",
        "method": "create_draft_po",
        "tenant_id": "tenant-a",
        "company": "Cty A",
        "supplier": "NCC-01",
        "items": [
            {"item_code": "IT-1", "qty": "2", "rate": "1500000.00"}
        ],
        "currency": "VND",
        "transaction_date": "2026-10-10",
        "source_refs": {"source_doc_ids": ["doc-1"]},
        "requester": "user:req@tenant:tenant-a",
        "permission_policy": {
            "role": "EWCP Write",
            "user_permissions": {},
            "strict_user_permissions": True,
        },
        "idempotency_key": "po-req-0001",
        # pinned so two _pa() calls produce byte-identical canonical
        # payloads — the default now+24h would differ across requests
        "expires_at": 1893456000,  # 2030-01-01
    }
    pa.update(over)
    return pa


@pytest.fixture()
def env(tmp_path):
    STUB.calls.clear()
    STUB.create_plan.clear()
    STUB.lookup_plan.clear()
    STUB.lookup_rows.clear()
    store_dir = tmp_path / "store"
    app = create_app(
        store_dir=store_dir,
        work_dir=tmp_path / "work",
        tenant_keys=dict(KEYS),
        extra_specs=[WRITE_SPEC],
        external_write_allowlist={"erp_write_po"},
    )
    return {
        "client": TestClient(app),
        "store": SqliteStore(store_dir / "runs.db"),
    }


def _propose(client, pa=None, headers=None, idem=None, actor="user:req"):
    h = dict(H_A)
    if actor is not None:
        h["X-Ewcp-Actor"] = actor
    h.update(headers or {})
    if idem:
        h["Idempotency-Key"] = idem
    return client.post(
        "/outcomes/erp_write_po/run",
        data={"proposed_action": json.dumps(pa or _pa())},
        headers=h,
    )


def _write_decision_id(client, wid):
    run = client.get(f"/workruns/{wid}", headers=H_A).json()
    return next(
        d["decision_id"]
        for d in run["pending_questions"]
        if d.get("payload_hash")
    )


def _decide(client, wid, answer, headers=None, did=None):
    if did is None:
        did = _write_decision_id(client, wid)
    h = dict(H_A)
    h.update(headers or {})
    return client.post(
        f"/workruns/{wid}/decisions",
        json={"decision_id": did, "answer": answer},
        headers=h,
    )


def _execute(client, wid, headers=None):
    h = dict(H_A)
    h.update(headers or {})
    return client.post(f"/workruns/{wid}/execute", headers=h)


# --- red matrix: registration gate -----------------------------------


def test_external_write_denied_by_default(tmp_path):
    """Regression (§8): without the allowlist, register() still refuses
    — the SIDE_EFFECT_DENIED check is gated, not deleted."""
    reg = OutcomeRegistry()
    with pytest.raises(KernelError, match="not invocable"):
        reg.register(WRITE_SPEC)
    with pytest.raises(KernelError, match="not invocable"):
        create_app(
            store_dir=tmp_path / "s",
            work_dir=tmp_path / "w",
            extra_specs=[WRITE_SPEC],
        )


def test_allowlist_admits_only_named_outcome(tmp_path):
    reg = OutcomeRegistry(external_write_allowlist={"erp_write_po"})
    reg.register(WRITE_SPEC)
    other = OutcomeSpec(
        outcome_type="sneaky_write", side_effect_class="external_write"
    )
    with pytest.raises(KernelError):
        reg.register(other)


# --- propose ----------------------------------------------------------


def test_propose_parks_awaiting_approval(env):
    r = _propose(env["client"])
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "awaiting_approval"
    pa = body["proposed_action"]
    assert pa["status"] == "proposed"
    assert len(pa["payload_hash"]) == 64
    # the bound decision carries the hash — the binding is the row,
    # not just the context subtree
    pd = body["pending_questions"]
    assert len(pd) == 1 and pd[0]["payload_hash"] == pa["payload_hash"]


def test_invoke_without_proposed_action_422(env):
    r = env["client"].post("/outcomes/erp_write_po/run", headers=H_A)
    assert r.status_code == 422
    assert r.json()["error"] == "missing_required_input"


def test_tenant_mismatch_403(env):
    r = _propose(env["client"], pa=_pa(tenant_id="tenant-b"))
    assert r.status_code == 403
    assert r.json()["error"] == "tenant_mismatch"


def test_requester_mismatch_403(env):
    # caller asserts no X-Ewcp-Actor — principal is `tenant:tenant-a`,
    # never the claimed requester string
    r = _propose(env["client"], actor=None)
    assert r.status_code == 403
    assert r.json()["error"] == "requester_mismatch"


def test_capability_mismatch_403(env):
    r = _propose(env["client"], pa=_pa(capability_id="pack:other"), headers=REQ)
    assert r.status_code == 403
    assert r.json()["error"] == "capability_mismatch"


def test_schema_allowlist_rejects_smuggled_fields(env):
    r = _propose(
        env["client"],
        pa=_pa(items=[{"item_code": "X", "qty": "1", "rate": "1",
                       "docstatus": 1}]),
        headers=REQ,
    )
    assert r.status_code == 422
    assert r.json()["error"] == "schema_invalid"


def test_caller_supplied_hash_ignored(env):
    """The kernel mints payload_hash — a caller's forged hash never
    binds the approval to a payload it didn't cover."""
    r = _propose(
        env["client"], pa=_pa(payload_hash="f" * 64), headers=REQ
    )
    assert r.status_code == 200
    pa = r.json()["proposed_action"]
    assert pa["payload_hash"] != "f" * 64
    # the view carries the hashed subtree verbatim — recomputing over it
    # must reproduce the bound hash
    assert pa["payload_hash"] == payload_hash_of(pa["payload"])


def test_hash_covers_all_fields():
    """Approval for H invalid for H′ — every §2.1 field is hashed, so
    ANY post-approval mutation drifts the digest."""
    a = canonical_payload(_pa() | {"expires_at": 1})
    base = payload_hash_of(a)
    for k in ("supplier", "currency", "transaction_date", "company"):
        b = dict(a)
        b[k] = f"MUTATED-{k}"
        assert payload_hash_of(b) != base, k
    b = dict(a)
    b["items"] = [{"item_code": "IT-1", "qty": "3", "rate": "1500000.00"}]
    assert payload_hash_of(b) != base


def test_propose_replay_same_key(env):
    """Same Idempotency-Key + same semantic payload → the SAME run
    (canonical re-encode must not break the fingerprint)."""
    r1 = _propose(env["client"], headers=REQ, idem="k-1")
    # different whitespace / key order — semantically identical
    raw = json.dumps(_pa(), indent=2, sort_keys=False)
    h = dict(H_A)
    h.update(REQ)
    h["Idempotency-Key"] = "k-1"
    r2 = env["client"].post(
        "/outcomes/erp_write_po/run",
        data={"proposed_action": raw},
        headers=h,
    )
    assert r1.status_code == r2.status_code == 200
    assert r1.json()["workrun_id"] == r2.json()["workrun_id"]
    assert r2.headers.get("Idempotent-Replay") == "true"


# --- approval ---------------------------------------------------------


def test_self_approval_denied(env):
    """§8 row: approver == requester is denied by default — policy
    layer, not politeness."""
    wid = _propose(env["client"], headers=REQ).json()["workrun_id"]
    r = _decide(env["client"], wid, "approve", headers=REQ)
    assert r.status_code == 403
    assert "approver_is_requester" in r.text
    # denied approver leaves the decision PENDING — it isn't burned
    run = env["client"].get(f"/workruns/{wid}", headers=H_A).json()
    assert run["status"] == "awaiting_approval"
    assert run["pending_questions"]


def test_approver_allowlist_denies_stranger(tmp_path):
    store_dir = tmp_path / "store"
    app = create_app(
        store_dir=store_dir,
        work_dir=tmp_path / "work",
        tenant_keys=dict(KEYS),
        extra_specs=[WRITE_SPEC],
        external_write_allowlist={"erp_write_po"},
        write_approvers={"user:boss@tenant:tenant-a"},
    )
    client = TestClient(app)
    wid = _propose(client, headers=REQ).json()["workrun_id"]
    # user:app is authenticated but NOT in the approver allowlist
    r = _decide(client, wid, "approve", headers=APP)
    assert r.status_code == 403
    assert "approver_not_allowed" in r.text
    r = _decide(client, wid, "approve",
               headers={"X-Ewcp-Actor": "user:boss"})
    assert r.status_code == 200
    assert r.json()["proposed_action"]["status"] == "approved"


def test_approval_replay_422(env):
    wid = _propose(env["client"], headers=REQ).json()["workrun_id"]
    did = _write_decision_id(env["client"], wid)
    assert _decide(
        env["client"], wid, "approve", headers=APP, did=did
    ).status_code == 200
    r = _decide(env["client"], wid, "approve", headers=APP, did=did)
    assert r.status_code == 422  # decision already DECIDED


def test_reject_cancels_run(env):
    wid = _propose(env["client"], headers=REQ).json()["workrun_id"]
    r = _decide(env["client"], wid, "reject", headers=APP)
    assert r.status_code == 200
    assert r.json()["status"] == "cancelled"
    assert r.json()["proposed_action"]["status"] == "rejected"
    # dead proposals never execute
    assert _execute(env["client"], wid).status_code == 409


def test_expired_proposal_cannot_be_approved(env):
    """§8.8 expiry enforced at intake — a stale proposal never gets
    a run at all."""
    r = _propose(
        env["client"], pa=_pa(expires_at=time.time() - 10)
    )
    assert r.status_code == 409
    assert r.json()["error"] == "proposal_expired"


def test_expiry_sweep_marks_dead(env, monkeypatch):
    wid = _propose(env["client"], headers=REQ).json()["workrun_id"]
    # age the proposal past expiry on the stored row
    run = env["store"].load_run(wid)
    pa = dict(run.task.context["proposed_action"])
    pa["expires_at"] = time.time() - 5
    ctx = dict(run.task.context)
    ctx["proposed_action"] = pa
    from dataclasses import replace as _repl

    run.task = _repl(run.task, context=ctx)
    env["store"].save_run(run)
    # any invoke triggers the sweep → run cancelled + decision expired
    env["client"].post(
        "/outcomes/erp_write_po/run", headers=H_A,
        data={"proposed_action": json.dumps(_pa(idempotency_key="x2"))},
    )
    run2 = env["client"].get(f"/workruns/{wid}", headers=H_A).json()
    assert run2["status"] == "cancelled"
    assert run2["proposed_action"]["status"] == "expired"


# --- execute gate -----------------------------------------------------


def _approved_wid(client, pa=None):
    wid = _propose(client, pa=pa, headers=REQ).json()["workrun_id"]
    assert _decide(client, wid, "approve", headers=APP).status_code == 200
    return wid


def test_execute_without_approval_409(env):
    """§8 row 12 — no bound approval, no dispatch."""
    wid = _propose(env["client"], headers=REQ).json()["workrun_id"]
    r = _execute(env["client"], wid)
    assert r.status_code == 409
    assert "proposal_not_approved" in r.text
    assert not STUB.calls  # the bridge was never touched


def test_mutated_payload_post_approval_409(env):
    """§8.1 — approval for H invalid for H′: tamper the stored payload
    after approval, execute recomputes and rejects."""
    wid = _approved_wid(env["client"])
    run = env["store"].load_run(wid)
    pa = dict(run.task.context["proposed_action"])
    pa["items"] = [
        {"item_code": "IT-1", "qty": "999", "rate": "1500000.00"}
    ]
    ctx = dict(run.task.context)
    ctx["proposed_action"] = pa
    from dataclasses import replace as _repl

    run.task = _repl(run.task, context=ctx)
    env["store"].save_run(run)
    r = _execute(env["client"], wid)
    assert r.status_code == 409
    assert "proposal_hash_mismatch" in r.text
    assert not STUB.calls


def test_execute_happy_path(env):
    wid = _approved_wid(env["client"])
    r = _execute(env["client"], wid)
    assert r.status_code == 200, r.text
    body = r.json()
    pa = body["proposed_action"]
    assert pa["status"] == "executed"
    assert pa["write"]["state"] == "created"
    assert pa["write"]["po_name"] == "PO-0001"
    assert body["status"] == "candidate_complete"
    # bridge saw the bound payload + a hex request id
    kinds = [c[0] for c in STUB.calls]
    assert kinds == ["create"]
    assert STUB.last_payload["payload_hash"] == pa["payload_hash"]
    # the bridge wire carries the bound decision as a nested object
    # (ewcp_bridge.write reads decision.approved_by/payload_hash)
    assert (
        STUB.last_payload["decision"]["approved_by"]
        == "user:app@tenant:tenant-a"
    )


# --- reconcile / UNKNOWN ----------------------------------------------


def test_timeout_then_lookup_hit_is_replayed(env):
    """§6 row 2 — timeout but the write committed: reconcile-by-key
    returns the row; NEVER a second create."""
    key = "po-req-0001"
    STUB.create_plan.append(BridgeTimeout("t/o"))
    STUB.lookup_rows[key] = {
        "name": "PO-0009",
        "docstatus": 0,
        "ewcp_idempotency_key": key,
        "ewcp_payload_hash": None,  # set below after propose
    }
    wid = _approved_wid(env["client"])
    pa_hash = env["store"].load_run(wid).task.context[
        "proposed_action"
    ]["payload_hash"]
    STUB.lookup_rows[key]["ewcp_payload_hash"] = pa_hash
    r = _execute(env["client"], wid)
    assert r.status_code == 200
    pa = r.json()["proposed_action"]
    assert pa["write"]["state"] == "replayed"
    assert pa["write"]["po_name"] == "PO-0009"
    kinds = [c[0] for c in STUB.calls]
    assert kinds == ["create", "lookup"]  # exactly one create


def test_timeout_empty_lookup_safe_retry(env):
    """§6 row 1 — provably absent → second create under the same key
    is safe (unique index guards); this is reconcile, not blind retry."""
    STUB.create_plan.extend(
        [
            BridgeTimeout("t/o"),
            {
                "po_name": "PO-0010",
                "docstatus": 0,
                "ewcp_idempotency_key": "po-req-0001",
                "ewcp_payload_hash": None,
            },
        ]
    )
    wid = _approved_wid(env["client"])
    pa_hash = env["store"].load_run(wid).task.context[
        "proposed_action"
    ]["payload_hash"]
    STUB.create_plan[1]["ewcp_payload_hash"] = pa_hash
    r = _execute(env["client"], wid)
    assert r.status_code == 200
    pa = r.json()["proposed_action"]
    assert pa["write"]["state"] == "created"
    kinds = [c[0] for c in STUB.calls]
    # create → reconcile-empty → create → W3 stamp-observation lookup
    # (the retry's read-back carries no ewcp_workrun_id, so the
    # dispatch re-reads the stored row through the oracle)
    assert kinds == ["create", "lookup", "create", "lookup"]


def test_double_timeout_unreachable_lookup_is_unknown(env):
    """§6 row 4 — cannot determine state → UNKNOWN with the attempt
    evidence; the run PARKS for operator reconcile, it never claims
    success and never retries blind."""
    # t/o on create 1 → reconcile empty (provably absent → safe retry)
    # → t/o on create 2 → reconcile itself unreachable → UNKNOWN
    STUB.create_plan.extend([BridgeTimeout("1"), BridgeTimeout("2")])
    STUB.lookup_plan.extend([None, BridgeTimeout("t/o")])
    wid = _approved_wid(env["client"])
    r = _execute(env["client"], wid)
    assert r.status_code == 200
    body = r.json()
    pa = body["proposed_action"]
    assert pa["status"] == "unknown"
    assert pa["write"]["state"] == "unknown"
    assert pa["write"]["error"] == "reconcile_unreachable"
    # the run is NOT terminal — an operator reconcile is the missing
    # input; UNKNOWN is a label on the write, never silent success
    assert body["status"] == "awaiting_input"
    kinds = [c[0] for c in STUB.calls]
    assert kinds == ["create", "lookup", "create", "lookup"]
    # every create attempt carried an ERP-monitor-joinable request id
    req_ids = [c[1] for c in STUB.calls if c[0] == "create"]
    assert all(len(rid) >= 8 for rid in req_ids)
    assert len(set(req_ids)) == 2


def test_key_mismatch_on_lookup_is_mismatch(env):
    """§6 row 3 — our key carries a DIFFERENT hash: operator surface,
    no retry."""
    STUB.create_plan.append(BridgeTimeout("t/o"))
    STUB.lookup_rows["po-req-0001"] = {
        "name": "PO-0077",
        "docstatus": 0,
        "ewcp_idempotency_key": "po-req-0001",
        "ewcp_payload_hash": "0" * 64,
    }
    wid = _approved_wid(env["client"])
    r = _execute(env["client"], wid)
    assert r.status_code == 200
    body = r.json()
    pa = body["proposed_action"]
    assert pa["write"]["state"] == "mismatch"
    assert pa["write"]["error"] == "idempotency_payload_mismatch"
    assert body["status"] == "failed"
    kinds = [c[0] for c in STUB.calls]
    assert kinds == ["create", "lookup"]  # no blind retry


def test_erp_reject_is_terminal(env):
    STUB.create_plan.append(WriteRejected("permission_denied", "nope"))
    wid = _approved_wid(env["client"])
    r = _execute(env["client"], wid)
    assert r.status_code == 200
    body = r.json()
    assert body["proposed_action"]["write"]["state"] == "rejected"
    assert body["status"] == "failed"
    assert [c[0] for c in STUB.calls] == ["create"]  # no reconcile


def test_non_draft_response_is_defect(env):
    """§4.4.3 — a bridge answer with docstatus != 0 is a defect alarm,
    never a success."""
    wid = _approved_wid(env["client"])
    pa_hash = env["store"].load_run(wid).task.context[
        "proposed_action"
    ]["payload_hash"]
    STUB.create_plan.append(
        {
            "po_name": "PO-X",
            "docstatus": 1,
            "ewcp_idempotency_key": "po-req-0001",
            "ewcp_payload_hash": pa_hash,
        }
    )
    r = _execute(env["client"], wid)
    assert r.status_code == 200
    body = r.json()
    assert body["proposed_action"]["write"]["state"] == "defect"
    assert body["proposed_action"]["write"]["error"] == "non_draft_write"
    assert body["status"] == "failed"


# --- required read-back fields: missing/mismatched → defect, never success ---


def _pa_hash(env, wid):
    return env["store"].load_run(wid).task.context["proposed_action"][
        "payload_hash"
    ]


def _full_row(po_name, key, pa_hash, **over):
    row = {
        "po_name": po_name,
        "docstatus": 0,
        "ewcp_idempotency_key": key,
        "ewcp_payload_hash": pa_hash,
    }
    row.update(over)
    return row


def test_create_response_missing_payload_hash_is_defect(env):
    """Council Rework-P0 — a 'committed' response that does not echo the
    bound `ewcp_payload_hash` proves nothing: it must NOT be reported
    created/replayed and must NOT seal. Defect → FAILED."""
    wid = _approved_wid(env["client"])
    # no ewcp_payload_hash key at all — the old code defaulted it to the
    # expected hash and claimed success
    STUB.create_plan.append(
        {
            "po_name": "PO-0001",
            "docstatus": 0,
            "ewcp_idempotency_key": "po-req-0001",
        }
    )
    r = _execute(env["client"], wid)
    assert r.status_code == 200
    body = r.json()
    write = body["proposed_action"]["write"]
    assert write["state"] == "defect"
    assert write["error"].startswith("readback_missing_fields")
    assert "ewcp_payload_hash" in write["error"]
    assert body["proposed_action"]["status"] == "failed"
    assert body["status"] == "failed"


def test_create_response_missing_docstatus_is_defect(env):
    """Docstatus absent → we cannot prove the write landed as a draft —
    defect, never a defaulted-0 success."""
    wid = _approved_wid(env["client"])
    pa_hash = _pa_hash(env, wid)
    STUB.create_plan.append(
        {
            "po_name": "PO-0001",
            "ewcp_idempotency_key": "po-req-0001",
            "ewcp_payload_hash": pa_hash,
        }
    )
    r = _execute(env["client"], wid)
    body = r.json()
    write = body["proposed_action"]["write"]
    assert write["state"] == "defect"
    assert "docstatus" in write["error"]
    assert body["status"] == "failed"


def test_create_response_hash_drift_is_mismatch(env):
    """Stored hash ≠ proposal hash on the create read-back → verified
    conflict, FAILED (not 'created')."""
    wid = _approved_wid(env["client"])
    STUB.create_plan.append(
        _full_row("PO-0042", "po-req-0001", "0" * 64)
    )
    r = _execute(env["client"], wid)
    body = r.json()
    write = body["proposed_action"]["write"]
    assert write["state"] == "mismatch"
    assert write["error"] == "idempotency_payload_mismatch"
    assert write["po_name"] == "PO-0042"
    assert body["status"] == "failed"


def test_lookup_row_missing_payload_hash_is_defect(env):
    """Reconcile row without `ewcp_payload_hash` → honest defect, never
    a 'replayed' pass and never mislabeled a verified mismatch."""
    key = "po-req-0001"
    STUB.create_plan.append(BridgeTimeout("t/o"))
    STUB.lookup_rows[key] = {
        "name": "PO-0009",
        "docstatus": 0,
        "ewcp_idempotency_key": key,
        # ewcp_payload_hash absent
    }
    wid = _approved_wid(env["client"])
    r = _execute(env["client"], wid)
    body = r.json()
    write = body["proposed_action"]["write"]
    assert write["state"] == "defect"
    assert write["error"].startswith("readback_missing_fields")
    assert body["status"] == "failed"
    assert [c[0] for c in STUB.calls] == ["create", "lookup"]


def test_lookup_replay_non_draft_is_defect(env):
    """Replay read-back returning a non-draft doc (docstatus=1) → defect
    path, surfaced honestly — never a silent 'replayed'."""
    key = "po-req-0001"
    STUB.create_plan.append(BridgeTimeout("t/o"))
    wid = _approved_wid(env["client"])
    pa_hash = _pa_hash(env, wid)
    STUB.lookup_rows[key] = {
        "name": "PO-0009",
        "docstatus": 1,
        "ewcp_idempotency_key": key,
        "ewcp_payload_hash": pa_hash,
    }
    r = _execute(env["client"], wid)
    body = r.json()
    write = body["proposed_action"]["write"]
    assert write["state"] == "defect"
    assert write["error"] == "non_draft_write"
    assert write["observed"]["docstatus"] == 1
    assert body["status"] == "failed"


def test_lookup_replay_missing_docstatus_is_defect(env):
    """Docstatus absent on the reconcile row → defect, not a draft."""
    key = "po-req-0001"
    STUB.create_plan.append(BridgeTimeout("t/o"))
    wid = _approved_wid(env["client"])
    pa_hash = _pa_hash(env, wid)
    STUB.lookup_rows[key] = {
        "name": "PO-0009",
        "ewcp_idempotency_key": key,
        "ewcp_payload_hash": pa_hash,
    }
    r = _execute(env["client"], wid)
    body = r.json()
    write = body["proposed_action"]["write"]
    assert write["state"] == "defect"
    assert "docstatus" in write["error"]
    assert body["status"] == "failed"


def test_lookup_key_mismatch_is_defect(env):
    """A row answering our key-read while carrying a DIFFERENT stored
    key is incoherent — defect, not 'replayed'."""
    key = "po-req-0001"
    STUB.create_plan.append(BridgeTimeout("t/o"))
    wid = _approved_wid(env["client"])
    pa_hash = _pa_hash(env, wid)
    STUB.lookup_rows[key] = {
        "name": "PO-0009",
        "docstatus": 0,
        "ewcp_idempotency_key": "other-key",
        "ewcp_payload_hash": pa_hash,
    }
    r = _execute(env["client"], wid)
    body = r.json()
    write = body["proposed_action"]["write"]
    assert write["state"] == "defect"
    assert write["error"] == "idempotency_key_mismatch"
    assert body["status"] == "failed"


def test_success_evidence_reports_observed_row(env):
    """The success path stamps the observed read-back (po_name, key,
    hash, docstatus) — the manifest join reads THESE, not expecteds."""
    wid = _approved_wid(env["client"])
    r = _execute(env["client"], wid)
    assert r.status_code == 200
    write = r.json()["proposed_action"]["write"]
    assert write["state"] == "created"
    obs = write["observed"]
    assert obs["po_name"] == "PO-0001"
    assert obs["docstatus"] == 0
    assert obs["ewcp_idempotency_key"] == "po-req-0001"
    assert obs["ewcp_payload_hash"] == _pa_hash(env, wid)


# --- W3: workrun_id correlation stamp ---------------------------------


def test_propose_stamps_workrun_id_into_source_refs(env):
    """W3 — the kernel stamps its own workrun_id into the hashed
    `source_refs` at invoke time: the ERP row's `ewcp_workrun_id` then
    names THIS run. The stamp lands inside the hashed subtree so the
    bound approval covers it."""
    r = _propose(env["client"], headers=REQ)
    assert r.status_code == 200, r.text
    body = r.json()
    wid = body["workrun_id"]
    pa = body["proposed_action"]
    # stamped into the hashed subtree the view echoes verbatim
    assert pa["payload"]["source_refs"]["workrun_id"] == wid
    # the bound hash covers the STAMPED payload (caller-supplied
    # source_refs had no workrun_id)
    assert pa["payload_hash"] == payload_hash_of(pa["payload"])
    # persisted on the stored run
    stored = env["store"].load_run(wid).task.context["proposed_action"]
    assert stored["source_refs"]["workrun_id"] == wid
    assert stored["payload_hash"] == pa["payload_hash"]


def test_caller_workrun_id_is_overwritten(env):
    """`source_refs.workrun_id` is kernel-authoritative — a caller
    cannot pin the ERP row's correlation to a different run."""
    r = _propose(
        env["client"],
        pa=_pa(source_refs={"workrun_id": "wr-forged-000"}),
        headers=REQ,
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["proposed_action"]["payload"]["source_refs"][
        "workrun_id"
    ] == body["workrun_id"]


def test_replay_keeps_first_run_stamp(env):
    """Same Idempotency-Key + same caller payload → same run; the stamp
    stays the FIRST run's id — the fingerprint binds the un-stamped
    canonical payload so replays converge."""
    r1 = _propose(env["client"], headers=REQ, idem="k-stamp")
    r2 = _propose(env["client"], headers=REQ, idem="k-stamp")
    assert r1.status_code == r2.status_code == 200
    assert r1.json()["workrun_id"] == r2.json()["workrun_id"]
    assert r2.headers.get("Idempotent-Replay") == "true"
    wid = r1.json()["workrun_id"]
    stored = env["store"].load_run(wid).task.context["proposed_action"]
    assert stored["source_refs"]["workrun_id"] == wid


def test_execute_wire_carries_stamped_workrun_id(env):
    """The bridge payload includes the stamped `source_refs` — the ERP
    row's `ewcp_workrun_id` is written from these bytes."""
    wid = _approved_wid(env["client"])
    r = _execute(env["client"], wid)
    assert r.status_code == 200, r.text
    assert STUB.last_payload["source_refs"]["workrun_id"] == wid


def test_stamp_echoed_on_create_needs_no_extra_read(env):
    """When the bridge's create read-back already carries
    `ewcp_workrun_id`, the dispatch fires no extra lookup."""
    wid = _approved_wid(env["client"])
    r = _execute(env["client"], wid)
    assert r.status_code == 200, r.text
    write = r.json()["proposed_action"]["write"]
    assert write["state"] == "created"
    assert write["observed"]["ewcp_workrun_id"] == wid
    assert [c[0] for c in STUB.calls] == ["create"]


def test_observed_enriched_via_lookup_when_response_lacks_stamp(env):
    """The deployed bridge's create read-back does NOT echo
    `ewcp_workrun_id` — the dispatch re-reads the stored row through
    the reconcile oracle so `write.observed` carries the stamp the
    manifest joins."""
    wid = _approved_wid(env["client"])
    pa_hash = env["store"].load_run(wid).task.context[
        "proposed_action"
    ]["payload_hash"]
    STUB.create_plan.append(
        {
            "po_name": "PO-0055",
            "docstatus": 0,
            "ewcp_idempotency_key": "po-req-0001",
            "ewcp_payload_hash": pa_hash,
            # no ewcp_workrun_id — the real bridge _response shape
        }
    )
    STUB.lookup_rows["po-req-0001"] = {
        "name": "PO-0055",
        "docstatus": 0,
        "ewcp_idempotency_key": "po-req-0001",
        "ewcp_payload_hash": pa_hash,
        "ewcp_workrun_id": wid,
    }
    r = _execute(env["client"], wid)
    assert r.status_code == 200, r.text
    write = r.json()["proposed_action"]["write"]
    assert write["state"] == "created"
    assert write["observed"]["ewcp_workrun_id"] == wid
    assert [c[0] for c in STUB.calls] == ["create", "lookup"]
    kinds = [e["kind"] for e in write["events"]]
    assert kinds == ["create", "lookup"]


# --- write-guard flag (S5 activation prep) -----------------------------

_GUARD_ENV = {
    "EWCP_WRITE_GUARD_ENABLED": "1",
    "EWCP_WRITE_TOKEN_KEYS": json.dumps({"k-test-1": "aa" * 32}),
    "EWCP_ERP_SITE_ID": "site-test",
}


def _guard_env(monkeypatch, **over):
    env = dict(_GUARD_ENV)
    env.update(over)
    for k, v in env.items():
        if v is None:
            monkeypatch.delenv(k, raising=False)
        else:
            monkeypatch.setenv(k, v)


def _pa_guarded():
    """The §1.2-complete payload the flag-ON mint binds: every field
    ERPNext would otherwise derive must be caller-explicit
    (conversion_rate, item uom/warehouse/schedule_date)."""
    return _pa(
        conversion_rate="1",
        items=[
            {
                "item_code": "IT-1",
                "qty": "2",
                "rate": "1500000.00",
                "uom": "Nos",
                "schedule_date": "2026-10-10",
                "warehouse": "Stores - A",
            }
        ],
    )


def test_flag_off_dispatches_without_token(env, monkeypatch):
    """Flag OFF — the wire is byte-identical to the unguarded contract:
    no mint call, no write_token/write_claims keys, no mint event."""
    monkeypatch.delenv("EWCP_WRITE_GUARD_ENABLED", raising=False)
    wid = _approved_wid(env["client"])
    r = _execute(env["client"], wid)
    assert r.status_code == 200, r.text
    write = r.json()["proposed_action"]["write"]
    assert write["state"] == "created"
    assert "write_token" not in STUB.last_payload
    assert "write_claims" not in STUB.last_payload
    assert [e["kind"] for e in write["events"]] == ["create"]


def test_flag_on_mints_token_with_bound_claims(env, monkeypatch):
    """Flag ON — after the approval re-verify the dispatch mints a v1
    token bound to this workrun + dedupe key + payload hash, and the
    claims verify against the synthetic keyring."""
    _guard_env(monkeypatch)
    wid = _approved_wid(env["client"], pa=_pa_guarded())
    pa = env["store"].load_run(wid).task.context["proposed_action"]
    r = _execute(env["client"], wid)
    assert r.status_code == 200, r.text
    body = r.json()
    write = body["proposed_action"]["write"]
    assert write["state"] == "created"

    token = STUB.last_payload["write_token"]
    claims = STUB.last_payload["write_claims"]
    assert token.startswith("v1.k-test-1.")
    # claim binding — workrun, dedupe key, payload hash, tenant, site
    assert claims["workrun_id"] == wid
    assert claims["action"] == "create"
    assert claims["doctype"] == "Purchase Order"
    assert claims["idempotency_key"] == pa["idempotency_key"]
    assert claims["payload_hash"] == pa["payload_hash"]
    assert claims["tenant_id"] == "tenant-a"
    assert claims["site_id"] == "site-test"
    assert len(claims["erp_doc_hash"]) == 64
    assert claims["expires_at"] <= min(
        time.time() + 300, pa["expires_at"]
    )
    # the minted pair round-trips through the shared verify oracle
    verified = wt.verify_write_token(
        token, claims, keyring={"k-test-1": "aa" * 32}, now=time.time()
    )
    assert verified["workrun_id"] == wid
    # evidence carries the mint event with the token's sha256 — the
    # bearer itself never lands in stored events
    mint_events = [
        e for e in write["events"] if e["kind"] == "write_token_minted"
    ]
    assert len(mint_events) == 1
    assert mint_events[0]["token_id"] == hashlib.sha256(
        token.encode()
    ).hexdigest()
    assert mint_events[0]["key_id"] == "k-test-1"


def test_flag_on_no_approval_no_mint(env, monkeypatch):
    """Fail-closed — without a verified approval the execute gate
    rejects BEFORE the mint seam; no token exists and the bridge was
    never touched."""
    _guard_env(monkeypatch)
    wid = _propose(env["client"], headers=REQ).json()["workrun_id"]
    r = _execute(env["client"], wid)
    assert r.status_code == 409
    assert "proposal_not_approved" in r.text
    assert not STUB.calls


def test_flag_on_bad_keyring_fails_closed(env, monkeypatch):
    """Half-configured guard — flag ON but the keyring env is missing
    or malformed: configure fault, no attempt, no bridge call."""
    _guard_env(monkeypatch, EWCP_WRITE_TOKEN_KEYS="{not json")
    wid = _approved_wid(env["client"], pa=_pa_guarded())
    r = _execute(env["client"], wid)
    assert r.status_code == 422
    assert "ewcp_write_guard_unconfigured" in r.text
    assert not STUB.calls

    _guard_env(monkeypatch, EWCP_WRITE_TOKEN_KEYS=None)
    r = _execute(env["client"], wid)
    assert r.status_code == 422
    assert "ewcp_write_guard_unconfigured" in r.text
    assert not STUB.calls


def test_flag_on_token_reused_on_bounded_retry(env, monkeypatch):
    """Mint-per-dispatch (§3.4): one token per execute call — the
    bounded attempt-2 reuses the SAME minted token, never re-mints."""
    _guard_env(monkeypatch)
    wid = _approved_wid(env["client"], pa=_pa_guarded())
    pa_hash = env["store"].load_run(wid).task.context[
        "proposed_action"
    ]["payload_hash"]
    STUB.create_plan.extend(
        [
            BridgeTimeout("t1"),
            {
                "po_name": "PO-0099",
                "docstatus": 0,
                "ewcp_idempotency_key": "po-req-0001",
                "ewcp_payload_hash": pa_hash,
                "ewcp_workrun_id": wid,
            },
        ]
    )
    payloads = []
    orig_create = STUB.create

    def _capture(payload, *, request_id):
        payloads.append(dict(payload))
        return orig_create(payload, request_id=request_id)

    STUB.create = _capture
    try:
        r = _execute(env["client"], wid)
    finally:
        STUB.create = orig_create
    assert r.status_code == 200, r.text
    assert [c[0] for c in STUB.calls] == ["create", "lookup", "create"]
    assert len(payloads) == 2
    assert payloads[0]["write_token"] == payloads[1]["write_token"]
    # the mint event appears once, before attempt 1
    events = r.json()["proposed_action"]["write"]["events"]
    kinds = [e["kind"] for e in events]
    assert kinds[0] == "write_token_minted"
    assert kinds.count("write_token_minted") == 1


def test_no_secret_material_in_artifacts(env, monkeypatch):
    """§3.5 — key material never lands in the wire payload, run view,
    or write events; only the sha256 token_id does."""
    _guard_env(monkeypatch)
    wid = _approved_wid(env["client"], pa=_pa_guarded())
    r = _execute(env["client"], wid)
    assert r.status_code == 200, r.text
    raw = r.text + json.dumps(STUB.last_payload)
    assert "aa" * 32 not in raw
    # the bearer is a payload field, never an evidence value
    for e in r.json()["proposed_action"]["write"]["events"]:
        assert STUB.last_payload["write_token"] not in json.dumps(e)
