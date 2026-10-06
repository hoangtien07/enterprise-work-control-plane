"""M-EA5 item 2: manifests record which seal key produced their HMAC
(`key_id`) so deployments can rotate `EWCP_SEAL_KEY` without losing the
ability to prove older manifests — a multi-key verify window.

`key_id` is additive header metadata: it is NOT covered by
`manifest_hash` (the canonical content anchor is unchanged) and NOT
bound into the seal input (the seal stays HMAC(manifest_hash) so a
manifest sealed before this change still verifies). During a rotation
window the deploy keeps retired keys in `EWCP_SEAL_KEY_PREVIOUS` and
verification tries the whole ring.
"""
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from ewcp.api.app import create_app
from ewcp.kernel.evidence import (
    CheckResult,
    StateCheck,
    VerificationManifest,
    compute_seal,
)
from ewcp.kernel.persistence import SqliteStore

FIX = Path(__file__).parent.parent / "fixtures" / "recon"


def _check(name="c1", result=CheckResult.PASS):
    return StateCheck(name=name, result=result)


def test_key_id_is_header_metadata_not_content():
    """manifest_hash must not change when key_id is stamped — it anchors
    content, not key bookkeeping."""
    a = VerificationManifest.create(
        "wr-1", [_check()], seal_key=b"k", seal_key_id="k2026-10"
    )
    b = VerificationManifest.create("wr-1", [_check()], seal_key=b"k")
    assert a.key_id == "k2026-10"
    assert b.key_id is None
    assert a.manifest_hash == b.manifest_hash
    assert a.seal == b.seal  # seal input unchanged (HMAC(hash) only)


def test_key_id_without_seal_key_is_dropped():
    """An unsigned manifest cannot claim a signing key."""
    m = VerificationManifest.create(
        "wr-1", [_check()], seal_key=None, seal_key_id="k1"
    )
    assert m.key_id is None
    assert m.seal is None


def test_manifest_key_id_round_trips_persistence(tmp_path):
    store = SqliteStore(tmp_path / "runs.db")
    m = VerificationManifest.create(
        "wr-1", [_check()], seal_key=b"secret", seal_key_id="kA"
    )
    store.save_manifest(m)
    assert store.load_manifest("wr-1").key_id == "kA"
    assert (
        store.load_manifest_by_hash(m.manifest_hash).key_id == "kA"
    )


def test_manifest_without_key_id_loads_null(tmp_path):
    store = SqliteStore(tmp_path / "runs.db")
    m = VerificationManifest.create("wr-1", [_check()], seal_key=b"s")
    store.save_manifest(m)
    assert store.load_manifest("wr-1").key_id is None


def _zip_of(dirpath: Path) -> bytes:
    import io
    import zipfile

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for p in sorted(dirpath.glob("*.xml")):
            z.write(p, p.name)
    return buf.getvalue()


def _sealed_run(client):
    """One recon run to VERIFIED (same shape as the seal tests)."""
    invoices_zip = _zip_of(FIX / "invoices")
    books = (FIX / "books" / "misa_export.csv").read_bytes()
    r = client.post(
        "/outcomes/invoice_recon/run",
        data={
            "tenant_id": "demo",
            "mst_doanh_nghiep": "0300000001",
            "ky": "2025-09",
        },
        files={
            "invoices_zip": ("z.zip", invoices_zip, "application/zip"),
            "books": ("b.csv", books, "text/csv"),
        },
    )
    assert r.status_code == 200, r.text
    body = r.json()
    wid = body["workrun_id"]
    for q in body["pending_questions"]:
        answer = (
            "xác nhận đúng"
            if q["kind"] == "anomaly_confirm"
            else "giữ nguyên và trình duyệt"
        )
        resp = client.post(
            f"/workruns/{wid}/decisions",
            json={
                "decided_by": "kt@x.vn",
                "answer": answer,
                "decision_id": q["decision_id"],
            },
        )
        assert resp.status_code == 200, resp.text
    resp = client.post(
        f"/workruns/{wid}/decisions",
        json={"decided_by": "kt@x.vn", "answer": "approve"},
    )
    assert resp.json()["status"] == "verified"
    return wid


def test_permalink_reports_key_id(tmp_path, monkeypatch):
    monkeypatch.setenv("EWCP_SEAL_KEY", "seal-key-a")
    monkeypatch.setenv("EWCP_SEAL_KEY_ID", "k2026-10")
    app = create_app(store_dir=tmp_path / "s", work_dir=tmp_path / "w")
    c = TestClient(app)
    wid = _sealed_run(c)
    man = c.get(f"/workruns/{wid}/manifest").json()
    assert man["key_id"] == "k2026-10"
    body = c.get(f"/verify/{man['manifest_hash']}").json()
    assert body["manifest"]["key_id"] == "k2026-10"
    assert body["seal_ok"] is True


