"""Sandbox env whitelist + env-arg filter + wrapper + netns (spec 005 §4).

The env whitelist is the boundary guarantee: a sandboxed command must
see ONLY the whitelisted vars — no os.environ inheritance, no secrets.
`deny_all` network goes through `unshare -Urn`; when userns is
unavailable the provider falls back to soft mode and the run is
flagged `sandbox_net="soft"` — bypassable env-proxy, displayed in the
run view, never called a security boundary.
"""

from __future__ import annotations

import os
import stat
import subprocess
from pathlib import Path

import pytest

from ewcp.sandbox.env import build_ewcp_sandbox_env, filter_extra_env
from ewcp.sandbox.exec_wrapper import ensure_wrapper
from ewcp.sandbox.netns import (
    EgressProxy,
    build_ewcp_command,
    probe_unshare_netns,
)

RLIMITS = {
    "cpu_s": 120,
    "as_bytes": 2 << 30,
    "fsize_bytes": 256 << 20,
    "nofile": 256,
    "nproc": 128,
}


class TestBuildEnv:
    def test_no_os_environ_inheritance(self, tmp_path, monkeypatch):
        monkeypatch.setenv("MY_API_KEY", "sekret")
        monkeypatch.setenv("SOME_TOKEN", "tok")
        env = build_ewcp_sandbox_env(tmp_path, RLIMITS)
        assert "MY_API_KEY" not in env
        assert "SOME_TOKEN" not in env

    def test_pinned_and_whitelisted(self, tmp_path, monkeypatch):
        monkeypatch.setenv("PATH", "/evil/bin")
        env = build_ewcp_sandbox_env(tmp_path, RLIMITS)
        assert env["PATH"] == "/usr/local/bin:/usr/bin:/bin"
        assert env["HOME"] == str(tmp_path)
        assert env["TMPDIR"] == str(tmp_path / "tmp")
        assert env["LANG"] == "C.UTF-8"
        assert "EWCP_WORKSPACE" in env
        assert env["EWCP_CPU_S"] == "120"
        assert env["EWCP_AS_KB"] == str((2 << 30) // 1024)
        assert env["EWCP_FSIZE_BLK"] == str((256 << 20) // 512)
        assert env["EWCP_NOFILE"] == "256"
        assert env["EWCP_NPROC"] == "128"
        allowed = {
            "PATH", "HOME", "LANG", "LC_ALL", "LC_CTYPE", "TZ", "TMPDIR",
        }
        assert set(env) <= allowed | {k for k in env if k.startswith("EWCP_")}

    def test_extra_only_whitelisted_names(self, tmp_path):
        env = build_ewcp_sandbox_env(tmp_path, RLIMITS, extra={"FOO": "1"})
        assert env["FOO"] == "1"
        # filter already ran inside; an unfiltered call path would
        # leak — this asserts the filter is wired into the builder
        env2 = build_ewcp_sandbox_env(
            tmp_path, RLIMITS, extra={"A_KEY": "x", "OK": "1"}
        )
        assert "A_KEY" not in env2 and env2["OK"] == "1"

    def test_proxy_only_in_soft_mode(self, tmp_path):
        env = build_ewcp_sandbox_env(tmp_path, RLIMITS)
        assert "HTTP_PROXY" not in env and "NO_PROXY" not in env
        env = build_ewcp_sandbox_env(
            tmp_path, RLIMITS, soft_proxy_port=19222
        )
        assert env["HTTP_PROXY"] == "http://127.0.0.1:19222"
        assert env["HTTPS_PROXY"] == "http://127.0.0.1:19222"
        assert "NO_PROXY" in env


class TestFilterExtraEnv:
    def test_rejects_secretish_and_control(self):
        rejected = []
        for name in [
            "OPENAI_API_KEY", "SECRET", "TOKEN", "PASSWORD", "X_TOKEN_X",
            "HTTP_PROXY", "https_proxy", "PATH", "HOME", "LD_PRELOAD",
            "EWCP_WORKSPACE", "FOO;rm", "1BAD", "a-BC",
        ]:
            out, rej = filter_extra_env({name: "v"})
            assert out == {}, name
            rejected += rej
        assert len(rejected) >= 14

    def test_accepts_plain_upper(self):
        out, rej = filter_extra_env({"FOO": "1", "_BAR2": "x"})
        assert out == {"FOO": "1", "_BAR2": "x"} and rej == []


class TestWrapper:
    def test_ensure_wrapper_mode_and_idempotent(self, tmp_path):
        p = ensure_wrapper(tmp_path)
        assert p.exists()
        assert stat.S_IMODE(p.stat().st_mode) == 0o700
        first = p.read_text()
        p2 = ensure_wrapper(tmp_path)
        assert p2.read_text() == first

    def test_wrapper_runs_command_in_workspace(self, tmp_path):
        wrapper = ensure_wrapper(tmp_path / "bin")
        ws = tmp_path / "ws"
        (ws / "tmp").mkdir(parents=True)
        env = build_ewcp_sandbox_env(ws, RLIMITS)
        env["EWCP_WORKSPACE"] = str(ws)
        out = subprocess.run(
            ["/bin/sh", str(wrapper), "pwd && ulimit -t"],
            capture_output=True,
            text=True,
            env=env,
            timeout=30,
        )
        assert out.returncode == 0, out.stderr
        lines = out.stdout.strip().splitlines()
        assert lines[0] == str(ws)
        assert lines[1] == "120"

    def test_wrapper_rejects_missing_workspace(self, tmp_path):
        """Missing workspace → 125 on any /bin/sh — the rlimit lines
        must not kill the process first (dash has no -v/-u and an
        unset operand used to crash the wrapper before `cd`)."""
        wrapper = ensure_wrapper(tmp_path / "bin")
        env = {"EWCP_WORKSPACE": str(tmp_path / "nope")}
        out = subprocess.run(
            ["/bin/sh", str(wrapper), "true"],
            capture_output=True,
            env=env,
            timeout=30,
        )
        assert out.returncode == 125

    def test_wrapper_warns_on_unset_rlimits(self, tmp_path):
        """Every rlimit var unset → one WARN per var on stderr; the
        command still runs — degraded containment is loud, never
        silently skipped."""
        wrapper = ensure_wrapper(tmp_path / "bin")
        ws = tmp_path / "ws"
        ws.mkdir()
        out = subprocess.run(
            ["/bin/sh", str(wrapper), "echo ok"],
            capture_output=True,
            text=True,
            env={"EWCP_WORKSPACE": str(ws)},
            timeout=30,
        )
        assert out.returncode == 0 and out.stdout.strip() == "ok"
        assert out.stderr.count("WARN") == 5  # all five rlimit vars

    def test_wrapper_failed_limit_warns_not_silent(self, tmp_path):
        """A limit the shell cannot apply warns; it must not silently
        skip containment, nor crash (dash: -v/-u unsupported; bash:
        all apply — either way the command runs, never -9)."""
        wrapper = ensure_wrapper(tmp_path / "bin")
        ws = tmp_path / "ws"
        ws.mkdir()
        env = {
            "EWCP_WORKSPACE": str(ws),
            "EWCP_CPU_S": "60",
            "EWCP_AS_KB": "100000",
            "EWCP_FSIZE_BLK": "100",
            "EWCP_NPROC": "64",
            "EWCP_NOFILE": "64",
        }
        out = subprocess.run(
            ["/bin/sh", str(wrapper), "echo ok"],
            capture_output=True,
            text=True,
            env=env,
            timeout=30,
        )
        assert out.returncode == 0
        assert out.stdout.strip() == "ok"
        # dash's raw "Illegal option" text must not leak through —
        # failures surface only as the wrapper's WARN lines
        assert "Illegal option" not in out.stderr
        for line in out.stderr.splitlines():
            assert "WARN" in line


class TestNetns:
    def test_command_wrap(self, tmp_path):
        wrapped = build_ewcp_command(
            "echo 'a;b'", wrapper=tmp_path / "w.sh", use_unshare=True
        )
        assert wrapped.startswith("unshare --user --map-root-user --net")
        assert str(tmp_path / "w.sh") in wrapped
        soft = build_ewcp_command(
            "true", wrapper=tmp_path / "w.sh", use_unshare=False
        )
        assert "unshare" not in soft

    @pytest.mark.skipif(
        os.name != "posix" or not probe_unshare_netns(),
        reason="unprivileged userns unavailable on this host",
    )
    def test_netns_deny_all(self, tmp_path):
        # inside the fresh netns there is no loopback → connect fails
        # ENETUNREACH, not ECONNREFUSED (host would refuse instead)
        out = subprocess.run(
            [
                "unshare", "--user", "--map-root-user", "--net",
                "/bin/sh", "-c",
                "python3 -c \"import socket;socket.create_connection(('127.0.0.1',9),2)\"",
            ],
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert out.returncode != 0
        assert "ENETUNREACH" in out.stderr or "Network is unreachable" in out.stderr


class TestEgressProxy:
    def test_deny_all_connect(self):
        import http.client

        proxy = EgressProxy()
        port = proxy.start()
        try:
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            conn.request("CONNECT", "example.com:443")
            resp = conn.getresponse()
            assert resp.status == 403
            conn.close()
        finally:
            proxy.stop()
