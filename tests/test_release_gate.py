"""R5-05 artifact release gate (kernel slice).

Covers: policy declaration, check recording, release binding
(sha + policy_version + approver), unsatisfied/failed-check deny,
edit-invalidation via content addressing, non-gated `none` (no
ceremony), tenant isolation, schema fail-closed. Synthetic only.
"""

import pytest
from fastapi.testclient import TestClient

from ewcp.api.app import create_app

H_A = {"X-Ewcp-Api-Key": "key-a"}
H_B = {"X-Ewcp-Api-Key": "key-b"}
SHA = "a" * 64
SHA2 = "b" * 64
POLICY = {"required_checks": ["recon_ok", "recon_ok2"], "policy_version": "v1"}


@pytest.fixture()
def c(tmp_path):
    app = create_app(
        store_dir=tmp_path / "s",
        work_dir=tmp_path / "w",
        tenant_keys={"key-a": "tenant-a", "key-b": "tenant-b"},
        scheduler_poll_s=0,
        retention_sweep_s=0,
    )
    return TestClient(app)


def test_ungated_artifact_is_none(c):
    r = c.get(f"/artifacts/{SHA}/release", headers=H_A)
    assert r.status_code == 200
    assert r.json()["status"] == "none"


def test_unauthenticated_denied(c):
    assert c.put(f"/artifacts/{SHA}/release-policy", json=POLICY).status_code == 401
    assert c.get(f"/artifacts/{SHA}/release").status_code == 401
    assert c.post(f"/artifacts/{SHA}/checks", json={"name": "x", "passed": True, "verifier": "v"}).status_code == 401
    assert c.post(f"/artifacts/{SHA}/release").status_code == 401


def test_full_gate_flow(c):
    r = c.put(f"/artifacts/{SHA}/release-policy", json=POLICY, headers=H_A)
    assert r.status_code == 200
    assert r.json()["status"] == "pending"
    # missing checks -> deterministic deny
    r = c.post(f"/artifacts/{SHA}/release", headers={**H_A, "X-Ewcp-Actor": "user:app"})
    assert r.status_code == 409
    assert r.json()["error"] == "release_checks_unsatisfied"
    # one passed, one failed -> still denied
    c.post(f"/artifacts/{SHA}/checks", json={"name": "recon_ok", "passed": True, "verifier": "v"}, headers=H_A)
    c.post(f"/artifacts/{SHA}/checks", json={"name": "recon_ok2", "passed": False, "verifier": "v"}, headers=H_A)
    assert c.post(f"/artifacts/{SHA}/release", headers={**H_A, "X-Ewcp-Actor": "user:app"}).status_code == 409
    # a later passing check on the failed name lifts the block (latest wins)
    c.post(f"/artifacts/{SHA}/checks", json={"name": "recon_ok2", "passed": True, "verifier": "v"}, headers=H_A)
    r = c.post(f"/artifacts/{SHA}/release", headers={**H_A, "X-Ewcp-Actor": "user:app"})
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "released"
    assert body["release"]["policy_version"] == "v1"
    assert body["release"]["released_by"] == "user:app@tenant:tenant-a"


def test_edit_invalidates_disposition(c):
    c.put(f"/artifacts/{SHA}/release-policy", json={"required_checks": ["x"], "policy_version": "v1"}, headers=H_A)
    c.post(f"/artifacts/{SHA}/checks", json={"name": "x", "passed": True, "verifier": "v"}, headers=H_A)
    assert c.post(f"/artifacts/{SHA}/release", headers={**H_A, "X-Ewcp-Actor": "user:app"}).status_code == 200
    # same flow on a different sha = a different artifact: fresh none
    r = c.get(f"/artifacts/{SHA2}/release", headers=H_A)
    assert r.json()["status"] == "none"
    assert c.post(f"/artifacts/{SHA2}/release", headers={**H_A, "X-Ewcp-Actor": "user:app"}).status_code == 422


