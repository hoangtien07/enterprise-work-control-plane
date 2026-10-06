"""Materialize the capability catalog into the workspace (spec 005 §5).

Two tiers per attempt:
- `ewcp/catalog.json` — cheap index the model always sees (names,
  summaries, when_to_use, cost hints).
- `ewcp/capabilities/<name>.md` — lazy detail docs, written on demand
  (or up-front for v1; the directory is the progressive-disclosure
  surface — reading is optional per entry).
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from .registry import CapabilityEntry, CapabilityRegistry

if TYPE_CHECKING:  # pragma: no cover
    from ewcp.workspace.primitive import Workspace


def _doc_body(entry: CapabilityEntry) -> str:
    if entry.doc:
        return entry.doc
    lines = [f"# {entry.name} ({entry.kind})", ""]
    lines.append(entry.summary)
    if entry.when_to_use:
        lines += ["", f"**Khi dùng:** {entry.when_to_use}"]
    if entry.inputs:
        lines += ["", "**Inputs:** " + ", ".join(entry.inputs)]
    if entry.outputs:
        lines += ["", "**Outputs:** " + ", ".join(entry.outputs)]
    if entry.load_ref:
        lines += ["", f"**load_ref:** `{entry.load_ref}`"]
    return "\n".join(lines) + "\n"


def materialize(
    ws: "Workspace",
    registry: CapabilityRegistry,
    workrun_id: str,
) -> list[dict]:
    """Write catalog.json + capabilities/<name>.md; return the index
    (list of {name, kind, summary}) — also embedded into prompts."""
    index: list[dict] = []
    for entry in registry.all():
        index.append(
            {
                "name": entry.name,
                "kind": entry.kind,
                "summary": entry.summary,
                "when_to_use": entry.when_to_use,
                "cost_hint": entry.cost_hint,
                "load_ref": entry.load_ref,
                "source": entry.source,
                "doc": f"capabilities/{entry.name}.md",
            }
        )
        (ws.capabilities_dir / f"{entry.name.replace(':', '_')}.md").write_text(
            _doc_body(entry)
        )
    ws.catalog_path.write_text(
        json.dumps(
            {"workrun_id": workrun_id, "capabilities": index},
            ensure_ascii=False,
            indent=2,
        )
    )
    return index
