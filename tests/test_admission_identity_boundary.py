"""K1 actor/admission boundary — security regression tests.

Two seams pinned here:

1. Budget-admission idempotency (`POST /budget/admissions`): the
   dedupe identity is (tenant, execution_run_id, Idempotency-Key) —
   the key names *one logical call of one run*. Replaying a key under
   a DIFFERENT execution_run_id must never borrow the first run's
   reservation (that would skip run B's own cap precheck — a
   deny-before-call bypass — and misattribute the settled charge to
   run A). Replaying a key with different money params is a caller
   conflict (409), same semantics as the invoke route's
   `idempotency_payload_mismatch`.

2. Actor assertion (`X-Ewcp-Actor`): only honored alongside a tenant
   key, and the authenticated tenant is ALWAYS appended as
   `@tenant:<t>` — no asserted value can mint a bare `tenant:<x>` or
   `policy:*` principal, and an injected second `:` makes the header
   malformed (falls back to the tenant principal).
"""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from ewcp.api.app import create_app

FIX = Path(__file__).parent.parent / "fixtures" / "recon"

KEYS = {"k-a": "tenant-a", "k-b": "tenant-b"}
H_A = {"x-ewcp-api-key": "k-a"}
H_B = {"x-ewcp-api-key": "k-b"}


@pytest.fixture()
def client(tmp_path):
    app = create_app(
        store_dir=tmp_path / "store",
        work_dir=tmp_path / "work",
        tenant_keys=KEYS,
    )
    return TestClient(app)


def _admit(
    client, headers=H_A, erun="erun-a", cap="0.10", reserve="0.02",
    key=None,
):
    h = dict(headers)
    if key is not None:
        h["Idempotency-Key"] = key
    return client.post(
        "/budget/admissions",
        json={
            "execution_run_id": erun,
            "cap_usd": cap,
            "reserve_usd": reserve,
        },
        headers=h,
    )


def _view(client, erun):
    r = client.get(f"/budget/accounts/{erun}", headers=H_A)
    assert r.status_code == 200, r.text
    return r.json()


class TestAdmissionReplayBinding:
    def test_replay_binds_same_reservation(self, client):
        """Baseline: same (tenant, run, key, params) replays the hold."""
        r1 = _admit(client, key="call-1")
        assert r1.status_code == 201
        r2 = _admit(client, key="call-1")
        assert r2.status_code == 200
        assert r2.json()["admission_id"] == r1.json()["admission_id"]
        assert _view(client, "erun-a")["reserved_usd"] == "0.02"

    def test_cross_run_key_reuse_denied_by_own_cap(self, client):
        """The idempotency key does not carry authority across runs:
        run B re-using run A's key must face ITS OWN cap — borrowing
        A's reservation would skip B's deny-before-call check."""
        r1 = _admit(client, erun="erun-a", cap="0.10", reserve="0.02",
                    key="call-1")
        assert r1.status_code == 201
        # erun-b's pinned cap cannot cover a 0.05 reserve -> 402, not
        # a silent borrow of erun-a's pending reservation
        r2 = _admit(client, erun="erun-b", cap="0.01", reserve="0.05",
                    key="call-1")
        assert r2.status_code == 402, r2.text

    def test_cross_run_key_reuse_is_a_new_admission(self, client):
        """Same key, different run: a distinct call — its own hold,
        its own ledger attribution."""
        r1 = _admit(client, erun="erun-a", cap="0.10", reserve="0.02",
                    key="call-1")
        r2 = _admit(client, erun="erun-b", cap="0.10", reserve="0.03",
                    key="call-1")
        assert r2.status_code == 201, r2.text
        assert r2.json()["admission_id"] != r1.json()["admission_id"]
        assert r2.json()["execution_run_id"] == "erun-b"
        assert _view(client, "erun-a")["reserved_usd"] == "0.02"
        assert _view(client, "erun-b")["reserved_usd"] == "0.03"
        # settling B's admission charges B's run, never A's
        s = client.post(
            f"/budget/admissions/{r2.json()['admission_id']}/settle",
            json={"tokens": 10, "usd": "0.01", "model": "m"},
            headers=H_A,
        )
        assert s.status_code == 200
        assert _view(client, "erun-a")["spent_usd"] == "0"
        assert _view(client, "erun-b")["spent_usd"] == "0.01"

    def test_replay_same_run_different_reserve_conflicts(self, client):
        """Same key + same run but a different reserve estimate is a
        different request — 409, like the invoke route's
        idempotency_payload_mismatch, not a silent re-bind."""
        r1 = _admit(client, key="call-1", reserve="0.02")
        assert r1.status_code == 201
        r2 = _admit(client, key="call-1", reserve="0.05")
        assert r2.status_code == 409, r2.text
        assert (
            r2.json()["detail"]["error"] == "idempotency_payload_mismatch"
        )

    def test_replay_same_run_different_cap_conflicts(self, client):
        """A replayed key re-declaring a different cap hits the same
        cap_mismatch a fresh admission would."""
        r1 = _admit(client, key="call-1", cap="0.10")
        assert r1.status_code == 201
        r2 = _admit(client, key="call-1", cap="0.50")
        assert r2.status_code == 409, r2.text
        assert r2.json()["detail"]["error"] == "cap_mismatch"

    def test_same_key_other_tenant_is_independent(self, client):
        """The dedupe identity is tenant-scoped: tenant-b's reuse of
        the same key+run id is its own admission."""
        r1 = _admit(client, headers=H_A, key="call-1")
        r2 = _admit(client, headers=H_B, key="call-1")
        assert r1.status_code == r2.status_code == 201
        assert r2.json()["admission_id"] != r1.json()["admission_id"]

    def test_deny_never_charges_and_does_not_burn_key(self, client):
        """A 402 writes no reservation and no spend — and the key
        stays unclaimed so the retried call admits fresh."""
        r = _admit(client, cap="0.10", reserve="0.20", key="call-big")
        assert r.status_code == 402
        # deny-before-call means literally nothing was written: the
        # admission tx rolled back, so no account exists yet at all
        r = client.get("/budget/accounts/erun-a", headers=H_A)
        assert r.status_code == 404
        # the denied request left no claim: a sized retry mints a
        # fresh reservation under the same key (201, not a replay)
        r2 = _admit(client, cap="0.10", reserve="0.05", key="call-big")
        assert r2.status_code == 201, r2.text
        assert _view(client, "erun-a")["reserved_usd"] == "0.05"

    def test_deny_on_existing_account_leaves_books_untouched(
        self, client
    ):
        """A denied reserve on an existing account changes nothing:
        no charge, no reservation — the caller must not invoke the
        provider."""
        ok = _admit(client, cap="0.10", reserve="0.02")
        assert ok.status_code == 201
        r = _admit(client, cap="0.10", reserve="0.20")
        assert r.status_code == 402
        view = _view(client, "erun-a")
        assert view["spent_usd"] == "0"
        assert view["reserved_usd"] == "0.02"  # only the live hold


