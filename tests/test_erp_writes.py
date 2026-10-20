"""erp_writes pack tests — WP-A5b wave 2 (real bridge client + spec).

The Frappe boundary is mocked at httpx.MockTransport — wire assertions
inspect request objects; no ERP-shaped behavior is fabricated by the
pack itself. The live G1′ run is docs/A5B_E2E_EVIDENCE.md.
"""

import json

import httpx
import pytest
from fastapi.testclient import TestClient

from ewcp.api.app import create_app
from ewcp.kernel.errors import KernelError
from ewcp.kernel.outcome import CheckContext, OutcomeRegistry
from ewcp.kernel.persistence import SqliteStore
from ewcp.kernel.write_dispatch import (
    BridgeTimeout,
    WriteBridgeError,
    WriteRejected,
)
from ewcp.outcomes.erp_writes.client import (
    CREATE_PATH,
    LOOKUP_PATH,
    ENV_API_KEY,
    ENV_API_SECRET,
    ENV_BASE_URL,
    ErpConfigError,
    ErpWriteClient,
)
from ewcp.outcomes.erp_writes.spec import SPEC, build_checks

KEYS = {"key-a": "tenant-a"}
H_A = {
    "X-Ewcp-Api-Key": "key-a",
    "X-Ewcp-Actor": "user:req",
    "X-Ewcp-Delegated-Erp-Token": "synthetic-jane-token",
    "X-Ewcp-Delegated-Erp-Subject": "jane@example.test",
}
APP_H = {"X-Ewcp-Actor": "user:app"}

IDEM = "po-req-0001"
ROW = {
    "name": "PUR-ORD-2026-00001",
    "docstatus": 0,
    "ewcp_idempotency_key": IDEM,
    "ewcp_payload_hash": "a" * 64,
    "company": "EWCP Dev Company A",
    "supplier": "EWCP Dev Supplier A1",
}


class _Site:
    """Canned Frappe side — the bridge method + the v1 resource
    endpoint; `plan` consumes scripted responses in order."""

    def __init__(self, plan=None):
        self.plan = list(plan or [])
        self.requests = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        act = self.plan.pop(0) if self.plan else httpx.Response(
            200, json={"data": []}
        )
        if isinstance(act, Exception):
            raise act
        return act(request) if callable(act) else act


def _client(site, **kw):
    return ErpWriteClient(
        "http://erp.test",
        "k",
        "s",
        http=httpx.Client(
            base_url="http://erp.test",
            transport=httpx.MockTransport(site),
        ),
        **kw,
    )


def _wire(**over):
    payload = {
        "version": "1",
        "action_type": "erp.draft_po",
        "capability_id": "pack:erp_write_po",
        "method": "create_draft_po",
        "tenant_id": "tenant-a",
        "company": "EWCP Dev Company A",
        "supplier": "EWCP Dev Supplier A1",
        "items": [{"item_code": "IT-1", "qty": "2", "rate": "1500000.00"}],
        "currency": "VND",
        "transaction_date": "2026-10-10",
        "requester": "user:req@tenant:tenant-a",
        "idempotency_key": IDEM,
        "source_refs": {"source_doc_ids": ["doc-1"]},
        "payload_hash": "a" * 64,
        "decision": {
            "decision_id": "d-1",
            "approved_by": "user:app@tenant:tenant-a",
            "approved_at": 1000,
            "payload_hash": "a" * 64,
        },
    }
    payload.update(over)
    return payload


def _err(exc_type: str, message: str, status: int):
    body = {
        "exc_type": exc_type,
        "_server_messages": json.dumps(
            [json.dumps({"message": f"{message}"})]
        ),
        "http_status_code": status,
    }
    return httpx.Response(status, json=body)


# -- config / fail-closed ----------------------------------------------------