def test_rotation_window_old_manifest_still_verifies(tmp_path, monkeypatch):
    """Rotate EWCP_SEAL_KEY: manifests sealed under the retired key keep
    verifying while it stays in EWCP_SEAL_KEY_PREVIOUS — once removed,
    the same manifest fails closed."""
    monkeypatch.setenv("EWCP_SEAL_KEY", "old-secret")
    monkeypatch.setenv("EWCP_SEAL_KEY_ID", "old")
    app = create_app(store_dir=tmp_path / "s", work_dir=tmp_path / "w")
    c = TestClient(app)
    wid = _sealed_run(c)
    man = c.get(f"/workruns/{wid}/manifest").json()
    assert man["key_id"] == "old"

    # rotate: new signing key, old one kept for verification only
    monkeypatch.setenv("EWCP_SEAL_KEY", "new-secret")
    monkeypatch.setenv("EWCP_SEAL_KEY_ID", "new")
    monkeypatch.setenv("EWCP_SEAL_KEY_PREVIOUS", "old=old-secret")
    app2 = create_app(store_dir=tmp_path / "s", work_dir=tmp_path / "w")
    c2 = TestClient(app2)
    body = c2.get(f"/verify/{man['manifest_hash']}").json()
    assert body["seal_ok"] is True
    # new manifests seal under the new key id
    wid2 = _sealed_run(c2)
    man2 = c2.get(f"/workruns/{wid2}/manifest").json()
    assert man2["key_id"] == "new"

    # window closed: retired key removed — old seal can no longer be
    # proven (fail closed, same convention as a wrong seal)
    monkeypatch.setenv("EWCP_SEAL_KEY_PREVIOUS", "")
    app3 = create_app(store_dir=tmp_path / "s", work_dir=tmp_path / "w")
    c3 = TestClient(app3)
    assert c3.get(f"/verify/{man['manifest_hash']}").json()["seal_ok"] is False


def test_post_verify_uses_previous_keys_too(tmp_path, monkeypatch):
    """POST /verify (uploaded evidence) shares the same key ring."""
    monkeypatch.setenv("EWCP_SEAL_KEY", "old-secret")
    monkeypatch.setenv("EWCP_SEAL_KEY_ID", "old")
    app = create_app(store_dir=tmp_path / "s", work_dir=tmp_path / "w")
    c = TestClient(app)
    wid = _sealed_run(c)
    ev_body = c.get(f"/workruns/{wid}/evidence").json()
    dl = c.get(f"/workruns/{wid}").json()["deliverables"]
    files = [
        (
            "files",
            (
                Path(d["uri"]).name,
                c.get(
                    f"/workruns/{wid}/deliverables/{d['deliverable_id']}"
                ).content,
            ),
        )
        for d in dl
    ]
    monkeypatch.setenv("EWCP_SEAL_KEY", "new-secret")
    monkeypatch.setenv("EWCP_SEAL_KEY_ID", "new")
    monkeypatch.setenv("EWCP_SEAL_KEY_PREVIOUS", "old=old-secret")
    c2 = TestClient(
        create_app(store_dir=tmp_path / "s", work_dir=tmp_path / "w")
    )
    resp = c2.post(
        "/verify",
        files=[("evidence_json", ("e.json", json.dumps(ev_body)))] + files,
    )
    assert resp.json()["verdict"] == "PASS"
    assert resp.json()["seal_ok"] is True


def test_unknown_key_id_label_does_not_forge_verdict(tmp_path, monkeypatch):
    """A manifest whose key_id label is edited to a name not in the ring
    still verifies under the key that actually sealed it — key_id is
    advisory metadata; authenticity comes from the HMAC itself."""
    monkeypatch.setenv("EWCP_SEAL_KEY", "secret")
    monkeypatch.setenv("EWCP_SEAL_KEY_ID", "real")
    c = TestClient(
        create_app(store_dir=tmp_path / "s", work_dir=tmp_path / "w")
    )
    store = SqliteStore(tmp_path / "s" / "runs.db")
    m = VerificationManifest.create(
        "wr-1", [_check()], seal_key=b"secret", seal_key_id="real"
    )
    store.save_manifest(
        VerificationManifest(
            workrun_id=m.workrun_id,
            checks=m.checks,
            manifest_hash=m.manifest_hash,
            seal=m.seal,
            deliverables=m.deliverables,
            key_id="renamed",
        )
    )
    body = c.get(f"/verify/{m.manifest_hash}").json()
    assert body["manifest"]["key_id"] == "renamed"
    assert body["seal_ok"] is True  # the seal itself still authenticates


def test_manifest_view_carries_key_id(tmp_path):
    from ewcp.api.app import _manifest_view

    m = VerificationManifest.create(
        "wr-1", [_check()], seal_key=b"s", seal_key_id="k1"
    )
    assert _manifest_view(m)["key_id"] == "k1"
    m2 = VerificationManifest.create("wr-2", [_check()])
    assert _manifest_view(m2)["key_id"] is None
