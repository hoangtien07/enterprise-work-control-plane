"""NEXT.md item 14 — `ewcp run` CLI: thin intake over the engine."""

import json
import subprocess
import sys

import pytest


def _cli(*args, cwd=None):
    return subprocess.run(
        [sys.executable, "-m", "ewcp.cli", *args],
        capture_output=True,
        text=True,
        cwd=cwd,
    )


def test_run_deterministic_verified(tmp_path):
    db = tmp_path / "ewcp.db"
    r = _cli(
        "run",
        "--intent", "test task",
        "--mode", "governed_workflow",
        "--tenant", "acme",
        "--executor", "deterministic",
        "--db", str(db),
    )
    assert r.returncode == 0, r.stderr
    out = json.loads(r.stdout)
    assert out["status"] == "verified"
    assert out["manifest_hash"]
    assert out["workrun_id"].startswith("wr-")


def test_run_persists_and_recovers(tmp_path):
    db = tmp_path / "ewcp.db"
    r1 = _cli(
        "run", "--intent", "x", "--mode", "governed_workflow",
        "--tenant", "acme", "--db", str(db),
    )
    assert r1.returncode == 0
    wr = json.loads(r1.stdout)["workrun_id"]

    r2 = _cli("status", "--db", str(db), "--workrun", wr)
    assert r2.returncode == 0
    out = json.loads(r2.stdout)
    assert out["status"] == "verified"
    assert out["tenant_id"] == "acme"


def test_run_unknown_workrun_status_fails(tmp_path):
    db = tmp_path / "ewcp.db"
    r = _cli("status", "--db", str(db), "--workrun", "wr-nope")
    assert r.returncode != 0


def test_exploratory_run_is_not_verified(tmp_path):
    db = tmp_path / "ewcp.db"
    r = _cli(
        "run", "--intent", "explore", "--mode", "exploratory",
        "--tenant", "acme", "--db", str(db),
    )
    assert r.returncode == 0
    out = json.loads(r.stdout)
    assert out["status"] == "candidate_complete"
    assert out["manifest_hash"] is None
