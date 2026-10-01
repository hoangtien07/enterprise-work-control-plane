"""Invariants 2 & 5: capability gateway fails closed; writes keyed-serialized."""

import threading
import time

import pytest

from ewcp.kernel.errors import CapabilityDenied
from ewcp.kernel.gateway import CapabilityGateway, CapabilityGrant, KeyedWriteLocks


def _grant(scopes, ttl=60):
    return CapabilityGrant(scopes=frozenset(scopes), expires_at=time.time() + ttl)


def test_no_grant_denies_everything():
    with pytest.raises(CapabilityDenied):
        CapabilityGateway().check(None, "write", "invoice/INV-1")


def test_grant_allows_only_scoped_action():
    gw = CapabilityGateway()
    grant = _grant({("write", "invoice/INV-1")})
    gw.check(grant, "write", "invoice/INV-1")  # allowed
    with pytest.raises(CapabilityDenied):
        gw.check(grant, "read", "invoice/INV-1")  # verb not granted
    with pytest.raises(CapabilityDenied):
        gw.check(grant, "write", "invoice/INV-2")  # resource not granted


def test_pattern_scope_matches():
    gw = CapabilityGateway()
    grant = _grant({("write", "invoice/*")})
    gw.check(grant, "write", "invoice/INV-9")


def test_expired_grant_denies():
    grant = _grant({("write", "x")}, ttl=-1)
    with pytest.raises(CapabilityDenied):
        CapabilityGateway().check(grant, "write", "x")


def test_check_error_fails_closed():
    class BadGrant:
        def allows(self, v, r):
            raise RuntimeError("boom")
    with pytest.raises(CapabilityDenied):
        CapabilityGateway().check(BadGrant(), "write", "x")


def test_keyed_locks_distinct_per_key_shared_within_key():
    locks = KeyedWriteLocks()
    assert locks.lock_for("invoice/1") is locks.lock_for("invoice/1")
    assert locks.lock_for("invoice/1") is not locks.lock_for("invoice/2")


def test_writes_serialize_within_key_parallel_across_keys():
    locks = KeyedWriteLocks()
    order = []

    def writer(key, label, delay):
        with locks.lock_for(key):
            order.append(f"{label}:start")
            time.sleep(delay)
            order.append(f"{label}:end")

    t1 = threading.Thread(target=writer, args=("a", "A", 0.05))
    t2 = threading.Thread(target=writer, args=("a", "B", 0.0))
    t3 = threading.Thread(target=writer, args=("b", "C", 0.0))
    t1.start(); t2.start(); t3.start()
    t1.join(); t2.join(); t3.join()

    a_start = order.index("A:start")
    a_end = order.index("A:end")
    # B (same key) cannot interleave inside A's critical section
    assert order.index("B:start") > a_end
    # C (different key) ran in parallel — started before A finished
    assert order.index("C:start") < a_end
    assert a_start < a_end
