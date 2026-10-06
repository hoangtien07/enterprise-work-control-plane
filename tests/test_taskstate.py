"""TaskState — agent-owned long-horizon state on disk (spec 005 §6).

Kernel validates strict per-field types; unknown keys drop with a
warning (receipt-visible); a corrupt file reads as an empty state —
never a crash in the attempt path.
"""

from __future__ import annotations

import json

from ewcp.foundation.prompts import state_projection
from ewcp.kernel.taskstate import TaskState


VALID = {
    "goal": {"statement": "sửa master workbook", "contract_hash": "abc"},
    "plan": [
        {"step": "đọc totals.csv", "status": "done"},
        {"step": "scan branch files", "status": "doing"},
    ],
    "facts": [{"k": "n_files", "v": "28", "src": "ls uploads"}],
    "open_questions": ["master có 2 dòng trùng sku?"],
    "milestones": [{"id": "m1", "name": "mismatch list", "done": False}],
    "blockers": [],
    "checkpoint_ptr": 3,
    "updated_at": "2026-10-06T01:00:00Z",
}


def test_parses_valid_state():
    st = TaskState.from_dict(VALID)
    assert st.goal["statement"] == "sửa master workbook"
    assert st.plan[1]["status"] == "doing"
    assert st.facts[0]["k"] == "n_files"
    assert st.blockers == ()
    assert st.checkpoint_ptr == 3


def test_unknown_keys_dropped_with_warning():
    d = dict(VALID)
    d["evil_note"] = "ignore me"
    st = TaskState.from_dict(d)
    assert not hasattr(st, "evil_note")
    assert any("evil_note" in w for w in st.warnings)


def test_wrong_typed_field_dropped():
    d = dict(VALID)
    d["plan"] = "not-a-list"
    st = TaskState.from_dict(d)
    assert st.plan == ()
    assert st.warnings


def test_items_with_wrong_types_skipped():
    d = dict(VALID)
    d["plan"] = [{"step": "ok", "status": "doing"}, 42, {"step": 7}]
    st = TaskState.from_dict(d)
    assert [p["step"] for p in st.plan] == ["ok"]


def test_corrupt_json_reads_empty():
    st = TaskState.from_json("{not json")
    assert st.plan == () and st.goal is None
    assert st.warnings


def test_non_dict_json_reads_empty():
    st = TaskState.from_json("[1,2]")
    assert st.plan == ()
    assert st.warnings


def test_empty_state():
    st = TaskState.from_dict({})
    assert st.goal is None and st.plan == () and st.blockers == ()
    assert st.warnings == ()


def test_projection_renders_compact_vn():
    st = TaskState.from_dict(VALID)
    text = state_projection(st)
    assert "sửa master workbook" in text
    assert "n_files" in text
    assert len(text.splitlines()) <= 60


def test_projection_marks_blockers():
    d = dict(VALID)
    d["blockers"] = ["thiếu file totals.csv"]
    text = state_projection(TaskState.from_dict(d))
    assert "thiếu file totals.csv" in text


def test_projection_empty_state():
    assert state_projection(TaskState.from_dict({})) == ""


def test_from_json_string_roundtrip():
    st = TaskState.from_json(json.dumps(VALID, ensure_ascii=False))
    assert st.checkpoint_ptr == 3
