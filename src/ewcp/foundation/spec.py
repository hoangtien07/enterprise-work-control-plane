"""build_general_spec — the general lane's synthetic OutcomeSpec
(spec 005 §2.2).

"general" is never registered; the kernel resolves it here per call so
`required_checks` always reflects the LATEST approved contract: every
required criterion id + `acceptance_contract_bound` (+ `human_approval`
—the run-approval binding check the app appends at close). No contract
approved yet → the binding check is the only requirement, and evaluate()
FAILs it — fail-closed, no seal without an approved contract.

`build_checks` delegates to CHECKS_ENGINE.evaluate; the app passes a
CheckContext carrying workspace/run/store (general-lane extras) so the
validators can measure files + decisions.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from ewcp.kernel.outcome import (
    GENERAL_OUTCOME_TYPE,
    OutcomeSpec,
)

if TYPE_CHECKING:  # pragma: no cover
    from ewcp.kernel.persistence import SqliteStore


def build_general_spec(
    store: "SqliteStore | None", workrun_id: str | None
) -> OutcomeSpec:
    contract = (
        store.load_approved_contract(workrun_id)
        if (store is not None and workrun_id)
        else None
    )
    required = ["acceptance_contract_bound", "human_approval"]
    if contract is not None:
        required = [
            c.id for c in contract.criteria if c.required
        ] + required

    def _build_checks(canonicals, result, deliverables, ctx):
        """canonicals/result/deliverables are pack-pipeline shapes the
        general lane does not have — contract validators measure
        workspace files + decisions instead."""
        from ewcp.checks.engine import CHECKS_ENGINE, ContractEvalContext

        c = (
            store.load_approved_contract(workrun_id)
            if (store is not None and workrun_id)
            else None
        )
        ectx = ContractEvalContext(
            workspace=getattr(ctx, "workspace", None),
            out_dir=getattr(ctx, "out_dir", None),
            run=getattr(ctx, "run", None),
            store=getattr(ctx, "store", None) or store,
        )
        return CHECKS_ENGINE.evaluate(c, ectx)

    return OutcomeSpec(
        outcome_type=GENERAL_OUTCOME_TYPE,
        required_checks=tuple(required),
        description="general agent lane (foundation slice)",
        requires_inputs=(),
        route=None,
        pipeline_factory=None,
        build_checks=_build_checks,
        correction_prompt="Bổ sung file/thông tin rồi chạy lại",
        # a mid-attempt crash pauses the run INTERRUPTED — resumable by
        # a later attempt, not FAILED (the general agent's work survives
        # a restart; deterministic packs keep "fail")
        on_crash="interrupt",
    )