# --- X-Ewcp-Actor forgery boundary -----------------------------------


def _zip_of(dirpath: Path) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for p in sorted(dirpath.glob("*.xml")):
            z.write(p, p.name)
    return buf.getvalue()


def _post_run(client, headers):
    invoices_zip = _zip_of(FIX / "invoices")
    books = (FIX / "books" / "misa_export.csv").read_bytes()
    r = client.post(
        "/outcomes/invoice_recon/run",
        headers=headers,
        data={"mst_doanh_nghiep": "0300000001", "ky": "2025-09"},
        files={
            "invoices_zip": ("z.zip", invoices_zip, "application/zip"),
            "books": ("b.csv", books, "text/csv"),
        },
    )
    assert r.status_code == 200, r.text
    return r.json()


def _answer_pending(client, body, headers):
    for q in body["pending_questions"]:
        answer = (
            "xác nhận đúng"
            if q["kind"] == "anomaly_confirm"
            else "giữ nguyên và trình duyệt"
        )
        resp = client.post(
            f"/workruns/{body['workrun_id']}/decisions",
            json={"answer": answer, "decision_id": q["decision_id"]},
            headers=headers,
        )
        assert resp.status_code == 200, resp.text


def _decided_by(client, actor_header: str) -> str:
    headers = {**H_A, "X-Ewcp-Actor": actor_header}
    body = _post_run(client, H_A)
    _answer_pending(client, body, H_A)
    r = client.post(
        f"/workruns/{body['workrun_id']}/decisions",
        json={"answer": "reject", "decided_by": "claimed-name"},
        headers=headers,
    )
    assert r.status_code == 200, r.text
    got = client.get(f"/workruns/{body['workrun_id']}", headers=H_A).json()
    return got["decision"]["decided_by"]


class TestActorHeaderForgery:
    def test_asserted_tenant_cannot_mint_bare_tenant_principal(
        self, client
    ):
        """Asserting `tenant:<other>` cannot yield the bare tenant
        principal — the authenticated tenant is always appended, so
        the audit identity stays under the caller's own credential."""
        decided = _decided_by(client, "tenant:tenant-b")
        assert decided == "tenant:tenant-b@tenant:tenant-a"

    def test_colon_injection_is_malformed_falls_back(self, client):
        """`user:x@tenant:tenant-b` tries to smuggle a foreign-tenant
        suffix into the asserted name — the grammar rejects it and the
        tenant principal records instead."""
        decided = _decided_by(client, "user:x@tenant:tenant-b")
        assert decided == "tenant:tenant-a"

    def test_policy_prefix_cannot_forge_policy_actor(self, client):
        """`policy:auto_accept_verified` is a kernel-only principal —
        an asserted copy gains the tenant suffix and can never equal
        the real policy actor."""
        decided = _decided_by(client, "policy:auto_accept_verified")
        assert decided == "policy:auto_accept_verified@tenant:tenant-a"
        assert decided != "policy:auto_accept_verified"
