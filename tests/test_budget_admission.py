"""POST /budget/admissions — remote budget admission for the product lane
(A3 Task 5: `docs/vnext/A3_BUDGET_ADMISSION.md` in ewcp-product).

The kernel is the hard-cap authority for product-side paid model calls:
the product's MODEL_PHYSICAL middleware admits (precheck + reserve) BEFORE
the provider is invoked, settles the metered charge after, and releases on
call failure. Contract fields: tenant_id (auth-derived), execution_run_id,
cap_usd (pinned at first admission), reserve_usd (worst-case estimate).

Deny-before-call semantics port BudgetGuard's reserve/charge/release to
HTTP: `spent(ledger) + Σpending-unexpired reservations + new_reserve <=
cap` or the provider is never called. Money always lands as Decimal —
`usd` fields are strings on the wire (kernel rule: no REAL for money).
"""

from __future__ import annotations

from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from ewcp.api.app import create_app

KEYS = {"ewcp-budget-key": "acme"}


@pytest.fixture()
def client(tmp_path):
    app = create_app(
        store_dir=tmp_path / "store",
        work_dir=tmp_path / "work",
        tenant_keys=KEYS,
    )
    return TestClient(app)


@pytest.fixture()
def dev_client(tmp_path):
    """No tenant keys — dev mode: callers claim tenant_id themselves."""
    app = create_app(store_dir=tmp_path / "store", work_dir=tmp_path / "work")
    return TestClient(app)


H = {"x-ewcp-api-key": "ewcp-budget-key"}


def _admit(client, erun="erun-1", cap="0.10", reserve="0.01", tenant="acme", key=None):
    headers = dict(H)
    if key:
        headers["Idempotency-Key"] = key
    return client.post(
        "/budget/admissions",
        json={
            "tenant_id": tenant,
            "execution_run_id": erun,
            "cap_usd": cap,
            "reserve_usd": reserve,
        },
        headers=headers,
    )


class TestAdmission:
    def test_admit_creates_reservation(self, client):
        r = _admit(client, reserve="0.02")
        assert r.status_code == 201, r.text
        body = r.json()
        assert body["admission_id"].startswith("adm-")
        assert body["execution_run_id"] == "erun-1"
        assert body["cap_usd"] == "0.10"
        assert body["spent_usd"] == "0"
        assert body["reserved_usd"] == "0.02"
        assert body["expires_at"] > 0

    def test_deny_before_call_when_cap_spent(self, client):
        # Fill the cap with settled spend first.
        a = _admit(client, cap="0.05", reserve="0.05").json()
        client.post(
            f"/budget/admissions/{a['admission_id']}/settle",
            json={"tokens": 100, "usd": "0.05", "model": "m"},
            headers=H,
        )
        r = _admit(client, cap="0.05", reserve="0.001")
        assert r.status_code == 402
        detail = r.json()["detail"]
        assert detail["error"] == "budget_exceeded"
        assert detail["cap_usd"] == "0.05"

    def test_deny_when_reserve_would_breach_cap(self, client):
        # spent 0 + this reserve 0.11 > cap 0.10 -> deny before call
        r = _admit(client, cap="0.10", reserve="0.11")
        assert r.status_code == 402

    def test_concurrent_reservations_count_against_cap(self, client):
        a = _admit(client, cap="0.10", reserve="0.06")
        assert a.status_code == 201
        # second in-flight call: 0 + 0.06 pending + 0.05 > 0.10 -> deny
        r = _admit(client, cap="0.10", reserve="0.05")
        assert r.status_code == 402
        # smaller reserve still fits
        r = _admit(client, cap="0.10", reserve="0.04")
        assert r.status_code == 201

    def test_cap_pinned_at_first_admission(self, client):
        _admit(client, erun="erun-pin", cap="0.25")
        r = _admit(client, erun="erun-pin", cap="0.50")
        assert r.status_code == 409
        detail = r.json()["detail"]
        assert detail["error"] == "cap_mismatch"
        assert detail["cap_usd"] == "0.25"

    def test_idempotent_replay_same_key(self, client):
        r1 = _admit(client, key="call-1", reserve="0.03")
        assert r1.status_code == 201
        r2 = _admit(client, key="call-1", reserve="0.03")
        assert r2.status_code == 200
        assert r2.headers.get("idempotent-replay") == "true"
        assert r2.json()["admission_id"] == r1.json()["admission_id"]
        # only ONE reservation stands — replay did not double-reserve
        view = client.get("/budget/accounts/erun-1", headers=H).json()
        assert view["reserved_usd"] == "0.03"

    def test_tenant_isolation(self, client):
        _admit(client, erun="erun-acme", tenant="acme", reserve="0.05")
        r = client.post(
            "/budget/admissions",
            json={
                "tenant_id": "acme",
                "execution_run_id": "erun-acme",
                "cap_usd": "0.10",
                "reserve_usd": "0.09",
            },
            headers={"x-ewcp-api-key": "bogus"},
        )
        assert r.status_code == 401

    def test_declared_tenant_must_match_auth(self, client):
        r = _admit(client, tenant="other-tenant")
        assert r.status_code == 403

    def test_dev_mode_claims_tenant(self, dev_client):
        r = dev_client.post(
            "/budget/admissions",
            json={
                "tenant_id": "demo",
                "execution_run_id": "erun-dev",
                "cap_usd": "0.10",
                "reserve_usd": "0.01",
            },
        )
        assert r.status_code == 201, r.text

    def test_missing_fields_422(self, client):
        r = client.post("/budget/admissions", json={}, headers=H)
        assert r.status_code == 422

    def test_negative_reserve_422(self, client):
        r = _admit(client, reserve="-0.01")
        assert r.status_code == 422


