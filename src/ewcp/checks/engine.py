"""Contract checks engine — measures an AcceptanceContract's criteria
against real files (spec 005 §7.2).

Each validator `(params, ctx) -> (CheckResult, detail, evidence_hash)`
is fail-closed: a missing file, a corrupt workbook, an escape path, or
an unreadable sheet all land as FAIL — never an exception, never a
pass-by-absence. `evaluate()` wraps the tuple into a StateCheck named
after the criterion id with `validator_ref="contract:v1:<kind>"`.
Optional criteria (`required=False`) still measure and record FAIL;
only the name-set gating in `close()` differs.

Row semantics: `row_count` counts every non-empty row (headers count —
no header param exists to declare otherwise; the contract writer must
count what the file actually holds). `totals_reconcile`/`formula_check`
treat a `column`/`group_by` string as a header name and use the first
row as the header.
"""

from __future__ import annotations

import csv
import hashlib
import re
import zipfile
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Callable

from openpyxl import load_workbook

from ewcp.kernel.contract import AcceptanceContract
from ewcp.kernel.errors import KernelError
from ewcp.kernel.evidence import CheckResult, StateCheck
from ewcp.kernel.models import DecisionStatus, TaskStatus, WorkRun

_Verdict = tuple[CheckResult, str, str | None]

# Intake stages uploads under ordinal slot names `NNNN-<name>`
# (api/app.py `_collect_uploads`); a contract names the file, not the
# slot index — `uploads/x.csv` resolves to `uploads/0000-x.csv` (W1 t5:
# a contract's file_exists on the bare name used to wedge the seal).
_ORDINAL_PREFIX = re.compile(r"^\d+-")


@dataclass(frozen=True)
class ContractEvalContext:
    """What a validator needs — the run's workspace, the harvest dir,
    the run + store (for decision checks)."""

    workspace: Any  # Workspace — untyped to avoid a hard import cycle
    out_dir: Path
    run: WorkRun | None = None
    store: Any = None  # SqliteStore


def _sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _resolve(params: dict, ctx: ContractEvalContext) -> Path:
    base = params.get("base") or "outputs"
    under = {
        "outputs": ctx.workspace.outputs,
        "workspace": ctx.workspace.ws,
        "uploads": ctx.workspace.uploads,
    }[base]
    rel = params.get("path") or params.get("file")
    # tolerate "outputs/x" spelling under the outputs base
    if isinstance(rel, str) and rel.startswith("outputs/"):
        rel = rel[len("outputs/"):]
    p = ctx.workspace.resolve(rel, under=under)
    if base == "uploads" and not p.exists() and p.parent.is_dir():
        # exact name missed — fall back to the unique ordinal-prefixed
        # sibling (`NNNN-<name>`); several matches are ambiguous and
        # fail closed, never a silent pick
        matches = sorted(
            q
            for q in p.parent.iterdir()
            if q.is_file()
            and _ORDINAL_PREFIX.match(q.name)
            and q.name.split("-", 1)[1] == p.name
        )
        if len(matches) == 1:
            return matches[0]
        if len(matches) > 1:
            raise KernelError(
                f"ambiguous uploads path {rel!r}: "
                f"{len(matches)} prefixed matches"
            )
    return p


def _rows(path: Path, sheet: str | None) -> list[list[Any]]:
    """Load an xlsx or csv into row lists. Raises on unreadable."""
    if path.suffix.lower() == ".csv":
        with path.open(newline="", encoding="utf-8", errors="replace") as f:
            return [r for r in csv.reader(f)]
    wb = load_workbook(path, data_only=True, read_only=True)
    try:
        ws = wb[sheet] if sheet else wb.active
        return [list(r) for r in ws.iter_rows(values_only=True)]
    finally:
        wb.close()


def _num(v: Any) -> Decimal | None:
    """Cell → Decimal; None for empty; raise for non-numeric text."""
    if v is None or (isinstance(v, str) and not v.strip()):
        return None
    try:
        return Decimal(str(v).replace(",", "").strip())
    except (InvalidOperation, ValueError, AttributeError) as exc:
        raise KernelError(f"non-numeric cell: {v!r}") from exc


