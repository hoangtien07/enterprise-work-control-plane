"""Tenant day/month caps + server-side run cap — P1 cost controls.

Extends the A3 budget-admission gate (POST /budget/admissions) with
tenant-level windows. `tenant_spend` aggregates the shared ledger
(WP-01 denormalized tenant_id covers workrun-, `intent:`-, and
admission-settled rows — the #115 attribution fix) PLUS in-flight
pending reservations, so a tenant at its daily/monthly ceiling cannot
admit another paid call until spend rolls out of the window. Unset
env caps keep current behavior (unlimited). `EWCP_RUN_CAP_USD`
floors every execution-run account's effective cap below its pinned
declared cap when tighter — the lowest applicable ceiling wins.

Windows are rolling: day = last 86400s, month = last 30*86400s.
Denial is structured: 402 `tenant_budget_exceeded` carrying
{tenant_id, window, spend_usd, cap_usd}.
"""

from __future__ import annotations

import time
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from ewcp.api.app import create_app
from ewcp.kernel.errors import BudgetExceeded, TenantBudgetExceeded
from ewcp.kernel.models import SpendEntry
from ewcp.kernel.persistence import SqliteStore
from ewcp.runtime.model_broker import ModelBroker

KEYS = {"ewcp-budget-key": "acme", "ewcp-key-b": "beta"}
H = {"x-ewcp-api-key": "ewcp-budget-key"}
H_B = {"x-ewcp-api-key": "ewcp-key-b"}

DAY_S = 86400.0
MONTH_S = 30 * DAY_S


def _app(tmp_path, **kw):
    return create_app(
        store_dir=tmp_path / "store",
        work_dir=tmp_path / "work",
        tenant_keys=KEYS,
        **kw,
    )


def _store(tmp_path) -> SqliteStore:
    return SqliteStore(tmp_path / "store" / "runs.db")


def _seed_spend(tmp_path, tenant, usd, *, age_s=0.0):
    """A settled ledger row attributed to `tenant` `age_s` ago.
    `intent:<tenant>:<ns>` ids carry tenancy without a workrun row —
    the #115-scoped spend the window must count."""
    _store(tmp_path).save_spend(
        SpendEntry(
            workrun_id=f"intent:{tenant}:{time.time_ns()}",
            model="m",
            tokens=1,
            usd=Decimal(usd),
            at=time.time() - age_s,
        )
    )


def _admit(
    client, erun="erun-1", cap="10.00", reserve="0.01",
    tenant="acme", key=None, headers=None,
):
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


def _settle(client, admission_id, usd, headers=None):
    return client.post(
        f"/budget/admissions/{admission_id}/settle",
        json={"tokens": 1, "usd": usd, "model": "m"},
        headers=headers or H,
    )


