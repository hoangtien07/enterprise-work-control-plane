"""DataExportPolicy — telemetry egress seam (Q5 debt, designed at M-1).

Business data never leaves the tenant; telemetry (decisions, check
results, timings, manifest hashes) may egress ONLY with explicit per-
tenant consent and only after anonymization. Fail-closed by default.
"""
from ewcp.policy.export import DataExportPolicy


def _telemetry_record():
    return {
        "workrun_id": "wr-1",
        "tenant_id": "dvkt-a",
        "outcome_type": "invoice_recon",
        "status": "verified",
        "checks": [{"name": "input_partition", "result": "pass"}],
        "manifest_hash": "ab" * 32,
        # business data that must NEVER leave:
        "deliverables": [{"uri": "/data/real_invoices/hd123.pdf"}],
        "buyer_mst": "0300000001",
        "seller_name": "CÔNG TY TNHH THẬT",
        "totals": {"vat": 47280, "grand": 638280},
        "source_files": ["inv_001.xml"],
    }


def test_no_consent_denies_export():
    policy = DataExportPolicy(consent={})
    assert not policy.egress_allowed("dvkt-a")


def test_consent_false_denies():
    policy = DataExportPolicy(consent={"dvkt-a": False})
    assert not policy.egress_allowed("dvkt-a")


def test_consent_true_prepares_telemetry_only():
    policy = DataExportPolicy(consent={"dvkt-a": True})
    out = policy.prepare_export("dvkt-a", _telemetry_record())
    assert out["status"] == "verified"
    assert out["checks"] == [{"name": "input_partition", "result": "pass"}]
    assert out["manifest_hash"] == "ab" * 32
    # business fields stripped
    for banned in ("deliverables", "buyer_mst", "seller_name",
                   "totals", "source_files"):
        assert banned not in out, f"{banned} must not egress"


def test_prepare_export_requires_consent():
    policy = DataExportPolicy(consent={})
    try:
        policy.prepare_export("dvkt-a", _telemetry_record())
        assert False, "should raise"
    except PermissionError:
        pass
