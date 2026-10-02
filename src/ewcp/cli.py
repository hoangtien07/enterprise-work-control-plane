"""`ewcp` CLI — thin intake over the kernel engine (NEXT.md item 14).

Commands:
    ewcp run     — run one TaskRequest through WorkRunEngine + close it
    ewcp status  — print a persisted run's state as JSON

No domain logic lives here; the CLI only wires store/engine/executor and
prints JSON so humans and scripts can consume it.
"""

from __future__ import annotations

import argparse
import json
import sys

from ewcp.kernel.errors import KernelError
from ewcp.kernel.evidence import CheckResult, StateCheck
from ewcp.kernel.gateway import CapabilityGateway
from ewcp.kernel.models import TaskMode, TaskRequest, TaskStatus
from ewcp.kernel.persistence import SqliteStore
from ewcp.kernel.run import ExecutionStrategy, ExecutorRegistry, WorkRunEngine
from ewcp.runtime.deterministic import DeterministicExecutor


def _build_engine(db_path: str | None) -> tuple[WorkRunEngine, SqliteStore | None]:
    store = SqliteStore(db_path) if db_path else None
    registry = ExecutorRegistry()
    # Demo executor: a no-op deterministic pipeline — real outcome packs
    # register their own executors via the same seam.
    registry.register(
        ExecutionStrategy.DETERMINISTIC,
        DeterministicExecutor(steps=[], gateway=CapabilityGateway()),
    )
    return WorkRunEngine(registry, store=store), store


def _strategy_for(executor: str) -> ExecutionStrategy:
    mapping = {
        "deterministic": ExecutionStrategy.DETERMINISTIC,
        "llm_step": ExecutionStrategy.LLM_STEP,
        "workflow": ExecutionStrategy.WORKFLOW,
        "foundation_agent": ExecutionStrategy.FOUNDATION_AGENT,
    }
    return mapping[executor]


def cmd_run(args: argparse.Namespace) -> int:
    engine, _ = _build_engine(args.db)
    task = TaskRequest(
        intent=args.intent,
        mode=TaskMode(args.mode),
        outcome_type=args.outcome_type,
        tenant_id=args.tenant,
        context={},
    )
    try:
        run = engine.run(task, _strategy_for(args.executor))
    except KernelError as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 2

    manifest_hash = None
    if run.task.mode is not TaskMode.EXPLORATORY:
        try:
            manifest = engine.close(
                run, [StateCheck("cli_smoke", CheckResult.PASS)]
            )
            manifest_hash = manifest.manifest_hash
        except KernelError:
            manifest_hash = None

    print(
        json.dumps(
            {
                "workrun_id": run.workrun_id,
                "task_id": run.task.task_id,
                "status": run.status.value,
                "manifest_hash": manifest_hash,
            }
        )
    )
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    engine, _ = _build_engine(args.db)
    try:
        run = engine.recover(args.workrun)
    except KernelError as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 2
    print(
        json.dumps(
            {
                "workrun_id": run.workrun_id,
                "task_id": run.task.task_id,
                "status": run.status.value,
                "tenant_id": run.task.tenant_id,
                "attempts": len(run.attempts),
                "deliverables": len(run.deliverables),
            }
        )
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="ewcp")
    sub = parser.add_subparsers(dest="command", required=True)

    p_run = sub.add_parser("run", help="run one TaskRequest end-to-end")
    p_run.add_argument("--intent", required=True)
    p_run.add_argument(
        "--mode",
        choices=[m.value for m in TaskMode],
        default=TaskMode.EXPLORATORY.value,
    )
    p_run.add_argument("--outcome-type", default=None)
    p_run.add_argument("--tenant", default="default")
    p_run.add_argument(
        "--executor",
        choices=["deterministic", "llm_step", "workflow", "foundation_agent"],
        default="deterministic",
    )
    p_run.add_argument("--db", default=None, help="SQLite path; omit for in-memory")
    p_run.set_defaults(fn=cmd_run)

    p_status = sub.add_parser("status", help="print a persisted run as JSON")
    p_status.add_argument("--db", required=True)
    p_status.add_argument("--workrun", required=True)
    p_status.set_defaults(fn=cmd_status)

    args = parser.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