class TestTenantWindowCaps:
    def test_daily_cap_boundary_spend_eq_cap_denies(self, tmp_path):
        c = TestClient(
            _app(tmp_path, tenant_daily_cap_usd=Decimal("0.05"))
        )
        _seed_spend(tmp_path, "acme", "0.05")
        r = _admit(c, reserve="0.001")
        assert r.status_code == 402, r.text
        d = r.json()["detail"]
        assert d["error"] == "tenant_budget_exceeded"
        assert d["tenant_id"] == "acme"
        assert d["window"] == "day"
        assert Decimal(d["spend_usd"]) >= Decimal("0.05")
        assert d["cap_usd"] == "0.05"

    def test_under_cap_admits(self, tmp_path):
        c = TestClient(
            _app(tmp_path, tenant_daily_cap_usd=Decimal("0.05"))
        )
        _seed_spend(tmp_path, "acme", "0.04")
        assert _admit(c, reserve="0.005").status_code == 201

    def test_reserve_pushing_over_cap_denies(self, tmp_path):
        c = TestClient(
            _app(tmp_path, tenant_daily_cap_usd=Decimal("0.05"))
        )
        _seed_spend(tmp_path, "acme", "0.04")
        r = _admit(c, reserve="0.02")  # 0.04 + 0.02 > 0.05
        assert r.status_code == 402
        assert r.json()["detail"]["window"] == "day"

    def test_day_window_rolls_off(self, tmp_path):
        # spend 25h ago is outside the rolling day window -> admits
        c = TestClient(
            _app(tmp_path, tenant_daily_cap_usd=Decimal("0.05"))
        )
        _seed_spend(tmp_path, "acme", "0.10", age_s=25 * 3600)
        assert _admit(c).status_code == 201

    def test_month_window_still_sees_aged_spend(self, tmp_path):
        # the same 25h-old spend is inside the 30d window -> denied
        c = TestClient(
            _app(tmp_path, tenant_monthly_cap_usd=Decimal("0.05"))
        )
        _seed_spend(tmp_path, "acme", "0.10", age_s=25 * 3600)
        r = _admit(c)
        assert r.status_code == 402
        assert r.json()["detail"]["window"] == "month"

    def test_month_window_rolls_off(self, tmp_path):
        c = TestClient(
            _app(tmp_path, tenant_monthly_cap_usd=Decimal("0.05"))
        )
        _seed_spend(tmp_path, "acme", "0.10", age_s=31 * DAY_S)
        assert _admit(c).status_code == 201

    def test_tenant_isolation(self, tmp_path):
        c = TestClient(
            _app(tmp_path, tenant_daily_cap_usd=Decimal("0.05"))
        )
        _seed_spend(tmp_path, "acme", "0.10")
        assert _admit(c, reserve="0.001").status_code == 402
        # a different tenant's window is independent — admits freely
        assert _admit(c, tenant="beta", headers=H_B).status_code == 201

    def test_pending_reservation_counts_toward_window(self, tmp_path):
        """An unsettled hold is in-flight spend — a tenant cannot
        multiply reserves past its cap across concurrent runs."""
        c = TestClient(
            _app(tmp_path, tenant_daily_cap_usd=Decimal("0.10"))
        )
        _admit(c, cap="10", reserve="0.09")  # pending hold
        _seed_spend(tmp_path, "acme", "0.015")
        # 0.015 settled + 0.09 pending + 0.005 new > 0.10 cap
        r = _admit(c, erun="erun-2", cap="10", reserve="0.005")
        assert r.status_code == 402
        assert r.json()["detail"]["window"] == "day"

    def test_admission_settled_spend_counts(self, tmp_path):
        """#115 attribution: admission-settle ledger rows count toward
        the tenant window (not only intent:/workrun spend)."""
        c = TestClient(
            _app(tmp_path, tenant_daily_cap_usd=Decimal("0.10"))
        )
        a = _admit(c, cap="10", reserve="0.09").json()
        _settle(c, a["admission_id"], "0.095")
        # another run under the same tenant: 0.095 + 0.01 > 0.10
        r = _admit(c, erun="erun-2", cap="10", reserve="0.01")
        assert r.status_code == 402
        assert r.json()["detail"]["window"] == "day"

    def test_caps_unset_unlimited(self, tmp_path):
        c = TestClient(_app(tmp_path))  # no caps configured
        _seed_spend(tmp_path, "acme", "999.99")
        assert _admit(c, cap="1000", reserve="0.01").status_code == 201

    def test_tightest_window_reports(self, tmp_path):
        # day breaches (remaining 0.01) AND month breaches (remaining
        # 0.005): the lowest applicable ceiling names the denial
        c = TestClient(
            _app(
                tmp_path,
                tenant_daily_cap_usd=Decimal("0.05"),
                tenant_monthly_cap_usd=Decimal("0.055"),
            )
        )
        _seed_spend(tmp_path, "acme", "0.04")
        _seed_spend(tmp_path, "acme", "0.01", age_s=2 * DAY_S)
        # day: 0.04 + 0.02 > 0.05; month: 0.05 + 0.02 > 0.055
        r = _admit(c, reserve="0.02")
        assert r.status_code == 402
        assert r.json()["detail"]["window"] == "month"


