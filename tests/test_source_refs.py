"""RB3a canonical source refs + pure deny helper (no RB2 allow)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from ewcp.erp_delegation import delegated_erp_call
from ewcp.kernel.models import TaskRequest
from ewcp.outcomes.erp_reads.pipeline import ErpReadsPipeline
from ewcp.outcomes.erp_reads.source_refs import (
    AP_REPORT,
    NS_DOC,
    NS_SCOPE,
    SOURCE_REF_SCHEMA,
    SourceRefConfigError,
    SourceRefDenied,
    ap_row_identities,
    build_result_refs,
    canonical_site_origin,
    doc_ref,
    parse_doc_ref,
    parse_scope_ref,
    require_source_refs,
    scope_binding,
    scope_ref,
)

SITE = "https://erp.example"
TENANT = "tenant-a"

DOC_CTX = {
    "capability": "erp_read_doc",
    "doctype": "Sales Invoice",
    "name": "ACC-SINV-2026-00001",
    "fields": ["name", "grand_total"],
    "filters": {},
    "limit": 20,
    "report": "",
    "company": "",
}

LIST_CTX = {
    "capability": "erp_read_list",
    "doctype": "Customer",
    "name": "",
    "fields": [],
    "filters": {},
    "limit": 20,
    "report": "",
    "company": "",
}


class _Store:
    """Tenant-scoped tombstone reader with the real decisive-event rule."""

    DECISIVE = {"deny_reuse", "purge_content_retain_audit", "allow_reuse"}

    def __init__(self):
        self.events: dict[tuple[str, str, str], list[dict]] = {}
        self.calls: list[tuple[str, str, str]] = []

    def add(self, tenant: str, ref: dict, disposition: str) -> None:
        key = (tenant, ref["namespace"], ref["native_id"])
        self.events.setdefault(key, []).append({"disposition": disposition})

    def source_tombstone_hit(self, tenant, namespace, native_id):
        self.calls.append((tenant, namespace, native_id))
        rows = [
            e
            for e in self.events.get((tenant, namespace, native_id), [])
            if e["disposition"] in self.DECISIVE
        ]
        return rows[-1] if rows else None


def _evidence(context, site=SITE, *, doc_ids=None, schema=SOURCE_REF_SCHEMA,
              erp_site=None, refs=None, scope=None):
    capability, target, params = scope_binding(context)
    ids = doc_ids
    if ids is None:
        ids = [context["name"]] if capability == "erp_read_doc" else []
    if refs is None:
        refs = [doc_ref(site, target, name) for name in ids]
    if scope is None:
        scope = scope_ref(site, capability, target, params)
    return {
        "capability": capability,
        "doctype": target,
        "source_doc_ids": ids,
        "source_ref_schema": schema,
        "erp_site_id": erp_site if erp_site is not None else site,
        "source_refs": refs,
        "source_scope_ref": scope,
    }


def _check(context, evidence, store=None, *, site=SITE, tenant=TENANT):
    require_source_refs(
        tenant_id=tenant,
        context=context,
        attempt_bindings=[(evidence, {})],
        expected_site=site,
        store=store or _Store(),
    )


# -- C1: canonical encoding / strict decode ----------------------------------


def test_doc_ref_canonical_roundtrip():
    ref = doc_ref(SITE, "Sales Invoice", "A/1 %")
    assert ref == {
        "namespace": NS_DOC,
        "native_id": "v1:https%3A%2F%2Ferp.example:Sales%20Invoice:A%2F1%20%25",
    }
    assert parse_doc_ref(ref["native_id"]) == (SITE, "Sales Invoice", "A/1 %")


@pytest.mark.parametrize(
    "native_id",
    [
        "v1:https%3a%2f%2ferp.example:Sales%20Invoice:X",  # lowercase escapes
        "v1:https%3A%2F%2Ferp.example:Sales%20Invoice:%41",  # alternate A
        "v1:https%3A%2F%2Ferp.example:Sales%20Invoice:%ZZ",  # bad percent
        "v1:https%3A%2F%2Ferp.example:Sales%20Invoice:%2",  # short percent
        "v1:https%3A%2F%2Ferp.example:Sales%20Invoice:%FF",  # invalid UTF-8
        "v1:https%3A%2F%2Ferp.example:Sales%20Invoice:%C0%AF",  # overlong
        "v1:https%3A%2F%2Ferp.example::X",  # empty doctype
        "v1:https%3A%2F%2Ferp.example:Sales%20Invoice",  # wrong arity
        "v2:https%3A%2F%2Ferp.example:Sales%20Invoice:X",  # wrong version
        "v1:https://erp.example:Sales Invoice:X",  # raw separators
        None,
        123,
    ],
)
def test_parse_doc_ref_rejects_noncanonical(native_id):
    assert parse_doc_ref(native_id) is None


def test_scope_ref_digest_is_lowercase_32_hex_and_roundtrips():
    _, target, params = scope_binding(DOC_CTX)
    ref = scope_ref(SITE, "erp_read_doc", target, params)
    assert ref["namespace"] == NS_SCOPE
    parsed = parse_scope_ref(ref["native_id"])
    assert parsed is not None
    site, parsed_target, digest = parsed
    assert site == SITE
    assert parsed_target == target
    assert re.fullmatch(r"[0-9a-f]{32}", digest)
    assert digest in ref["native_id"]


@pytest.mark.parametrize("digest", ["A" * 32, "a" * 31, "a" * 33, "g" * 32])
def test_parse_scope_ref_rejects_bad_digest(digest):
    native = f"v1:https%3A%2F%2Ferp.example:Sales%20Invoice:{digest}"
    assert parse_scope_ref(native) is None


def test_parse_scope_ref_rejects_alternate_escape_and_invalid_utf8():
    _, target, params = scope_binding(DOC_CTX)
    ref = scope_ref(SITE, "erp_read_doc", target, params)
    assert parse_scope_ref(ref["native_id"].replace("%3A", "%3a")) is None
    assert parse_scope_ref(
        ref["native_id"].replace("Sales%20Invoice", "Sales+Invoice")
    ) is None
    bad = ref["native_id"].replace("https%3A", "%FF")
    assert parse_scope_ref(bad) is None


def test_build_result_refs_empty_list_is_scope_only():
    _, target, params = scope_binding(LIST_CTX)
    block = build_result_refs(SITE, "erp_read_list", target, [], params)
    assert block["source_ref_schema"] == SOURCE_REF_SCHEMA
    assert block["erp_site_id"] == SITE
    assert block["source_refs"] == []
    assert block["source_scope_ref"]["namespace"] == NS_SCOPE
    assert parse_scope_ref(block["source_scope_ref"]["native_id"]) is not None


# -- C2: immutable delegated request_base only -------------------------------


def test_canonical_site_origin_requires_delegated_context(monkeypatch):
    monkeypatch.setenv("EWCP_ERP_BASE_URL", SITE)
    with pytest.raises(SourceRefConfigError):
        canonical_site_origin()


def test_canonical_site_origin_uses_context_snapshot():
    with delegated_erp_call(request_base=SITE):
        assert canonical_site_origin() == SITE


@pytest.mark.parametrize(
    "base",
    [
        "https://erp.example/",
        "https://erp.example/erp",
        "HTTPS://ERP.EXAMPLE",
        "not-a-url",
    ],
)
def test_canonical_site_origin_rejects_noncanonical_base(base):
    with delegated_erp_call(request_base=base):
        with pytest.raises(SourceRefConfigError):
            canonical_site_origin()


# -- C3: full scope reconstruction -------------------------------------------


@pytest.mark.parametrize(
    "ctx",
    [
        DOC_CTX,
        LIST_CTX,
        {**DOC_CTX, "fields": "name,grand_total", "filters": '{"a":1}', "limit": "42"},
        {**DOC_CTX, "report": "Accounts Receivable", "company": "EWCP Co"},
        {"capability": "erp_read_list", "doctype": "Customer"},
    ],
)
def test_scope_binding_matches_pipeline(ctx):
    pipeline = ErpReadsPipeline(
        task=TaskRequest(intent="erp read", context=dict(ctx)),
        run_input=Path("in"),
        out_parent=Path("out"),
    )
    capability, target, params = scope_binding(ctx)
    assert capability == pipeline.capability
    assert target == (pipeline.doctype or pipeline.report or pipeline.capability)
    assert params == {
        "name": pipeline.name,
        "fields": pipeline.fields,
        "filters": pipeline.filters,
        "limit": pipeline.limit,
        "report": pipeline.report,
        "company": pipeline.company,
    }


@pytest.mark.parametrize(
    "mutation",
    [
        {"limit": 21},
        {"fields": ["name", "grand_total", "extra"]},
        {"filters": {"a": 1}},
        {"company": "EWCP Co"},
        {"report": "Accounts Receivable"},
        {"capability": "erp_read_list"},
        {"doctype": "Customer"},
        {"name": "OTHER"},
    ],
)
def test_changed_context_denies_full_scope(mutation):
    evidence = _evidence(DOC_CTX)
    changed = {**DOC_CTX, **mutation}
    with pytest.raises(SourceRefDenied):
        _check(changed, evidence)


# -- helper: positive / adversarial ------------------------------------------


def test_positive_doc_and_list_refs():
    store = _Store()
    _check(DOC_CTX, _evidence(DOC_CTX), store)
    doc_refs = [c for c in store.calls if c[1] == NS_DOC]
    assert len(doc_refs) == 1
    assert doc_refs[0][2] == doc_ref(SITE, "Sales Invoice",
                                     "ACC-SINV-2026-00001")["native_id"]

    store = _Store()
    _check(LIST_CTX, _evidence(LIST_CTX, doc_ids=["A", "B"]), store)
    assert [c[1] for c in store.calls].count(NS_DOC) == 2


def test_tenant_scoped_tombstone_semantics():
    evidence = _evidence(DOC_CTX)
    ref = evidence["source_refs"][0]

    store = _Store()
    store.add("tenant-b", ref, "deny_reuse")
    _check(DOC_CTX, evidence, store, tenant=TENANT)  # other tenant inert

    store = _Store()
    store.add(TENANT, ref, "deny_reuse")
    with pytest.raises(SourceRefDenied):
        _check(DOC_CTX, evidence, store)

    store.add(TENANT, ref, "hold")  # hold never lifts a standing deny
    with pytest.raises(SourceRefDenied):
        _check(DOC_CTX, evidence, store)

    store.add(TENANT, ref, "allow_reuse")
    _check(DOC_CTX, evidence, store)  # latest decisive allow lifts


def test_list_row_and_scope_tombstones_deny_whole_result():
    evidence = _evidence(LIST_CTX, doc_ids=["A", "B"])
    row_b = evidence["source_refs"][1]

    store = _Store()
    store.add(TENANT, row_b, "deny_reuse")
    with pytest.raises(SourceRefDenied):
        _check(LIST_CTX, evidence, store)

    store = _Store()
    store.add(TENANT, evidence["source_scope_ref"], "purge_content_retain_audit")
    with pytest.raises(SourceRefDenied):
        _check(LIST_CTX, evidence, store)


@pytest.mark.parametrize(
    "mutate",
    [
        lambda e: {**e, "source_ref_schema": "legacy"},
        lambda e: {**e, "erp_site_id": "https://other.example"},
        lambda e: {**e, "source_doc_ids": []},
        lambda e: {**e, "source_doc_ids": ["OTHER"]},
        lambda e: {**e, "source_refs": e["source_refs"] + e["source_refs"]},
        lambda e: {**e, "source_scope_ref": {**e["source_scope_ref"],
                                             "native_id": "v1:bad"}},
    ],
)
def test_malformed_or_mismatched_evidence_denies(mutate):
    evidence = _evidence(DOC_CTX)
    with pytest.raises(SourceRefDenied):
        _check(DOC_CTX, mutate(evidence))


def test_noncanonical_ref_bytes_deny_even_if_decode_equal():
    evidence = _evidence(DOC_CTX)
    native = evidence["source_refs"][0]["native_id"].replace("%3A", "%3a")
    bad = {**evidence,
           "source_refs": [{"namespace": NS_DOC, "native_id": native}]}
    with pytest.raises(SourceRefDenied):
        _check(DOC_CTX, bad)


def test_guard_helper_is_network_free(monkeypatch):
    import ewcp.outcomes.erp_reads.client as client_mod

    def _boom(*_a, **_kw):
        raise AssertionError("ERP client must not be constructed by the helper")

    monkeypatch.setattr(client_mod.ErpClient, "from_env", classmethod(_boom))
    _check(DOC_CTX, _evidence(DOC_CTX))


def test_empty_bindings_deny():
    with pytest.raises(SourceRefDenied):
        require_source_refs(
            tenant_id=TENANT,
            context=DOC_CTX,
            attempt_bindings=[],
            expected_site=SITE,
            store=_Store(),
        )


def test_empty_list_is_scope_only_and_positive():
    store = _Store()
    _check(LIST_CTX, _evidence(LIST_CTX, doc_ids=[]), store)
    assert [call[1] for call in store.calls] == [NS_SCOPE]


def test_legacy_slug_or_schemaless_evidence_denies():
    legacy = _evidence(DOC_CTX)
    legacy["source_ref_schema"] = "erp-source-refs/0"
    with pytest.raises(SourceRefDenied):
        _check(DOC_CTX, legacy)

    # An old slug site (the pre-V4 identity) cannot match the canonical origin.
    slug = _evidence(DOC_CTX, site="site-slug")
    with pytest.raises(SourceRefDenied):
        _check(DOC_CTX, slug)


@pytest.mark.parametrize("row", [
    {"disposition": "weird"},
    {"x": 1},
    "junk",
    {"disposition": ["deny_reuse"]},
    {"disposition": {"deny_reuse": True}},
    {"disposition": None},
    {"disposition": 1},
    {"disposition": True},
    {},
])
def test_malformed_tombstone_rows_deny(row):
    class _BadStore:
        def source_tombstone_hit(self, tenant, namespace, native_id):
            return row

    with pytest.raises(SourceRefDenied):
        _check(DOC_CTX, _evidence(DOC_CTX), _BadStore())


def test_valid_tombstone_dispositions_preserved():
    class _StoreRow:
        def __init__(self, disposition):
            self.disposition = disposition

        def source_tombstone_hit(self, tenant, namespace, native_id):
            if self.disposition is None:
                return None
            return {"disposition": self.disposition}

    _check(DOC_CTX, _evidence(DOC_CTX), _StoreRow("allow_reuse"))
    for disposition in ("deny_reuse", "purge_content_retain_audit"):
        with pytest.raises(SourceRefDenied):
            _check(DOC_CTX, _evidence(DOC_CTX), _StoreRow(disposition))


# -- AP (erp_payables_observe) personal provenance ---------------------------

AP_CTX = {
    "capability": "erp_payables_observe",
    "company": "Company A",
    "supplier": "Supplier A1",
    "report_date": "2026-10-29",
    "purpose": "as_of",
    "requested_fields": [],
}


def _ap_evidence(context=AP_CTX, rows=None, site=SITE, *, refs=None, scope=None,
                 identityless=None, complete=None):
    rows = rows if rows is not None else [
        {"voucher_type": "Purchase Invoice", "voucher_no": "ACC-PINV-2026-00001"},
    ]
    capability, target, params = scope_binding(context)
    identities = ap_row_identities(site, rows)
    return {
        "capability": capability,
        "doctype": "",
        "report": AP_REPORT,
        "source_ref_schema": SOURCE_REF_SCHEMA,
        "erp_site_id": site,
        "source_doc_ids": identities.names,
        "source_refs": identities.refs if refs is None else refs,
        "identityless_rows": (
            identities.identityless if identityless is None else identityless
        ),
        "source_refs_complete": (
            identities.identityless == 0 if complete is None else complete
        ),
        "source_scope_ref": scope_ref(site, capability, target, params) if scope is None else scope,
    }


def test_ap_canonical_refs_bind_each_row_identity():
    evidence = _ap_evidence(rows=[
        {"voucher_type": "Purchase Invoice", "voucher_no": "ACC-PINV-1"},
        {"voucher_type": "Purchase Invoice", "voucher_no": "ACC-PINV-2"},
    ])
    assert evidence["source_doc_ids"] == ["ACC-PINV-1", "ACC-PINV-2"]
    assert [parse_doc_ref(r["native_id"]) for r in evidence["source_refs"]] == [
        (SITE, "Purchase Invoice", "ACC-PINV-1"),
        (SITE, "Purchase Invoice", "ACC-PINV-2"),
    ]
    assert evidence["source_refs_complete"] is True
    _check(AP_CTX, evidence)


def test_ap_unapproved_voucher_type_fails_closed():
    with pytest.raises(SourceRefDenied):
        ap_row_identities(SITE, [{"voucher_type": "Journal Entry", "voucher_no": "JE-1"}])
    with pytest.raises(SourceRefDenied):
        ap_row_identities(SITE, [{"voucher_no": "NO-TYPE"}])
    with pytest.raises(SourceRefDenied):
        ap_row_identities(SITE, [{"voucher_type": "Purchase Invoice", "voucher_no": ""}])


# -- F1: the unflagged subtotal marker keeps its row, not a fake ref ---------

_MARKER_ROW = {"party": "Total", "bold": 1, "outstanding": "1000000"}
_VOUCHER_ROW = {"voucher_type": "Purchase Invoice", "voucher_no": "ACC-PINV-1",
                "party": "Supplier A1", "outstanding": "100"}


def test_ap_unflagged_marker_keeps_partial_lineage():
    identities = ap_row_identities(SITE, [_VOUCHER_ROW, _MARKER_ROW])
    assert identities.names == ["ACC-PINV-1"]
    assert [parse_doc_ref(r["native_id"]) for r in identities.refs] == [
        (SITE, "Purchase Invoice", "ACC-PINV-1"),
    ]
    assert identities.identityless == 1

    evidence = _ap_evidence(rows=[_VOUCHER_ROW, _MARKER_ROW])
    assert evidence["source_refs_complete"] is False
    _check(AP_CTX, evidence)  # partial lineage is honest, not a denial


def test_ap_identityless_row_must_be_the_source_grounded_marker():
    # A business row cannot drop its voucher to become "identity-less".
    with pytest.raises(SourceRefDenied):
        ap_row_identities(SITE, [{"party": "Supplier A1", "outstanding": "100"}])
    with pytest.raises(SourceRefDenied):
        ap_row_identities(SITE, [{"party": "Total", "bold": 0}])
    # A marker-shaped row that still names a voucher is a PARTIAL identity.
    with pytest.raises(SourceRefDenied):
        ap_row_identities(SITE, [{"party": "Total", "bold": 1,
                                  "voucher_no": "ACC-PINV-1"}])


def test_ap_partial_identity_denies_both_directions():
    with pytest.raises(SourceRefDenied):
        ap_row_identities(SITE, [{"voucher_type": "Purchase Invoice"}])
    with pytest.raises(SourceRefDenied):
        ap_row_identities(SITE, [{"voucher_no": "ACC-PINV-1"}])


def test_ap_identityless_count_cannot_erase_a_real_ref():
    evidence = _ap_evidence(rows=[_VOUCHER_ROW, _MARKER_ROW])
    broken = dict(evidence, source_refs=[], identityless_rows=2,
                  source_refs_complete=False)
    with pytest.raises(SourceRefDenied):
        _check(AP_CTX, broken)


def test_ap_identityless_evidence_must_be_consistent():
    evidence = _ap_evidence()
    missing = {k: v for k, v in evidence.items() if k != "identityless_rows"}
    with pytest.raises(SourceRefDenied):
        _check(AP_CTX, missing)
    with pytest.raises(SourceRefDenied):
        _check(AP_CTX, dict(evidence, identityless_rows=1))
    with pytest.raises(SourceRefDenied):
        _check(AP_CTX, dict(evidence, identityless_rows=True))
    with pytest.raises(SourceRefDenied):
        _check(AP_CTX, dict(evidence, source_refs_complete=False))


# -- F2: the legacy AP doctype label is irrelevant, never authoritative ------

def test_ap_doctype_bearing_context_is_ignored_not_widening():
    evidence = _ap_evidence()
    labelled = dict(AP_CTX, doctype="Purchase Invoice")
    # The canonical producing scope is unaffected by the caller's legacy label.
    assert scope_binding(labelled) == scope_binding(AP_CTX)
    # It still authorizes ONLY against the canonical fixed-report evidence ...
    _check(labelled, evidence)
    # ... and a spoofed evidence doctype is still refused.
    with pytest.raises(SourceRefDenied):
        _check(AP_CTX, dict(evidence, doctype="Sales Invoice"))


# -- F3: ordered duplicate voucher identity (report rows may repeat) ---------

def test_ap_duplicate_voucher_rows_authorize_in_order():
    rows = [dict(_VOUCHER_ROW, outstanding="100"),
            dict(_VOUCHER_ROW, outstanding="40")]
    evidence = _ap_evidence(rows=rows)
    assert evidence["source_doc_ids"] == ["ACC-PINV-1", "ACC-PINV-1"]
    assert len(evidence["source_refs"]) == 2
    _check(AP_CTX, evidence)

    store = _Store()
    store.add(TENANT, evidence["source_refs"][1], "deny_reuse")
    with pytest.raises(SourceRefDenied):
        _check(AP_CTX, evidence, store)


def test_ap_scope_and_identity_mismatch_deny():
    evidence = _ap_evidence()
    with pytest.raises(SourceRefDenied):
        _check(dict(AP_CTX, supplier="Supplier B2"), evidence)
    lying = _ap_evidence(rows=[{"voucher_type": "Purchase Invoice", "voucher_no": "ACC-PINV-OTHER"}])
    lying["source_doc_ids"] = ["ACC-PINV-2026-00001"]
    with pytest.raises(SourceRefDenied):
        _check(AP_CTX, lying)
    legacy = _ap_evidence()
    legacy.pop("source_ref_schema")
    with pytest.raises(SourceRefDenied):
        _check(AP_CTX, legacy)


def test_ap_tombstone_on_voucher_or_scope_denies():
    evidence = _ap_evidence()
    store = _Store()
    store.add(TENANT, evidence["source_refs"][0], "deny_reuse")
    with pytest.raises(SourceRefDenied):
        _check(AP_CTX, evidence, store)
    store2 = _Store()
    store2.add(TENANT, evidence["source_scope_ref"], "purge_content_retain_audit")
    with pytest.raises(SourceRefDenied):
        _check(AP_CTX, evidence, store2)
