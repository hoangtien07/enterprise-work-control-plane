"""TaskState — agent-owned long-horizon state on disk (spec 005 §6).

`{workspace}/ewcp/state.json` is written by the AGENT and validated by
the kernel. Parse discipline: strict per-field type checks, unknown
keys dropped with a warning, and a corrupt file reads as an empty
state — never a crash inside an attempt.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class TaskState:
    """Validated projection of ewcp/state.json. `warnings` carries the
    parse/schema complaints — receipt-visible, not part of state."""

    goal: dict | None = None
    plan: tuple[dict, ...] = ()
    facts: tuple[dict, ...] = ()
    open_questions: tuple[str, ...] = ()
    milestones: tuple[dict, ...] = ()
    blockers: tuple[str, ...] = ()
    checkpoint_ptr: int | None = None
    updated_at: str | None = None
    warnings: tuple[str, ...] = ()

    @classmethod
    def from_json(cls, raw: str | bytes) -> "TaskState":
        try:
            data = json.loads(raw)
        except (ValueError, TypeError):
            return cls(warnings=("state.json hỏng — JSON không parse được",))
        return cls.from_dict(data)

    @classmethod
    def from_dict(cls, data: Any) -> "TaskState":
        if not isinstance(data, dict):
            return cls(warnings=("state.json hỏng — không phải object",))
        warnings: list[str] = []
        known = {
            "goal", "plan", "facts", "open_questions", "milestones",
            "blockers", "checkpoint_ptr", "updated_at",
        }
        for k in data:
            if k not in known:
                warnings.append(f"unknown key {k!r} dropped")

        goal = data.get("goal")
        if goal is not None:
            if (
                isinstance(goal, dict)
                and isinstance(goal.get("statement"), str)
            ):
                goal = {
                    "statement": goal["statement"],
                    "contract_hash": (
                        goal.get("contract_hash")
                        if isinstance(goal.get("contract_hash"), (str, type(None)))
                        else None
                    ),
                }
            else:
                warnings.append("goal dropped — needs {statement: str}")
                goal = None

        def _list_of_dicts(key: str, req: dict) -> tuple[dict, ...]:
            raw = data.get(key)
            if raw is None:
                return ()
            if not isinstance(raw, list):
                warnings.append(f"{key} dropped — not a list")
                return ()
            out = []
            for item in raw:
                if not isinstance(item, dict) or any(
                    not isinstance(item.get(f), t)
                    for f, t in req.items()
                ):
                    warnings.append(f"{key} item dropped — bad shape")
                    continue
                out.append(dict(item))
            return tuple(out)

        plan = _list_of_dicts("plan", {"step": str, "status": str})
        facts = _list_of_dicts("facts", {"k": str, "src": str})
        milestones = _list_of_dicts(
            "milestones", {"id": str, "name": str, "done": bool}
        )

        def _list_of_str(key: str) -> tuple[str, ...]:
            raw = data.get(key)
            if raw is None:
                return ()
            if not isinstance(raw, list):
                warnings.append(f"{key} dropped — not a list")
                return ()
            return tuple(x for x in raw if isinstance(x, str))

        open_questions = _list_of_str("open_questions")
        blockers = _list_of_str("blockers")

        ptr = data.get("checkpoint_ptr")
        if ptr is not None and (not isinstance(ptr, int) or isinstance(ptr, bool)):
            warnings.append("checkpoint_ptr dropped — not an int")
            ptr = None

        updated = data.get("updated_at")
        if updated is not None and not isinstance(updated, str):
            warnings.append("updated_at dropped — not a str")
            updated = None

        return cls(
            goal=goal,
            plan=plan,
            facts=facts,
            open_questions=open_questions,
            milestones=milestones,
            blockers=blockers,
            checkpoint_ptr=ptr,
            updated_at=updated,
            warnings=tuple(warnings),
        )