def test_from_env_missing_is_config_error(monkeypatch):
    for k in (ENV_BASE_URL, ENV_API_KEY, ENV_API_SECRET):
        monkeypatch.delenv(k, raising=False)
    with pytest.raises(ErpConfigError, match=ENV_API_KEY):
        ErpWriteClient.from_env()
    with pytest.raises(ErpConfigError):
        ErpWriteClient("http://x", "", "s")


# -- create: request shape + read-back --------------------------------------


def test_create_posts_bound_payload_and_returns_read_back():
    site = _Site(
        [
            httpx.Response(
                200,
                json={
                    "message": {
                        "replayed": False,
                        "po_name": "PUR-ORD-2026-00001",
                        "docstatus": 0,
                        "ewcp_idempotency_key": IDEM,
                        "ewcp_payload_hash": "a" * 64,
                    }
                },
            )
        ]
    )
    out = _client(site).create(_wire(), request_id="a1" * 16)
    assert out["po_name"] == "PUR-ORD-2026-00001"
    req = site.requests[0]
    assert req.url.path == CREATE_PATH
    assert req.headers["Authorization"] == "token k:s"
    assert req.headers["X-Frappe-Request-Id"] == "a1" * 16
    body = json.loads(req.content)
    assert body["payload"]["decision"]["approved_by"].endswith("tenant-a")
    assert body["payload"]["idempotency_key"] == IDEM


@pytest.mark.parametrize(
    "resp,code",
    [
        (_err("SchemaInvalid", "schema_invalid: items empty", 400),
         "schema_invalid"),
        (_err("NotFound", "not_found: Supplier X", 404), "not_found"),
        (_err("PermissionDenied", "permission_denied: role", 403),
         "permission_denied"),
        (_err("PolicyViolation", "policy_violation: company B", 403),
         "policy_violation"),
        (_err("ProposalExpired", "proposal_expired: stale", 409),
         "proposal_expired"),
        (_err("DefectAlarm", "draft_violation: docstatus 1", 500),
         "draft_violation"),
        # R5-04 bridge precondition rejections (erp-r5-04 write-point
        # check) map to their own codes, never collapse to
        # upstream_error
        (_err("SourcePreconditionConflict",
              "source_revision_conflict: drifted", 409),
         "source_revision_conflict"),
        (_err("SourcePreconditionConflict",
              "source_missing: bound source gone", 409),
         "source_missing"),
        # untyped EWCPBridgeError — code recovered from message prefix
        (_err("EWCPBridgeError", "proposal_hash_mismatch: bound h",
              400), "proposal_hash_mismatch"),
        (_err("AuthenticationError", "bad token", 401),
         "unauthenticated"),
    ],
)
def test_create_deterministic_rejections(resp, code):
    site = _Site([resp])
    with pytest.raises(WriteRejected) as ei:
        _client(site).create(_wire(), request_id="r" * 8)
    assert ei.value.code == code
    assert len(site.requests) == 1  # no retry, no lookup


def test_create_timeout_is_bridge_timeout():
    site = _Site([httpx.TimeoutException("read timed out")])
    with pytest.raises(BridgeTimeout):
        _client(site).create(_wire(), request_id="r" * 8)


def test_create_bare_5xx_is_indeterminate_not_rejected():
    """A non-Frappe 5xx (proxy HTML, no exc_type) can't prove the txn
    rolled back — BridgeTimeout, not a claimed rejection."""
    site = _Site([httpx.Response(502, text="<html>bad gateway</html>")])
    with pytest.raises(BridgeTimeout):
        _client(site).create(_wire(), request_id="r" * 8)


def test_create_200_without_message_is_bridge_error():
    site = _Site([httpx.Response(200, json={"unexpected": 1})])
    with pytest.raises(WriteBridgeError):
        _client(site).create(_wire(), request_id="r" * 8)


# -- idempotency_payload_mismatch convergence --------------------------------


