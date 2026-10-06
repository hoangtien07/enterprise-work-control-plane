"""AcceptanceContract — per-run acceptance criteria (spec 005 §7).

The agent *proposes* acceptance criteria; a human approves via a
`contract_approval` decision; the kernel's checks engine measures each
criterion against real files at seal time — never honor-system.

`contract_hash` binds (workrun_id, version, criteria) only — approver
and proposer stay outside the hash, so an approval can never rewrite
what was approved. Model-supplied identity fields (workrun_id, version,
approved_by) are stripped at intake: model output never names kernel
identity (invariant 6).
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any

from .errors import KernelError

# Criterion kinds — the validator implementations live in
# checks/engine.py (the registry maps each kind to a fn). This set is
# the intake contract: anything outside it cannot be a valid criterion.
CRITERION_KINDS = frozenset(
    {
        "file_exists",
        "file_opens",
        "row_count",
        "totals_reconcile",
        "formula_check",
        "human_approval",
        "pack_checks_pass",  # M-EA2: requires invoked sub-runs sealed
    }
)

_FILE_OPEN_KINDS = frozenset({"xlsx", "csv", "zip", "md", "txt"})
_PATH_BASES = frozenset({"outputs", "workspace", "uploads"})
_EXPECT_OPS = frozenset({"eq", "gt", "lt", "gte", "lte", "approx"})


def _bad(reason: str) -> KernelError:
    return KernelError(f"contract criterion: {reason}")


def _req_str(params: dict, key: str) -> str:
    v = params.get(key)
    if not isinstance(v, str) or not v:
        raise _bad(f"{key!r} must be a non-empty string")
    return v


def _req_num(params: dict, key: str) -> None:
    v = params.get(key)
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise _bad(f"{key!r} must be a number")


def _opt_base(params: dict) -> None:
    base = params.get("base")
    if base is not None and base not in _PATH_BASES:
        raise _bad(f"base must be one of {sorted(_PATH_BASES)}, got {base!r}")


def _check_path_value(value: str, key: str) -> None:
    """Reject escaping paths at proposal time — the validator confines
    again at measure time, but a contract should never *carry* a
    traversal (the contract file itself is auditable evidence)."""
    if (
        value.startswith(("/", "\\"))
        or "\\" in value
        or ":" in value.split("/")[0]  # drive letter
        or ".." in value.split("/")
    ):
        raise _bad(f"{key!r} must stay inside the workspace: {value!r}")


def _validate_params(kind: str, params: Any) -> dict:
    """Per-kind schema — hand-rolled strict (no jsonschema dep pinned).
    Returns a cleaned params dict (model junk stripped)."""
    if not isinstance(params, dict):
        raise _bad("params must be an object")
    p = dict(params)
    if kind == "file_exists":
        _check_path_value(_req_str(p, "path"), "path")
        _opt_base(p)
        keep = {"path", "base"}
    elif kind == "file_opens":
        _check_path_value(_req_str(p, "path"), "path")
        _opt_base(p)
        if p.get("kind") not in _FILE_OPEN_KINDS:
            raise _bad(f"kind must be one of {sorted(_FILE_OPEN_KINDS)}")
        keep = {"path", "kind", "base"}
    elif kind == "row_count":
        _check_path_value(_req_str(p, "path"), "path")
        _opt_base(p)
        bounds = {k: p[k] for k in ("min", "max", "eq") if k in p}
        if not bounds:
            raise _bad("row_count needs at least one of min/max/eq")
        for k, v in bounds.items():
            if isinstance(v, bool) or not isinstance(v, int):
                raise _bad(f"{k!r} must be an int")
        keep = {"path", "sheet", "min", "max", "eq", "base"}
    elif kind == "totals_reconcile":
        _check_path_value(_req_str(p, "file"), "file")
        _opt_base(p)
        col = p.get("column")
        if not isinstance(col, (str, int)) or isinstance(col, bool):
            raise _bad("'column' must be a column name or index")
        _req_num(p, "tolerance")
        if p.get("tolerance") < 0:
            raise _bad("tolerance must be >= 0")
        if "expected" in p:
            _req_num(p, "expected")
        if "expected_file" in p:
            _check_path_value(_req_str(p, "expected_file"), "expected_file")
            _req_str(p, "expected_column")
        if "expected" not in p and "expected_file" not in p:
            raise _bad("totals_reconcile needs expected or expected_file")
        keep = {
            "file", "sheet", "column", "group_by", "expected_file",
            "expected_column", "expected", "tolerance", "base",
        }
    elif kind == "formula_check":
        _check_path_value(_req_str(p, "file"), "file")
        _opt_base(p)
        _req_str(p, "sheet")
        _req_str(p, "cell")
        if p.get("expect_op") not in _EXPECT_OPS:
            raise _bad(f"expect_op must be one of {sorted(_EXPECT_OPS)}")
        _req_num(p, "expect_value")
        if p.get("expect_op") == "approx" and "tolerance" not in p:
            raise _bad("approx needs tolerance")
        if "tolerance" in p:
            _req_num(p, "tolerance")
        keep = {
            "file", "sheet", "cell", "expect_op", "expect_value",
            "tolerance", "base",
        }
    elif kind == "human_approval":
        keep = set()
    elif kind == "pack_checks_pass":
        _req_str(p, "capability")
        if "workrun_id" in p:
            _req_str(p, "workrun_id")
        keep = {"capability", "workrun_id"}
    else:  # pragma: no cover — kind membership checked by caller
        keep = set()
    return {k: p[k] for k in keep if k in p}


@dataclass(frozen=True)
class AcceptanceCriterion:
    """One measurable acceptance criterion — `id` is the check name in
    the sealed manifest (`validator_ref` = "contract:v1:<kind>")."""

    id: str
    kind: str  # one of CRITERION_KINDS
    params: dict
    required: bool = True
    label: str = ""


@dataclass(frozen=True)
class AcceptanceContract:
    """The per-run acceptance contract — proposed by the agent (or
    kernel-fallback), approved by a human decision. `approved_by` is
    the deciding decision_id; it never enters `contract_hash`."""

    workrun_id: str
    version: int
    criteria: tuple[AcceptanceCriterion, ...]
    proposed_by: str  # "agent" | "kernel-fallback"
    approved_by: str | None
    contract_hash: str

    @staticmethod
    def canonical_hash(
        workrun_id: str,
        version: int,
        criteria: tuple[AcceptanceCriterion, ...],
    ) -> str:
        """sha256 over canonical JSON — sorted keys, tight separators;
        params are re-serialized canonically so key order cannot change
        the hash."""
        canonical = json.dumps(
            {
                "workrun_id": workrun_id,
                "version": version,
                "criteria": [
                    [
                        c.id,
                        c.kind,
                        json.dumps(
                            c.params, sort_keys=True, separators=(",", ":")
                        ),
                        c.required,
                    ]
                    for c in criteria
                ],
            },
            sort_keys=True,
            separators=(",", ":"),
        )
        return hashlib.sha256(canonical.encode()).hexdigest()

    @classmethod
    def build(
        cls,
        workrun_id: str,
        version: int,
        criteria: tuple[AcceptanceCriterion, ...],
        proposed_by: str,
        approved_by: str | None = None,
    ) -> "AcceptanceContract":
        if not workrun_id:
            raise _bad("workrun_id required")
        if version < 1:
            raise _bad("version must be >= 1")
        if not criteria:
            raise _bad("contract needs at least one criterion")
        ids = [c.id for c in criteria]
        if len(set(ids)) != len(ids):
            raise _bad("criterion ids must be unique")
        return cls(
            workrun_id=workrun_id,
            version=version,
            criteria=criteria,
            proposed_by=proposed_by,
            approved_by=approved_by,
            contract_hash=cls.canonical_hash(workrun_id, version, criteria),
        )

    @classmethod
    def from_payload(
        cls,
        workrun_id: str,
        payload: dict,
        *,
        version: int,
        proposed_by: str,
    ) -> "AcceptanceContract":
        """Validate an agent's propose_contract payload.

        Strict: the payload is `{criteria: [...]}` — model-supplied
        workrun_id/version/approved_by are stripped, never honored.
        """
        if not isinstance(payload, dict):
            raise _bad("payload must be an object")
        raw_criteria = payload.get("criteria")
        if not isinstance(raw_criteria, list) or not raw_criteria:
            raise _bad("payload.criteria must be a non-empty list")
        criteria = []
        for i, raw in enumerate(raw_criteria):
            if not isinstance(raw, dict):
                raise _bad(f"criteria[{i}] must be an object")
            cid = raw.get("id") or f"c{i + 1}"
            if not isinstance(cid, str) or not cid:
                raise _bad(f"criteria[{i}].id must be a non-empty string")
            kind = raw.get("kind")
            if kind not in CRITERION_KINDS:
                raise _bad(f"criteria[{i}].kind unknown: {kind!r}")
            params = _validate_params(kind, raw.get("params"))
            required = raw.get("required", True)
            if not isinstance(required, bool):
                raise _bad(f"criteria[{i}].required must be a bool")
            criteria.append(
                AcceptanceCriterion(
                    id=cid,
                    kind=kind,
                    params=params,
                    required=required,
                    label=str(raw.get("label", "") or ""),
                )
            )
        return cls.build(
            workrun_id,
            version,
            tuple(criteria),
            proposed_by,
        )

    def to_dict(self) -> dict:
        return {
            "workrun_id": self.workrun_id,
            "version": self.version,
            "criteria": [
                {
                    "id": c.id,
                    "kind": c.kind,
                    "params": c.params,
                    "required": c.required,
                    "label": c.label,
                }
                for c in self.criteria
            ],
            "proposed_by": self.proposed_by,
            "approved_by": self.approved_by,
            "contract_hash": self.contract_hash,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "AcceptanceContract":
        return cls(
            workrun_id=d["workrun_id"],
            version=d["version"],
            criteria=tuple(
                AcceptanceCriterion(
                    id=c["id"],
                    kind=c["kind"],
                    params=dict(c["params"]),
                    required=bool(c.get("required", True)),
                    label=c.get("label", ""),
                )
                for c in d["criteria"]
            ),
            proposed_by=d["proposed_by"],
            approved_by=d.get("approved_by"),
            contract_hash=d["contract_hash"],
        )


_KIND_LABEL_VN = {
    "file_exists": "file tồn tại",
    "file_opens": "file mở đọc được",
    "row_count": "đủ số dòng dữ liệu",
    "totals_reconcile": "tổng số liệu khớp",
    "formula_check": "công thức ô tính đúng",
    "human_approval": "con người duyệt",
    "pack_checks_pass": "sub-run pack đã sealed",
}


def render_criteria_vn(contract: AcceptanceContract) -> str:
    """Human-readable criteria list for the approval prompt."""
    lines = []
    for c in contract.criteria:
        target = c.params.get("path") or c.params.get("file") or ""
        need = "" if c.required else " (tùy chọn)"
        label = c.label or _KIND_LABEL_VN.get(c.kind, c.kind)
        lines.append(f"- [{c.id}] {label}: {target}{need}")
    return "\n".join(lines)
