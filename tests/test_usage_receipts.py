"""Usage-receipt evidence — what the kernel durably records per run for
budget/cost tracking (W2 kernel task K2_USAGE_RECEIPTS).

Surface under test: the remote budget-admission lane
(POST /budget/admissions -> settle | release;
GET /budget/accounts/{execution_run_id}) and the spend ledger it writes
(`ledger` + `budget_admissions` tables in kernel persistence). The
product-lane execution_run_id doubles as the ledger's workrun_id key.

Assertions pinned:

(a) An admitted+settled run leaves a QUERYABLE spend/usage record keyed
    by run — three read surfaces over one durable record: the aggregate
    audit view (budget_account_view / GET /budget/accounts), the
    per-entry ledger (load_ledger / spend_since), and the admission
    row's own settled_usd / settled_tokens columns.
(b) Released (call failed before metering) and expired (caller died
    before closing) admissions refund the hold IN the record —
    reserved_usd returns to 0 and no ledger charge is written. The
    admission row itself is not erased: refund returns the hold while
    keeping the audit row.
(c) Receipts carry tenant + actor + run identity for audit: the ledger
    row denormalizes tenant_id (WP-01 — survives delete_run), keys
    workrun_id = execution_run_id, and its virtual_key
    `adm:<admission_id>` joins the charge back to the admission row
    carrying tenant_id + execution_run_id + the caller's admission_key
    (Idempotency-Key = the call's client identity). The lane's
    authenticated actor is the tenant credential itself — the kernel
    records NO per-user principal on usage rows (X-Ewcp-Actor binds
    only decisions/acceptance, see app.py _actor); the actor boundary
    enforced here is tenant auth — a foreign principal cannot read,
    settle, or release the receipt.
(d) A denied admission mints no receipt: precheck fails inside the
    admit transaction, the whole transaction rolls back — no
    budget_admissions row, no ledger row, not even a budget_accounts
    row.
"""

from __future__ import annotations

import sqlite3
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from ewcp.api.app import create_app
from ewcp.kernel.persistence import SqliteStore

KEYS = {"ewcp-budget-key": "acme", "ewcp-key-b": "beta"}
H = {"x-ewcp-api-key": "ewcp-budget-key"}
H_B = {"x-ewcp-api-key": "ewcp-key-b"}


@pytest.fixture()
def client(tmp_path):
    app = create_app(
        store_dir=tmp_path / "store",
        work_dir=tmp_path / "work",
        tenant_keys=KEYS,
    )
    return TestClient(app)


def _db(tmp_path):
    return tmp_path / "store" / "runs.db"


def _admit(client, erun="erun-1", cap="0.10", reserve="0.02",
           tenant="acme", key=None, headers=None):
    h = dict(headers or H)
    if key:
        h["Idempotency-Key"] = key
    return client.post(
        "/budget/admissions",
        json={
            "tenant_id": tenant,
            "execution_run_id": erun,
            "cap_usd": cap,
            "reserve_usd": reserve,
        },
        headers=h,
    )


def _settle(client, admission_id, usd="0.015", tokens=500,
            model="gemini-test", headers=None):
    return client.post(
        f"/budget/admissions/{admission_id}/settle",
        json={"tokens": tokens, "usd": usd, "model": model},
        headers=headers or H,
    )


def _ledger_rows(tmp_path):
    """Durable ledger rows straight from sqlite — proof the record is
    on disk, not in-process state."""
    conn = sqlite3.connect(str(_db(tmp_path)))
    try:
        return conn.execute(
            "SELECT workrun_id, model, tokens, usd, virtual_key,"
            " tenant_id FROM ledger ORDER BY id"
        ).fetchall()
    finally:
        conn.close()


def _admission_rows(tmp_path, admission_id=None):
    conn = sqlite3.connect(str(_db(tmp_path)))
    try:
        sql = (
            "SELECT admission_id, tenant_id, execution_run_id,"
            " reserve_usd, status, settled_usd, settled_tokens,"
            " admission_key FROM budget_admissions"
        )
        if admission_id is None:
            return conn.execute(sql).fetchall()
        return conn.execute(
            sql + " WHERE admission_id=?", (admission_id,)
        ).fetchall()
    finally:
        conn.close()


def _store(tmp_path) -> SqliteStore:
    """A second connection onto the app's own runs.db (same pattern as
    test_tenant_budget_caps._store) — reads what durably persists."""
    return SqliteStore(_db(tmp_path))