def _col_index(header: list[Any], column) -> int:
    if isinstance(column, int):
        if not (0 <= column < len(header)):
            raise KernelError(f"column index {column} out of range")
        return column
    for i, h in enumerate(header):
        if str(h).strip() == str(column).strip():
            return i
    raise KernelError(f"column {column!r} not in header {header!r}")


# ---- validators ----------------------------------------------------


def _v_file_exists(params: dict, ctx: ContractEvalContext) -> _Verdict:
    p = _resolve(params, ctx)
    if not p.is_file():
        return CheckResult.FAIL, f"missing file {params['path']}", None
    size = p.stat().st_size
    if size == 0:
        return CheckResult.FAIL, f"empty file {params['path']}", None
    return CheckResult.PASS, f"{params['path']} ({size}B)", _sha256(p)


def _v_file_opens(params: dict, ctx: ContractEvalContext) -> _Verdict:
    p = _resolve(params, ctx)
    kind = params["kind"]
    if not p.is_file():
        return CheckResult.FAIL, f"missing file {params['path']}", None
    try:
        if kind == "xlsx":
            wb = load_workbook(p, read_only=True)
            wb.close()
        elif kind == "csv":
            with p.open(newline="", encoding="utf-8", errors="strict") as f:
                list(csv.reader(f))
        elif kind == "zip":
            with zipfile.ZipFile(p) as z:
                if z.testzip() is not None:
                    raise KernelError("zip CRC mismatch")
        else:  # md / txt — must decode as utf-8
            p.read_text(encoding="utf-8", errors="strict")
    except Exception as exc:
        return CheckResult.FAIL, f"cannot open {params['path']}: {exc}", None
    return (
        CheckResult.PASS,
        f"{params['path']} opens as {kind}",
        _sha256(p),
    )


def _v_row_count(params: dict, ctx: ContractEvalContext) -> _Verdict:
    p = _resolve(params, ctx)
    if not p.is_file():
        return CheckResult.FAIL, f"missing file {params['path']}", None
    rows = _rows(p, params.get("sheet"))
    n = sum(1 for r in rows if any(v is not None and v != "" for v in r))
    bounds = []
    ok = True
    if "eq" in params:
        ok = n == params["eq"]
        bounds.append(f"eq={params['eq']}")
    if "min" in params:
        ok = ok and n >= params["min"]
        bounds.append(f"min={params['min']}")
    if "max" in params:
        ok = ok and n <= params["max"]
        bounds.append(f"max={params['max']}")
    return (
        CheckResult.PASS if ok else CheckResult.FAIL,
        f"rows={n} (need {', '.join(bounds)})",
        _sha256(p),
    )


def _v_totals_reconcile(
    params: dict, ctx: ContractEvalContext
) -> _Verdict:
    p = _resolve(params, ctx)
    if not p.is_file():
        return CheckResult.FAIL, f"missing file {params['file']}", None
    rows = _rows(p, params.get("sheet"))
    if not rows:
        return CheckResult.FAIL, "empty sheet", None
    header = rows[0]
    ci = _col_index(header, params["column"])
    tol = Decimal(str(params["tolerance"]))
    group_by = params.get("group_by")
    gi = _col_index(header, group_by) if group_by else None

    sums: dict[str, Decimal] = {}
    for r in rows[1:]:
        if ci >= len(r):
            continue
        v = _num(r[ci])
        if v is None:
            continue
        key = (
            str(r[gi]).strip()
            if gi is not None and gi < len(r)
            else "__total__"
        )
        sums[key] = sums.get(key, Decimal(0)) + v

    if "expected_file" in params:
        ep = _resolve(
            {"path": params["expected_file"], "base": params.get("base")},
            ctx,
        )
        if not ep.is_file():
            return (
                CheckResult.FAIL,
                f"missing expected_file {params['expected_file']}",
                None,
            )
        erows = _rows(ep, None)
        ehdr = erows[0]
        eci = _col_index(ehdr, params["expected_column"])
        egi = _col_index(ehdr, group_by) if group_by else None
        expected_map: dict[str, Decimal] = {}
        for r in erows[1:]:
            if eci >= len(r):
                continue
            v = _num(r[eci])
            if v is None:
                continue
            gkey = (
                str(r[egi]).strip()
                if egi is not None and egi < len(r)
                else "__total__"
            )
            expected_map[gkey] = expected_map.get(gkey, Decimal(0)) + v
        if not group_by:
            expected_map = {
                "__total__": sum(expected_map.values(), Decimal(0))
            }
    else:
        ev = Decimal(str(params["expected"]))
        expected_map = {k: ev for k in (sums or {"__total__": None})}

    mismatches = []
    for k in sorted(set(sums) | set(expected_map)):
        got = sums.get(k)
        want = expected_map.get(k)
        if got is None:
            mismatches.append(f"{k}: missing in file")
        elif want is None:
            mismatches.append(f"{k}: unexpected row {got}")
        elif abs(got - want) > tol:
            mismatches.append(f"{k}: got {got} != expected {want}")
    if mismatches:
        return (
            CheckResult.FAIL,
            "; ".join(mismatches[:5]),
            _sha256(p),
        )
    return (
        CheckResult.PASS,
        "reconciled: "
        + ", ".join(f"{k}={v}" for k, v in sorted(sums.items())[:5]),
        _sha256(p),
    )