class TestSettle:
    def test_settle_records_ledger_charge(self, client):
        adm = _admit(client, reserve="0.02").json()
        r = client.post(
            f"/budget/admissions/{adm['admission_id']}/settle",
            json={"tokens": 500, "usd": "0.015", "model": "gemini-test"},
            headers=H,
        )
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["settled"] is True
        assert body["charged_usd"] == "0.015"
        # the charge is attributed to the execution run, not the caller
        view = client.get("/budget/accounts/erun-1", headers=H).json()
        assert view["spent_usd"] == "0.015"
        assert view["reserved_usd"] == "0"

    def test_settle_replay_no_double_charge(self, client):
        adm = _admit(client, reserve="0.02").json()
        payload = {"tokens": 100, "usd": "0.01", "model": "m"}
        r1 = client.post(
            f"/budget/admissions/{adm['admission_id']}/settle",
            json=payload,
            headers=H,
        )
        r2 = client.post(
            f"/budget/admissions/{adm['admission_id']}/settle",
            json=payload,
            headers=H,
        )
        assert r1.status_code == r2.status_code == 200
        view = client.get("/budget/accounts/erun-1", headers=H).json()
        assert view["spent_usd"] == "0.01"  # charged once

    def test_settle_unknown_404(self, client):
        r = client.post(
            "/budget/admissions/adm-nope/settle",
            json={"tokens": 1, "usd": "0.01", "model": "m"},
            headers=H,
        )
        assert r.status_code == 404

    def test_settle_released_409(self, client):
        adm = _admit(client).json()
        client.post(f"/budget/admissions/{adm['admission_id']}/release", headers=H)
        r = client.post(
            f"/budget/admissions/{adm['admission_id']}/settle",
            json={"tokens": 1, "usd": "0.01", "model": "m"},
            headers=H,
        )
        assert r.status_code == 409

    def test_settle_may_overshoot_cap_and_reports_it(self, client):
        """Provider lacks hard caps: the metered charge can exceed the
        reservation. The ledger records the TRUTH (actual spend) and the
        response flags overshoot — published bounded-overshoot contract."""
        adm = _admit(client, cap="0.05", reserve="0.04").json()
        r = client.post(
            f"/budget/admissions/{adm['admission_id']}/settle",
            json={"tokens": 1, "usd": "0.07", "model": "m"},
            headers=H,
        )
        assert r.status_code == 200
        body = r.json()
        assert body["overshoot"] is True
        assert body["spent_usd"] == "0.07"
        # next admission denies — the overshoot is now on the books
        assert _admit(client, cap="0.05", reserve="0.001").status_code == 402


class TestRelease:
    def test_release_frees_reservation(self, client):
        adm = _admit(client, cap="0.10", reserve="0.08").json()
        r = client.post(
            f"/budget/admissions/{adm['admission_id']}/release", headers=H
        )
        assert r.status_code == 200
        assert r.json()["released"] is True
        # the freed budget admits again
        assert _admit(client, cap="0.10", reserve="0.08").status_code == 201

    def test_release_idempotent(self, client):
        adm = _admit(client).json()
        client.post(f"/budget/admissions/{adm['admission_id']}/release", headers=H)
        r = client.post(
            f"/budget/admissions/{adm['admission_id']}/release", headers=H
        )
        assert r.status_code == 200

    def test_release_settled_409(self, client):
        adm = _admit(client).json()
        client.post(
            f"/budget/admissions/{adm['admission_id']}/settle",
            json={"tokens": 1, "usd": "0.01", "model": "m"},
            headers=H,
        )
        r = client.post(
            f"/budget/admissions/{adm['admission_id']}/release", headers=H
        )
        assert r.status_code == 409

    def test_release_unknown_404(self, client):
        r = client.post("/budget/admissions/adm-nope/release", headers=H)
        assert r.status_code == 404