def test_check_without_policy_is_meaningless(c):
    r = c.post(f"/artifacts/{SHA}/checks", json={"name": "x", "passed": True, "verifier": "v"}, headers=H_A)
    assert r.status_code == 422
    assert r.json()["error"] == "release_policy_absent"


def test_release_without_policy_fails_closed(c):
    r = c.post(f"/artifacts/{SHA}/release", headers={**H_A, "X-Ewcp-Actor": "user:app"})
    assert r.status_code == 422
    assert r.json()["error"] == "release_policy_absent"


def test_schema_fail_closed(c):
    for path, body in (
        (f"/artifacts/{'z' * 10}/release-policy", POLICY),          # bad sha
        (f"/artifacts/{SHA}/release-policy", {}),                  # missing fields
        (f"/artifacts/{SHA}/release-policy", {"required_checks": [], "policy_version": "v"}),  # empty list
        (f"/artifacts/{SHA}/release-policy", {"required_checks": ["x"], "policy_version": "v", "extra": 1}),
    ):
        r = c.put(path, json=body, headers=H_A)
        assert r.status_code == 422, (path, body, r.text)
        assert r.json()["error"] == "schema_invalid"
    r = c.post(f"/artifacts/{SHA}/checks", json={"name": "x", "passed": "yes", "verifier": "v"}, headers=H_A)
    assert r.status_code == 422


def _released(c):
    """Drive one artifact through policy->check->release."""
    c.put(f"/artifacts/{SHA}/release-policy",
          json={"required_checks": ["x"], "policy_version": "v1"},
          headers=H_A)
    c.post(f"/artifacts/{SHA}/checks",
           json={"name": "x", "passed": True, "verifier": "v"},
           headers=H_A)
    return c.post(f"/artifacts/{SHA}/release",
                  headers={**H_A, "X-Ewcp-Actor": "user:app"})


def test_policy_redeclare_keeps_immutable_binding(c):
    """Review F1+r2: re-declaring on a RELEASED row is rejected —
    sealed binding stays untouched; a new policy binds a new sha."""
    _released(c)
    r = c.put(f"/artifacts/{SHA}/release-policy",
              json={"required_checks": ["y"], "policy_version": "v2"},
              headers=H_A)
    assert r.status_code == 409
    assert r.json()["error"] == "release_sealed"
    body = c.get(f"/artifacts/{SHA}/release", headers=H_A).json()
    assert body["status"] == "released"
    assert body["policy_version"] == "v1"
    assert body["release"]["policy_version"] == "v1"
    assert body["release"]["checks"][0]["name"] == "x"
    assert body["release"]["released_by"] == "user:app@tenant:tenant-a"


def test_rerelease_never_rewrites_approver(c):
    """Review F3: a second /release by ANY holder of the tenant key is
    an idempotent replay — the recorded approver is never laundered."""
    _released(c)
    r = c.post(f"/artifacts/{SHA}/release",
               headers={**H_A, "X-Ewcp-Actor": "user:mallory"})
    assert r.status_code == 200
    rel = r.json()["release"]
    assert rel["released_by"] == "user:app@tenant:tenant-a"  # not mallory


def test_post_release_check_rejected(c):
    """Review F4: check writes against a sealed binding are rejected —
    the release evidence snapshot is the truth."""
    _released(c)
    r = c.post(f"/artifacts/{SHA}/checks",
               json={"name": "x", "passed": False, "verifier": "v"},
               headers=H_A)
    assert r.status_code == 409
    assert r.json()["error"] == "release_sealed"
    body = c.get(f"/artifacts/{SHA}/release", headers=H_A).json()
    assert body["release"]["checks"][0]["passed"] is True


def test_tenant_isolation(c):
    c.put(f"/artifacts/{SHA}/release-policy", json={"required_checks": ["x"], "policy_version": "v1"}, headers=H_A)
    r = c.get(f"/artifacts/{SHA}/release", headers=H_B)
    assert r.json()["status"] == "none"
