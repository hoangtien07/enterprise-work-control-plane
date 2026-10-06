"""EwcpSandboxProvider / EwcpSandbox — the fork-side seam class
kept kernel-side so the contract is defined where the spec lives
(spec 005 §4.1).

The product deployment wires it via
``sandbox.use: "ewcp.sandbox.provider:EwcpSandboxProvider"`` — inside
the deer-flow env it subclasses ``LocalSandboxProvider``; without the
harness installed the module still imports and the classes raise on
use (kernel unit tests cover env/netns/wrapper, not the provider).

An EWCP thread (``user_id`` starts ``"ewcp-"``) gets an ``EwcpSandbox``
— commands wrapped through ``ewcp-exec.sh`` (rlimits + cwd pin) inside
a deny-all netns when the probe passed, else soft mode with a
loopback EgressProxy and ``sandbox_net="soft"`` on the run. Ordinary
threads delegate to the stock ``LocalSandboxProvider`` path unchanged.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

from ewcp.kernel.errors import KernelError

from .env import build_ewcp_sandbox_env, filter_extra_env
from .exec_wrapper import ensure_wrapper
from .netns import EgressProxy, build_ewcp_command, probe_unshare_netns

logger = logging.getLogger(__name__)

try:  # the harness only exists in the product deployment env
    from deerflow.sandbox.local.local_sandbox import LocalSandbox
    from deerflow.sandbox.local.local_sandbox_provider import (
        LocalSandboxProvider,
    )
    from deerflow.sandbox.sandbox import _validate_extra_env

    _HARNESS_OK = True
except ImportError:  # pragma: no cover — kernel env
    LocalSandbox = object  # type: ignore[assignment,misc]
    LocalSandboxProvider = object  # type: ignore[assignment,misc]

    def _validate_extra_env(_env) -> None:
        return None

    _HARNESS_OK = False


class EwcpSandbox(LocalSandbox):  # type: ignore[misc]
    """LocalSandbox with the EWCP command boundary: netns + wrapper +
    env whitelist + ``EWCP_AGENT_CMD_TIMEOUT_S`` default timeout."""

    def __init__(
        self,
        id: str,
        path_mappings=None,
        *,
        wrapper: Path,
        rlimits: dict,
        use_unshare: bool,
        soft_proxy_port: int | None = None,
        cfg_cmd_timeout_s: float = 120.0,
    ) -> None:
        if not _HARNESS_OK:
            raise KernelError("EwcpSandbox requires deerflow-harness")
        super().__init__(id, path_mappings=path_mappings)
        self._wrapper = Path(wrapper)
        self._rlimits = dict(rlimits)
        self._use_unshare = use_unshare
        self._soft_proxy_port = soft_proxy_port
        self._cfg_cmd_timeout_s = cfg_cmd_timeout_s

    def _workspace_dir(self) -> Path:
        for m in self.path_mappings:
            if m.container_path == "/mnt/user-data/workspace":
                return Path(m.local_path)
        raise KernelError(
            "ewcp sandbox has no /mnt/user-data/workspace mapping"
        )

    def execute_command(
        self,
        command: str,
        env: dict[str, str] | None = None,
        timeout: float | None = None,
    ) -> str:
        if os.name == "nt":
            raise KernelError("ewcp sandbox is posix-only")
        _validate_extra_env(env)  # POSIX-name check (shared contract)
        extra, rejected = filter_extra_env(env)
        if rejected:
            logger.info("ewcp sandbox dropped env keys: %s", rejected)
        resolved = self._resolve_paths_in_command(command)
        workspace = self._workspace_dir()
        sandbox_env = build_ewcp_sandbox_env(
            workspace,
            self._rlimits,
            extra=extra,
            soft_proxy_port=self._soft_proxy_port,
        )
        if timeout is None:
            timeout = float(
                os.environ.get(
                    "EWCP_AGENT_CMD_TIMEOUT_S",
                    str(self._cfg_cmd_timeout_s),
                )
            )
        wrapped = build_ewcp_command(
            resolved,
            wrapper=self._wrapper,
            use_unshare=self._use_unshare,
        )
        stdout, stderr, returncode, timed_out = self._run_posix_command(
            ["/bin/sh", "-c", wrapped], timeout, sandbox_env
        )
        output = stdout
        if stderr:
            output += f"\nStd Error:\n{stderr}" if output else stderr
        if timed_out:
            notice = self._format_timeout_notice(timeout)
            output += f"\n{notice}" if output else notice
            output += "\nExit Code: 124"
        elif returncode != 0:
            output += f"\nExit Code: {returncode}"
        final_output = output if output else "(no output)"
        return self._reverse_resolve_paths_in_output(final_output)


class EwcpSandboxProvider(LocalSandboxProvider):  # type: ignore[misc]
    """Routes ``ewcp-`` users to ``EwcpSandbox``; everything else is
    the stock LocalSandboxProvider path (interactive lane untouched)."""

    def __init__(
        self,
        *args,
        cfg=None,
        wrapper_bin: Path | None = None,
        rlimits: dict | None = None,
        **kwargs,
    ) -> None:
        if not _HARNESS_OK:
            raise KernelError("EwcpSandboxProvider requires deerflow-harness")
        super().__init__(*args, **kwargs)
        net_mode = getattr(cfg, "net_mode", "deny_all") if cfg else "deny_all"
        if net_mode != "deny_all":
            raise NotImplementedError(
                f"net_mode {net_mode!r} reserved — v1 enforces deny_all only"
            )
        self._cfg = cfg
        self._rlimits = dict(
            rlimits or getattr(cfg, "rlimits", None) or {}
        )
        self._wrapper_bin = Path(wrapper_bin) if wrapper_bin else None
        self._proxy: EgressProxy | None = None

    def _net_flags(self) -> tuple[bool, int | None]:
        """(use_unshare, soft_proxy_port) for a new EWCP sandbox."""
        if probe_unshare_netns():
            return True, None
        if self._proxy is None:
            self._proxy = EgressProxy()
            logger.warning(
                "unprivileged userns unavailable — sandbox_net=soft "
                "(loopback deny-all proxy, env-based; bypassable)"
            )
        return False, self._proxy.start()

    def _make_sandbox(self, sandbox_id: str, mappings) -> EwcpSandbox:
        wrapper = ensure_wrapper(
            self._wrapper_bin or Path.home() / ".ewcp" / "_sandbox_bin"
        )
        use_unshare, proxy_port = self._net_flags()
        return EwcpSandbox(
            sandbox_id,
            path_mappings=mappings,
            wrapper=wrapper,
            rlimits=self._rlimits,
            use_unshare=use_unshare,
            soft_proxy_port=proxy_port,
            cfg_cmd_timeout_s=getattr(self._cfg, "cmd_timeout_s", 120.0)
            if self._cfg
            else 120.0,
        )

    def acquire(
        self, thread_id: str | None = None, *, user_id: str | None = None
    ) -> str:
        if not (thread_id and user_id and user_id.startswith("ewcp-")):
            return super().acquire(thread_id, user_id=user_id)
        effective_user_id = self._effective_acquire_user_id(user_id)
        skill_projection = self._ensure_skills_projection(
            effective_user_id, thread_id=thread_id
        )
        key = self._thread_key(thread_id, effective_user_id)
        from deerflow.config.paths import get_paths

        policy_scoped = bool(
            skill_projection is not None
            and skill_projection.public.parent
            == get_paths().thread_skills_view_dir(
                thread_id, user_id=effective_user_id
            )
        )
        new_mappings = self._without_managed_skill_mappings(
            list(self._path_mappings), policy_scoped=policy_scoped
        )
        new_mappings += self._build_thread_path_mappings(
            thread_id,
            user_id=effective_user_id,
            skill_projection=skill_projection,
        )
        with self._lock:
            cached = self._thread_sandboxes.get(key)
            if (
                cached is None
                or cached.path_mappings != new_mappings
                or not isinstance(cached, EwcpSandbox)
            ):
                replacement = self._make_sandbox(
                    self._sandbox_id_for_thread(
                        thread_id, effective_user_id
                    ),
                    new_mappings,
                )
                if cached is not None:
                    replacement._agent_written_paths.update(
                        cached._agent_written_paths
                    )
                cached = replacement
                self._thread_sandboxes[key] = cached
                self._evict_until_within_cap_locked()
            else:
                self._thread_sandboxes.move_to_end(key)
            return cached.id
