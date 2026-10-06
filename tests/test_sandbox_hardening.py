"""M-EA5-A sandbox hardening — fs jail + net allowlist mode (spec 005 §4).

fs jail: ``unshare --user --map-root-user --net --mount
--propagation private --pid --fork`` then bind-mount a minimal root
(ro /bin /usr /lib /lib64 /sbin, skeleton /etc, char-only /dev, fresh
/proc for the new pid ns) + rw workspace binds + chroot — the
bubblewrap pattern rebuilt from util-linux primitives, no bwrap, no
root.

allowlist net: the netns stays (no route out); loopback comes up and a
tiny forwarder bridges 127.0.0.1:FWD -> a path-based unix socket owned
by the kernel's EgressProxy, which allowlist-gates CONNECT and
absolute-form requests. Raw egress still fails — the unix socket lands
on the same allowlist check.
"""

from __future__ import annotations

import http.client
import http.server
import os
import socket
import subprocess
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from ewcp.foundation.port import FoundationConfig
from ewcp.sandbox.env import build_ewcp_sandbox_env
from ewcp.sandbox.exec_wrapper import ensure_wrapper
from ewcp.sandbox.jail import (
    JailSpec,
    ensure_egress_forwarder,
    ensure_jail,
    ensure_jail_etc,
    probe_jail,
)
from ewcp.sandbox.netns import (
    EgressProxy,
    build_ewcp_command,
    probe_unshare_netns,
)
from ewcp.sandbox.provider import _resolve_flags

RLIMITS = {
    "cpu_s": 120,
    "as_bytes": 2 << 30,
    "fsize_bytes": 256 << 20,
    "nofile": 256,
    "nproc": 128,
}

FWD_PORT = 18387


def _workspace(tmp_path: Path) -> Path:
    ws = tmp_path / "ws"
    (ws / "tmp").mkdir(parents=True, exist_ok=True)
    return ws


def _jail_setup(tmp_path: Path, **spec_kw):
    """Build the scripts + env a jailed command runs under."""
    bin_dir = tmp_path / "bin"
    wrapper = ensure_wrapper(bin_dir)
    jail_sh = ensure_jail(bin_dir)
    etc = ensure_jail_etc(bin_dir)
    ensure_egress_forwarder(bin_dir)
    ws = _workspace(tmp_path)
    spec = JailSpec(
        root=tmp_path / "jail-root",
        bin_dir=bin_dir,
        etc_dir=etc,
        binds=((str(ws), "/mnt/user-data/workspace"),),
        **spec_kw,
    )
    env = build_ewcp_sandbox_env(ws, RLIMITS, jail=spec)
    return wrapper, jail_sh, spec, env, ws


def _run_jailed(command: str, tmp_path: Path, **spec_kw) -> subprocess.CompletedProcess:
    wrapper, jail_sh, spec, env, _ws = _jail_setup(tmp_path, **spec_kw)
    wrapped = build_ewcp_command(
        command,
        wrapper=wrapper,
        jail=jail_sh,
        jail_root=spec.root,
        use_unshare=True,
    )
    return subprocess.run(
        ["/bin/sh", "-c", wrapped],
        capture_output=True,
        text=True,
        env=env,
        timeout=60,
    )


NEEDS_JAIL = pytest.mark.skipif(
    os.name != "posix" or not (probe_unshare_netns() and probe_jail()),
    reason="unprivileged userns/mountns unavailable on this host",
)


class TestJailProbe:
    def test_probe_returns_bool(self):
        assert isinstance(probe_jail(), bool)