class TestSettledRunUsageRecord:
    """(a) admitted + settled -> queryable usage record keyed by run."""

    def test_settled_run_leaves_queryable_spend_record(
        self, client, tmp_path
    ):
        adm = _admit(client, key="call-1").json()
        adm_id = adm["admission_id"]
        r = _settle(client, adm_id)
        assert r.status_code == 200, r.text

        # Surface 1 — aggregate audit view keyed by execution_run_id.
        view = client.get("/budget/accounts/erun-1", headers=H).json()
        assert view["execution_run_id"] == "erun-1"
        assert view["tenant_id"] == "acme"
        assert view["spent_usd"] == "0.015"
        assert view["reserved_usd"] == "0"

        # Surface 2 — durable ledger entry keyed by the run id.
        entries = _store(tmp_path).load_ledger("erun-1")
        assert len(entries) == 1
        e = entries[0]
        assert e.workrun_id == "erun-1"
        assert e.usd == Decimal("0.015")
        assert e.tokens == 500
        assert e.model == "gemini-test"
        # the charge names its admission — the join key to the
        # reservation row (call identity)
        assert e.virtual_key == f"adm:{adm_id}"

        # Surface 2b — tenant-windowed read returns the same record.
        rows = _store(tmp_path).spend_since("acme", 0)
        assert [(r_["workrun_id"], r_["usd"], r_["tokens"]) for r_ in rows] == [
            ("erun-1", "0.015", 500)
        ]

        # Surface 3 — the admission row itself records the charge.
        (row,) = _admission_rows(tmp_path, adm_id)
        (_, tenant_id, erun, reserve, status, settled_usd,
         settled_tokens, adm_key) = row
        assert status == "settled"
        assert tenant_id == "acme"
        assert erun == "erun-1"
        assert Decimal(reserve) == Decimal("0.02")
        assert Decimal(settled_usd) == Decimal("0.015")
        assert settled_tokens == 500
        # K1 namespacing: stored key = "{len(run)}:{run}:{logical}".
        assert adm_key == "6:erun-1:call-1"

    def test_usage_record_queryable_after_restart(self, tmp_path):
        """The receipt is durable: a fresh app over the same store_dir
        still answers the per-run spend query."""
        store_dir, work_dir = tmp_path / "store", tmp_path / "work"
        c1 = TestClient(
            create_app(
                store_dir=store_dir, work_dir=work_dir, tenant_keys=KEYS
            )
        )
        adm = _admit(c1).json()
        _settle(c1, adm["admission_id"])

        c2 = TestClient(
            create_app(
                store_dir=store_dir, work_dir=work_dir, tenant_keys=KEYS
            )
        )
        view = c2.get("/budget/accounts/erun-1", headers=H).json()
        assert view["spent_usd"] == "0.015"
        entries = SqliteStore(_db(tmp_path)).load_ledger("erun-1")
        assert [e.usd for e in entries] == [Decimal("0.015")]


class TestReleasedRefund:
    """(b) released / expired admissions refund the hold in the record."""

    def test_release_refunds_hold_and_mints_no_charge(
        self, client, tmp_path
    ):
        adm = _admit(client, reserve="0.08").json()
        r = client.post(
            f"/budget/admissions/{adm['admission_id']}/release",
            headers=H,
        )
        assert r.status_code == 200

        view = client.get("/budget/accounts/erun-1", headers=H).json()
        assert view["reserved_usd"] == "0"  # the refund, in the record
        assert view["spent_usd"] == "0"
        assert _ledger_rows(tmp_path) == []  # no charge was metered

        # refund != erasure: the closed-out row stays for audit
        (row,) = _admission_rows(tmp_path, adm["admission_id"])
        assert row[4] == "released"
        assert row[5] is None and row[6] is None  # no settled charge
        assert row[1] == "acme" and row[2] == "erun-1"

        # and the refunded budget is spendable again
        assert _admit(client, reserve="0.08").status_code == 201

    def test_expired_unclosed_admission_refunds_hold(self, tmp_path):
        """Caller died between admit and settle: the orphaned hold
        expires terminally (lazy transition on next admission touch)
        and releases the budget — still no charge minted."""
        app = create_app(
            store_dir=tmp_path / "store",
            work_dir=tmp_path / "work",
            tenant_keys=KEYS,
            budget_admission_ttl_s=0,  # hold lapses immediately
        )
        c = TestClient(app)
        adm = _admit(c, reserve="0.08").json()

        view = c.get("/budget/accounts/erun-1", headers=H).json()
        assert view["reserved_usd"] == "0"
        assert view["spent_usd"] == "0"
        (row,) = _admission_rows(tmp_path, adm["admission_id"])
        assert row[4] == "expired"
        assert _ledger_rows(tmp_path) == []


