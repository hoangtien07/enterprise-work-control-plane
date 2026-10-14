"""K1 follow-up — deep replay/reserve/settle regression for budget
admission (follow-on to commit 729cbef1).

`test_admission_identity_boundary.py` pins the dedupe identity
(tenant, execution_run_id, Idempotency-Key) and the money-param
conflict surface. This file drills the lifecycle seams the fix must
hold end to end:

a. Same-run replay is idempotent across the whole reservation
   lifecycle: one logical call -> one reservation row -> one ledger
   charge, whether the key replays while the hold is pending, after
   it settled, or after it was released (the revive path).
b. Cross-run key reuse is NEVER served from the first run's row: a
   different execution_run_id mints a distinct admission that faces
   its own cap precheck (402) and its own pinned cap (409) — the key
   carries no authority across runs.
c. Settle after release cannot charge: the released hold stays closed,
   and the retried call's revive->settle writes exactly one charge.
d. Concurrent admissions on the same key serialize: N racers bind the
   same admission_id and one hold; concurrent settles are
   first-write-wins — exactly one ledger row regardless of which
   thread's usd wins.
e. The cap boundary is strict `>`: a reserve exactly at cap (or at
   remaining headroom) admits, one unit over denies; a metered charge
   landing exactly on the cap is not overshoot.
"""

from __future__ import annotations

import concurrent.futures
import threading
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from ewcp.api.app import create_app
from ewcp.kernel.errors import BudgetAdmissionStateError
from ewcp.kernel.persistence import SqliteStore

KEYS = {"k-a": "tenant-a", "k-b": "tenant-b"}
H_A = {"x-ewcp-api-key": "k-a"}


@pytest.fixture()
def client(tmp_path):
    app = create_app(
        store_dir=tmp_path / "store",
        work_dir=tmp_path / "work",
        tenant_keys=KEYS,
    )
    return TestClient(app)


@pytest.fixture()
def store(tmp_path):
    s = SqliteStore(tmp_path / "s.db")
    yield s
    s.close()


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


