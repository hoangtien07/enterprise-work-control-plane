"""Workspace facade — deer-flow user-data layout + confinement
(spec 005 §3). resolve() canonicalizes and confines under the given
root: `..`, absolute escapes, and symlink breakouts all fail closed
(same discipline as `_canonical_resource`).
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from ewcp.kernel.contract import AcceptanceContract, AcceptanceCriterion
from ewcp.kernel.errors import KernelError
from ewcp.kernel.taskstate import TaskState
from ewcp.workspace.primitive import Workspace


def _ws(tmp_path: Path, workrun="wr-abc") -> Workspace:
    ws = Workspace.for_run(tmp_path / "home", "demo", workrun, "task-7")
    ws.ensure()
    return ws


class TestLayout:
    def test_canonical_layout(self, tmp_path):
        ws = _ws(tmp_path)
        assert ws.root == (
            tmp_path / "home" / "users" / "ewcp-demo" / "threads"
            / "ewcp-wr-abc" / "user-data"
        )
        assert ws.ewcp == ws.ws / "ewcp"
        for d in (ws.uploads, ws.outputs, ws.outbox, ws.inbox):
            assert d.is_dir()


class TestResolve:
    def test_inside_ok(self, tmp_path):
        ws = _ws(tmp_path)
        p = ws.resolve("x/y.txt", under=ws.outputs)
        assert p == (ws.outputs / "x" / "y.txt").resolve()

    def test_rejects_dotdot(self, tmp_path):
        ws = _ws(tmp_path)
        with pytest.raises(KernelError):
            ws.resolve("../escape.txt", under=ws.outputs)

    def test_rejects_absolute_escape(self, tmp_path):
        ws = _ws(tmp_path)
        with pytest.raises(KernelError):
            ws.resolve("/etc/passwd", under=ws.outputs)

    def test_rejects_symlink_escape(self, tmp_path):
        ws = _ws(tmp_path)
        (ws.outputs / "evil").symlink_to("/tmp")
        with pytest.raises(KernelError):
            ws.resolve("evil/pwned", under=ws.outputs)


class TestStageInputs:
    def test_stages_and_is_idempotent(self, tmp_path):
        ws = _ws(tmp_path)
        input_dir = tmp_path / "input"
        input_dir.mkdir()
        (input_dir / "0000-a.csv").write_bytes(b"a,b\n1,2\n")
        (input_dir / "0001-b.txt").write_bytes(b"hi")
        staged = ws.stage_inputs(input_dir)
        assert sorted(staged) == ["0000-a.csv", "0001-b.txt"]
        assert (ws.uploads / "0000-a.csv").read_bytes() == b"a,b\n1,2\n"
        # re-stage: same content → no new entries; changed file → staged
        assert ws.stage_inputs(input_dir) == []
        (input_dir / "0000-a.csv").write_bytes(b"changed")
        assert ws.stage_inputs(input_dir) == ["0000-a.csv"]

    def test_missing_input_dir_ok(self, tmp_path):
        ws = _ws(tmp_path)
        assert ws.stage_inputs(tmp_path / "nope") == []


class TestHarvest:
    def _contract(self, ws):
        c = AcceptanceContract.build(
            ws.workrun_id,
            1,
            (
                AcceptanceCriterion(
                    id="c1", kind="file_exists", params={"path": "a.xlsx"}
                ),
            ),
            "agent",
            approved_by="hd-1",
        )
        ws.write_contract(c)
        return c

    def test_harvest_declared(self, tmp_path):
        ws = _ws(tmp_path)
        self._contract(ws)
        (ws.outputs / "report.xlsx").write_bytes(b"PK\x03\x04fake")
        out_dir = tmp_path / "out" / "wr-abc"
        dels = ws.harvest_outputs(
            [{"path": "report.xlsx", "kind": "workbook", "label": "bao cao"}],
            out_dir,
            seq=2,
        )
        kinds = {d.kind for d in dels}
        assert kinds == {"workbook", "contract"}
        wb = next(d for d in dels if d.kind == "workbook")
        assert wb.deliverable_id == "report-a2"
        assert Path(wb.uri).read_bytes() == b"PK\x03\x04fake"
        assert Path(wb.uri).parent == out_dir

    def test_harvest_outputs_prefix_path(self, tmp_path):
        # model may write "outputs/x" or bare "x" — both resolve
        ws = _ws(tmp_path)
        (ws.outputs / "a.txt").write_bytes(b"x")
        dels = ws.harvest_outputs(
            [{"path": "outputs/a.txt"}], tmp_path / "out", seq=1
        )
        assert [d.deliverable_id for d in dels] == ["a-a1"]

    def test_harvest_rejects_traversal(self, tmp_path):
        ws = _ws(tmp_path)
        with pytest.raises(KernelError):
            ws.harvest_outputs(
                [{"path": "../secret"}], tmp_path / "out", seq=1
            )

    def test_harvest_missing_file(self, tmp_path):
        ws = _ws(tmp_path)
        with pytest.raises(KernelError):
            ws.harvest_outputs(
                [{"path": "ghost.xlsx"}], tmp_path / "out", seq=1
            )

    def test_deliverable_id_dedup(self, tmp_path):
        ws = _ws(tmp_path)
        (ws.outputs / "a.txt").write_bytes(b"1")
        (ws.outputs / "b" ).mkdir(exist_ok=True)
        (ws.outputs / "b" / "a.txt").write_bytes(b"2")
        dels = ws.harvest_outputs(
            [{"path": "a.txt"}, {"path": "b/a.txt"}],
            tmp_path / "out",
            seq=1,
        )
        ids = [d.deliverable_id for d in dels]
        assert ids[0] == "a-a1" and ids[1].startswith("a-")


class TestStateCheckpoint:
    def test_read_state_and_checkpoint(self, tmp_path):
        ws = _ws(tmp_path)
        ws.state_path.write_text(
            json.dumps({"goal": {"statement": "x"}, "blockers": ["b1"]})
        )
        st = ws.read_state()
        assert st.blockers == ("b1",)
        ws.checkpoint(2)
        snap = ws.checkpoints_dir / "2.json"
        assert snap.exists()
        assert TaskState.from_json(snap.read_text()).blockers == ("b1",)

    def test_read_state_missing_is_empty(self, tmp_path):
        ws = _ws(tmp_path)
        assert ws.read_state().plan == ()

    def test_checkpoint_without_state_is_noop(self, tmp_path):
        ws = _ws(tmp_path)
        ws.checkpoint(1)
        assert not (ws.checkpoints_dir / "1.json").exists()


class TestInbox:
    def test_write_inbox(self, tmp_path):
        ws = _ws(tmp_path)
        ws.write_inbox("001-x", {"error": "invoke_deferred"})
        data = json.loads((ws.inbox / "001-x.json").read_text())
        assert data["error"] == "invoke_deferred"

    def test_inbox_id_sanitized(self, tmp_path):
        ws = _ws(tmp_path)
        with pytest.raises(KernelError):
            ws.write_inbox("../evil", {"a": 1})


class TestContractFile:
    def test_write_contract(self, tmp_path):
        ws = _ws(tmp_path)
        c = AcceptanceContract.build(
            "wr-abc",
            1,
            (AcceptanceCriterion(id="c1", kind="human_approval", params={}),),
            "agent",
            approved_by="hd-9",
        )
        ws.write_contract(c)
        data = json.loads(ws.contract_path.read_text())
        assert data["contract_hash"] == c.contract_hash
        assert data["approved_by"] == "hd-9"
