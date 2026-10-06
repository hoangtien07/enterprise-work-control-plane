"""ModelBroker — per-WorkRun virtual keys over the LLMGateway (M-EA3).

Invariant 7: every paid model call in the general lane passes the
gateway under a WorkRun-bound virtual key — the adapter never sees a
provider credential, the broker resolves key -> BudgetGuard, and the
guard denies at cap BEFORE the provider client is invoked. Sessions
re-seed spent spend from the durable ledger so a broker restart cannot
reset a run's cap.
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from ewcp.kernel.errors import BudgetExceeded, KernelError
from ewcp.kernel.models import SpendEntry
from ewcp.kernel.persistence import SqliteStore
from ewcp.runtime.model_broker import (
    ModelBroker,
    get_broker,
    set_broker,
)


class _FakeClient:
    """ModelClient stub — records calls, returns metered usage."""

    def __init__(self, total_tokens: int = 100) -> None:
        self.calls: list[dict] = []
        self.total_tokens = total_tokens

    def complete(self, model, messages, **kwargs):
        self.calls.append({"model": model, "messages": messages, **kwargs})
        return {
            "text": "ok",
            "usage": {"total_tokens": self.total_tokens},
        }


def _broker(
    store=None,
    cap: str = "0.10",
    price_mtok: str = "0.4",
    tokens: int = 100,
    max_out: int = 512,
):
    client = _FakeClient(total_tokens=tokens)
    broker = ModelBroker(
        client=client,
        price_per_mtok_usd=Decimal(price_mtok),
        cap_usd=Decimal(cap),
        max_output_tokens=max_out,
        store=store,
    )
    return broker, client


class TestSessions:
    def test_mints_opaque_key_idempotent_per_run(self):
        broker, _ = _broker()
        k1 = broker.open_session("wr-1", tenant_id="demo")
        assert isinstance(k1, str) and k1 and k1 != "wr-1"
        assert broker.open_session("wr-1", tenant_id="demo") == k1  # same run, same key
        assert broker.open_session("wr-2", tenant_id="demo") != k1  # different run, new key

    def test_unknown_key_denied(self):
        broker, _ = _broker()
        with pytest.raises(KernelError):
            broker.complete(
                virtual_key="vk-forged",
                workrun_id="wr-1",
                model="m",
                messages=[{"role": "user", "content": "hi"}],
            )

    def test_key_bound_to_its_run(self):
        broker, _ = _broker()
        key = broker.open_session("wr-1", tenant_id="demo")
        with pytest.raises(KernelError):
            broker.complete(
                virtual_key=key,
                workrun_id="wr-2",  # key minted for wr-1
                model="m",
                messages=[{"role": "user", "content": "hi"}],
            )


class TestGovernedComplete:
    def test_routes_through_gateway_records_spend_with_key(
        self, tmp_path
    ):
        store = SqliteStore(tmp_path / "s.db")
        broker, client = _broker(store=store)
        key = broker.open_session("wr-1", tenant_id="demo")
        resp = broker.complete(
            virtual_key=key,
            workrun_id="wr-1",
            model="gemini-3.1-flash-lite",
            messages=[{"role": "user", "content": "hi"}],
            tools=[{"name": "read_file", "description": "d"}],
            tool_choice="any",
        )
        assert resp["text"] == "ok"
        call = client.calls[0]
        # gateway forwarded the call with the tool surface intact
        assert call["tools"] == [{"name": "read_file", "description": "d"}]
        assert call["tool_choice"] == "any"
        assert call["max_output_tokens"] == 512  # broker bound applied
        ledger = store.load_ledger("wr-1")
        assert len(ledger) == 1
        entry = ledger[0]
        assert entry.model == "gemini-3.1-flash-lite"
        assert entry.tokens == 100
        assert entry.virtual_key == key
        assert entry.usd == Decimal("100") * Decimal("0.4") / Decimal(1e6)

    def test_caller_bound_wins_over_broker_default(self, tmp_path):
        broker, client = _broker()
        key = broker.open_session("wr-1", tenant_id="demo")
        broker.complete(
            virtual_key=key,
            workrun_id="wr-1",
            model="m",
            messages=[{"role": "user", "content": "hi"}],
            max_output_tokens=8,
        )
        assert client.calls[0]["max_output_tokens"] == 8

    def test_over_cap_denies_before_provider_call(self, tmp_path):
        store = SqliteStore(tmp_path / "s.db")
        # cap smaller than the reservation price: est(1) + max_out(512)
        # tokens * 0.4/mtok ≈ $0.000205 — a $0.0001 cap can never admit
        broker, client = _broker(
            store=store, cap="0.0001", price_mtok="0.4", max_out=512
        )
        key = broker.open_session("wr-1", tenant_id="demo")
        with pytest.raises(BudgetExceeded):
            broker.complete(
                virtual_key=key,
                workrun_id="wr-1",
                model="m",
                messages=[{"role": "user", "content": "hi"}],
            )
        assert client.calls == []  # denied BEFORE the provider call
        assert store.load_ledger("wr-1") == []

    def test_spent_budget_denies_second_call(self, tmp_path):
        store = SqliteStore(tmp_path / "s.db")
        # cap admits exactly one call at this metering
        broker, client = _broker(
            store=store,
            cap="0.00004",
            price_mtok="0.4",
            tokens=100,
            max_out=1,
        )
        key = broker.open_session("wr-1", tenant_id="demo")
        broker.complete(
            virtual_key=key,
            workrun_id="wr-1",
            model="m",
            messages=[{"role": "user", "content": "hi"}],
        )
        assert len(client.calls) == 1
        with pytest.raises(BudgetExceeded):
            broker.complete(
                virtual_key=key,
                workrun_id="wr-1",
                model="m",
                messages=[{"role": "user", "content": "hi"}],
            )
        assert len(client.calls) == 1  # still denied before the call
        assert len(store.load_ledger("wr-1")) == 1  # only the real spend

    def test_spend_reloaded_from_ledger_on_new_session(self, tmp_path):
        """A broker restart re-seeds the guard from the durable ledger —
        a run's cap is not reset by losing in-memory state."""
        store = SqliteStore(tmp_path / "s.db")
        store.save_spend(
            SpendEntry(
                workrun_id="wr-1",
                model="m",
                tokens=50,
                usd=Decimal("0.05"),
            )
        )
        broker, client = _broker(
            store=store, cap="0.05005", price_mtok="0.4", max_out=512
        )
        key = broker.open_session("wr-1", tenant_id="demo")
        # the reloaded $0.05 leaves $0.00005 headroom — one metered
        # 100-token call ($0.00004) fits; the next call's reservation
        # (est 1 + 100 out = 101 tok ≈ $0.0000404) overflows -> denied
        # BEFORE the provider client is touched
        broker.complete(
            virtual_key=key,
            workrun_id="wr-1",
            model="m",
            messages=[{"role": "user", "content": "hi"}],
            max_output_tokens=1,
        )
        with pytest.raises(BudgetExceeded):
            broker.complete(
                virtual_key=key,
                workrun_id="wr-1",
                model="m",
                messages=[{"role": "user", "content": "hi"}],
                max_output_tokens=100,
            )
        assert len(client.calls) == 1

    def test_close_session_invalidates_key(self):
        broker, _ = _broker()
        key = broker.open_session("wr-1", tenant_id="demo")
        broker.close_session("wr-1")
        with pytest.raises(KernelError):
            broker.complete(
                virtual_key=key,
                workrun_id="wr-1",
                model="m",
                messages=[{"role": "user", "content": "hi"}],
            )
        # a fresh session mints a new key — the old one stays dead
        assert broker.open_session("wr-1", tenant_id="demo") != key


class TestRegistry:
    def test_process_registry_roundtrip(self):
        broker, _ = _broker()
        set_broker(broker)
        try:
            assert get_broker() is broker
        finally:
            set_broker(None)
        assert get_broker() is None
