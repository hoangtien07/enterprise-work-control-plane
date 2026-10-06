"""build_general_spec — the general lane's synthetic OutcomeSpec.

The spec is *rebuilt* each time the kernel resolves it, so its
required_checks always reflect the latest APPROVED contract. A run
with no approved contract cannot satisfy required checks (the binding
check FAILs at evaluate → manifest refuses to seal — fail-closed).
"""

from __future__ import annotations

import pytest
from openpyxl import Workbook

from ewcp.kernel.contract import AcceptanceContract, AcceptanceCriterion
from ewcp.kernel.evidence import CheckResult
from ewcp.kernel.outcome import CheckContext
from ewcp.kernel.persistence import SqliteStore
from ewcp.foundation.spec import build_general_spec
from ewcp.workspace.primitive import Workspace


def _store(tmp_path):
    return SqliteStore(tmp_path / "s.db")


def _approved(store, workrun_id, criteria):
    c = AcceptanceContract.build(
        workrun_id, 1, tuple(criteria), "agent", approved_by="hd-1"
    )
    store.save_contract(c)
    return c


class TestSpecShape:
    def test_fields(self, tmp_path):
        spec = build_general_spec(_store(tmp_path), "wr-1")
        assert spec.outcome_type == "general"
        assert spec.requires_inputs == ()
        assert spec.route is None
        assert spec.pipeline_factory is None
        # resumable — a restart pauses the run INTERRUPTED, not FAILED
        assert spec.on_crash == "interrupt"

    def test_required_checks_binding_only_without_contract(self, tmp_path):
        spec = build_general_spec(_store(tmp_path), "wr-1")
        assert "acceptance_contract_bound" in spec.required_checks

    def test_required_checks_include_criteria(self, tmp_path):
        store = _store(tmp_path)
        _approved(
            store,
            "wr-9",
            [
                AcceptanceCriterion(
                    id="c1", kind="file_exists", params={"path": "a.txt"}
                ),
                AcceptanceCriterion(
                    id="c2",
                    kind="file_exists",
                    params={"path": "b.txt"},
                    required=False,
                ),
            ],
        )
        spec = build_general_spec(store, "wr-9")
        assert "c1" in spec.required_checks
        assert "c2" not in spec.required_checks  # optional not required

    def test_boundary_check_tolerates_no_store_no_workrun(self, tmp_path):
        spec = build_general_spec(None, None)
        assert spec.outcome_type == "general"


class TestBuildChecks:
    def test_evaluates_approved_contract(self, tmp_path):
        store = _store(tmp_path)
        _approved(
            store,
            "wr-1",
            [
                AcceptanceCriterion(
                    id="c1", kind="file_exists", params={"path": "a.txt"}
                )
            ],
        )
        ws = Workspace.for_run(tmp_path / "ws", "demo", "wr-1", "t1")
        ws.ensure()
        (ws.outputs / "a.txt").write_bytes(b"x")
        spec = build_general_spec(store, "wr-1")
        ctx = CheckContext(
            out_dir=tmp_path / "out",
            workspace=ws,
        )
        checks = spec.build_checks(None, None, (), ctx)
        by_name = {c.name: c for c in checks}
        assert by_name["c1"].result is CheckResult.PASS
        assert by_name["acceptance_contract_bound"].result is CheckResult.PASS

    def test_no_contract_binding_fails(self, tmp_path):
        store = _store(tmp_path)
        spec = build_general_spec(store, "wr-1")
        ctx = CheckContext()
        checks = spec.build_checks(None, None, (), ctx)
        assert checks[0].name == "acceptance_contract_bound"
        assert checks[0].result is CheckResult.FAIL
