"""Checks engine — contract criteria measured against real files
(spec 005 §7.2). Every validator needs pass + fail + a mutation test:
deliberately wrong output must FAIL, not pass.
"""

from __future__ import annotations

import csv
import zipfile
from pathlib import Path

import pytest
from openpyxl import Workbook

from ewcp.checks.engine import (
    ContractEvalContext,
    evaluate,
)
from ewcp.kernel.contract import AcceptanceContract, AcceptanceCriterion
from ewcp.kernel.evidence import CheckResult
from ewcp.kernel.errors import KernelError
from ewcp.kernel.models import (
    HumanDecision,
    DecisionOption,
    TaskMode,
    TaskRequest,
    WorkRun,
)
from ewcp.kernel.outcome import OutcomeSpec
from ewcp.kernel.persistence import SqliteStore
from ewcp.workspace.primitive import Workspace


def _ws(tmp_path: Path) -> Workspace:
    ws = Workspace.for_run(tmp_path, "demo", "wr-c", "task-1")
    ws.ensure()
    return ws


def _ctx(ws: Workspace, out_dir=None, store=None, run=None):
    return ContractEvalContext(
        workspace=ws,
        out_dir=out_dir or (ws.root / "out"),
        run=run,
        store=store,
    )


def _contract(criteria, **kw):
    return AcceptanceContract.build(
        kw.pop("workrun_id", "wr-c"),
        kw.pop("version", 1),
        tuple(criteria),
        kw.pop("proposed_by", "agent"),
        approved_by=kw.pop("approved_by", "hd-1"),
        **kw,
    )


def _crit(cid, kind, params, required=True):
    return AcceptanceCriterion(id=cid, kind=kind, params=params, required=required)


def _xlsx(path: Path, rows: list[list], sheet="Data"):
    wb = Workbook()
    ws = wb.active
    ws.title = sheet
    for r in rows:
        ws.append(r)
    wb.save(path)


def _evaluate_one(ws, crit, **ctx_kw):
    results = evaluate(_contract([crit]), _ctx(ws, **ctx_kw))
    return next(c for c in results if c.name == crit.id)


class TestFileExists:
    def test_pass(self, tmp_path):
        ws = _ws(tmp_path)
        (ws.outputs / "a.txt").write_bytes(b"x")
        c = _evaluate_one(ws, _crit("c1", "file_exists", {"path": "a.txt"}))
        assert c.result is CheckResult.PASS
        assert c.validator_ref == "contract:v1:file_exists"
        assert c.evidence_hash

    def test_fail_missing(self, tmp_path):
        ws = _ws(tmp_path)
        c = _evaluate_one(ws, _crit("c1", "file_exists", {"path": "ghost"}))
        assert c.result is CheckResult.FAIL

    def test_fail_empty_file(self, tmp_path):
        ws = _ws(tmp_path)
        (ws.outputs / "a.txt").write_bytes(b"")
        c = _evaluate_one(ws, _crit("c1", "file_exists", {"path": "a.txt"}))
        assert c.result is CheckResult.FAIL

    def test_base_workspace(self, tmp_path):
        ws = _ws(tmp_path)
        (ws.ws / "ewcp" / "scratch.md").write_text("hi")
        c = _evaluate_one(
            ws,
            _crit(
                "c1",
                "file_exists",
                {"path": "ewcp/scratch.md", "base": "workspace"},
            ),
        )
        assert c.result is CheckResult.PASS

    def test_escape_rejected(self, tmp_path):
        ws = _ws(tmp_path)
        c = _evaluate_one(
            ws, _crit("c1", "file_exists", {"path": "../etc/passwd"})
        )
        # contract validation should have caught this; engine must still
        # fail closed if a crafted contract sneaks past
        assert c.result is CheckResult.FAIL

    def test_uploads_prefixed_intake_name_resolves(self, tmp_path):
        """W1 t5: intake stages uploads as `NNNN-<name>` but a contract
        proposes `file_exists(uploads/<name>)` — resolution must match
        the ordinal-prefixed slot name, not wedge the seal gate."""
        ws = _ws(tmp_path)
        (ws.uploads / "0000-ghi_chu_hop.txt").write_text("nội dung họp")
        c = _evaluate_one(
            ws,
            _crit(
                "c1",
                "file_exists",
                {"path": "ghi_chu_hop.txt", "base": "uploads"},
            ),
        )
        assert c.result is CheckResult.PASS, c.detail

    def test_uploads_exact_match_wins_over_prefixed(self, tmp_path):
        """A file stored under the exact contract name always wins —
        the prefix fallback never shadows it."""
        ws = _ws(tmp_path)
        (ws.uploads / "f.txt").write_text("exact")
        (ws.uploads / "0000-f.txt").write_text("prefixed copy")
        c = _evaluate_one(
            ws,
            _crit(
                "c1", "file_exists", {"path": "f.txt", "base": "uploads"}
            ),
        )
        assert c.result is CheckResult.PASS
        import hashlib

        assert c.evidence_hash == hashlib.sha256(b"exact").hexdigest()

    def test_uploads_ambiguous_prefixed_names_fail(self, tmp_path):
        """Two prefixed slots carrying the same basename are ambiguous —
        fail-closed with a readable reason, never a silent pick."""
        ws = _ws(tmp_path)
        (ws.uploads / "0000-x.csv").write_text("a")
        (ws.uploads / "0002-x.csv").write_text("b")
        c = _evaluate_one(
            ws,
            _crit(
                "c1", "file_exists", {"path": "x.csv", "base": "uploads"}
            ),
        )
        assert c.result is CheckResult.FAIL and "ambiguous" in c.detail

    def test_prefix_fallback_not_applied_to_outputs(self, tmp_path):
        """outputs/ is agent-declared, never ordinal-prefixed — the
        fallback must not rescue a name the agent didn't write."""
        ws = _ws(tmp_path)
        (ws.outputs / "0000-out.txt").write_text("x")
        c = _evaluate_one(ws, _crit("c1", "file_exists", {"path": "out.txt"}))
        assert c.result is CheckResult.FAIL

    def test_uploads_missing_still_fails(self, tmp_path):
        ws = _ws(tmp_path)
        (ws.uploads / "0000-other.txt").write_text("x")
        c = _evaluate_one(
            ws,
            _crit(
                "c1",
                "file_exists",
                {"path": "ghost.txt", "base": "uploads"},
            ),
        )
        assert c.result is CheckResult.FAIL


