"""Network policy for the general lane (spec 005 §4.3).

Two modes, both fail-closed:

- ``deny_all`` (default): ``unshare --user --map-root-user --net`` — a
  fresh empty netns (no loopback, no DNS, no route; every outbound
  socket fails immediately).
- ``allowlist``: same netns, but the jail script brings loopback up
  and spawns ``ewcp-egress-fwd.py`` bridging ``127.0.0.1:FWD`` to a
  path-based unix socket owned by ``EgressProxy`` — unix path sockets
  cross netns, TCP does not. The proxy forwards only allowlisted
  ``CONNECT``/absolute-form targets; raw egress still has no route.
  The agent may bypass the forwarder and talk proxy protocol to the
  socket directly — it lands on the same allowlist check.

When unprivileged userns is unavailable the provider degrades to soft
mode: a per-process loopback ``EgressProxy`` bound on TCP with the
same allowlist (empty under deny_all = denies every request) plus
``HTTP_PROXY`` env injection. Soft mode is env-based and bypassable by
a determined subprocess — runs flag ``sandbox_net="soft"`` in the run
view and a boot WARN is logged.

Neither layer is a VM-grade security boundary; containment is netns +
fs jail + rlimits + env whitelist + HOME/TMPDIR pinning.
"""

from __future__ import annotations

import functools
import logging
import shlex
import socket
import socketserver
import subprocess
import threading
from pathlib import Path

from .jail import UNSHARE_JAIL_ARGS

logger = logging.getLogger(__name__)

UNSHARE_ARGV = ("unshare", "--user", "--map-root-user", "--net")

_PROXY_IDLE_TIMEOUT_S = 120.0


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
    command: str,
    *,
    wrapper: Path,
    use_unshare: bool,
    jail: Path | None = None,
    jail_root: Path | None = None,
) -> str:
    """Wrap a bash command through the rlimit wrapper (+ netns/jail).

    ``jail`` selects the jail script as the unshare'd entrypoint (it
    execs ``ewcp-exec.sh`` itself); ``jail_root`` is the host-side
    skeleton dir swept after unshare returns.
    """
    inner = f"/bin/sh {shlex.quote(str(jail or wrapper))} {shlex.quote(command)}"
    if not use_unshare:
        return inner
    argv = " ".join(UNSHARE_ARGV)
    if jail is not None:
        argv += " " + " ".join(UNSHARE_JAIL_ARGS)
    line = f"{argv} {inner}"
    if jail_root is not None:
        line += (
            f"; rc=$?; rm -rf {shlex.quote(str(jail_root))} 2>/dev/null;"
            " exit $rc"
        )
    return line


def _split_authority(authority: str) -> tuple[str, int | None]:
    """CONNECT/absolute-form authority → (host, port|None)."""
    host, sep, port = authority.rpartition(":")
    if sep and port.isdigit():
        return host.strip("[]").lower(), int(port)
    return authority.strip("[]").lower(), None


def _splice(a: socket.socket, b: socket.socket, timeout_s: float) -> None:
    """Shuttle bytes between two sockets until either side closes."""
    for s in (a, b):
        s.settimeout(timeout_s)

    def pump(src: socket.socket, dst: socket.socket) -> None:
        try:
            while True:
                data = src.recv(65536)
                if not data:
                    break
                dst.sendall(data)
        except OSError:
            pass
        finally:
            try:
                dst.shutdown(socket.SHUT_WR)
            except OSError:
                pass

    t = threading.Thread(target=pump, args=(a, b), daemon=True)
    t.start()
    pump(b, a)


