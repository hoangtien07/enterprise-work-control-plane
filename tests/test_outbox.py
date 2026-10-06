"""Outbox envelope — the only model→kernel channel (spec 005 §2.5).

Strict schema: {"id", "type", "payload"}; unknown types/malformed files
reject with an inbox error + a reject record — never a silent drop.
Drained files move to outbox/done/ (audit trail).
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from ewcp.foundation.outbox import Envelope, OutboxError, parse_envelope
from ewcp.workspace.primitive import Workspace


def _ws(tmp_path: Path) -> Workspace:
    ws = Workspace.for_run(tmp_path, "demo", "wr-1", "task-1")
    ws.ensure()
    return ws


def _write_envelope(ws: Workspace, name: str, obj) -> Path:
    p = ws.outbox / name
    p.write_text(json.dumps(obj, ensure_ascii=False))
    return p


class TestParseEnvelope:
    def test_valid(self, tmp_path):
        env = parse_envelope(
            '{"id":"001-ask_human","type":"ask_human","payload":{"kind":"missing_input","prompt":"cần file"}}',
            tmp_path / "001-ask_human.json",
        )
        assert env.id == "001-ask_human"
        assert env.type == "ask_human"
        assert env.payload["kind"] == "missing_input"

    def test_rejects_non_object(self, tmp_path):
        with pytest.raises(OutboxError):
            parse_envelope('[1,2]', tmp_path / "x.json")

    def test_rejects_bad_json(self, tmp_path):
        with pytest.raises(OutboxError):
            parse_envelope("{oops", tmp_path / "x.json")

    def test_rejects_unknown_type(self, tmp_path):
        with pytest.raises(OutboxError):
            parse_envelope(
                '{"id":"x","type":"run_shell","payload":{}}',
                tmp_path / "x.json",
            )

    def test_rejects_missing_id(self, tmp_path):
        with pytest.raises(OutboxError):
            parse_envelope(
                '{"type":"ask_human","payload":{}}', tmp_path / "x.json"
            )

    def test_rejects_non_dict_payload(self, tmp_path):
        with pytest.raises(OutboxError):
            parse_envelope(
                '{"id":"x","type":"declare_done","payload":"done"}',
                tmp_path / "x.json",
            )


class TestDrain:
    def test_fifo_order(self, tmp_path):
        ws = _ws(tmp_path)
        _write_envelope(ws, "002-declare_done.json",
                        {"id": "002", "type": "declare_done", "payload": {"deliverables": []}})
        _write_envelope(ws, "001-ask_human.json",
                        {"id": "001", "type": "ask_human", "payload": {"kind": "missing_input", "prompt": "x"}})
        envs, rejects = ws.drain_outbox()
        assert [e.id for e in envs] == ["001", "002"]
        assert rejects == []

    def test_malformed_rejected_and_reported(self, tmp_path):
        ws = _ws(tmp_path)
        _write_envelope(ws, "001-ask_human.json",
                        {"id": "001", "type": "ask_human", "payload": {"kind": "missing_input", "prompt": "x"}})
        (ws.outbox / "002-bad.json").write_text("{broken")
        envs, rejects = ws.drain_outbox()
        assert len(envs) == 1
        assert len(rejects) == 1
        assert rejects[0]["reason"]
        # inbox error file written for the model to self-correct
        err_files = list(ws.inbox.glob("*.json"))
        assert err_files
        assert "error" in json.loads(err_files[0].read_text())

    def test_processed_files_move_to_done(self, tmp_path):
        ws = _ws(tmp_path)
        _write_envelope(ws, "001-declare_done.json",
                        {"id": "001", "type": "declare_done", "payload": {"deliverables": []}})
        (ws.outbox / "002-bad.json").write_text("nah")
        ws.drain_outbox()
        remaining = [p.name for p in ws.outbox.glob("*.json")]
        assert remaining == []
        done = sorted(p.name for p in (ws.outbox / "done").glob("*.json"))
        assert done == ["001-declare_done.json", "002-bad.json"]

    def test_non_json_ignored(self, tmp_path):
        ws = _ws(tmp_path)
        (ws.outbox / "note.txt").write_text("hi")
        envs, rejects = ws.drain_outbox()
        assert envs == [] and rejects == []
        assert (ws.outbox / "note.txt").exists()