class TestJailSpecEnv:
    def test_env_carries_jail_vars(self, tmp_path):
        _w, _j, spec, env, ws = _jail_setup(tmp_path)
        assert env["EWCP_JAIL_ROOT"] == str(spec.root)
        assert env["EWCP_JAIL_BIN"] == str(spec.bin_dir)
        assert env["EWCP_JAIL_ETC"] == str(spec.etc_dir)
        assert env["EWCP_JAIL_BINDS"] == f"{ws}@/mnt/user-data/workspace"
        assert "EWCP_EGRESS_SOCK" not in env

    def test_env_carries_egress_when_set(self, tmp_path):
        _w, _j, _s, env, _ws = _jail_setup(
            tmp_path,
            egress_sock=str(tmp_path / "bin" / "egress.sock"),
            fwd_port=FWD_PORT,
        )
        assert env["EWCP_EGRESS_SOCK"].endswith("egress.sock")
        assert env["EWCP_FWD_PORT"] == str(FWD_PORT)


class TestJailScriptNoChroot:
    """fs_jail=off kill-switch: EWCP_JAIL_ROOT unset → the entrypoint
    execs the wrapper directly (no mounts, no chroot)."""

    def test_nochroot_path_runs_wrapper(self, tmp_path):
        ws = _workspace(tmp_path)
        bin_dir = tmp_path / "bin"
        ensure_wrapper(bin_dir)
        jail_sh = ensure_jail(bin_dir)
        env = build_ewcp_sandbox_env(ws, RLIMITS, bin_dir=bin_dir)
        out = subprocess.run(
            ["/bin/sh", str(jail_sh), "pwd"],
            capture_output=True,
            text=True,
            env=env,
            timeout=30,
        )
        assert out.returncode == 0
        assert out.stdout.strip() == str(ws)


class TestBuildCommandJail:
    def test_jail_line_has_mount_pid_fork(self, tmp_path):
        wrapped = build_ewcp_command(
            "true",
            wrapper=tmp_path / "w.sh",
            jail=tmp_path / "jail.sh",
            jail_root=tmp_path / "j",
            use_unshare=True,
        )
        assert "unshare" in wrapped
        assert "--mount" in wrapped and "--propagation private" in wrapped
        assert "--pid" in wrapped and "--fork" in wrapped
        assert "jail.sh" in wrapped
        # skeleton cleanup is appended after unshare returns
        assert "rm -rf" in wrapped and "exit $rc" in wrapped

    def test_no_jail_line_unchanged(self, tmp_path):
        wrapped = build_ewcp_command(
            "true", wrapper=tmp_path / "w.sh", use_unshare=True
        )
        assert "--mount" not in wrapped and wrapped.startswith("unshare")
        assert "w.sh" in wrapped


