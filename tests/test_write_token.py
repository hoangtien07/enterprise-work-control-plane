"""Inert write-token mint plumbing — design §1–§3 of
docs/program/ERP_WRITE_GUARD_DESIGN.md (PR #148).

Scope discipline (S1 of the §5 rollout): this module is NOT wired into
`execute_governed_write` or any API surface. The mint exists only as an
internal helper behind an explicit `allow_mint` capability flag; the
enforcement recompute lives ERP-side. What these tests pin is the
contract both sides must satisfy byte-for-byte:

- canonical form v1 (`erp_doc_hash`) — §1.1 allowlist + normalization,
  including the worked test vector the doc ships;
- token shape `v1.<key_id>.<nonce>.<expires_at>.<hmac64>` — §2.5;
- claims = {v, key_id, workrun_id, action, doctype, docname,
  idempotency_key, payload_hash, erp_doc_hash, site_id, tenant_id,
  nonce, expires_at}, signed over canonical_json — §2.5/§3.2;
- expiry cap `min(now + ttl, pa.expires_at)` — §1.4(i);
- fail-closed defaults — mint disabled unless explicitly permitted.
"""

from __future__ import annotations

import hashlib
import hmac
import re

import pytest

from ewcp.kernel import write_token
from ewcp.kernel.write_token import (
    TOKEN_VERSION,
    WRITE_TOKEN_TTL_S,
    InMemoryTokenRegistry,
    WriteTokenConsumed,
    WriteTokenError,
    WriteTokenMintDisabled,
)

KEYRING = {"k-alpha-1": "aa" * 32, "k-alpha-2": "bb" * 32}
SITE_ID = "ewcp-dev.localhost"
NOW = 1_760_000_000.0


def _pa(**overrides):
    """A minimal valid ProposedAction payload for `erp.draft_po` —
    decimal strings on the wire per proposed_action.py:135-139."""
    pa = {
        "version": "1",
        "action_type": "erp.draft_po",
        "capability_id": "cap-erp-write",
        "method": "create_draft_po",
        "tenant_id": "tenant-a",
        "company": "Company A",
        "supplier": "Supplier A",
        "items": [
            {
                "item_code": "ITEM-001",
                "qty": "10",
                "rate": "250000",
                "uom": "Nos",
                "schedule_date": "2026-10-10",
                "warehouse": "Stores - A",
            }
        ],
        "currency": "VND",
        "conversion_rate": "1",
        "transaction_date": "2026-10-10",
        "source_refs": {"workrun_id": "wr-1"},
        "requester": "user:founder@tenant:tenant-a",
        "permission_policy": "strict",
        "idempotency_key": "idem-abc",
        "expires_at": NOW + 24 * 3600,
        "payload_hash": "0" * 64,
    }
    pa.update(overrides)
    return pa


def _mint(pa=None, **kw):
    args = dict(
        workrun_id="wr-1",
        action="create",
        doctype="Purchase Order",
        keyring=KEYRING,
        key_id="k-alpha-1",
        ttl_s=WRITE_TOKEN_TTL_S,
        now=NOW,
        site_id=SITE_ID,
        tenant_id="tenant-a",
        allow_mint=True,
    )
    args.update(kw)
    return write_token.mint_write_token(pa or _pa(), **args)


def _verify(minted, claims=None, **kw):
    args = dict(keyring=KEYRING, now=NOW + 1)
    args.update(kw)
    return write_token.verify_write_token(
        minted.token, claims if claims is not None else minted.claims, **args
    )


# --- canonical form v1 (§1.1) ------------------------------------------


def test_erp_doc_hash_matches_design_vector():
    """The §1.1 worked vector — kernel projection must equal the digest
    the design doc computed and the ERP-side guard will recompute."""
    assert (
        write_token.erp_doc_hash_v1(_pa())
        == "a1b3256cb588759d46c286dffba86f023c5d763b8a05e008841eee2d1dd593ea"
    )


def test_erp_doc_hash_deterministic_under_key_order():
    pa = _pa()
    scrambled = dict(reversed(list(pa.items())))
    scrambled["items"] = [
        dict(reversed(list(i.items()))) for i in pa["items"]
    ]
    assert write_token.erp_doc_hash_v1(pa) == write_token.erp_doc_hash_v1(
        scrambled
    )


def test_decimal_normalization_converges():
    """'10', 10.0, '10.00' → '10'; 0.5 → '0.5' — wire strings and stored
    floats land on the same digest (§1.1 normalization)."""
    base = write_token.erp_doc_hash_v1(_pa())
    for variant in ("10.0", 10.0, "10.00", 10):
        pa = _pa(items=[{**_pa()["items"][0], "qty": variant}])
        assert write_token.erp_doc_hash_v1(pa) == base
    pa = _pa(
        items=[{**_pa()["items"][0], "rate": "250000.5", "qty": "0.5"}]
    )
    assert write_token.erp_doc_hash_v1(pa) != base