class TestAccountView:
    def test_unknown_account_404(self, client):
        r = client.get("/budget/accounts/erun-none", headers=H)
        assert r.status_code == 404

    def test_view_tenant_scoped(self, client):
        _admit(client, erun="erun-scoped", tenant="acme")
        r = client.get("/budget/accounts/erun-scoped", headers=H)
        assert r.status_code == 200
        assert r.json()["tenant_id"] == "acme"


class TestExpiry:
    def test_expired_reservation_frees_budget(self, tmp_path):
        app = create_app(
            store_dir=tmp_path / "store",
            work_dir=tmp_path / "work",
            tenant_keys=KEYS,
            budget_admission_ttl_s=0,  # reservations expire immediately
        )
        c = TestClient(app)
        adm = _admit(c, cap="0.10", reserve="0.08").json()
        assert adm["admission_id"]
        # expired pending no longer counts — a same-size reserve admits
        r = _admit(c, cap="0.10", reserve="0.08")
        assert r.status_code == 201
        # a late settle on the expired reservation still records the
        # charge — spent money is always accounted
        r = c.post(
            f"/budget/admissions/{adm['admission_id']}/settle",
            json={"tokens": 1, "usd": "0.07", "model": "m"},
            headers=H,
        )
        assert r.status_code == 200
        assert r.json()["spent_usd"] == "0.07"


