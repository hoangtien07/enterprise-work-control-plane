"""ewcp-exec.sh — the rlimit + cwd wrapper every sandboxed command
runs through (spec 005 §4.1).

Generated once at ``create_app`` into ``{work_dir}/_sandbox_bin/``,
mode 0700, outside every workspace so the agent cannot write it.
"""

from __future__ import annotations

import os
import stat
from pathlib import Path

# Portability (CI 2026-10): `-v` (address space) and `-u` (nproc) are
# bash/ksh extensions — dash (`/bin/sh` on Debian/Ubuntu) lacks them,
# and an unset operand there could crash the wrapper before `cd`.
# Fix: re-exec bash when present so the full limit set applies, else
# probe each flag — an unset or unsupported limit WARNS to stderr,
# never silently skipping containment and never killing the turn.
EXEC_WRAPPER = """#!/bin/sh
# Prefer bash when present — its ulimit covers every flag below.
if [ -z "$_EWCP_WRAPPED" ] && command -v bash >/dev/null 2>&1; then
    _EWCP_WRAPPED=1 exec bash "$0" "$@"
fi
_ewcp_rlimit() {
    # Apply one rlimit; warn (not silent) when it cannot be applied.
    if [ -z "$2" ]; then
        echo "ewcp-exec: WARN rlimit var unset for 'ulimit $1' — limit not applied" >&2
        return 0
    fi
    if ! ulimit "$1" "$2" 2>/dev/null; then
        echo "ewcp-exec: WARN 'ulimit $1 $2' failed — limit not applied" >&2
    fi
}
_ewcp_rlimit -t "$EWCP_CPU_S"
_ewcp_rlimit -v "$EWCP_AS_KB"
_ewcp_rlimit -f "$EWCP_FSIZE_BLK"
_ewcp_rlimit -u "$EWCP_NPROC"
_ewcp_rlimit -n "$EWCP_NOFILE"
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
