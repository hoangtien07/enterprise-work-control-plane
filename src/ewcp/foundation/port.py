"""FoundationPort — the seam between the kernel and an external agent
runtime (spec 005 §2.5).

The kernel knows nothing about the substrate (deer-flow today, another
runtime later): one WorkRun = one thread (`ewcp-{workrun_id}` /
`ewcp-{tenant_id}`), one attempt = one `turn()`. The product-side
adapter (`DeerFlowPortImpl` in ewcp-product) is a separate worker —
kernel tests drive this port with fakes.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol


@dataclass(frozen=True)
class TurnResult:
    """One turn's outcome. `usage` is token counts for the spend ledger;
    `stop_reason` is "end" | "timeout" | "error:<cls>"."""

    final_text: str
    usage: dict = field(default_factory=dict)
    stop_reason: str = "end"


class FoundationPort(Protocol):
    """Minimal agent-runtime surface the kernel needs.

    - `turn`: send `message` to the thread bound to `workspace`; returns
      when the turn ends, times out, or errors (never raises for a
      normal timeout — timeout is data, not an exception). `virtual_key`
      carries the run's LLM virtual key (invariant 7): when the kernel
      wires a ModelBroker the port MUST route every paid model call of
      the turn under it — `None` means the lane is ungoverned and the
      adapter must deny rather than call a provider directly.
    - `upload_files`: stage host files into the thread's uploads dir.
    - `abort`: best-effort stop of the in-flight turn.
    """

    def turn(
        self,
        *,
        thread_id: str,
        user_id: str,
        message: str,
        workspace: Path,
        model: str | None,
        timeout_s: float,
        virtual_key: str | None = None,
    ) -> TurnResult: ...

    def upload_files(
        self, *, thread_id: str, user_id: str, files: list[Path]
    ) -> None: ...

    def abort(self, *, thread_id: str) -> None: ...


@dataclass(frozen=True)
class FoundationConfig:
    """Kernel-side knobs for the general lane (founder defaults
    Q37–Q41: human-approve every contract run; attempts/turn/run caps;
    deny-all net; no subagents)."""

    model: str | None = None  # model name in the gateway config
    max_attempts: int = 8
    turn_timeout_s: float = 600.0
    run_budget_s: float = 3600.0
    net_mode: str = "deny_all"  # "deny_all" | "allowlist"
    net_allowlist: tuple[str, ...] = ()  # host | host:port entries
    # M-EA5-A: fs jail (userns+mountns+chroot via ewcp-jail.sh). Probe-
    # driven; "0"/"off" forces the v1 cwd-pin surface (kill switch).
    fs_jail: bool = True
    cmd_timeout_s: float = 120.0
    rlimits: dict = field(
        default_factory=lambda: {
            "cpu_s": 120,
            "as_bytes": 2 << 30,
            "fsize_bytes": 256 << 20,
            "nofile": 256,
            "nproc": 128,
        }
    )
    token_usd_per_mtok: float = 0.0  # 0 = record tokens, no price
    # M-EA3 $ governance (invariant 7): per-WorkRun usd cap enforced by
    # the ModelBroker's BudgetGuard — bites only when
    # token_usd_per_mtok > 0 prices the spend. max_output_tokens bounds
    # each call AND prices the pre-call reservation.
    budget_usd: float = 2.0
    max_output_tokens: int = 8192
    # kernel-side workspace root override — [giả định] not in the spec's
    # field list: the product adapter passes the deer-flow home; a
    # standalone kernel falls back to {work_dir}/_general_ws.
    workspace_base: str | None = None

    @classmethod
    def from_env(cls) -> "FoundationConfig":
        """EWCP_FOUNDATION_* env surface (product plugin entry)."""
        rlimits = {
            "cpu_s": int(os.environ.get("EWCP_FOUNDATION_CPU_S", "120")),
            "as_bytes": int(
                os.environ.get(
                    "EWCP_FOUNDATION_AS_BYTES", str(2 << 30)
                )
            ),
            "fsize_bytes": int(
                os.environ.get(
                    "EWCP_FOUNDATION_FSIZE_BYTES", str(256 << 20)
                )
            ),
            "nofile": int(
                os.environ.get("EWCP_FOUNDATION_NOFILE", "256")
            ),
            "nproc": int(os.environ.get("EWCP_FOUNDATION_NPROC", "128")),
        }
        return cls(
            model=os.environ.get("EWCP_FOUNDATION_MODEL") or None,
            max_attempts=int(
                os.environ.get("EWCP_FOUNDATION_MAX_ATTEMPTS", "8")
            ),
            turn_timeout_s=float(
                os.environ.get("EWCP_FOUNDATION_TURN_TIMEOUT_S", "600")
            ),
            run_budget_s=float(
                os.environ.get("EWCP_FOUNDATION_RUN_BUDGET_S", "3600")
            ),
            net_mode=os.environ.get(
                "EWCP_FOUNDATION_NET_MODE", "deny_all"
            ),
            net_allowlist=tuple(
                h.strip().lower()
                for h in os.environ.get(
                    "EWCP_FOUNDATION_NET_ALLOWLIST", ""
                ).split(",")
                if h.strip()
            ),
            fs_jail=os.environ.get(
                "EWCP_FOUNDATION_FS_JAIL", "1"
            ).strip().lower()
            not in ("0", "false", "off", "no"),
            cmd_timeout_s=float(
                os.environ.get("EWCP_FOUNDATION_CMD_TIMEOUT_S", "120")
            ),
            rlimits=rlimits,
            token_usd_per_mtok=float(
                os.environ.get("EWCP_FOUNDATION_TOKEN_USD_PER_MTOK", "0")
            ),
            budget_usd=float(
                os.environ.get("EWCP_FOUNDATION_BUDGET_USD", "2.0")
            ),
            max_output_tokens=int(
                os.environ.get(
                    "EWCP_FOUNDATION_MAX_OUTPUT_TOKENS", "8192"
                )
            ),
            workspace_base=os.environ.get(
                "EWCP_FOUNDATION_WORKSPACE_BASE"
            )
            or None,
        )
