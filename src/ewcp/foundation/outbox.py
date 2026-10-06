"""Outbox envelope — the only model→kernel channel (spec 005 §2.5).

The agent never calls kernel APIs; it writes JSON files to
`ewcp/outbox/<NNN>-<type>.json`. The kernel drains them FIFO after each
turn, validates the strict envelope schema, and dispatches on `type`.
Anything malformed is rejected with an inbox error + a reject record —
fail-closed, never a silent drop.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ewcp.kernel.errors import KernelError

# The closed signal vocabulary — v1 has exactly four.
OUTBOX_TYPES = frozenset(
    {"propose_contract", "ask_human", "invoke_capability", "declare_done"}
)


class OutboxError(KernelError):
    """Envelope rejected — payload is the reason string."""


@dataclass(frozen=True)
class Envelope:
    id: str
    type: str  # one of OUTBOX_TYPES
    payload: dict
    path: Path


def parse_envelope(raw: str | bytes, path: Path) -> Envelope:
    """Strict parse — raises OutboxError(reason) on any violation."""
    try:
        data: Any = json.loads(raw)
    except (ValueError, UnicodeDecodeError) as exc:
        raise OutboxError(f"invalid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise OutboxError("envelope must be a JSON object")
    env_id = data.get("id")
    if not isinstance(env_id, str) or not env_id:
        raise OutboxError("envelope.id must be a non-empty string")
    env_type = data.get("type")
    if env_type not in OUTBOX_TYPES:
        raise OutboxError(f"envelope.type must be one of {sorted(OUTBOX_TYPES)}")
    payload = data.get("payload")
    if not isinstance(payload, dict):
        raise OutboxError("envelope.payload must be an object")
    return Envelope(id=env_id, type=env_type, payload=payload, path=path)