def _v_formula_check(params: dict, ctx: ContractEvalContext) -> _Verdict:
    p = _resolve(params, ctx)
    if not p.is_file():
        return CheckResult.FAIL, f"missing file {params['file']}", None
    if p.suffix.lower() != ".xlsx":
        return CheckResult.FAIL, "formula_check needs an xlsx file", None
    wb = load_workbook(p, data_only=True)
    try:
        if params["sheet"] not in wb.sheetnames:
            return (
                CheckResult.FAIL,
                f"sheet {params['sheet']!r} not found",
                None,
            )
        raw = wb[params["sheet"]][params["cell"]].value
    finally:
        wb.close()
    try:
        got = _num(raw)
    except KernelError:
        return (
            CheckResult.FAIL,
            f"cell {params['cell']} = {raw!r} (non-numeric)",
            None,
        )
    if got is None:
        return CheckResult.FAIL, f"cell {params['cell']} empty", None
    want = Decimal(str(params["expect_value"]))
    tol = Decimal(str(params.get("tolerance", 0)))
    op = params["expect_op"]
    ok = {
        "eq": got == want,
        "gt": got > want,
        "lt": got < want,
        "gte": got >= want,
        "lte": got <= want,
        "approx": abs(got - want) <= tol,
    }[op]
    return (
        CheckResult.PASS if ok else CheckResult.FAIL,
        f"{params['cell']}={got} {op} {want}" + (f"±{tol}" if tol else ""),
        _sha256(p),
    )


def _v_human_approval(params: dict, ctx: ContractEvalContext) -> _Verdict:
    if ctx.store is None or ctx.run is None:
        return CheckResult.FAIL, "human_approval needs run+store context", None
    for d in ctx.store.list_decisions(ctx.run.workrun_id):
        if (
            d.status is DecisionStatus.DECIDED
            and d.kind == "approval"
            and d.answer == "approve"
        ):
            return CheckResult.PASS, f"approved by {d.decision_id}", None
    return CheckResult.FAIL, "no approved human decision", None


