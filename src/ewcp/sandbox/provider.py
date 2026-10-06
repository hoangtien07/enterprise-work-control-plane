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
a deny-all netns, and — when the jail probe passes — inside the
userns+mountns+pidns chroot built by ``ewcp-jail.sh``. Probe failures
degrade to the v1 soft mode (loopback EgressProxy + env whitelist) with
``sandbox_net="soft"`` / ``sandbox_fs="none"`` on the run view.
``net_mode="allowlist"`` keeps the netns closed but bridges
``127.0.0.1:FWD`` inside it to the kernel's unix-socket EgressProxy,
which only forwards allowlisted hosts. Ordinary threads delegate to
the stock ``LocalSandboxProvider`` path unchanged.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

from ewcp.kernel.errors import KernelError

from .env import build_ewcp_sandbox_env, filter_extra_env
from .exec_wrapper import ensure_wrapper
from .jail import (
    EGRESS_FWD_PORT,
    JailSpec,
    ensure_egress_forwarder,
    ensure_jail,
    ensure_jail_etc,
    jail_root_for,
    probe_jail,
    sweep_jail_roots,
)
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


NET_MODES = ("deny_all", "allowlist")


def _resolve_flags(
    *, net_mode: str, fs_jail: bool, unshare_ok: bool, jail_ok: bool
) -> dict:
    """Pure flag decision (unit-tested kernel-side; the provider is
    only loadable inside the harness env).

    jail requires userns — ``jail_ok`` is only consulted when the
    unshare probe passed. ``soft_proxy`` = loopback TCP proxy +
    env injection (deny-all or allowlist); ``egress_unix`` = the
    netns loopback→unix-socket bridge (allowlist hard mode only).
    """
    if net_mode not in NET_MODES:
        raise ValueError(
            f"net_mode {net_mode!r} must be one of {NET_MODES}"
        )
    flags = {
        "use_unshare": unshare_ok,
        "use_jail": bool(unshare_ok and fs_jail and jail_ok),
        "soft_proxy": not unshare_ok,
        "egress_unix": bool(unshare_ok and net_mode == "allowlist"),
    }
    return flags


