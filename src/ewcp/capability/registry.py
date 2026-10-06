"""Capability registry — what the general agent can see (spec 005 §5).

Two tiers: `catalog.json` (names + summaries — cheap, written every
attempt) and `capabilities/<name>.md` (lazy detail — the model reads
only what it needs). `register_pack_capabilities` folds installed
packs in as `pack:<outcome_type>` entries so a general task can redi-
rect to a governed pack instead of free-running it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from ewcp.kernel.errors import KernelError


@dataclass(frozen=True)
class CapabilityEntry:
    name: str
    kind: str  # "tool" | "skill" | "pack" | "mcp"
    summary: str
    when_to_use: str = ""
    inputs: tuple[str, ...] = ()
    outputs: tuple[str, ...] = ()
    cost_hint: str = "low"  # "low" | "medium" | "high"
    load_ref: str = ""  # path/id to fetch full detail
    source: str = "kernel"  # "kernel" | "harness" | "ewcp-packs"
    doc: str | None = None  # pre-rendered markdown body, else generated


_NAME_RE = re.compile(r"^[a-z0-9_.:\-]+$")


class CapabilityRegistry:
    """Name-keyed registry — duplicate names fail closed."""

    def __init__(self) -> None:
        self._entries: dict[str, CapabilityEntry] = {}

    def register(self, entry: CapabilityEntry) -> None:
        if not _NAME_RE.match(entry.name):
            raise KernelError(f"illegal capability name {entry.name!r}")
        if entry.name in self._entries:
            raise KernelError(f"capability already registered: {entry.name}")
        self._entries[entry.name] = entry

    def get(self, name: str) -> CapabilityEntry | None:
        return self._entries.get(name)

    def all(self) -> tuple[CapabilityEntry, ...]:
        return tuple(self._entries.values())

    def search(self, query: str) -> list[CapabilityEntry]:
        """Ranked substring match over name+summary+when_to_use."""
        terms = [t for t in re.split(r"\s+", query.lower()) if t]
        if not terms:
            return list(self._entries.values())
        scored = []
        for e in self._entries.values():
            hay = f"{e.name} {e.summary} {e.when_to_use}".lower()
            score = sum(1 for t in terms if t in hay)
            if score:
                scored.append((score, e))
        scored.sort(key=lambda s: -s[0])
        return [e for _, e in scored]


def register_builtin_tools(registry: CapabilityRegistry) -> None:
    """The static tool surface v1 ships (spec §5.2)."""
    from .builtin_docs import BUILTIN_TOOLS

    for entry in BUILTIN_TOOLS:
        registry.register(entry)


def register_pack_capabilities(
    registry: CapabilityRegistry, outcomes
) -> None:
    """Fold each installed pack in as a `pack:<outcome_type>` entry.

    RouteInfo carries `label`/`example` (not `example_intents` — field
    name differs from spec draft; noted in PR).
    """
    for spec in outcomes.specs():
        hint = ""
        route = getattr(spec, "route", None)
        if route is not None:
            example = getattr(route, "example", "") or ""
            label = getattr(route, "label", "") or ""
            hint = f" — ví dụ: {example}" if example else ""
            if label:
                hint = f" — {label}{hint}"
        registry.register(
            CapabilityEntry(
                name=f"pack:{spec.outcome_type}",
                kind="pack",
                summary=f"Pack governed cho outcome '{spec.outcome_type}'{hint}",
                when_to_use=(
                    "khi yêu cầu khớp outcome này — nên dùng pack "
                    "(governed, có checks sẵn) thay vì tự làm"
                ),
                inputs=tuple(r.name for r in spec.requires_inputs),
                outputs=("deliverables qua pack pipeline",),
                cost_hint="medium",
                load_ref=spec.outcome_type,
                source="ewcp-packs",
            )
        )
