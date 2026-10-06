"""EWCP sandbox env — whitelist (spec 005 §4.2).

Stricter than the fork's ``build_sandbox_env`` (a blacklist): the
sandboxed command inherits NOTHING from ``os.environ`` — only the
pinned whitelist plus ``EWCP_*`` bookkeeping vars, plus proxy vars in
soft mode. Secret injection (per-capability) is a slice-2 TODO: v1
always passes ``extra=None``.

Model-supplied tool ``env`` args go through ``filter_extra_env``:
POSIX-name shape plus a reject set — a model can only carry harmless
vars (``FOO=1``), never hijack PATH/HOME/proxies/EWCP_/secrets.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

_PINNED_PATH = "/usr/local/bin:/usr/bin:/bin"
_NAME_RE = re.compile(r"^[A-Z_][A-Z0-9_]*$")
_EXACT_REJECT = {"PATH", "HOME"}
_PREFIX_REJECT = ("LD_", "EWCP_")
_SUFFIX_REJECT = "_PROXY"
_SUBSTRING_REJECT = ("KEY", "SECRET", "TOKEN", "PASS")


def _env_arg_rejected(name: str) -> bool:
    """Reason a model-supplied env key is refused — True = reject."""
    if not _NAME_RE.fullmatch(name):
        return True
    if name in _EXACT_REJECT or name.endswith(_SUFFIX_REJECT):
        return True
    if name.startswith(_PREFIX_REJECT):
        return True
    return any(s in name for s in _SUBSTRING_REJECT)


def filter_extra_env(
    extra: dict[str, str] | None,
) -> tuple[dict[str, str], list[str]]:
    """Split model-supplied env into (kept, rejected-keys)."""
    if not extra:
        return {}, []
    kept: dict[str, str] = {}
    rejected: list[str] = []
    for k, v in extra.items():
        if _env_arg_rejected(k):
            rejected.append(k)
        else:
            kept[k] = v
    return kept, rejected


def build_ewcp_sandbox_env(
    workspace: Path,
    rlimits: dict,
    *,
    extra: dict[str, str] | None = None,
    soft_proxy_port: int | None = None,
    egress_port: int | None = None,
    egress_sock: str | None = None,
    fwd_port: int | None = None,
    bin_dir: Path | None = None,
    jail=None,
) -> dict[str, str]:
    """Whitelist env for a sandboxed command.

    ``HOME``/``TMPDIR`` pin into the workspace so relative writes and
    ``cd ~`` land inside it — cheap mitigation for the missing fs jail
    (NOT a security boundary; see spec §4 residual note).

    ``soft_proxy_port`` is the deny-all soft-mode proxy (loopback TCP,
    ``NO_PROXY`` preserved). ``egress_port`` is the allowlist bridge —
    the in-netns forwarder the jail script spawns; no ``NO_PROXY`` is
    set there: a bypass list would let allowlisted targets skip the
    gate. ``jail`` (a ``JailSpec``) emits the EWCP_JAIL_* vars
    ``ewcp-jail.sh`` reads before chroot.
    """
    workspace = Path(workspace)
    env = {
        "PATH": _PINNED_PATH,
        "HOME": str(workspace),
        "TMPDIR": str(workspace / "tmp"),
        "LANG": "C.UTF-8",
        "LC_ALL": "C.UTF-8",
        "LC_CTYPE": "C.UTF-8",
        "TZ": os.environ.get("TZ", "UTC"),
        "EWCP_WORKSPACE": str(workspace),
        "EWCP_CPU_S": str(int(rlimits["cpu_s"])),
        "EWCP_AS_KB": str(int(rlimits["as_bytes"]) // 1024),
        "EWCP_FSIZE_BLK": str(int(rlimits["fsize_bytes"]) // 512),
        "EWCP_NOFILE": str(int(rlimits["nofile"])),
        "EWCP_NPROC": str(int(rlimits["nproc"])),
    }
    if soft_proxy_port is not None:
        proxy = f"http://127.0.0.1:{soft_proxy_port}"
        env.update(
            {
                "HTTP_PROXY": proxy,
                "HTTPS_PROXY": proxy,
                "http_proxy": proxy,
                "https_proxy": proxy,
                "NO_PROXY": "localhost,127.0.0.1",
                "no_proxy": "localhost,127.0.0.1",
            }
        )
    elif egress_port is not None:
        proxy = f"http://127.0.0.1:{egress_port}"
        env.update(
            {
                "HTTP_PROXY": proxy,
                "HTTPS_PROXY": proxy,
                "http_proxy": proxy,
                "https_proxy": proxy,
            }
        )
    if jail is not None or bin_dir is not None:
        env["EWCP_JAIL_BIN"] = str(jail.bin_dir if jail else bin_dir)
    if jail is not None:
        env["EWCP_JAIL_ROOT"] = str(jail.root)
        env["EWCP_JAIL_ETC"] = str(jail.etc_dir)
        env["EWCP_JAIL_BINDS"] = ":".join(
            f"{lp}@{cp}" for lp, cp in jail.binds
        )
        if jail.egress_sock and egress_sock is None:
            egress_sock, fwd_port = jail.egress_sock, jail.fwd_port
    if egress_sock:
        env["EWCP_EGRESS_SOCK"] = str(egress_sock)
        env["EWCP_FWD_PORT"] = str(fwd_port)
    kept, _ = filter_extra_env(extra)
    env.update(kept)
    return env
