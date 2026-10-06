"""ewcp-exec.sh — the rlimit + cwd wrapper every sandboxed command
runs through (spec 005 §4.1).

Generated once at ``create_app`` into ``{work_dir}/_sandbox_bin/``,
mode 0700, outside every workspace so the agent cannot write it.
"""

from __future__ import annotations

import os
import stat
from pathlib import Path

# dash's builtin ulimit applies only one limit per call — split lines
# (same semantics as the spec's single combined bash line).
EXEC_WRAPPER = """#!/bin/sh
ulimit -t "$EWCP_CPU_S"
ulimit -v "$EWCP_AS_KB"
ulimit -f "$EWCP_FSIZE_BLK"
ulimit -u "$EWCP_NPROC"
ulimit -n "$EWCP_NOFILE"
cd "$EWCP_WORKSPACE" || exit 125
exec /bin/sh -c "$1"
"""


def ensure_wrapper(bin_dir: Path) -> Path:
    """Materialize ``ewcp-exec.sh`` under ``bin_dir``; idempotent —
    identical content is left in place."""
    bin_dir = Path(bin_dir)
    bin_dir.mkdir(parents=True, exist_ok=True)
    path = bin_dir / "ewcp-exec.sh"
    if not path.exists() or path.read_text() != EXEC_WRAPPER:
        path.write_text(EXEC_WRAPPER)
    path.chmod(stat.S_IRWXU)
    return path
