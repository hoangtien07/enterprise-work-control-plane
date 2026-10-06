"""AcceptanceContract — schema validation, canonical hash, versioning.

Spec 005 §7.1: the contract binds workrun_id + version + criteria —
never the approver/proposer (those live outside the hash so an approval
cannot rewrite what was approved). Model-supplied identity fields are
stripped at intake (invariant 6: model output never names kernel ids).
"""

from __future__ import annotations

import pytest

from ewcp.kernel.contract import (
    AcceptanceContract,
    AcceptanceCriterion,
    render_criteria_vn,
)
from ewcp.kernel.errors import KernelError


def _criterion(cid="c1", kind="file_exists", params=None, **kw):
    return AcceptanceCriterion(
        id=cid,
        kind=kind,
        params=params if params is not None else {"path": "report.xlsx"},
        **kw,
    )


def _contract(criteria=None, **kw):
    return AcceptanceContract.build(
        workrun_id=kw.pop("workrun_id", "wr-1"),
        version=kw.pop("version", 1),
        criteria=tuple(criteria if criteria is not None else [_criterion()]),
        proposed_by=kw.pop("proposed_by", "agent"),
        approved_by=kw.pop("approved_by", None),
        **kw,
    )


class TestFromPayload:
    def test_valid_payload(self):
        c = AcceptanceContract.from_payload(
            "wr-9",
            {
                "criteria": [
                    {"id": "c1", "kind": "file_exists", "params": {"path": "a.xlsx"}},
                    {"id": "c2", "kind": "human_approval", "params": {}},
                ]
            },
            version=1,
            proposed_by="agent",
        )
        assert c.workrun_id == "wr-9"
        assert [x.id for x in c.criteria] == ["c1", "c2"]
        assert c.criteria[0].required is True
        assert c.approved_by is None

    def test_strips_model_supplied_identity(self):
        # model khai workrun_id/id sai — kernel gán lại, không honor
        c = AcceptanceContract.from_payload(
            "wr-7",
            {
                "workrun_id": "wr-FORGED",
                "version": 99,
                "approved_by": "hd-fake",
                "criteria": [
                    {
                        "id": "c1",
                        "kind": "file_exists",
                        "params": {"path": "a.xlsx"},
                        "workrun_id": "wr-FORGED",
                    }
                ],
            },
            version=1,
            proposed_by="agent",
        )
        assert c.workrun_id == "wr-7"
        assert c.version == 1
        assert c.approved_by is None
        assert "workrun_id" not in c.criteria[0].params

    def test_rejects_non_dict_payload(self):
        with pytest.raises(KernelError):
            AcceptanceContract.from_payload(
                "w", ["not", "a", "dict"], version=1, proposed_by="agent"
            )

    def test_rejects_empty_criteria(self):
        with pytest.raises(KernelError):
            AcceptanceContract.from_payload(
                "w", {"criteria": []}, version=1, proposed_by="agent"
            )

    def test_rejects_duplicate_ids(self):
        with pytest.raises(KernelError):
            AcceptanceContract.from_payload(
                "w",
                {
                    "criteria": [
                        {"id": "c1", "kind": "file_exists", "params": {"path": "a"}},
                        {"id": "c1", "kind": "file_exists", "params": {"path": "b"}},
                    ]
                },
                version=1,
                proposed_by="agent",
            )

    def test_rejects_unknown_kind(self):
        with pytest.raises(KernelError):
            AcceptanceContract.from_payload(
                "w",
                {"criteria": [{"id": "c1", "kind": "shell_eval", "params": {}}]},
                version=1,
                proposed_by="agent",
            )

    def test_pack_checks_pass_requires_capability(self):
        # M-EA2 un-reserved: the kind validates like any other —
        # `capability` is the required param (validator coverage lives
        # in tests/test_executor_invoke.py)
        ok = AcceptanceContract.from_payload(
            "w",
            {
                "criteria": [
                    {
                        "id": "c1",
                        "kind": "pack_checks_pass",
                        "params": {"capability": "mini_check"},
                    }
                ]
            },
            version=1,
            proposed_by="agent",
        )
        assert ok.criteria[0].params == {"capability": "mini_check"}
        with pytest.raises(KernelError):
            AcceptanceContract.from_payload(
                "w",
                {
                    "criteria": [
                        {"id": "c1", "kind": "pack_checks_pass", "params": {}}
                    ]
                },
                version=1,
                proposed_by="agent",
            )

    def test_rejects_missing_params(self):
        with pytest.raises(KernelError):
            AcceptanceContract.from_payload(
                "w",
                {"criteria": [{"id": "c1", "kind": "file_exists"}]},
                version=1,
                proposed_by="agent",
            )

    def test_rejects_row_count_without_bound(self):
        with pytest.raises(KernelError):
            AcceptanceContract.from_payload(
                "w",
                {
                    "criteria": [
                        {"id": "c1", "kind": "row_count", "params": {"path": "a.csv"}}
                    ]
                },
                version=1,
                proposed_by="agent",
            )

    def test_rejects_bad_expect_op(self):
        with pytest.raises(KernelError):
            AcceptanceContract.from_payload(
                "w",
                {
                    "criteria": [
                        {
                            "id": "c1",
                            "kind": "formula_check",
                            "params": {
                                "file": "a.xlsx",
                                "sheet": "s",
                                "cell": "B2",
                                "expect_op": "almost",
                                "expect_value": 3,
                            },
                        }
                    ]
                },
                version=1,
                proposed_by="agent",
            )


class TestCanonicalHash:
    def test_hash_stable_regardless_of_approval(self):
        c1 = _contract()
        c2 = _contract(approved_by="hd-9")
        assert c1.contract_hash == c2.contract_hash

    def test_hash_binds_version(self):
        assert _contract(version=1).contract_hash != _contract(version=2).contract_hash

    def test_hash_binds_params(self):
        a = _contract([_criterion(params={"path": "a.xlsx"})])
        b = _contract([_criterion(params={"path": "b.xlsx"})])
        assert a.contract_hash != b.contract_hash

    def test_hash_canonical_param_order(self):
        # key order trong params không đổi hash — canonical JSON
        a = AcceptanceContract.build(
            "w",
            1,
            (
                _criterion(
                    kind="row_count",
                    params={"path": "a.csv", "min": 1, "max": 9},
                ),
            ),
            "agent",
        )
        b = AcceptanceContract.build(
            "w",
            1,
            (
                _criterion(
                    kind="row_count",
                    params={"max": 9, "min": 1, "path": "a.csv"},
                ),
            ),
            "agent",
        )
        assert a.contract_hash == b.contract_hash


class TestDictRoundtrip:
    def test_roundtrip(self):
        c = _contract(
            [
                _criterion("c1", "file_exists", {"path": "a.xlsx"}),
                _criterion("c2", "human_approval", {}, required=False, label="duyệt"),
            ],
            approved_by="hd-1",
        )
        c2 = AcceptanceContract.from_dict(c.to_dict())
        assert c2 == c
        assert c2.contract_hash == c.contract_hash


class TestRenderVn:
    def test_renders_each_criterion(self):
        c = _contract(
            [
                _criterion("c1", "file_exists", {"path": "a.xlsx"}),
                _criterion("c2", "human_approval", {}),
            ]
        )
        text = render_criteria_vn(c)
        assert "c1" in text and "c2" in text and "a.xlsx" in text