@NEEDS_JAIL
class TestFsJail:
    def test_denies_host_etc(self, tmp_path):
        host_hostname = Path("/etc/hostname").read_text().strip()
        host_passwd_users = {
            l.split(":", 1)[0]
            for l in Path("/etc/passwd").read_text().splitlines()
        }
        out = _run_jailed(
            "cat /etc/hostname; echo HOST_RC=$?; cat /etc/passwd", tmp_path
        )
        assert "HOST_RC=1" in out.stdout
        assert host_hostname not in out.stdout
        # skeleton /etc/passwd must not carry the host's real accounts
        for user in host_passwd_users - {"root", "nobody"}:
            assert f"{user}:" not in out.stdout

    def test_jail_root_listing_minimal(self, tmp_path):
        out = _run_jailed("ls /", tmp_path)
        entries = set(out.stdout.split())
        assert "home" not in entries and "root" not in entries
        assert {"bin", "usr", "etc"} <= entries

    def test_workspace_read_write(self, tmp_path):
        _w, _j, spec, env, ws = _jail_setup(tmp_path)
        (ws / "in.txt").write_text("ws-content")
        wrapped = build_ewcp_command(
            "cat $EWCP_WORKSPACE/in.txt; echo made > $EWCP_WORKSPACE/new.txt",
            wrapper=_w,
            jail=_j,
            jail_root=spec.root,
            use_unshare=True,
        )
        out = subprocess.run(
            ["/bin/sh", "-c", wrapped],
            capture_output=True,
            text=True,
            env=env,
            timeout=60,
        )
        assert "ws-content" in out.stdout
        assert (ws / "new.txt").read_text().strip() == "made"

    def test_workspace_visible_at_container_path(self, tmp_path):
        ws = _workspace(tmp_path)
        (ws / "x.txt").write_text("via-container-path")
        out = _run_jailed(
            "cat /mnt/user-data/workspace/x.txt", tmp_path
        )
        assert "via-container-path" in out.stdout

    def test_cwd_is_workspace(self, tmp_path):
        _w, _j, spec, env, ws = _jail_setup(tmp_path)
        wrapped = build_ewcp_command(
            "pwd", wrapper=_w, jail=_j, jail_root=spec.root, use_unshare=True
        )
        out = subprocess.run(
            ["/bin/sh", "-c", wrapped],
            capture_output=True,
            text=True,
            env=env,
            timeout=60,
        )
        assert out.stdout.strip() == str(ws)

    def test_bin_dir_readonly(self, tmp_path):
        out = _run_jailed(
            "echo pwn > $EWCP_JAIL_BIN/pwned 2>/dev/null; echo RC=$?", tmp_path
        )
        assert "RC=0" not in out.stdout

    def test_usr_readonly(self, tmp_path):
        out = _run_jailed(
            "touch /usr/bin/ewcp-x 2>/dev/null; echo RC=$?", tmp_path
        )
        assert "RC=0" not in out.stdout
        assert not Path("/usr/bin/ewcp-x").exists()

    def test_pidns_hides_host_processes(self, tmp_path):
        host_procs = sum(1 for p in Path("/proc").iterdir() if p.name.isdigit())
        out = _run_jailed(
            "ls /proc | grep -E '^[0-9]+$' | wc -l", tmp_path
        )
        assert host_procs > 50  # sanity: host really has more
        assert int(out.stdout.strip()) < host_procs

    def test_extra_mapping_bound_both_forms(self, tmp_path):
        uploads = tmp_path / "up"
        uploads.mkdir()
        (uploads / "doc.txt").write_text("upload-body")
        _w, _j, spec, _env, ws = _jail_setup(tmp_path / "b2")
        spec = JailSpec(
            root=tmp_path / "jail-b2",
            bin_dir=spec.bin_dir,
            etc_dir=spec.etc_dir,
            binds=(
                (str(ws), "/mnt/user-data/workspace"),
                (str(uploads), "/mnt/user-data/uploads"),
            ),
        )
        env = build_ewcp_sandbox_env(ws, RLIMITS, jail=spec)
        wrapped = build_ewcp_command(
            "cat /mnt/user-data/uploads/doc.txt; cat %s/doc.txt" % uploads,
            wrapper=_w,
            jail=_j,
            jail_root=spec.root,
            use_unshare=True,
        )
        res = subprocess.run(
            ["/bin/sh", "-c", wrapped],
            capture_output=True,
            text=True,
            env=env,
            timeout=60,
        )
        assert res.stdout.count("upload-body") == 2


# ---------------------------------------------------------------- proxy


class _QuietHandler(http.server.BaseHTTPRequestHandler):
    body = b"ok"

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Length", str(len(self.body)))
        self.end_headers()
        self.wfile.write(self.body)

    def log_message(self, *_a):  # silence
        return


def _target_server():
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _QuietHandler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, srv.server_address[1]