class TestRunCapFloor:
    def test_env_run_cap_binds_below_declared(self, tmp_path):
        c = TestClient(_app(tmp_path, run_cap_usd=Decimal("0.05")))
        # declared cap 10 but the env floor is 0.05 -> reserve 0.06
        # denied with the run-level error shape (still budget_exceeded)
        r = _admit(c, cap="10", reserve="0.06")
        assert r.status_code == 402
        assert r.json()["detail"]["error"] == "budget_exceeded"

    def test_env_run_cap_unset_uses_declared(self, tmp_path):
        c = TestClient(_app(tmp_path))
        assert _admit(c, cap="10", reserve="0.06").status_code == 201

    def test_env_run_cap_above_declared_keeps_declared(self, tmp_path):
        c = TestClient(_app(tmp_path, run_cap_usd=Decimal("10")))
        # declared 0.05 is the tighter ceiling — it binds
        _admit(c, cap="0.05", reserve="0.04")
        assert _admit(c, cap="0.05", reserve="0.02").status_code == 402

    def test_lowest_of_run_cap_and_window_reports_tenant(self, tmp_path):
        """Both ceilings breach: tenant window headroom (0.01) is lower
        than run headroom (5.0) — the tenant error names the binding
        constraint."""
        c = TestClient(
            _app(
                tmp_path,
                run_cap_usd=Decimal("5"),
                tenant_daily_cap_usd=Decimal("0.05"),
            )
        )
        _seed_spend(tmp_path, "acme", "0.04")
        r = _admit(c, cap="10", reserve="0.02")
        assert r.status_code == 402
        assert r.json()["detail"]["error"] == "tenant_budget_exceeded"


class TestReplayAndErrors:
    def test_idempotent_replay_survives_cap(self, tmp_path):
        """A replayed Idempotency-Key returns the SAME reservation —
        the hold already exists; replay must not re-deny."""
        c = TestClient(
            _app(tmp_path, tenant_daily_cap_usd=Decimal("0.05"))
        )
        r1 = _admit(c, cap="10", reserve="0.04", key="k1")
        assert r1.status_code == 201
        _seed_spend(tmp_path, "acme", "0.05")  # now at the day cap
        r2 = _admit(c, cap="10", reserve="0.04", key="k1")
        assert r2.status_code == 200
        assert r2.json()["admission_id"] == r1.json()["admission_id"]

    def test_error_shape(self, tmp_path):
        c = TestClient(
            _app(tmp_path, tenant_daily_cap_usd=Decimal("0.05"))
        )
        _seed_spend(tmp_path, "acme", "0.06")
        r = _admit(c)
        d = r.json()["detail"]
        assert d["error"] == "tenant_budget_exceeded"
        assert isinstance(d["message"], str) and d["message"]
        assert d["tenant_id"] == "acme"
        assert d["window"] == "day"
        assert Decimal(d["spend_usd"]) == Decimal("0.06")
        assert d["cap_usd"] == "0.05"


class TestEnvConfig:
    def test_env_vars_wire_caps(self, tmp_path, monkeypatch):
        monkeypatch.setenv("EWCP_TENANT_DAILY_CAP_USD", "0.05")
        monkeypatch.setenv("EWCP_TENANT_MONTHLY_CAP_USD", "1.00")
        monkeypatch.setenv("EWCP_RUN_CAP_USD", "8")
        c = TestClient(
            create_app(
                store_dir=tmp_path / "store",
                work_dir=tmp_path / "work",
                tenant_keys=KEYS,
            )
        )
        _seed_spend(tmp_path, "acme", "0.05")
        r = _admit(c)
        assert r.status_code == 402
        assert r.json()["detail"]["error"] == "tenant_budget_exceeded"

    def test_invalid_env_fails_boot(self, tmp_path, monkeypatch):
        monkeypatch.setenv("EWCP_TENANT_DAILY_CAP_USD", "not-a-number")
        with pytest.raises(Exception):
            create_app(
                store_dir=tmp_path / "s", work_dir=tmp_path / "w"
            )

    def test_negative_env_fails_boot(self, tmp_path, monkeypatch):
        monkeypatch.setenv("EWCP_TENANT_MONTHLY_CAP_USD", "-1")
        with pytest.raises(Exception):
            create_app(
                store_dir=tmp_path / "s", work_dir=tmp_path / "w"
            )


