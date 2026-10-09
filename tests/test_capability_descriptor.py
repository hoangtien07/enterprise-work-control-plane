"""WP-A5a §4 rows 12-13 — the CapabilityDescriptor projection.

`CapabilityDescriptor` is a read-only projection of `OutcomeSpec`: no
new storage, no registry service. The wire surface is the additive
`capability` block on `GET /outcomes` items plus the
`GET /outcomes/{outcome_type}` detail route.
"""

import pytest
from fastapi.testclient import TestClient

from ewcp.api.app import create_app
from ewcp.capability.descriptor import (
    CAPABILITY_CONTRACT_VERSION,
    descriptor_for,
)
from ewcp.kernel.errors import KernelError
from ewcp.kernel.outcome import OutcomeRegistry, OutcomeSpec
from tests.test_pack_contract import ECHO_SPEC


@pytest.fixture()
def client(tmp_path):
    app = create_app(store_dir=tmp_path / "store", work_dir=tmp_path / "work")
    return TestClient(app)


def test_external_write_rejected_at_register():
    """Row 12: a spec declaring an external_write side effect cannot
    register in A5a — fail-closed until the founder-gated A5b unlock.
    read_only and the workspace_write default still register."""
    spec = OutcomeSpec(
        outcome_type="erp_writer", side_effect_class="external_write"
    )
    reg = OutcomeRegistry()
    with pytest.raises(KernelError):
        reg.register(spec)
    assert "erp_writer" not in reg

    reg.register(OutcomeSpec(outcome_type="ro", side_effect_class="read_only"))
    reg.register(ECHO_SPEC)  # implicit workspace_write default
    assert ECHO_SPEC.side_effect_class == "workspace_write"
    assert "ro" in reg and "echo_check" in reg


def test_descriptor_fields(client):
    """Row 13: every GET /outcomes item carries the descriptor block and
    the detail route returns the single descriptor."""
    items = client.get("/outcomes").json()
    by_type = {i["outcome_type"]: i for i in items}
    assert "invoice_recon" in by_type

    for item in items:
        cap = item["capability"]
        assert cap["capability_id"] == f"pack:{item['outcome_type']}"
        assert cap["contract_version"] == CAPABILITY_CONTRACT_VERSION
        assert cap["kind"] == "pack"
        assert cap["summary"] == item["description"]
        assert cap["side_effect_class"] in (
            "read_only",
            "workspace_write",
        )
        grants = cap["grant_requirements"]
        assert grants["transport"] == "tenant_key"
        assert grants["actor_binding"] == "X-Ewcp-Actor optional"
        assert isinstance(grants["required_scopes"], list)
        idem = cap["idempotency"]
        assert idem["key_header"] == "Idempotency-Key"
        assert idem["ttl_s"] > 0
        assert idem["conflict"] == "409 idempotency_payload_mismatch"
        assert "Idempotent-Replay" in idem["replay"]
        # declared but unenforced in A5a — consumers must not rely on it
        assert cap["timeout"]["enforced"] is False
        ev = cap["evidence"]
        assert ev["verify_url"] == "GET /verify/{manifest_hash}"
        assert ev["accept_url"] == "POST /workruns/{id}/accept"

    cap = by_type["invoice_recon"]["capability"]
    schema = cap["input_schema"]
    assert {i["name"] for i in schema["inputs"]} >= {
        "invoices_zip",
        "books",
    }
    assert set(schema["required_context"]) >= {"mst_doanh_nghiep", "ky"}
    scopes = {tuple(s) for s in cap["grant_requirements"]["required_scopes"]}
    # derived from the pipeline's real step `requires` — invoice_recon
    # reads its input slots and writes under the run's out dir
    assert any(s[0] == "write" for s in scopes)
    assert any(s[0] == "read" for s in scopes)

    detail = client.get("/outcomes/invoice_recon")
    assert detail.status_code == 200
    assert detail.json() == cap

    # unknown / reserved outcome names are not capabilities
    r = client.get("/outcomes/__nope__")
    assert r.status_code == 404
    assert r.json()["error"] == "unknown_capability"
    r = client.get("/outcomes/general")
    assert r.status_code == 404


def test_descriptor_derives_real_scopes():
    """required_scopes come from the pipeline's declared step `requires`
    (deterministic.py:36-39) — ECHO_SPEC's pipeline reads both input
    slots and writes its out dir, surfaced as task-relative paths."""
    d = descriptor_for(ECHO_SPEC)
    scopes = {tuple(s) for s in d["grant_requirements"]["required_scopes"]}
    assert ("read", "<task>/input/docs") in scopes
    assert ("read", "<task>/input/supplements") in scopes
    assert any(
        s[0] == "write" and s[1].startswith("<task>/out/") for s in scopes
    )