class TestEgressProxyAllowlist:
    def test_connect_allowed(self):
        srv, tport = _target_server()
        proxy = EgressProxy(allowlist=(f"127.0.0.1:{tport}",))
        port = proxy.start()
        try:
            conn = socket.create_connection(("127.0.0.1", port), timeout=10)
            conn.sendall(
                f"CONNECT 127.0.0.1:{tport} HTTP/1.1\r\n"
                f"Host: 127.0.0.1:{tport}\r\n\r\n".encode()
            )
            buf = b""
            while b"\r\n\r\n" not in buf:
                chunk = conn.recv(4096)
                assert chunk, "proxy closed before CONNECT response"
                buf += chunk
            head, _, rest = buf.partition(b"\r\n\r\n")
            assert head.split(b"\r\n", 1)[0] == (
                b"HTTP/1.1 200 Connection Established"
            )
            # tunnel is live: a real GET through it reaches the target
            conn.sendall(b"GET /data.txt HTTP/1.0\r\nHost: x\r\n\r\n")
            data = rest
            while b"ok" not in data:
                chunk = conn.recv(4096)
                assert chunk, "tunnel closed before response"
                data += chunk
            assert b"ok" in data
            conn.close()
        finally:
            proxy.stop()
            srv.shutdown()

    def test_connect_denied_when_not_listed(self):
        srv, tport = _target_server()
        proxy = EgressProxy(allowlist=("127.0.0.1:9",))  # wrong port
        port = proxy.start()
        try:
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
            conn.request("CONNECT", f"127.0.0.1:{tport}")
            assert conn.getresponse().status == 403
            conn.close()
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
            conn.request("CONNECT", "other.example.com:443")
            assert conn.getresponse().status == 403
            conn.close()
        finally:
            proxy.stop()
            srv.shutdown()

    def test_bare_host_allows_only_80_443(self):
        proxy = EgressProxy(allowlist=("example.com",))
        port = proxy.start()
        try:
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
            conn.request("CONNECT", "example.com:8443")
            assert conn.getresponse().status == 403
            conn.close()
        finally:
            proxy.stop()

    def test_absolute_get_forwarded(self):
        srv, tport = _target_server()
        proxy = EgressProxy(allowlist=(f"127.0.0.1:{tport}",))
        port = proxy.start()
        try:
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
            conn.request(
                "GET", f"http://127.0.0.1:{tport}/data.txt",
                headers={"Host": "127.0.0.1"},
            )
            resp = conn.getresponse()
            body = resp.read()
            assert resp.status == 200
            assert body == b"ok"
            conn.close()
        finally:
            proxy.stop()
            srv.shutdown()

    def test_absolute_get_denied_host(self):
        srv, tport = _target_server()
        proxy = EgressProxy(allowlist=("127.0.0.1:1",))
        port = proxy.start()
        try:
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
            conn.request("GET", f"http://127.0.0.1:{tport}/data.txt")
            assert conn.getresponse().status == 403
            conn.close()
        finally:
            proxy.stop()
            srv.shutdown()

    def test_origin_form_denied(self):
        proxy = EgressProxy(allowlist=("127.0.0.1",))
        port = proxy.start()
        try:
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
            conn.request("GET", "/local-path", headers={"Host": "x"})
            assert conn.getresponse().status == 403
            conn.close()
        finally:
            proxy.stop()


class TestEgressProxyUnix:
    def test_unix_listener_serves_allowlist(self, tmp_path):
        srv, tport = _target_server()
        proxy = EgressProxy(allowlist=(f"127.0.0.1:{tport}",))
        sock = tmp_path / "egress.sock"
        proxy.start_unix(sock)
        try:
            conn = socket.socket(socket.AF_UNIX)
            conn.settimeout(10)
            conn.connect(str(sock))
            conn.sendall(
                f"CONNECT 127.0.0.1:{tport} HTTP/1.1\r\nHost: x\r\n\r\n".encode()
            )
            buf = conn.recv(4096)
            assert b" 200 " in buf
            conn.close()
        finally:
            proxy.stop()
            srv.shutdown()
        assert not sock.exists()  # stop() unlinks


# ------------------------------------------------- end-to-end allowlist