class TestFileOpens:
    def test_xlsx_pass(self, tmp_path):
        ws = _ws(tmp_path)
        _xlsx(ws.outputs / "r.xlsx", [["a", "b"], [1, 2]])
        c = _evaluate_one(
            ws, _crit("c1", "file_opens", {"path": "r.xlsx", "kind": "xlsx"})
        )
        assert c.result is CheckResult.PASS

    def test_xlsx_fail_corrupt(self, tmp_path):
        ws = _ws(tmp_path)
        (ws.outputs / "r.xlsx").write_bytes(b"not a zip at all")
        c = _evaluate_one(
            ws, _crit("c1", "file_opens", {"path": "r.xlsx", "kind": "xlsx"})
        )
        assert c.result is CheckResult.FAIL

    def test_csv_pass(self, tmp_path):
        ws = _ws(tmp_path)
        (ws.outputs / "d.csv").write_text("a,b\n1,2\n")
        c = _evaluate_one(
            ws, _crit("c1", "file_opens", {"path": "d.csv", "kind": "csv"})
        )
        assert c.result is CheckResult.PASS

    def test_zip(self, tmp_path):
        ws = _ws(tmp_path)
        with zipfile.ZipFile(ws.outputs / "z.zip", "w") as z:
            z.writestr("a.txt", "x")
        c = _evaluate_one(
            ws, _crit("c1", "file_opens", {"path": "z.zip", "kind": "zip"})
        )
        assert c.result is CheckResult.PASS

    def test_wrong_kind_fails(self, tmp_path):
        # mutation: md file claimed as xlsx must not "open as xlsx"
        ws = _ws(tmp_path)
        (ws.outputs / "d.md").write_text("# hi\n")
        c = _evaluate_one(
            ws, _crit("c1", "file_opens", {"path": "d.md", "kind": "xlsx"})
        )
        assert c.result is CheckResult.FAIL