class EwcpSandbox(LocalSandbox):  # type: ignore[misc]
    """LocalSandbox with the EWCP command boundary: netns + fs jail +
    rlimit wrapper + env whitelist + ``EWCP_AGENT_CMD_TIMEOUT_S``
    default timeout."""

    def __init__(
        self,
        id: str,
        path_mappings=None,
        *,
        wrapper: Path,
        rlimits: dict,
        use_unshare: bool,
        jail_script: Path | None = None,
        jail: JailSpec | None = None,
        bin_dir: Path | None = None,
        egress_sock: str | None = None,
        fwd_port: int | None = None,
        soft_proxy_port: int | None = None,
        egress_port: int | None = None,
        cfg_cmd_timeout_s: float = 120.0,
    ) -> None:
        if not _HARNESS_OK:
            raise KernelError("EwcpSandbox requires deerflow-harness")
        super().__init__(id, path_mappings=path_mappings)
        self._wrapper = Path(wrapper)
        self._rlimits = dict(rlimits)
        self._use_unshare = use_unshare
        self._jail_script = Path(jail_script) if jail_script else None
        self._jail = jail
        self._bin_dir = bin_dir
        self._egress_sock = egress_sock
        self._fwd_port = fwd_port
        self._soft_proxy_port = soft_proxy_port
        self._egress_port = egress_port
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
            egress_port=self._egress_port,
            egress_sock=self._egress_sock,
            fwd_port=self._fwd_port,
            bin_dir=self._bin_dir,
            jail=self._jail,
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
            jail=self._jail_script,
            jail_root=self._jail.root if self._jail else None,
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
        if net_mode not in NET_MODES:
            raise ValueError(
                f"net_mode {net_mode!r} must be one of {NET_MODES}"
            )
        self._cfg = cfg
        self._net_mode = net_mode
        self._net_allowlist = tuple(
            getattr(cfg, "net_allowlist", ()) or ()
        )
        self._fs_jail = bool(getattr(cfg, "fs_jail", True) if cfg else True)
        self._rlimits = dict(
            rlimits or getattr(cfg, "rlimits", None) or {}
        )
        self._wrapper_bin = Path(wrapper_bin) if wrapper_bin else None
        self._proxy: EgressProxy | None = None
        self._unix_proxy: EgressProxy | None = None

    def _bin_dir(self) -> Path:
        return self._wrapper_bin or Path.home() / ".ewcp" / "_sandbox_bin"

    def _flags(self) -> dict:
        """Resolved sandbox flags for a new EWCP sandbox — the probes
        are process-cached; the proxies are per-provider singletons."""
        flags = _resolve_flags(
            net_mode=self._net_mode,
            fs_jail=self._fs_jail,
            unshare_ok=probe_unshare_netns(),
            jail_ok=probe_jail() if self._fs_jail else False,
        )
        if self._fs_jail and flags["use_unshare"] and not flags["use_jail"]:
            logger.warning(
                "fs jail probe failed — sandbox_fs=none "
                "(cwd pin + env whitelist only)"
            )
        if flags["soft_proxy"] and self._proxy is None:
            self._proxy = EgressProxy(
                allowlist=self._net_allowlist
                if self._net_mode == "allowlist"
                else ()
            )
            logger.warning(
                "unprivileged userns unavailable — sandbox_net=%s-soft "
                "(loopback proxy, env-based; bypassable)",
                self._net_mode,
            )
        if flags["egress_unix"] and self._unix_proxy is None:
            self._unix_proxy = EgressProxy(allowlist=self._net_allowlist)
        if flags["use_jail"]:
            sweep_jail_roots(self._bin_dir())
        return flags

    def _make_sandbox(self, sandbox_id: str, mappings) -> EwcpSandbox:
        bin_dir = self._bin_dir()
        wrapper = ensure_wrapper(bin_dir)
        flags = self._flags()
        jail = None
        entry_script = None
        egress_sock = None
        egress_port = None
        soft_proxy_port = None
        if flags["use_jail"]:
            jail = JailSpec(
                root=jail_root_for(bin_dir, sandbox_id),
                bin_dir=bin_dir,
                etc_dir=ensure_jail_etc(bin_dir),
                binds=tuple(
                    (str(m.local_path), str(m.container_path))
                    for m in mappings
                ),
            )
        if flags["egress_unix"]:
            egress_sock = str(
                self._unix_proxy.start_unix(bin_dir / "egress.sock")
            )
            ensure_egress_forwarder(bin_dir)
            egress_port = EGRESS_FWD_PORT
            if jail is not None:
                jail = JailSpec(
                    root=jail.root,
                    bin_dir=jail.bin_dir,
                    etc_dir=jail.etc_dir,
                    binds=jail.binds,
                    egress_sock=egress_sock,
                    fwd_port=EGRESS_FWD_PORT,
                )
        if flags["use_jail"] or flags["egress_unix"]:
            # ewcp-jail.sh is the ns entrypoint for both duties (fs jail
            # and/or the allowlist forwarder); it execs the wrapper.
            entry_script = ensure_jail(bin_dir)
        if flags["soft_proxy"]:
            soft_proxy_port = self._proxy.start()
        return EwcpSandbox(
            sandbox_id,
            path_mappings=mappings,
            wrapper=wrapper,
            rlimits=self._rlimits,
            use_unshare=flags["use_unshare"],
            jail_script=entry_script,
            jail=jail,
            bin_dir=bin_dir if entry_script else None,
            egress_sock=None if jail else egress_sock,
            fwd_port=None if jail else EGRESS_FWD_PORT,
            soft_proxy_port=soft_proxy_port,
            egress_port=egress_port,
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