def test_idempotency_conflict_converges_by_lookup():
    """409 + our key already committed → the stored row comes back so
    the kernel labels the outcome `mismatch` with the real po_name."""
    site = _Site(
        [
            _err(
                "IdempotencyConflict",
                "idempotency_payload_mismatch: key",
                409,
            ),
            httpx.Response(200, json={"data": [ROW]}),
        ]
    )
    out = _client(site).create(_wire(), request_id="r" * 8)
    assert out["name"] == "PUR-ORD-2026-00001"
    assert site.requests[1].url.path == LOOKUP_PATH
    assert IDEM in site.requests[1].url.query.decode()


def test_idempotency_conflict_lookup_empty_still_rejected():
    site = _Site(
        [
            _err("IdempotencyConflict", "idempotency_payload_mismatch", 409),
            httpx.Response(200, json={"data": []}),
        ]
    )
    with pytest.raises(WriteRejected) as ei:
        _client(site).create(_wire(), request_id="r" * 8)
    assert ei.value.code == "idempotency_payload_mismatch"


# -- lookup -------------------------------------------------------------------


def test_lookup_absent_returns_none():
    site = _Site([httpx.Response(200, json={"data": []})])
    assert _client(site).lookup(IDEM) is None


def test_lookup_returns_row_and_is_read_only():
    site = _Site([httpx.Response(200, json={"data": [ROW]})])
    out = _client(site).lookup(IDEM)
    assert out["ewcp_payload_hash"] == "a" * 64
    assert site.requests[0].method == "GET"


def test_lookup_http_error_is_bridge_error():
    site = _Site([httpx.Response(500, text="down")])
    with pytest.raises(WriteBridgeError):
        _client(site).lookup(IDEM)


def test_lookup_transport_error_is_bridge_error():
    site = _Site([httpx.ConnectError("refused")])
    with pytest.raises(WriteBridgeError):
        _client(site).lookup(IDEM)


# -- pack registration gating --------------------------------------------------


def test_pack_denied_without_allowlist(tmp_path):
    reg = OutcomeRegistry()
    with pytest.raises(KernelError, match="not invocable"):
        reg.register(SPEC)
    # the app itself never registers it — the capability 404s like it
    # never existed
    app = create_app(
        store_dir=tmp_path / "s",
        work_dir=tmp_path / "w",
        tenant_keys=dict(KEYS),
        external_write_allowlist=set(),
    )
    r = TestClient(app).post(
        "/outcomes/erp_write_po/run",
        data={"proposed_action": "{}"},
        headers=H_A,
    )
    assert r.status_code == 404


def test_pack_registered_when_allowlisted(tmp_path, monkeypatch):
    monkeypatch.setattr(
        ErpWriteClient,
        "from_env",
        classmethod(lambda cls, environ=None: _Stub()),
    )
    app = create_app(
        store_dir=tmp_path / "s",
        work_dir=tmp_path / "w",
        tenant_keys=dict(KEYS),
        external_write_allowlist={"erp_write_po"},
        mandate_resolver=_mandate_resolver,
    )
    r = TestClient(app).post(
        "/outcomes/erp_write_po/run",
        data={"proposed_action": json.dumps(_wire_pa())},
        headers=H_A,
    )
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "awaiting_approval"


# -- full path: propose → approve → execute → seal (stubbed transport) -------


class _Stub:
    """Post-factory stub — same shape the kernel's WriteClient expects.
    Mini-ERP: `create` lands the stamped row (queried back via `lookup`,
    like the real bridge) and returns the bridge's minimal read-back —
    which does NOT echo `ewcp_workrun_id` (write.py::_response)."""

    def __init__(self, rows=None):
        self.rows = rows or {}

    def create(self, payload, *, request_id):
        key = payload["idempotency_key"]
        self.rows[key] = {
            "name": "PUR-ORD-2026-00001",
            "docstatus": 0,
            "ewcp_idempotency_key": key,
            "ewcp_payload_hash": payload["payload_hash"],
            "ewcp_workrun_id": (payload.get("source_refs") or {}).get(
                "workrun_id"
            ),
        }
        return {
            "po_name": "PUR-ORD-2026-00001",
            "docstatus": 0,
            "ewcp_idempotency_key": key,
            "ewcp_payload_hash": payload["payload_hash"],
        }

    def lookup(self, key):
        return self.rows.get(key)