def test_erp_doc_hash_covers_every_business_field():
    """Changing any covered field must change the digest — the §0.4 hole
    is closed only if supplier/company/items/uom/warehouse/
    conversion_rate/transaction_date are all bound."""
    base = write_token.erp_doc_hash_v1(_pa())
    mutations = [
        {"supplier": "Supplier B"},
        {"company": "Company B"},
        {"currency": "USD"},
        {"conversion_rate": "2"},
        {"transaction_date": "2026-10-11"},
        {"items": [{**_pa()["items"][0], "qty": "11"}]},
        {"items": [{**_pa()["items"][0], "uom": "Kg"}]},
        {"items": [{**_pa()["items"][0], "warehouse": "Stores - B"}]},
        {"items": [{**_pa()["items"][0], "item_code": "ITEM-002"}]},
        {"items": [{**_pa()["items"][0], "schedule_date": "2026-10-11"}]},
    ]
    for m in mutations:
        assert write_token.erp_doc_hash_v1(_pa(**m)) != base, m


def test_uncovered_fields_do_not_move_the_hash():
    """Bookkeeping keys never enter the digest — only the §1.1
    projection counts."""
    base = write_token.erp_doc_hash_v1(_pa())
    for m in (
        {"payload_hash": "f" * 64},
        {"idempotency_key": "idem-other"},
        {"source_refs": {"workrun_id": "wr-9"}},
        {"tenant_id": "tenant-b"},
        {"requester": "user:x@tenant:tenant-b"},
    ):
        assert write_token.erp_doc_hash_v1(_pa(**m)) == base, m


def test_required_explicit_fields_rejected_when_absent():
    """§1.2: conversion_rate/uom/warehouse are REQUIRED-explicit — a
    payload relying on ERP-side derivation cannot be bound."""
    pa = _pa()
    del pa["conversion_rate"]
    with pytest.raises(WriteTokenError):
        write_token.erp_doc_hash_v1(pa)
    for field in ("uom", "warehouse"):
        item = dict(_pa()["items"][0])
        del item[field]
        with pytest.raises(WriteTokenError):
            write_token.erp_doc_hash_v1(_pa(items=[item]))


def test_schedule_date_normalizes_to_transaction_date():
    """§1.1: absent schedule_date normalizes to transaction_date — the
    bridge default (write.py:280)."""
    item = dict(_pa()["items"][0])
    del item["schedule_date"]
    assert write_token.erp_doc_hash_v1(
        _pa(items=[item])
    ) == write_token.erp_doc_hash_v1(_pa())


def test_item_order_is_semantic():
    items = [
        dict(_pa()["items"][0]),
        {
            "item_code": "ITEM-002",
            "qty": "1",
            "rate": "5",
            "uom": "Nos",
            "schedule_date": "2026-10-10",
            "warehouse": "Stores - A",
        },
    ]
    assert write_token.erp_doc_hash_v1(
        _pa(items=items)
    ) != write_token.erp_doc_hash_v1(_pa(items=list(reversed(items))))


# --- token format + signature (§2.5) ------------------------------------

_TOKEN_RE = re.compile(r"^v1\.[^.\s]+\.[0-9a-f]{32}\.\d+\.[0-9a-f]{64}$")


def test_token_format():
    minted = _mint()
    assert _TOKEN_RE.match(minted.token), minted.token
    _, key_id, nonce, exp, mac = minted.token.split(".")
    assert key_id == "k-alpha-1"
    assert int(exp) == int(NOW + WRITE_TOKEN_TTL_S)


def test_verify_round_trip():
    minted = _mint()
    verified = _verify(minted)
    assert verified["v"] == TOKEN_VERSION
    assert verified["workrun_id"] == "wr-1"
    assert verified["action"] == "create"
    assert verified["doctype"] == "Purchase Order"
    assert verified["docname"] == ""
    assert verified["idempotency_key"] == "idem-abc"
    assert verified["payload_hash"] == "0" * 64
    assert verified["erp_doc_hash"] == write_token.erp_doc_hash_v1(_pa())
    assert verified["site_id"] == SITE_ID
    assert verified["tenant_id"] == "tenant-a"


def test_signature_covers_every_claim():
    """The HMAC binds the full §2.5 claim set — including site_id/
    tenant_id the prompt's shorthand omitted (doc §2.5 is normative)."""
    minted = _mint()
    recomputed = hmac.new(
        bytes.fromhex(KEYRING["k-alpha-1"]),
        write_token.canonical_json(minted.claims).encode(),
        hashlib.sha256,
    ).hexdigest()
    assert minted.token.endswith(recomputed)