class _FakeClient:
    """ModelClient stub — records calls, returns metered usage."""

    def __init__(self):
        self.calls = 0

    def complete(self, model, messages, **kwargs):
        self.calls += 1
        return {"text": "ok", "usage": {"total_tokens": 10}}


class TestPaneLaneCaps:
    """Pane (in-process ModelBroker) budget calls are best-effort on
    store errors but deny BEFORE the provider on a real breach."""

    def _broker(self, store, caps):
        client = _FakeClient()
        return (
            ModelBroker(
                client=client,
                price_per_mtok_usd=Decimal("0.4"),
                cap_usd=Decimal("10"),
                max_output_tokens=8,
                store=store,
                window_caps=caps,
            ),
            client,
        )

    # 'demo' is the builtin non-sensitive tenant the default
    # DataEgressPolicy allows — the pane tests use it so the egress
    # gate stays out of the way of the budget assertion
    def test_broker_denies_over_tenant_cap(self, tmp_path):
        store = SqliteStore(tmp_path / "runs.db")
        broker, client = self._broker(
            store, (("day", DAY_S, Decimal("0.05")),)
        )
        store.save_spend(
            SpendEntry(
                workrun_id="intent:demo:1",
                model="m",
                tokens=1,
                usd=Decimal("0.05"),
            )
        )
        key = broker.open_session("wr-1", tenant_id="demo")
        with pytest.raises(TenantBudgetExceeded):
            broker.complete(
                virtual_key=key,
                workrun_id="wr-1",
                model="m",
                messages=[{"role": "user", "content": "hi"}],
            )
        assert client.calls == 0  # denied before the provider ran

    def test_broker_allows_under_cap(self, tmp_path):
        store = SqliteStore(tmp_path / "runs.db")
        broker, client = self._broker(
            store, (("day", DAY_S, Decimal("0.05")),)
        )
        key = broker.open_session("wr-1", tenant_id="demo")
        broker.complete(
            virtual_key=key,
            workrun_id="wr-1",
            model="m",
            messages=[{"role": "user", "content": "hi"}],
        )
        assert client.calls == 1

    def test_broker_store_error_best_effort(self, tmp_path):
        """Pane path convention: a failed cap read does NOT block the
        call (the governed /budget/admissions path fails closed)."""
        store = SqliteStore(tmp_path / "runs.db")
        broker, client = self._broker(
            store, (("day", DAY_S, Decimal("0.05")),)
        )

        def _boom(*a, **k):
            raise RuntimeError("store down")

        store.tenant_spend = _boom  # simulate the read failing
        key = broker.open_session("wr-1", tenant_id="demo")
        broker.complete(
            virtual_key=key,
            workrun_id="wr-1",
            model="m",
            messages=[{"role": "user", "content": "hi"}],
        )
        assert client.calls == 1


class TestTenantSpendRead:
    def test_tenant_spend_aggregates_ledger_and_pending(self, tmp_path):
        store = SqliteStore(tmp_path / "runs.db")
        now = time.time()
        store.save_spend(
            SpendEntry(
                workrun_id="intent:acme:1",
                model="m",
                tokens=1,
                usd=Decimal("0.02"),
                at=now - 100,
            )
        )
        store.save_spend(
            SpendEntry(
                workrun_id="intent:acme:2",
                model="m",
                tokens=1,
                usd=Decimal("0.50"),
                at=now - 2 * DAY_S,  # outside day, inside month
            )
        )
        # a pending unexpired reservation in-window also counts
        store.admit_spend(
            tenant_id="acme",
            execution_run_id="erun-x",
            cap_usd=Decimal("10"),
            reserve_usd=Decimal("0.03"),
            admission_key=None,
            ttl_s=300,
        )
        day = store.tenant_spend("acme", now - DAY_S)
        month = store.tenant_spend("acme", now - MONTH_S)
        assert day == Decimal("0.05")  # 0.02 settled + 0.03 pending
        assert month == Decimal("0.55")  # + aged 0.50
        assert store.tenant_spend("beta", now - DAY_S) == Decimal("0")
