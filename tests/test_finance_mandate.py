from ewcp.kernel.finance_mandate import (
    MandateError,
    StaleMandateVersion,
    authorize_financial_action,
)


NOW = 1_800_000_000.0
ACTION = {
    "tenant_id": "tenant-test",
    "requester": "user:requester@tenant:tenant-test",
    "action_type": "erp.draft_po",
    "capability_id": "pack:erp_write_po",
    "company": "Company Test",
    "supplier": "Supplier Test",
    "brief_revision": "brief-rev-3",
    "mandate": {"id": "mandate-test-01", "version": "7"},
}
RECORD = {
    "tenant_id": "tenant-test",
    "subject": "user:requester@tenant:tenant-test",
    "action_types": ["erp.draft_po"],
    "capability_ids": ["pack:erp_write_po"],
    "companies": ["Company Test"],
    "suppliers": ["Supplier Test"],
    "not_before": NOW - 100,
    "expires_at": NOW + 100,
    "revoked_at": None,
    "brief_revision": "brief-rev-3",
}


def _resolve(record=RECORD):
    return lambda tenant, mandate_id, version: record


def test_mandate_admits_only_its_bound_action():
    assert authorize_financial_action(
        ACTION, _resolve(), now=NOW
    )["version"] == "7"


def test_missing_or_forged_mandate_fails_closed():
    action = {**ACTION, "mandate": {"id": "forged", "version": "7"}}
    with __import__("pytest").raises(MandateError) as exc:
        authorize_financial_action(action, _resolve(None), now=NOW)
    assert exc.value.code == "mandate_invalid"


def test_trusted_resolver_marks_superseded_version_as_conflict():
    with __import__("pytest").raises(MandateError) as exc:
        authorize_financial_action(
            ACTION, _resolve(StaleMandateVersion()), now=NOW
        )
    assert exc.value.code == "mandate_version_stale"
    assert exc.value.status == 409


def test_cross_tenant_resolver_mismatch_is_indistinguishable_from_unknown():
    foreign_record = {**RECORD, "tenant_id": "tenant-other"}
    with __import__("pytest").raises(MandateError) as exc:
        authorize_financial_action(ACTION, _resolve(foreign_record), now=NOW)
    assert exc.value.code == "mandate_invalid"
    assert exc.value.status == 403


def test_expired_and_revoked_mandates_are_denied():
    for patch, expected in (
        ({"expires_at": NOW}, "mandate_expired"),
        ({"revoked_at": NOW - 1}, "mandate_revoked"),
    ):
        with __import__("pytest").raises(MandateError) as exc:
            authorize_financial_action(
                ACTION, _resolve({**RECORD, **patch}), now=NOW
            )
        assert exc.value.code == expected


def test_resource_actor_and_brief_drift_are_denied():
    for field, value in (
        ("supplier", "Supplier Other"),
        ("requester", "user:other@tenant:tenant-test"),
        ("brief_revision", "brief-rev-4"),
    ):
        with __import__("pytest").raises(MandateError):
            authorize_financial_action(
                {**ACTION, field: value}, _resolve(), now=NOW
            )


def test_policy_lookup_failure_is_unavailable_and_fail_closed():
    def broken(*args):
        raise OSError("offline")

    with __import__("pytest").raises(MandateError) as exc:
        authorize_financial_action(ACTION, broken, now=NOW)
    assert exc.value.code == "mandate_policy_unavailable"