class _ProxyHandler(socketserver.StreamRequestHandler):
    """HTTP forward proxy honoring the server's host allowlist.

    - ``CONNECT host:port`` → upstream connect iff allowed, then a raw
      bidirectional tunnel (this is the HTTPS path).
    - ``METHOD http://host[:port]/path`` → rewritten to origin-form and
      forwarded to host:port iff allowed (the plain-HTTP path).
    - anything else (origin-form, unknown scheme) → 403.
    """

    server: "_ProxyServer"

    def _deny(self) -> None:
        body = b"ewcp sandbox: egress denied"
        self.wfile.write(
            b"HTTP/1.1 403 Forbidden\r\nContent-Length: "
            + str(len(body)).encode()
            + b"\r\nConnection: close\r\n\r\n"
            + body
        )

    def _bad_gateway(self) -> None:
        body = b"ewcp sandbox: upstream unreachable"
        self.wfile.write(
            b"HTTP/1.1 502 Bad Gateway\r\nContent-Length: "
            + str(len(body)).encode()
            + b"\r\nConnection: close\r\n\r\n"
            + body
        )

    def _read_headers(self) -> list[tuple[str, str]] | None:
        headers = []
        for _ in range(200):
            try:
                line = self.rfile.readline(65537)
            except OSError:
                return None
            if not line:
                return None
            text = line.decode("latin-1").strip()
            if not text:
                return headers
            k, _, v = text.partition(":")
            headers.append((k.strip(), v.strip()))
        return None

    def handle(self) -> None:
        try:
            line = self.rfile.readline(65537)
        except OSError:
            return
        if not line:
            return
        try:
            method, target, _ver = line.decode("latin-1").split(" ", 2)
        except ValueError:
            self._deny()
            return
        if method == "CONNECT":
            self._connect(target.strip())
        elif target.startswith("http://") or target.startswith("https://"):
            self._absolute_form(method, target)
        else:
            self._deny()

    def _allowed(self, host: str, port: int) -> bool:
        allowlist = self.server.allowlist
        return f"{host}:{port}" in allowlist or (
            host in allowlist and port in (80, 443)
        )

    def _connect(self, target: str) -> None:
        host, port = _split_authority(target)
        port = port or 443
        headers = self._read_headers()
        if headers is None:
            return
        if not self._allowed(host, port):
            self._deny()
            return
        try:
            upstream = socket.create_connection((host, port), 15)
        except OSError:
            self._bad_gateway()
            return
        self.wfile.write(b"HTTP/1.1 200 Connection Established\r\n\r\n")
        self.wfile.flush()
        _splice(self.connection, upstream, _PROXY_IDLE_TIMEOUT_S)

    def _absolute_form(self, method: str, target: str) -> None:
        scheme, _, rest = target.partition("://")
        authority, _, path = rest.partition("/")
        host, port = _split_authority(authority)
        port = port or (443 if scheme == "https" else 80)
        headers = self._read_headers()
        if headers is None:
            return
        if not self._allowed(host, port):
            self._deny()
            return
        try:
            upstream = socket.create_connection((host, port), 15)
        except OSError:
            self._bad_gateway()
            return
        out = [f"{method} /{path} HTTP/1.1\r\n".encode("latin-1")]
        for k, v in headers:
            kl = k.lower()
            if kl.startswith("proxy-") or kl in ("connection", "keep-alive"):
                continue
            out.append(f"{k}: {v}\r\n".encode("latin-1"))
        out.append(b"Connection: close\r\n\r\n")
        upstream.sendall(b"".join(out))
        _splice(self.connection, upstream, _PROXY_IDLE_TIMEOUT_S)


class _ProxyServer(socketserver.ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = True
    allowlist: frozenset = frozenset()


class _UnixProxyServer(
    socketserver.ThreadingMixIn, socketserver.UnixStreamServer
):
    daemon_threads = True
    allowlist: frozenset = frozenset()


class EgressProxy:
    """Allowlist-gated egress sink.

    ``start()`` binds TCP loopback (soft mode — env-injected
    ``HTTP_PROXY``); ``start_unix(path)`` binds a filesystem socket
    reachable from inside the sandbox netns (hard allowlist mode).
    An empty allowlist denies everything — the deny_all soft mode.
    """

    def __init__(self, allowlist: tuple | list = ()) -> None:
        self.allowlist = frozenset(h.lower() for h in allowlist)
        self._server: socketserver.BaseServer | None = None
        self._thread: threading.Thread | None = None
        self._unix_path: Path | None = None

    def _serve(self, server: socketserver.BaseServer):
        server.allowlist = self.allowlist
        self._server = server
        self._thread = threading.Thread(
            target=server.serve_forever, daemon=True
        )
        self._thread.start()
        return server

    def start(self) -> int:
        if self._server is not None:
            return self._server.server_address[1]
        return self._serve(
            _ProxyServer(("127.0.0.1", 0), _ProxyHandler)
        ).server_address[1]

    def start_unix(self, path) -> Path:
        """Bind AF_UNIX at ``path`` — reachable across netns."""
        if self._server is not None:
            return self._unix_path
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            path.unlink()
        self._unix_path = path
        self._serve(_UnixProxyServer(str(path), _ProxyHandler))
        return path

    @property
    def port(self) -> int | None:
        if self._server is None or self._unix_path is not None:
            return None
        return self._server.server_address[1]

    @property
    def sock_path(self) -> Path | None:
        return self._unix_path

    def stop(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
        if self._unix_path is not None:
            try:
                self._unix_path.unlink()
            except OSError:
                pass
            self._unix_path = None