def _v_pack_checks_pass(params: dict, ctx: ContractEvalContext) -> _Verdict:
    """M-EA2: the sub-run(s) this run invoked for `capability` must be
    sealed. Measures the STORE's end-state (run status + manifest),
    never the run's self-report — a candidate/failed/missing sub-run
    all FAIL. `params.workrun_id` pins one named sub-run.

    Reads task.context["general"]["invocations"] — kernel-written
    records (the agent can only reach the file protocol, never task
    context), so the map of *which* governed runs this run spawned is
    unforgeable evidence.
    """
    if ctx.store is None or ctx.run is None:
        return (
            CheckResult.FAIL,
            "pack_checks_pass needs run+store context",
            None,
        )
    gen = ctx.run.task.context.get("general") or {}
    invocations = gen.get("invocations") or {}
    cap = str(params["capability"])
    outcome_type = cap[5:] if cap.startswith("pack:") else cap
    wanted = params.get("workrun_id")
    matched = [
        r
        for r in invocations.values()
        if isinstance(r, dict)
        and r.get("outcome_type") == outcome_type
        and (not wanted or r.get("workrun_id") == wanted)
    ]
    if not matched:
        return (
            CheckResult.FAIL,
            f"no sub-run invoked for capability {cap!r}",
            None,
        )
    bad: list[str] = []
    hashes: list[str] = []
    for rec in matched:
        wid = rec["workrun_id"]
        try:
            sub = ctx.store.load_run(wid)
        except KernelError:
            bad.append(f"{wid}: run không tồn tại")
            continue
        if sub.status is not TaskStatus.VERIFIED:
            bad.append(f"{wid}: {sub.status.value}")
            continue
        try:
            manifest = ctx.store.load_manifest(wid)
            hashes.append(manifest.manifest_hash)
        except KernelError:
            bad.append(f"{wid}: verified nhưng manifest thiếu")
    if bad:
        return (
            CheckResult.FAIL,
            "sub-run chưa sealed: " + "; ".join(bad[:4]),
            None,
        )
    evidence = (
        hashes[0]
        if len(hashes) == 1
        else hashlib.sha256(",".join(hashes).encode()).hexdigest()
    )
    return (
        CheckResult.PASS,
        f"{len(matched)} sub-run sealed: "
        + ", ".join(h[:12] for h in hashes),
        evidence,
    )


VALIDATORS: dict[str, Callable[[dict, ContractEvalContext], _Verdict]] = {
    "file_exists": _v_file_exists,
    "file_opens": _v_file_opens,
    "row_count": _v_row_count,
    "totals_reconcile": _v_totals_reconcile,
    "formula_check": _v_formula_check,
    "human_approval": _v_human_approval,
    "pack_checks_pass": _v_pack_checks_pass,
}


def evaluate(
    contract: AcceptanceContract | None, ctx: ContractEvalContext
) -> list[StateCheck]:
    """Measure every criterion + bind the contract itself.

    No contract → one FAIL binding check (the caller decides what to
    do with a FAIL — the manifest rejects it at seal)."""
    if contract is None:
        return [
            StateCheck(
                name="acceptance_contract_bound",
                result=CheckResult.FAIL,
                detail="no approved contract for this run",
                validator_ref="contract:v1",
            )
        ]
    checks: list[StateCheck] = []
    for crit in contract.criteria:
        fn = VALIDATORS.get(crit.kind)
        if fn is None:
            checks.append(
                StateCheck(
                    name=crit.id,
                    result=CheckResult.FAIL,
                    detail=f"no validator for kind {crit.kind!r}",
                    validator_ref="contract:v1",
                )
            )
            continue
        try:
            result, detail, evidence = fn(crit.params, ctx)
        except KernelError as exc:
            result, detail, evidence = CheckResult.FAIL, str(exc), None
        except Exception as exc:  # fail closed — never propagate
            result, detail, evidence = (
                CheckResult.FAIL,
                f"validator error: {exc}",
                None,
            )
        checks.append(
            StateCheck(
                name=crit.id,
                result=result,
                detail=detail,
                validator_ref=f"contract:v1:{crit.kind}",
                evidence_hash=evidence,
            )
        )
    checks.append(
        StateCheck(
            name="acceptance_contract_bound",
            result=CheckResult.PASS,
            detail=(
                f"contract v{contract.version} "
                f"approved_by={contract.approved_by}"
            ),
            validator_ref="contract:v1",
            evidence_hash=contract.contract_hash,
        )
    )
    return checks


class ChecksEngine:
    """Named seam for the spec's `CHECKS_ENGINE.evaluate` — thin class
    so a future versioned engine can slot in."""

    VALIDATORS = VALIDATORS

    def evaluate(
        self,
        contract: AcceptanceContract | None,
        ctx: ContractEvalContext,
    ) -> list[StateCheck]:
        return evaluate(contract, ctx)


CHECKS_ENGINE = ChecksEngine()