def test_wrong_key_rejected():
    minted = _mint()
    with pytest.raises(WriteTokenError) as e:
        _verify(minted, keyring={"k-alpha-1": "cc" * 32})
    assert e.value.code == "ewcp_write_token_invalid"


def test_unknown_key_id_rejected():
    minted = _mint(key_id="k-alpha-2")
    with pytest.raises(WriteTokenError) as e:
        _verify(minted, keyring={"k-alpha-1": "aa" * 32})
    assert e.value.code == "ewcp_write_token_invalid"


def test_unconfigured_keyring_fail_closed():
    minted = _mint()
    with pytest.raises(WriteTokenError) as e:
        _verify(minted, keyring={})
    assert e.value.code == "ewcp_write_guard_unconfigured"


def test_expired_token_rejected():
    minted = _mint()
    with pytest.raises(WriteTokenError) as e:
        _verify(minted, now=NOW + WRITE_TOKEN_TTL_S + 1)
    assert e.value.code == "ewcp_write_token_expired"


def test_malformed_tokens_rejected():
    minted = _mint()
    for bad in ("", "v1", "v2.k.nonce.1." + "0" * 64, "v1.k.zz.abc.x"):
        with pytest.raises(WriteTokenError):
            write_token.verify_write_token(
                bad, minted.claims, keyring=KEYRING, now=NOW + 1
            )


def test_tampered_token_rejected():
    minted = _mint()
    parts = minted.token.split(".")
    parts[4] = ("0" if parts[4][0] != "0" else "1") + parts[4][1:]
    with pytest.raises(WriteTokenError):
        write_token.verify_write_token(
            ".".join(parts), minted.claims, keyring=KEYRING, now=NOW + 1
        )


def test_tampered_claims_rejected():
    """Presented claims are MAC-covered — editing any signed field fails
    verification before any doc-binding check runs."""
    minted = _mint()
    for field in (
        "workrun_id",
        "action",
        "doctype",
        "idempotency_key",
        "payload_hash",
        "erp_doc_hash",
        "site_id",
        "tenant_id",
    ):
        bad = dict(minted.claims)
        bad[field] = "forged"
        with pytest.raises(WriteTokenError):
            _verify(minted, claims=bad)


def test_claims_bearer_inconsistency_rejected():
    """A claims blob that doesn't match its own bearer (different
    nonce) is invalid — not merely mismatched."""
    minted = _mint()
    other = _mint()
    with pytest.raises(WriteTokenError):
        _verify(other, claims=minted.claims)


# --- mint gating + claims (§3.1-3.2) -------------------------------------


def test_mint_disabled_by_default():
    """The capability gate defaults OFF — callers must opt in
    explicitly; nothing may mint accidentally."""
    with pytest.raises(WriteTokenMintDisabled):
        write_token.mint_write_token(
            _pa(),
            workrun_id="wr-1",
            action="create",
            doctype="Purchase Order",
            keyring=KEYRING,
            key_id="k-alpha-1",
            ttl_s=60,
            now=NOW,
            site_id=SITE_ID,
            tenant_id="tenant-a",
        )


def test_expiry_capped_by_proposal():
    """§1.4(i): expires_at ≤ min(now+ttl, pa.expires_at) — a dying
    proposal kills its tokens early."""
    pa = _pa(expires_at=NOW + 10)
    minted = _mint(pa, ttl_s=WRITE_TOKEN_TTL_S)
    assert int(minted.token.split(".")[3]) == int(NOW + 10)


def test_nonce_unique_per_mint():
    assert _mint().token != _mint().token


def test_update_action_binds_docname():
    minted = _mint(action="update", docname="PO-0001")
    verified = _verify(minted)
    assert verified["action"] == "update"
    assert verified["docname"] == "PO-0001"


# --- consumed-token check stub (§2.3 surface, kernel side) ---------------


def test_registry_single_use():
    reg = InMemoryTokenRegistry()
    minted = _mint()
    sha = hashlib.sha256(minted.token.encode()).hexdigest()
    reg.consume(sha, {"workrun_id": "wr-1"})
    with pytest.raises(WriteTokenConsumed) as e:
        reg.consume(sha, {"workrun_id": "wr-1"})
    assert e.value.code == "ewcp_write_token_consumed"


def test_registry_is_consumed_lookup():
    reg = InMemoryTokenRegistry()
    minted = _mint()
    sha = hashlib.sha256(minted.token.encode()).hexdigest()
    assert reg.is_consumed(sha) is False
    reg.consume(sha, {"workrun_id": "wr-1"})
    assert reg.is_consumed(sha) is True