def _view(client, erun, headers=H_A):
    r = client.get(f"/budget/accounts/{erun}", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def _settle(client, admission_id, usd="0.01", tokens=10, headers=H_A):
    return client.post(
        f"/budget/admissions/{admission_id}/settle",
        json={"tokens": tokens, "usd": usd, "model": "m"},
        headers=headers,
    )


def _release(client, admission_id, headers=H_A):
    return client.post(
        f"/budget/admissions/{admission_id}/release", headers=headers
    )


# --- (a) same-run replay across the lifecycle -------------------------


class TestSameRunReplayLifecycle:
    def test_replay_binds_one_hold_one_charge(self, client):
        """Full lifecycle: admit -> replay -> settle -> settle replay.
        One logical call surfaces as exactly one reservation row and
        exactly one ledger charge at every step."""
        r1 = _admit(client, key="call-1", reserve="0.02")
        assert r1.status_code == 201
        adm_id = r1.json()["admission_id"]

        r2 = _admit(client, key="call-1", reserve="0.02")
        assert r2.status_code == 200
        assert r2.headers.get("idempotent-replay") == "true"
        body = r2.json()
        assert body["admission_id"] == adm_id
        # the replay echoes the FIRST request's reservation terms
        assert body["reserve_usd"] == "0.02"
        assert _view(client, "erun-a")["reserved_usd"] == "0.02"

        s1 = _settle(client, adm_id, usd="0.015")
        assert s1.status_code == 200
        assert s1.json()["replayed"] is False
        s2 = _settle(client, adm_id, usd="0.015")
        assert s2.status_code == 200
        assert s2.json()["replayed"] is True
        view = _view(client, "erun-a")
        assert view["spent_usd"] == "0.015"  # charged exactly once
        assert view["reserved_usd"] == "0"

    def test_replay_after_settle_returns_closed_result_no_new_hold(
        self, client
    ):
        """A key replayed after its reservation settled is still the
        same logical call: it returns the settled admission (200, no
        new hold) rather than minting a fresh reservation or
        re-charging."""
        adm = _admit(client, key="call-1", reserve="0.02").json()
        s = _settle(client, adm["admission_id"], usd="0.01")
        assert s.status_code == 200

        r = _admit(client, key="call-1", reserve="0.02")
        assert r.status_code == 200, r.text
        assert r.headers.get("idempotent-replay") == "true"
        body = r.json()
        assert body["admission_id"] == adm["admission_id"]
        # the closed hold is not resurrected: nothing newly reserved
        assert body["reserved_usd"] == "0"
        view = _view(client, "erun-a")
        assert view["spent_usd"] == "0.01"
        assert view["reserved_usd"] == "0"

    def test_replay_after_settle_with_drifted_params_still_conflicts(
        self, client
    ):
        """The 409 conflict check is status-agnostic: a settled row's
        key replayed with a different reserve_usd is a caller conflict,
        not a silent re-bind onto a closed reservation."""
        adm = _admit(client, key="call-1", reserve="0.02").json()
        _settle(client, adm["admission_id"], usd="0.01")
        r = _admit(client, key="call-1", reserve="0.05")
        assert r.status_code == 409
        assert (
            r.json()["detail"]["error"] == "idempotency_payload_mismatch"
        )
        view = _view(client, "erun-a")
        assert view["spent_usd"] == "0.01"
        assert view["reserved_usd"] == "0"


# --- (b) cross-run key reuse never borrows ----------------------------


class TestCrossRunKeyReuse:
    def test_cross_run_reuse_mints_distinct_admission(self, client):
        """Same key + different run = a DIFFERENT logical call, not a
        replay: 201 (no Idempotent-Replay marker), a distinct
        admission_id, and its own hold on its own run's books."""
        r1 = _admit(client, erun="erun-a", key="call-1", reserve="0.02")
        assert r1.status_code == 201
        r2 = _admit(client, erun="erun-b", key="call-1", reserve="0.03")
        assert r2.status_code == 201, r2.text
        assert r2.headers.get("idempotent-replay") is None
        assert r2.json()["admission_id"] != r1.json()["admission_id"]
        assert _view(client, "erun-a")["reserved_usd"] == "0.02"
        assert _view(client, "erun-b")["reserved_usd"] == "0.03"

    def test_cross_run_reuse_denied_by_second_runs_own_cap(self, client):
        """The reused key must not borrow run A's pending reservation:
        run B faces its own deny-before-call precheck. A pinned cap of
        0.01 with a 0.005 hold cannot cover a 0.02 reserve -> 402, and
        run A's books are untouched."""
        r1 = _admit(client, erun="erun-a", cap="0.10", reserve="0.02",
                    key="call-1")
        assert r1.status_code == 201
        b0 = _admit(client, erun="erun-b", cap="0.01", reserve="0.005")
        assert b0.status_code == 201
        r2 = _admit(client, erun="erun-b", cap="0.01", reserve="0.02",
                    key="call-1")
        assert r2.status_code == 402, r2.text
        assert r2.json()["detail"]["error"] == "budget_exceeded"
        assert _view(client, "erun-a")["reserved_usd"] == "0.02"
        assert _view(client, "erun-b")["reserved_usd"] == "0.005"

    def test_cross_run_reuse_conflicts_with_second_runs_pinned_cap(
        self, client
    ):
        """Key reuse never relaxes the target run's account: run B has
        0.05 pinned; declaring 0.10 under run A's key still hits
        cap_mismatch on run B's books."""
        _admit(client, erun="erun-a", cap="0.10", reserve="0.02",
               key="call-1")
        _admit(client, erun="erun-b", cap="0.05", reserve="0.01")
        r = _admit(client, erun="erun-b", cap="0.10", reserve="0.01",
                   key="call-1")
        assert r.status_code == 409
        detail = r.json()["detail"]
        assert detail["error"] == "cap_mismatch"
        assert detail["cap_usd"] == "0.05"

    def test_cross_run_reuse_after_first_run_settled_is_independent(
        self, client
    ):
        """Even a fully closed first run cannot export its key: the
        settled charge stays on run A's ledger and run B's same-key
        call is its own fresh admission with its own hold."""
        r1 = _admit(client, erun="erun-a", key="call-1", reserve="0.02")
        _settle(client, r1.json()["admission_id"], usd="0.01")
        r2 = _admit(client, erun="erun-b", key="call-1", reserve="0.04")
        assert r2.status_code == 201, r2.text
        assert r2.json()["admission_id"] != r1.json()["admission_id"]
        assert _view(client, "erun-a")["spent_usd"] == "0.01"
        assert _view(client, "erun-a")["reserved_usd"] == "0"
        assert _view(client, "erun-b")["reserved_usd"] == "0.04"


# --- (c) settle after release never double-charges --------------------


class TestSettleAfterRelease:
    def test_settle_after_release_denied_and_charges_nothing(self, client):
        """Released = closed uncharged: a late settle is 409 and
        writes nothing — the books show no spend, no reservation."""
        adm = _admit(client, reserve="0.02").json()
        rel = _release(client, adm["admission_id"])
        assert rel.status_code == 200
        r = _settle(client, adm["admission_id"], usd="0.02")
        assert r.status_code == 409
        view = _view(client, "erun-a")
        assert view["spent_usd"] == "0"
        assert view["reserved_usd"] == "0"

    def test_release_revive_settle_charges_exactly_once(self, client):
        """The retried-call path end to end: admit -> (attempt fails)
        release -> stale settle denied (no charge) -> retry re-admits
        the same key (revive, same row) -> settle -> settle replay.
        Net ledger effect: exactly one charge."""
        r1 = _admit(client, key="call-1", reserve="0.02")
        adm_id = r1.json()["admission_id"]
        _release(client, adm_id)
        stale = _settle(client, adm_id, usd="0.99")
        assert stale.status_code == 409
        assert _view(client, "erun-a")["spent_usd"] == "0"

        r2 = _admit(client, key="call-1", reserve="0.02")
        assert r2.status_code == 201
        assert r2.json()["admission_id"] == adm_id  # revived in place

        s1 = _settle(client, adm_id, usd="0.015")
        assert s1.status_code == 200
        # a settle replay carrying a DIFFERENT usd must not append a
        # second ledger row — the recorded charge is authoritative
        # (first-write-wins is the endpoint's published idempotency
        # semantic: settle replays return the recorded charge)
        s2 = _settle(client, adm_id, usd="0.50")
        assert s2.status_code == 200
        assert s2.json()["replayed"] is True
        assert s2.json()["charged_usd"] == "0.015"
        view = _view(client, "erun-a")
        assert view["spent_usd"] == "0.015"
        assert view["reserved_usd"] == "0"


# --- (d) concurrent admissions/settles on one key serialize -----------


class TestConcurrentSameKey:
    """The store serializes admit/settle under one lock — every
    assertion below is order-invariant: whatever interleaving the
    scheduler picks, one logical call = one row = one charge."""

    def _race(self, fn, n):
        barrier = threading.Barrier(n)

        def wrapped(i):
            barrier.wait()
            return fn(i)

        with concurrent.futures.ThreadPoolExecutor(max_workers=n) as ex:
            return list(ex.map(wrapped, range(n)))

    def test_threaded_same_key_admits_collapse_to_one_hold(self, store):
        """8 concurrent admits of (tenant, run, key, params): every
        caller succeeds and binds the SAME admission_id; the books
        hold exactly one reservation row for the key, not 8."""
        results = self._race(
            lambda i: store.admit_spend(
                tenant_id="tenant-a",
                execution_run_id="erun-a",
                cap_usd=Decimal("0.10"),
                reserve_usd=Decimal("0.02"),
                admission_key="call-1",
                ttl_s=300.0,
            ),
            n=8,
        )
        ids = {r["admission_id"] for r in results}
        assert len(ids) == 1
        assert sum(1 for r in results if not r["replayed"]) == 1
        view = store.budget_account_view("tenant-a", "erun-a")
        assert view["reserved_usd"] == Decimal("0.02")
        rows = store._conn.execute(
            "SELECT COUNT(*) FROM budget_admissions"
            " WHERE admission_key='call-1'"
        ).fetchone()
        assert rows[0] == 1

    def test_threaded_same_key_distinct_runs_never_cross_bind(
        self, client
    ):
        """The composite dedupe key under HTTP concurrency: the same
        Idempotency-Key fired at 4 different runs never cross-binds —
        each run gets its own admission and its own hold."""
        eruns = [f"erun-{i}" for i in range(4)]
        results = self._race(
            lambda i: _admit(
                client, erun=eruns[i], key="call-1", reserve="0.02"
            ),
            n=4,
        )
        assert all(r.status_code == 201 for r in results)
        ids = {r.json()["admission_id"] for r in results}
        assert len(ids) == 4
        for e in eruns:
            assert _view(client, e)["reserved_usd"] == "0.02"

    def test_threaded_settles_write_exactly_one_charge(self, store):
        """A settle burst on one admission is first-write-wins:
        however the threads interleave, the ledger gains exactly ONE
        row and every caller reads back that recorded charge."""
        adm = store.admit_spend(
            tenant_id="tenant-a",
            execution_run_id="erun-a",
            cap_usd=Decimal("0.10"),
            reserve_usd=Decimal("0.02"),
            admission_key="call-1",
            ttl_s=300.0,
        )
        adm_id = adm["admission_id"]
        results = self._race(
            lambda i: store.settle_admission(
                admission_id=adm_id,
                usd=Decimal("0.010") + Decimal(i) * Decimal("0.001"),
                tokens=10 + i,
                model="m",
            ),
            n=8,
        )
        charged = {r["charged_usd"] for r in results}
        assert len(charged) == 1  # all report the winning charge
        assert sum(1 for r in results if not r["replayed"]) == 1
        rows = store._conn.execute(
            "SELECT COUNT(*) FROM ledger WHERE virtual_key=?",
            (f"adm:{adm_id}",),
        ).fetchone()
        assert rows[0] == 1
        view = store.budget_account_view("tenant-a", "erun-a")
        assert view["spent_usd"] == next(iter(charged))

    def test_threaded_release_vs_settle_is_atomic_xor(self, store):
        """release vs settle on one admission is an atomic XOR: either
        the charge lands (settle wins, releases conflict) or the hold
        closes empty (release wins, settles conflict) — never both.
        The ledger matches whichever side won."""
        adm = store.admit_spend(
            tenant_id="tenant-a",
            execution_run_id="erun-a",
            cap_usd=Decimal("0.10"),
            reserve_usd=Decimal("0.02"),
            admission_key="call-1",
            ttl_s=300.0,
        )
        adm_id = adm["admission_id"]

        def attempt(i):
            try:
                if i % 2:
                    store.settle_admission(
                        admission_id=adm_id,
                        usd=Decimal("0.015"),
                        tokens=10,
                        model="m",
                    )
                    return "settled"
                store.release_admission(admission_id=adm_id)
                return "released"
            except BudgetAdmissionStateError:
                return "conflict"

        outcomes = self._race(attempt, n=4)
        settled = "settled" in outcomes
        released = "released" in outcomes
        assert settled != released  # exactly one side won
        view = store.budget_account_view("tenant-a", "erun-a")
        expected = Decimal("0.015") if settled else Decimal("0")
        assert view["spent_usd"] == expected
        assert view["reserved_usd"] == Decimal("0")


# --- (e) cap boundary: exactly-at-cap vs one-over ---------------------


class TestCapBoundary:
    def test_reserve_exactly_at_cap_admits(self, client):
        """The precheck is strict `>`: a reserve equal to the cap is
        the largest admissible hold — the boundary is inclusive."""
        r = _admit(client, cap="0.10", reserve="0.10")
        assert r.status_code == 201, r.text
        assert _view(client, "erun-a")["reserved_usd"] == "0.10"

    def test_reserve_one_over_cap_denies(self, client):
        """One quantum over the cap is a deny-before-call 402 — the
        boundary is exclusive upward, and Decimal money has no float
        slop at the edge."""
        r = _admit(client, cap="0.10", reserve="0.1000000001")
        assert r.status_code == 402, r.text
        assert r.json()["detail"]["error"] == "budget_exceeded"
        # deny-before-call rolled the whole tx back — no account
        r = client.get("/budget/accounts/erun-a", headers=H_A)
        assert r.status_code == 404

    def test_reserve_exactly_at_remaining_headroom_admits(self, client):
        """Headroom is spend-aware: with 0.06 settled against a 0.10
        cap, a reserve of exactly the remaining 0.04 still admits."""
        adm = _admit(client, cap="0.10", reserve="0.06").json()
        _settle(client, adm["admission_id"], usd="0.06")
        r = _admit(client, cap="0.10", reserve="0.04")
        assert r.status_code == 201, r.text
        view = _view(client, "erun-a")
        assert view["spent_usd"] == "0.06"
        assert view["reserved_usd"] == "0.04"

    def test_reserve_one_over_remaining_headroom_denies(self, client):
        adm = _admit(client, cap="0.10", reserve="0.06").json()
        _settle(client, adm["admission_id"], usd="0.06")
        r = _admit(client, cap="0.10", reserve="0.0401")
        assert r.status_code == 402
        assert _view(client, "erun-a")["reserved_usd"] == "0"

    def test_pending_hold_shrinks_headroom_exactly(self, client):
        """Pending reservations consume headroom at the boundary too:
        cap 0.10 with an open 0.06 hold -> a second reserve of exactly
        0.04 admits while anything more denies — in-flight money
        counts, not just settled spend."""
        r1 = _admit(client, cap="0.10", reserve="0.06")
        assert r1.status_code == 201
        r2 = _admit(client, cap="0.10", reserve="0.04")
        assert r2.status_code == 201, r2.text
        # the two holds now pin the whole cap — zero headroom left
        r3 = _admit(client, cap="0.10", reserve="0.0001")
        assert r3.status_code == 402

    def test_settle_landing_exactly_on_cap_is_not_overshoot(
        self, client
    ):
        """Overshoot is `spent > cap`, not `>=`: a metered charge that
        brings spent exactly to the pinned cap is on-limit, and the
        next admission correctly sees zero headroom."""
        adm = _admit(client, cap="0.05", reserve="0.05").json()
        r = _settle(client, adm["admission_id"], usd="0.05")
        assert r.status_code == 200
        assert r.json()["overshoot"] is False
        assert r.json()["spent_usd"] == "0.05"
        assert (
            _admit(client, cap="0.05", reserve="0.0001").status_code
            == 402
        )

    def test_settle_one_over_cap_flags_overshoot(self, client):
        """The mirror edge: a metered charge one unit past the cap is
        recorded truthfully AND flagged — bounded-overshoot reporting
        holds at the boundary, not just in the large."""
        adm = _admit(client, cap="0.05", reserve="0.04").json()
        r = _settle(client, adm["admission_id"], usd="0.0501")
        assert r.status_code == 200
        assert r.json()["overshoot"] is True
        assert r.json()["spent_usd"] == "0.0501"