@NEEDS_JAIL
class TestAllowlistNetns:
    def test_allowlisted_fetch_ok_others_denied(self, tmp_path):
        allow_srv, allow_port = _target_server()
        deny_srv, deny_port = _target_server()
        bin_dir = tmp_path / "bin"
        wrapper = ensure_wrapper(bin_dir)
        jail_sh = ensure_jail(bin_dir)
        etc = ensure_jail_etc(bin_dir)
        ensure_egress_forwarder(bin_dir)
        ws = _workspace(tmp_path)
        sock = str(bin_dir / "egress.sock")
        proxy = EgressProxy(allowlist=(f"127.0.0.1:{allow_port}",))
        proxy.start_unix(sock)
        try:
            spec = JailSpec(
                root=tmp_path / "jail",
                bin_dir=bin_dir,
                etc_dir=etc,
                binds=((str(ws), "/mnt/user-data/workspace"),),
                egress_sock=sock,
                fwd_port=FWD_PORT,
            )
            env = build_ewcp_sandbox_env(
                ws, RLIMITS, egress_port=FWD_PORT, jail=spec
            )
            (ws / "probe.py").write_text(
                "import socket, urllib.request, urllib.error\n"
                f"ok = urllib.request.urlopen('http://127.0.0.1:{allow_port}/data.txt', timeout=15).read()\n"
                "print('ALLOWED:' + ok.decode().strip())\n"
                "try:\n"
                f"    urllib.request.urlopen('http://127.0.0.1:{deny_port}/data.txt', timeout=15)\n"
                "    print('DENY-FAIL')\n"
                "except urllib.error.HTTPError as e:\n"
                "    print('DENIED:' + str(e.code))\n"
                "try:\n"
                f"    socket.create_connection(('127.0.0.1', {allow_port}), 3)\n"
                "    print('RAW-OPEN')\n"
                "except OSError:\n"
                "    print('RAW-DENIED')\n"
            )
            wrapped = build_ewcp_command(
                "python3 $EWCP_WORKSPACE/probe.py",
                wrapper=wrapper,
                jail=jail_sh,
                jail_root=spec.root,
                use_unshare=True,
            )
            out = subprocess.run(
                ["/bin/sh", "-c", wrapped],
                capture_output=True,
                text=True,
                env=env,
                timeout=90,
            )
            assert "ALLOWED:ok" in out.stdout, out.stdout + out.stderr
            assert "DENIED:403" in out.stdout
            # the netns is still closed: 127.0.0.1 here is the jail's own
            # loopback — the host's server is unreachable raw
            assert "RAW-DENIED" in out.stdout
            assert "RAW-OPEN" not in out.stdout
        finally:
            proxy.stop()
            allow_srv.shutdown()
            deny_srv.shutdown()

    def test_env_no_proxy_absent_in_egress_mode(self, tmp_path):
        ws = _workspace(tmp_path)
        env = build_ewcp_sandbox_env(ws, RLIMITS, egress_port=FWD_PORT)
        assert env["HTTP_PROXY"] == f"http://127.0.0.1:{FWD_PORT}"
        assert env["HTTPS_PROXY"] == f"http://127.0.0.1:{FWD_PORT}"
        # a bypass list would let listed targets skip the allowlist gate
        assert "NO_PROXY" not in env and "no_proxy" not in env


# ------------------------------------------------------ config + flags


class TestFoundationConfigAllowlist:
    def test_net_allowlist_env_parse(self, monkeypatch):
        monkeypatch.setenv("EWCP_FOUNDATION_NET_MODE", "allowlist")
        monkeypatch.setenv(
            "EWCP_FOUNDATION_NET_ALLOWLIST",
            "api.example.com, cdn.example.com:8443 ,",
        )
        cfg = FoundationConfig.from_env()
        assert cfg.net_mode == "allowlist"
        assert cfg.net_allowlist == (
            "api.example.com",
            "cdn.example.com:8443",
        )

    def test_net_allowlist_default_empty(self, monkeypatch):
        for k in ("EWCP_FOUNDATION_NET_MODE", "EWCP_FOUNDATION_NET_ALLOWLIST"):
            monkeypatch.delenv(k, raising=False)
        cfg = FoundationConfig.from_env()
        assert cfg.net_mode == "deny_all"
        assert cfg.net_allowlist == ()

    def test_fs_jail_env_off(self, monkeypatch):
        monkeypatch.setenv("EWCP_FOUNDATION_FS_JAIL", "off")
        assert FoundationConfig.from_env().fs_jail is False
        monkeypatch.setenv("EWCP_FOUNDATION_FS_JAIL", "1")
        assert FoundationConfig.from_env().fs_jail is True