class TestReceiptIdentity:
    """(c) tenant + actor + run identity on the usage record."""

    def test_ledger_row_denormalizes_tenant_and_keys_run(
        self, client, tmp_path
    ):
        adm = _admit(client).json()
        _settle(client, adm["admission_id"])

        (workrun_id, model, tokens, usd, virtual_key, tenant_id) = (
            _ledger_rows(tmp_path)[0]
        )
        assert workrun_id == "erun-1"          # run identity
        assert tenant_id == "acme"             # tenant (WP-01 row)
        # call identity: the ledger's virtual_key names the admission
        assert virtual_key == f"adm:{adm['admission_id']}"

    def test_charge_joins_back_to_admission_identity(
        self, client, tmp_path
    ):
        """The full audit join resolves: ledger.virtual_key ->
        budget_admissions.{tenant_id, execution_run_id, admission_key}."""
        adm = _admit(client, key="call-join").json()
        _settle(client, adm["admission_id"])

        conn = sqlite3.connect(str(_db(tmp_path)))
        try:
            row = conn.execute(
                "SELECT a.tenant_id, a.execution_run_id,"
                " a.admission_key FROM ledger l"
                " JOIN budget_admissions a"
                "  ON a.admission_id = replace(l.virtual_key, 'adm:', '')"
                " WHERE l.workrun_id=?",
                ("erun-1",),
            ).fetchone()
        finally:
            conn.close()
        # K1 namespacing: stored key = "{len(run)}:{run}:{logical}".
        assert row == ("acme", "erun-1", "6:erun-1:call-join")

    def test_foreign_principal_cannot_touch_the_receipt(self, client):
        """Actor binding = the tenant credential: beta's key gets 404
        (existence hidden) on every receipt surface — account view,
        settle, release."""
        adm = _admit(client).json()
        adm_id = adm["admission_id"]
        assert (
            client.get("/budget/accounts/erun-1", headers=H_B).status_code
            == 404
        )
        assert _settle(client, adm_id, headers=H_B).status_code == 404
        assert (
            client.post(
                f"/budget/admissions/{adm_id}/release", headers=H_B
            ).status_code
            == 404
        )

    def test_spend_record_scopes_to_owning_tenant(
        self, client, tmp_path
    ):
        adm = _admit(client).json()
        _settle(client, adm["admission_id"])

        store = _store(tmp_path)
        assert [r_["workrun_id"] for r_ in store.spend_since("acme", 0)] == [
            "erun-1"
        ]
        assert store.spend_since("beta", 0) == []


class TestDeniedMintsNoReceipt:
    """(d) no usage receipt for denied admissions."""

    def test_denied_first_admission_writes_nothing(
        self, client, tmp_path
    ):
        """reserve > cap -> 402 before the call; the admit transaction
        rolls back whole — no admission row, no ledger charge, not even
        the pinned account row."""
        r = _admit(client, cap="0.10", reserve="0.11")
        assert r.status_code == 402
        assert r.json()["detail"]["error"] == "budget_exceeded"

        assert _admission_rows(tmp_path) == []
        assert _ledger_rows(tmp_path) == []
        # rolled-back INSERT: no budget account was pinned either
        conn = sqlite3.connect(str(_db(tmp_path)))
        try:
            assert conn.execute(
                "SELECT COUNT(*) FROM budget_accounts"
            ).fetchone()[0] == 0
        finally:
            conn.close()
        # and the public read agrees: no account view exists
        assert (
            client.get("/budget/accounts/erun-1", headers=H).status_code
            == 404
        )

    def test_denied_second_admission_leaves_first_record(
        self, client, tmp_path
    ):
        """Cap reached by an in-flight hold: the denied admission adds
        nothing — the record still shows exactly one pending hold."""
        assert _admit(client, reserve="0.09").status_code == 201
        r = _admit(client, reserve="0.02")
        assert r.status_code == 402

        (row,) = _admission_rows(tmp_path)
        assert row[4] == "pending"
        assert _ledger_rows(tmp_path) == []
        view = client.get("/budget/accounts/erun-1", headers=H).json()
        assert view["reserved_usd"] == "0.09"
        assert view["spent_usd"] == "0"

    def test_unauthenticated_admission_mints_nothing(
        self, client, tmp_path
    ):
        """401 is also a deny-before-call: nothing is recorded."""
        r = client.post(
            "/budget/admissions",
            json={
                "tenant_id": "acme",
                "execution_run_id": "erun-1",
                "cap_usd": "0.10",
                "reserve_usd": "0.01",
            },
            headers={"x-ewcp-api-key": "bogus"},
        )
        assert r.status_code == 401
        assert _admission_rows(tmp_path) == []
        assert _ledger_rows(tmp_path) == []