class TestRowCount:
    def test_csv_eq_pass(self, tmp_path):
        # no declared header param → every non-empty row counts
        ws = _ws(tmp_path)
        with (ws.outputs / "d.csv").open("w", newline="") as f:
            csv.writer(f).writerows([[1, 2], [3, 4], [5, 6]])
        c = _evaluate_one(
            ws,
            _crit("c1", "row_count", {"path": "d.csv", "eq": 3}),
        )
        assert c.result is CheckResult.PASS

    def test_csv_header_counts_as_row(self, tmp_path):
        ws = _ws(tmp_path)
        with (ws.outputs / "d.csv").open("w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["a", "b"])
            w.writerows([[1, 2], [3, 4], [5, 6]])
        c = _evaluate_one(
            ws,
            _crit("c1", "row_count", {"path": "d.csv", "eq": 4}),
        )
        assert c.result is CheckResult.PASS

    def test_csv_min_fail(self, tmp_path):
        ws = _ws(tmp_path)
        with (ws.outputs / "d.csv").open("w", newline="") as f:
            csv.writer(f).writerow(["only one"])
        c = _evaluate_one(
            ws,
            _crit("c1", "row_count", {"path": "d.csv", "min": 5}),
        )
        assert c.result is CheckResult.FAIL

    def test_xlsx_rows(self, tmp_path):
        ws = _ws(tmp_path)
        _xlsx(ws.outputs / "r.xlsx", [["h1"], ["x"], ["y"], ["z"]])
        c = _evaluate_one(
            ws,
            _crit(
                "c1",
                "row_count",
                {"path": "r.xlsx", "sheet": "Data", "eq": 4},
            ),
        )
        assert c.result is CheckResult.PASS


class TestTotalsReconcile:
    def _sales(self, ws: Workspace):
        # master file: sku, qty
        _xlsx(
            ws.outputs / "master.xlsx",
            [
                ["sku", "qty"],
                ["A", 10],
                ["B", 20],
                ["A", 5],
            ],
            sheet="S",
        )

    def test_total_eq_expected(self, tmp_path):
        ws = _ws(tmp_path)
        self._sales(ws)
        c = _evaluate_one(
            ws,
            _crit(
                "c1",
                "totals_reconcile",
                {
                    "file": "master.xlsx",
                    "sheet": "S",
                    "column": "qty",
                    "expected": 35,
                    "tolerance": 0,
                },
            ),
        )
        assert c.result is CheckResult.PASS

    def test_total_wrong_fails(self, tmp_path):
        # mutation: expected 36 ≠ actual 35 → must FAIL
        ws = _ws(tmp_path)
        self._sales(ws)
        c = _evaluate_one(
            ws,
            _crit(
                "c1",
                "totals_reconcile",
                {
                    "file": "master.xlsx",
                    "sheet": "S",
                    "column": "qty",
                    "expected": 36,
                    "tolerance": 0,
                },
            ),
        )
        assert c.result is CheckResult.FAIL

    def test_tolerance(self, tmp_path):
        ws = _ws(tmp_path)
        self._sales(ws)
        c = _evaluate_one(
            ws,
            _crit(
                "c1",
                "totals_reconcile",
                {
                    "file": "master.xlsx",
                    "sheet": "S",
                    "column": "qty",
                    "expected": 36,
                    "tolerance": 1,
                },
            ),
        )
        assert c.result is CheckResult.PASS

    def test_group_by_expected_file(self, tmp_path):
        ws = _ws(tmp_path)
        self._sales(ws)
        with (ws.outputs / "expected.csv").open("w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["sku", "total"])
            w.writerows([["A", 15], ["B", 20]])
        c = _evaluate_one(
            ws,
            _crit(
                "c1",
                "totals_reconcile",
                {
                    "file": "master.xlsx",
                    "sheet": "S",
                    "column": "qty",
                    "group_by": "sku",
                    "expected_file": "expected.csv",
                    "expected_column": "total",
                    "tolerance": 0,
                },
            ),
        )
        assert c.result is CheckResult.PASS

    def test_group_mismatch_fails(self, tmp_path):
        # mutation: group B expected wrong → FAIL
        ws = _ws(tmp_path)
        self._sales(ws)
        with (ws.outputs / "expected.csv").open("w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["sku", "total"])
            w.writerows([["A", 15], ["B", 99]])
        c = _evaluate_one(
            ws,
            _crit(
                "c1",
                "totals_reconcile",
                {
                    "file": "master.xlsx",
                    "sheet": "S",
                    "column": "qty",
                    "group_by": "sku",
                    "expected_file": "expected.csv",
                    "expected_column": "total",
                    "tolerance": 0,
                },
            ),
        )
        assert c.result is CheckResult.FAIL


class TestFormulaCheck:
    def test_eq(self, tmp_path):
        ws = _ws(tmp_path)
        wb = Workbook()
        s = wb.active
        s.title = "S"
        s["A1"] = 10
        s["A2"] = 20
        s["B1"] = "=A1+A2"
        wb.save(ws.outputs / "f.xlsx")
        # openpyxl data_only gives None for formulas not evaluated — use
        # a cached value by writing result directly
        wb2 = Workbook()
        s2 = wb2.active
        s2.title = "S"
        s2["B1"] = 30
        wb2.save(ws.outputs / "f.xlsx")
        c = _evaluate_one(
            ws,
            _crit(
                "c1",
                "formula_check",
                {
                    "file": "f.xlsx",
                    "sheet": "S",
                    "cell": "B1",
                    "expect_op": "eq",
                    "expect_value": 30,
                },
            ),
        )
        assert c.result is CheckResult.PASS

    def test_wrong_value_fails(self, tmp_path):
        ws = _ws(tmp_path)
        wb = Workbook()
        s = wb.active
        s.title = "S"
        s["B1"] = 99
        wb.save(ws.outputs / "f.xlsx")
        c = _evaluate_one(
            ws,
            _crit(
                "c1",
                "formula_check",
                {
                    "file": "f.xlsx",
                    "sheet": "S",
                    "cell": "B1",
                    "expect_op": "eq",
                    "expect_value": 30,
                },
            ),
        )
        assert c.result is CheckResult.FAIL

    def test_approx(self, tmp_path):
        ws = _ws(tmp_path)
        wb = Workbook()
        s = wb.active
        s.title = "S"
        s["B1"] = 30.4
        wb.save(ws.outputs / "f.xlsx")
        c = _evaluate_one(
            ws,
            _crit(
                "c1",
                "formula_check",
                {
                    "file": "f.xlsx",
                    "sheet": "S",
                    "cell": "B1",
                    "expect_op": "approx",
                    "expect_value": 30,
                    "tolerance": 0.5,
                },
            ),
        )
        assert c.result is CheckResult.PASS


class TestHumanApproval:
    def _run(self, store: SqliteStore):
        task = TaskRequest(
            task_id="t1",
            tenant_id="demo",
            intent="x",
            mode=TaskMode.GOVERNED_OUTCOME,
            outcome_type="general",
        )
        store.save_run(WorkRun(workrun_id="wr-c", task=task))

    def test_approved_passes(self, tmp_path):
        store = SqliteStore(tmp_path / "s.db")
        self._run(store)
        run = store.load_run("wr-c")
        d = HumanDecision(
            workrun_id="wr-c",
            kind="approval",
            prompt="duyệt kết quả",
            options=(DecisionOption(id="approve", label="Duyệt"),),
        )
        store.save_decision(d)
        store.save_decision(d.decide(by="u", answer="approve"))
        ws = _ws(tmp_path)
        c = _evaluate_one(
            ws,
            _crit("c1", "human_approval", {}),
            store=store,
            run=run,
        )
        assert c.result is CheckResult.PASS

    def test_no_approval_fails(self, tmp_path):
        store = SqliteStore(tmp_path / "s.db")
        self._run(store)
        run = store.load_run("wr-c")
        ws = _ws(tmp_path)
        c = _evaluate_one(
            ws, _crit("c1", "human_approval", {}), store=store, run=run
        )
        assert c.result is CheckResult.FAIL


class TestEvaluate:
    def test_binding_check_appended(self, tmp_path):
        ws = _ws(tmp_path)
        (ws.outputs / "a.txt").write_bytes(b"x")
        c = _contract([_crit("c1", "file_exists", {"path": "a.txt"})])
        results = evaluate(c, _ctx(ws))
        names = [x.name for x in results]
        assert "acceptance_contract_bound" in names
        bound = next(x for x in results if x.name == "acceptance_contract_bound")
        assert bound.result is CheckResult.PASS
        assert bound.evidence_hash == c.contract_hash

    def test_no_contract_fails_binding(self, tmp_path):
        ws = _ws(tmp_path)
        results = evaluate(None, _ctx(ws))
        assert results[0].result is CheckResult.FAIL
        assert results[0].name == "acceptance_contract_bound"

    def test_pack_checks_pass_fails_without_records(self, tmp_path):
        # M-EA2: un-reserved validator — a run with no invocation
        # records fails the criterion (fail-closed, never passes)
        ws = _ws(tmp_path)
        c = _contract(
            [
                AcceptanceCriterion(
                    id="p",
                    kind="pack_checks_pass",
                    params={"capability": "mini_check"},
                )
            ]
        )
        checks = evaluate(c, _ctx(ws))
        got = next(x for x in checks if x.name == "p")
        assert got.result is CheckResult.FAIL
        assert "run+store" in got.detail

    def test_optional_fail_not_in_required_names(self, tmp_path):
        # required=False criterion → eval result is informational; the
        # spec's required_checks stays name-listed only for required
        ws = _ws(tmp_path)
        c = _contract(
            [
                _crit("c1", "file_exists", {"path": "ghost"}, required=False),
            ]
        )
        results = evaluate(c, _ctx(ws))
        opt = next(x for x in results if x.name == "c1")
        assert opt.result is CheckResult.FAIL

    def test_eval_error_is_fail_not_crash(self, tmp_path):
        # validator exception → FAIL detail, never propagate
        ws = _ws(tmp_path)
        c = _evaluate_one(
            ws,
            _crit("c1", "file_opens", {"path": "ghost.xlsx", "kind": "xlsx"}),
        )
        assert c.result is CheckResult.FAIL