class TestResolveFlags:
    """The provider's pure flag decision — jail requires userns; soft
    mode is the probe-fail fallback for both net modes."""

    def test_deny_all_hard_with_jail(self):
        f = _resolve_flags(
            net_mode="deny_all",
            fs_jail=True,
            unshare_ok=True,
            jail_ok=True,
        )
        assert f["use_unshare"] is True and f["use_jail"] is True
        assert f["soft_proxy"] is False and f["egress_unix"] is False

    def test_deny_all_jail_off(self):
        f = _resolve_flags(
            net_mode="deny_all",
            fs_jail=False,
            unshare_ok=True,
            jail_ok=True,
        )
        assert f["use_jail"] is False

    def test_deny_all_jail_probe_fail_falls_back(self):
        f = _resolve_flags(
            net_mode="deny_all",
            fs_jail=True,
            unshare_ok=True,
            jail_ok=False,
        )
        assert f["use_unshare"] is True and f["use_jail"] is False

    def test_soft_mode_no_userns(self):
        f = _resolve_flags(
            net_mode="deny_all",
            fs_jail=True,
            unshare_ok=False,
            jail_ok=False,
        )
        assert f["use_unshare"] is False and f["use_jail"] is False
        assert f["soft_proxy"] is True

    def test_allowlist_hard_uses_unix_bridge(self):
        f = _resolve_flags(
            net_mode="allowlist",
            fs_jail=True,
            unshare_ok=True,
            jail_ok=True,
        )
        assert f["use_unshare"] is True and f["egress_unix"] is True
        assert f["soft_proxy"] is False

    def test_allowlist_soft_uses_tcp_proxy(self):
        f = _resolve_flags(
            net_mode="allowlist",
            fs_jail=True,
            unshare_ok=False,
            jail_ok=False,
        )
        assert f["soft_proxy"] is True and f["egress_unix"] is False

    def test_unknown_mode_rejected(self):
        with pytest.raises(ValueError):
            _resolve_flags(
                net_mode="open",
                fs_jail=True,
                unshare_ok=True,
                jail_ok=True,
            )


class TestSandboxFlags:
    def test_flags_deny_all(self, monkeypatch):
        from ewcp.foundation import executor as ex

        monkeypatch.setattr(ex, "probe_unshare_netns", lambda: True)
        monkeypatch.setattr(ex, "probe_jail", lambda: True)
        flags = ex._sandbox_flags(FoundationConfig())
        assert flags["sandbox_net"] == "netns"
        assert flags["sandbox_fs"] == "jail"

    def test_flags_allowlist_soft(self, monkeypatch):
        from ewcp.foundation import executor as ex

        monkeypatch.setattr(ex, "probe_unshare_netns", lambda: False)
        monkeypatch.setattr(ex, "probe_jail", lambda: False)
        cfg = FoundationConfig(net_mode="allowlist")
        flags = ex._sandbox_flags(cfg)
        assert flags["sandbox_net"] == "allowlist-soft"
        assert flags["sandbox_fs"] == "none"

    def test_flags_jail_off(self, monkeypatch):
        from ewcp.foundation import executor as ex

        monkeypatch.setattr(ex, "probe_unshare_netns", lambda: True)
        monkeypatch.setattr(ex, "probe_jail", lambda: True)
        flags = ex._sandbox_flags(FoundationConfig(fs_jail=False))
        assert flags["sandbox_fs"] == "none"
