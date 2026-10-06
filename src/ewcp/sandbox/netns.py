"""Network policy for the general lane (spec 005 §4.3).

v1 hard-enforces exactly one mode: ``deny_all`` via
``unshare --user --map-root-user --net`` — a fresh empty netns (no
loopback, no DNS, no route; every outbound socket fails immediately).

When unprivileged userns is unavailable the provider degrades to soft
mode: a per-process loopback ``EgressProxy`` with an empty allowlist
(denies every CONNECT/forward) plus ``HTTP_PROXY`` env injection. Soft
mode is env-based and bypassable by a determined subprocess — runs
flag ``sandbox_net="soft"`` in the run view and a boot WARN is logged.
Neither layer is a security boundary (LocalSandbox is not one either);
containment is netns + rlimits + env whitelist + HOME/TMPDIR pinning.
"""

from __future__ import annotations

import functools
import logging
import shlex
import socketserver
import subprocess
import threading
from pathlib import Path

logger = logging.getLogger(__name__)

UNSHARE_ARGV = ("unshare", "--user", "--map-root-user", "--net")


@functools.lru_cache(maxsize=1)
def probe_unshare_netns() -> bool:
    """Boot-time probe (cached per-process): ``unshare -Urn true``."""
    try:
        return (
            subprocess.run(
                [*UNSHARE_ARGV, "true"],
                capture_output=True,
                timeout=10,
            ).returncode
            == 0
        )
    except (OSError, subprocess.SubprocessError):
        return False


def reset_probe_cache() -> None:
    probe_unshare_netns.cache_clear()


def build_ewcp_command(
    command: str, *, wrapper: Path, use_unshare: bool
) -> str:
    """Wrap a bash command through the rlimit wrapper (+ netns)."""
    line = f"/bin/sh {shlex.quote(str(wrapper))} {shlex.quote(command)}"
    if use_unshare:
        line = " ".join(UNSHARE_ARGV) + " " + line
    return line


class _DenyAllHandler(socketserver.StreamRequestHandler):
    """Replies 403 to every request — the allowlist is empty."""

    def handle(self) -> None:
        try:
            self.rfile.readline(65536)
        except OSError:
            return
        body = b"ewcp sandbox: egress denied (soft mode)"
        self.wfile.write(
            b"HTTP/1.1 403 Forbidden\r\nContent-Length: "
            + str(len(body)).encode()
            + b"\r\nConnection: close\r\n\r\n"
            + body
        )


class _Server(socketserver.ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = True


class EgressProxy:
    """Loopback-only deny-all proxy — the soft-mode egress sink."""

    def __init__(self) -> None:
        self._server: _Server | None = None
        self._thread: threading.Thread | None = None

    def start(self) -> int:
        if self._server is not None:
            return self._server.server_address[1]
        self._server = _Server(("127.0.0.1", 0), _DenyAllHandler)
        self._thread = threading.Thread(
            target=self._server.serve_forever, daemon=True
        )
        self._thread.start()
        return self._server.server_address[1]

    @property
    def port(self) -> int | None:
        return self._server.server_address[1] if self._server else None

    def stop(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