class TestRetryReservationLifecycle:
    """GP-01 re-eval follow-up (`ewcp-product` `docs/vnext/GP01_REEVAL.md`
    finding 3): a retried model call must not leave unsettled reservation
    rows behind. The product mints one admission per physical attempt
    (host retries re-enter MODEL_PHYSICAL); a failed attempt's hold has
    to close — by the client's release, or terminally as `expired` —
    and a retried attempt that re-presents the same call key must get a
    LIVE reservation, not the released corpse of the previous one."""

    def test_released_row_revives_under_same_call_key(self, client):
        """One logical call retried after a failed attempt re-presents
        its Idempotency-Key. The previous attempt's reservation is
        `released`; replaying the key must re-hold it (subject to the
        same precheck), not return a dead row — otherwise the retried
        provider call runs unreserved and its settle then 409s (the
        measured spend leak)."""
        adm = _admit(client, key="call-1", reserve="0.02").json()
        adm_id = adm["admission_id"]
        client.post(f"/budget/admissions/{adm_id}/release", headers=H)

        r = _admit(client, key="call-1", reserve="0.02")
        assert r.status_code == 201, r.text
        # the call's single reservation row is carried across attempts —
        # not replayed as a dead row, not doubled into a second hold
        assert r.json()["admission_id"] == adm_id
        view = client.get("/budget/accounts/erun-1", headers=H).json()
        assert view["reserved_usd"] == "0.02"

        # second transient failure -> release again -> third attempt
        client.post(f"/budget/admissions/{adm_id}/release", headers=H)
        r = _admit(client, key="call-1", reserve="0.02")
        assert r.status_code == 201
        assert r.json()["admission_id"] == adm_id

        # success -> exactly ONE admission outstanding->settled
        r = client.post(
            f"/budget/admissions/{adm_id}/settle",
            json={"tokens": 100, "usd": "0.015", "model": "m"},
            headers=H,
        )
        assert r.status_code == 200, r.text
        view = client.get("/budget/accounts/erun-1", headers=H).json()
        assert view["spent_usd"] == "0.015"
        assert view["reserved_usd"] == "0"

    def test_revive_still_runs_the_cap_precheck(self, client):
        """Revival is a re-hold, not a free pass: spend booked between
        attempts is counted before the reservation re-opens."""
        adm = _admit(client, cap="0.05", reserve="0.02").json()
        adm_id = adm["admission_id"]
        client.post(f"/budget/admissions/{adm_id}/release", headers=H)
        # another call spends most of the cap meanwhile
        other = _admit(client, key="other", cap="0.05", reserve="0.04").json()
        client.post(
            f"/budget/admissions/{other['admission_id']}/settle",
            json={"tokens": 1, "usd": "0.04", "model": "m"},
            headers=H,
        )
        r = _admit(client, cap="0.05", reserve="0.02")
        assert r.status_code == 402
        # and the retried call under its old key denies the same way —
        # no unreserved bypass
        r = client.post(
            "/budget/admissions",
            json={
                "tenant_id": "acme",
                "execution_run_id": "erun-1",
                "cap_usd": "0.05",
                "reserve_usd": "0.02",
            },
            headers={**H, "Idempotency-Key": "call-1"},
        )
        assert r.status_code == 402

    def test_orphaned_pending_reservations_expire_terminal(self, tmp_path):
        """2 transient failures then success, where the failed attempts'
        releases never arrived (process died / RPC lost — the measured
        leak): their rows must not stay `pending` forever. At expiry
        they transition to terminal `expired` — exactly one admission
        outstanding->settled, spend counted once."""
        import sqlite3

        from ewcp.kernel.persistence import SqliteStore

        db = tmp_path / "s.db"
        store = SqliteStore(db)
        for key in ("attempt-1", "attempt-2", "attempt-3"):
            store.admit_spend(
                tenant_id="acme",
                execution_run_id="erun-retry",
                cap_usd=Decimal("0.10"),
                reserve_usd=Decimal("0.02"),
                admission_key=key,
                ttl_s=0,  # expires immediately
            )
        rows = {
            r[0]: r[1]
            for r in store._conn.execute(
                "SELECT admission_key, admission_id"
                " FROM budget_admissions"
            ).fetchall()
        }
        # attempt 3 succeeds -> settles
        store.settle_admission(
            admission_id=rows["attempt-3"],
            usd=Decimal("0.015"),
            tokens=100,
            model="m",
        )
        # a later admission touch lazily closes the orphans
        store.budget_account_view("acme", "erun-retry")
        statuses = dict(
            store._conn.execute(
                "SELECT status, COUNT(*) FROM budget_admissions"
                " GROUP BY status"
            ).fetchall()
        )
        # not 3 pending: attempts 1-2 expired, attempt 3 settled
        assert statuses == {"expired": 2, "settled": 1}
        # tenant spend counts the charge exactly once
        assert store.tenant_spend("acme", 0) == Decimal("0.015")
        store.close()
        # persisted, not just in-memory state
        conn = sqlite3.connect(str(db))
        persisted = dict(
            conn.execute(
                "SELECT status, COUNT(*) FROM budget_admissions"
                " GROUP BY status"
            ).fetchall()
        )
        conn.close()
        assert persisted == {"expired": 2, "settled": 1}

    def test_expired_reservation_still_settles_and_releases_idempotent(
        self, tmp_path
    ):
        """The `expired` terminal is audit-honest, not charge-blocking:
        a late settle on an expired reservation still records real spend
        (money spent is always accounted) and a late release on it is a
        safe idempotent close."""
        from ewcp.kernel.persistence import SqliteStore

        store = SqliteStore(tmp_path / "s.db")
        adm = store.admit_spend(
            tenant_id="acme",
            execution_run_id="erun-x",
            cap_usd=Decimal("0.10"),
            reserve_usd=Decimal("0.05"),
            admission_key="call-x",
            ttl_s=0,
        )
        # force the transition, then confirm both terminal paths
        store.budget_account_view("acme", "erun-x")
        row = store._conn.execute(
            "SELECT status FROM budget_admissions WHERE admission_id=?",
            (adm["admission_id"],),
        ).fetchone()
        assert row[0] == "expired"
        r = store.release_admission(admission_id=adm["admission_id"])
        assert r["released"] is True
        r = store.settle_admission(
            admission_id=adm["admission_id"],
            usd=Decimal("0.04"),
            tokens=10,
            model="m",
        )
        assert r["charged_usd"] == Decimal("0.04")
        store.close()


class TestRestart:
    def test_spent_survives_restart(self, tmp_path):
        """The ledger is durable — a kernel restart cannot reset the cap
        (same guarantee ModelBroker's open_session re-seed gives)."""
        store_dir = tmp_path / "store"
        work_dir = tmp_path / "work"
        c1 = TestClient(
            create_app(store_dir=store_dir, work_dir=work_dir, tenant_keys=KEYS)
        )
        adm = _admit(c1, cap="0.05", reserve="0.04").json()
        c1.post(
            f"/budget/admissions/{adm['admission_id']}/settle",
            json={"tokens": 1, "usd": "0.04", "model": "m"},
            headers=H,
        )
        c2 = TestClient(
            create_app(store_dir=store_dir, work_dir=work_dir, tenant_keys=KEYS)
        )
        assert _admit(c2, cap="0.05", reserve="0.02").status_code == 402
        view = c2.get("/budget/accounts/erun-1", headers=H).json()
        assert view["spent_usd"] == "0.04"