def _wire_pa(**over):
    pa = _wire()
    pa["version"] = "2"
    pa["mandate"] = {"id": "mandate-test-01", "version": "7"}
    pa.pop("decision")
    pa.pop("payload_hash")
    pa["expires_at"] = 1893456000
    pa["permission_policy"] = {
        "role": "EWCP Write",
        "user_permissions": {"Company": ["EWCP Dev Company A"]},
        "strict_user_permissions": True,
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
        "companies": ["EWCP Dev Company A"],
        "suppliers": ["EWCP Dev Supplier A1"],
        "not_before": 0,
        "expires_at": 2_000_000_000,
        "revoked_at": None,
        "brief_revision": None,
    }


def test_governed_write_e2e_stubbed_transport(tmp_path, monkeypatch):
    """App-level: the REAL SPEC's factory path with ErpWriteClient
    stubbed at the boundary — propose parks, bound approval executes,
    write evidence lands on the run, seal emits the manifest checks."""
    monkeypatch.setattr(
        ErpWriteClient,
        "from_env",
        classmethod(lambda cls, environ=None: _Stub()),
    )
    app = create_app(
        store_dir=tmp_path / "s",
        work_dir=tmp_path / "w",
        tenant_keys=dict(KEYS),
        external_write_allowlist={"erp_write_po"},
        mandate_resolver=_mandate_resolver,
    )
    c = TestClient(app)
    r = c.post(
        "/outcomes/erp_write_po/run",
        data={"proposed_action": json.dumps(_wire_pa())},
        headers=H_A,
    )
    wid = r.json()["workrun_id"]
    did = next(
        d["decision_id"]
        for d in c.get(f"/workruns/{wid}", headers=H_A).json()[
            "pending_questions"
        ]
        if d.get("payload_hash")
    )
    r = c.post(
        f"/workruns/{wid}/decisions",
        json={"decision_id": did, "answer": "approve"},
        headers={**H_A, **APP_H},
    )
    assert r.status_code == 200, r.text
    r = c.post(f"/workruns/{wid}/execute", headers=H_A)
    assert r.status_code == 200, r.text
    assert r.json()["proposed_action"]["write"]["state"] == "created"
    # seal — pipeline-less path through the pack's build_checks
    r = c.post(
        f"/workruns/{wid}/decisions",
        json={"decided_by": "op@x.vn", "answer": "approve"},
        headers=H_A,
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "verified"
    # A completed personal write cannot be read back through a tenant key
    # without a current Frappe resolver. The sealed data remains available
    # to the test harness for validating the write's internal evidence.
    assert c.get(f"/workruns/{wid}/manifest", headers=H_A).status_code == 403
    run_view = c.get(f"/workruns/{wid}", headers=H_A)
    assert run_view.status_code == 200
    assert run_view.json()["proposed_action"] == {
        "status": "executed",
        "result_redacted": True,
    }
    assert "PUR-ORD-2026-00001" not in run_view.text
    manifest = SqliteStore(tmp_path / "s" / "runs.db").load_manifest(wid)
    assert manifest.manifest_hash == body["manifest_hash"]
    names = {check.name for check in manifest.checks}
    assert {
        "write_reconciled",
        "approval_binding",
        "evidence_join",
        "human_approval",
    } <= names
    assert all(check.result.value == "pass" for check in manifest.checks)
    # the sealed join reports the ERP-OBSERVED anchors (read-back row),
    # never the expected/proposal values as a stand-in
    ej = next(
        json.loads(check.detail)
        for check in manifest.checks
        if check.name == "evidence_join"
    )
    run_pa = SqliteStore(tmp_path / "s" / "runs.db").load_run(
        wid
    ).task.context["proposed_action"]
    assert ej["docstatus"] == 0
    assert ej["ewcp_payload_hash"] == run_pa["payload_hash"]
    assert ej["ewcp_idempotency_key"] == run_pa["idempotency_key"]
    assert ej["po_name"] == "PUR-ORD-2026-00001"
    # W3 — the observed row's stamp equals the kernel-stamped
    # source_refs.workrun_id, i.e. this run's own id
    assert ej["ewcp_workrun_id"] == ej["workrun_id"] == wid
    assert run_pa["source_refs"]["workrun_id"] == wid


def test_seal_refuses_unreconciled_write(tmp_path, monkeypatch):
    """UNKNOWN (lookup unreachable) can never seal — write_reconciled
    fails closed instead of the manifest claiming a landed write."""
    stub = _Stub()
    monkeypatch.setattr(
        ErpWriteClient,
        "from_env",
        classmethod(lambda cls, environ=None: stub),
    )

    def _timeout(payload, *, request_id):
        raise BridgeTimeout("read timed out")

    stub.create = _timeout
    app = create_app(
        store_dir=tmp_path / "s",
        work_dir=tmp_path / "w",
        tenant_keys=dict(KEYS),
        external_write_allowlist={"erp_write_po"},
        mandate_resolver=_mandate_resolver,
    )
    c = TestClient(app)
    wid = c.post(
        "/outcomes/erp_write_po/run",
        data={"proposed_action": json.dumps(_wire_pa())},
        headers=H_A,
    ).json()["workrun_id"]
    did = next(
        d["decision_id"]
        for d in c.get(f"/workruns/{wid}", headers=H_A).json()[
            "pending_questions"
        ]
        if d.get("payload_hash")
    )
    c.post(
        f"/workruns/{wid}/decisions",
        json={"decision_id": did, "answer": "approve"},
        headers={**H_A, **APP_H},
    )
    r = c.post(f"/workruns/{wid}/execute", headers=H_A)
    assert r.json()["proposed_action"]["write"]["state"] == "unknown"
    run = c.get(f"/workruns/{wid}", headers=H_A).json()
    assert run["status"] == "awaiting_input"
    # an AWAITING_INPUT run can't take an approve decision at all —
    # the write never seals
    r = c.post(
        f"/workruns/{wid}/decisions",
        json={"decided_by": "op@x.vn", "answer": "approve"},
        headers=H_A,
    )
    assert r.status_code == 409
    assert c.get(f"/workruns/{wid}", headers=H_A).json()[
        "status"
    ] == "awaiting_input"


def test_readback_missing_hash_fails_run_no_seal(tmp_path, monkeypatch):
    """App-level defect: the bridge 'commits' but its read-back drops
    `ewcp_payload_hash` — the run FAILS (never CANDIDATE_COMPLETE), and
    a failed run can't be sealed."""
    stub = _Stub()
    monkeypatch.setattr(
        ErpWriteClient,
        "from_env",
        classmethod(lambda cls, environ=None: stub),
    )

    def _incomplete(payload, *, request_id):
        return {
            "po_name": "PUR-ORD-2026-00099",
            "docstatus": 0,
            "ewcp_idempotency_key": payload["idempotency_key"],
            # ewcp_payload_hash absent — proves nothing about binding
        }

    stub.create = _incomplete
    app = create_app(
        store_dir=tmp_path / "s",
        work_dir=tmp_path / "w",
        tenant_keys=dict(KEYS),
        external_write_allowlist={"erp_write_po"},
        mandate_resolver=_mandate_resolver,
    )
    c = TestClient(app)
    wid = c.post(
        "/outcomes/erp_write_po/run",
        data={"proposed_action": json.dumps(_wire_pa())},
        headers=H_A,
    ).json()["workrun_id"]
    did = next(
        d["decision_id"]
        for d in c.get(f"/workruns/{wid}", headers=H_A).json()[
            "pending_questions"
        ]
        if d.get("payload_hash")
    )
    c.post(
        f"/workruns/{wid}/decisions",
        json={"decision_id": did, "answer": "approve"},
        headers={**H_A, **APP_H},
    )
    r = c.post(f"/workruns/{wid}/execute", headers=H_A)
    body = r.json()
    write = body["proposed_action"]["write"]
    assert write["state"] == "defect"
    assert "ewcp_payload_hash" in write["error"]
    assert body["status"] == "failed"
    # a FAILED run takes no further decision — the write never seals
    r = c.post(
        f"/workruns/{wid}/decisions",
        json={"decided_by": "op@x.vn", "answer": "approve"},
        headers=H_A,
    )
    assert r.status_code == 409
    assert c.get(f"/workruns/{wid}", headers=H_A).json()[
        "status"
    ] == "failed"


# -- build_checks unit surface ----------------------------------------------


def _ctx(pa):
    return CheckContext(task_context={"proposed_action": pa})


def _executed_pa(**over):
    pa = _wire_pa()
    pa["status"] = "executed"
    # W3 — the kernel stamps source_refs.workrun_id BEFORE hashing:
    # the bound approval covers the stamp, so it must land inside the
    # subtree the canonical hash covers
    pa["source_refs"] = {"workrun_id": "wr-w3-stamp"}
    # the hash the check recomputes must be the real canonical hash
    from ewcp.kernel.proposed_action import (
        canonical_payload,
        payload_hash_of,
    )

    h = payload_hash_of(canonical_payload(pa))
    pa["payload_hash"] = h
    pa["decision"] = {
        "decision_id": "d-1",
        "approved_by": "user:app@tenant:tenant-a",
        "approved_at": 1000,
        "payload_hash": h,
    }
    pa["write"] = {
        "state": "created",
        "po_name": "PUR-ORD-2026-00001",
        "observed": {
            "po_name": "PUR-ORD-2026-00001",
            "docstatus": 0,
            "ewcp_idempotency_key": pa["idempotency_key"],
            "ewcp_payload_hash": h,
            "ewcp_workrun_id": "wr-w3-stamp",
        },
        "events": [{"kind": "create", "request_id": "a1" * 16}],
    }
    pa.update(over)
    return pa


def test_build_checks_pass_on_landed_write():
    checks = {c.name: c.result for c in build_checks(
        None, None, (), _ctx(_executed_pa())
    )}
    assert all(r.value == "pass" for r in checks.values())


def test_build_checks_catch_hash_drift():
    pa = _executed_pa()
    pa["decision"]["payload_hash"] = "b" * 64
    checks = {
        c.name: c.result
        for c in build_checks(None, None, (), _ctx(pa))
    }
    assert checks["approval_binding"].value == "fail"


def test_build_checks_fail_without_write_evidence():
    checks = {
        c.name: c.result
        for c in build_checks(
            None, None, (), _ctx({"status": "executed"})
        )
    }
    assert checks["write_reconciled"].value == "fail"
    assert checks["evidence_join"].value == "fail"


def test_evidence_join_fail_when_observed_hash_differs():
    """Council rework — the join must report OBSERVED values: a stored
    hash that isn't the bound proposal hash fails, never echoes the
    expected value through."""
    pa = _executed_pa()
    pa["write"]["observed"]["ewcp_payload_hash"] = "0" * 64
    checks = {
        c.name: c.result
        for c in build_checks(None, None, (), _ctx(pa))
    }
    assert checks["evidence_join"].value == "fail"


def test_evidence_join_fail_when_observed_docstatus_nonzero():
    """Observed docstatus=1 on the stored row → the join can't claim a
    draft; it reports the observed 1 and fails."""
    pa = _executed_pa()
    pa["write"]["observed"]["docstatus"] = 1
    res = {
        c.name: c
        for c in build_checks(None, None, (), _ctx(pa))
    }["evidence_join"]
    assert res.result.value == "fail"
    assert json.loads(res.detail)["docstatus"] == 1


def test_evidence_join_fail_without_observed_block():
    """A 'created' verdict without the observed row can't seal — the
    manifest has nothing OBSERVED to join."""
    pa = _executed_pa()
    del pa["write"]["observed"]
    checks = {
        c.name: c.result
        for c in build_checks(None, None, (), _ctx(pa))
    }
    assert checks["evidence_join"].value == "fail"


def test_evidence_join_fail_when_observed_key_differs():
    pa = _executed_pa()
    pa["write"]["observed"]["ewcp_idempotency_key"] = "other-key"
    checks = {
        c.name: c.result
        for c in build_checks(None, None, (), _ctx(pa))
    }
    assert checks["evidence_join"].value == "fail"


def test_evidence_join_reports_observed_values():
    """The detail payload carries the ERP-observed anchors verbatim —
    including a stored hash that happens to differ, it is never
    substituted by the expected value."""
    pa = _executed_pa()
    pa["write"]["observed"]["ewcp_payload_hash"] = "c" * 64
    detail = json.loads(
        {
            c.name: c
            for c in build_checks(None, None, (), _ctx(pa))
        }["evidence_join"].detail
    )
    assert detail["ewcp_payload_hash"] == "c" * 64
    assert detail["docstatus"] == 0
    assert detail["ewcp_idempotency_key"] == pa["idempotency_key"]
    assert detail["po_name"] == "PUR-ORD-2026-00001"


# -- W3: ewcp_workrun_id seal-join --------------------------------------------


def test_evidence_join_fail_when_observed_stamp_absent():
    """W3 — a stored row the bridge left un-stamped (no
    ewcp_workrun_id) can't seal: the correlation anchor is missing."""
    pa = _executed_pa()
    del pa["write"]["observed"]["ewcp_workrun_id"]
    checks = {
        c.name: c.result
        for c in build_checks(None, None, (), _ctx(pa))
    }
    assert checks["evidence_join"].value == "fail"


def test_evidence_join_fail_when_stamp_differs():
    """A row stamped for ANOTHER workrun is not this run's write —
    the join fails on the observed mismatch."""
    pa = _executed_pa()
    pa["write"]["observed"]["ewcp_workrun_id"] = "wr-other-run"
    res = {
        c.name: c
        for c in build_checks(None, None, (), _ctx(pa))
    }["evidence_join"]
    assert res.result.value == "fail"
    detail = json.loads(res.detail)
    assert detail["ewcp_workrun_id"] == "wr-other-run"
    assert detail["workrun_id"] == "wr-w3-stamp"


def test_evidence_join_fail_when_source_refs_unstamped():
    """A proposal whose source_refs carries no workrun_id can't seal
    even when the observed row has one — the bound approval never
    covered a stamp."""
    pa = _executed_pa()
    pa["source_refs"] = {"source_doc_ids": ["doc-1"]}
    checks = {
        c.name: c.result
        for c in build_checks(None, None, (), _ctx(pa))
    }
    assert checks["evidence_join"].value == "fail"


def test_evidence_join_reports_workrun_ids():
    """Detail reports both sides of the join: the kernel-stamped
    workrun_id and the ERP-observed ewcp_workrun_id."""
    pa = _executed_pa()
    res = {
        c.name: c
        for c in build_checks(None, None, (), _ctx(pa))
    }["evidence_join"]
    assert res.result.value == "pass"
    detail = json.loads(res.detail)
    assert detail["workrun_id"] == "wr-w3-stamp"
    assert detail["ewcp_workrun_id"] == "wr-w3-stamp"
