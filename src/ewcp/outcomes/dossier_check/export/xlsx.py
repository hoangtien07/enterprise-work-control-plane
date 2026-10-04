"""Dossier report export — xlsx + json + exceptions md, formula-safe."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from openpyxl import Workbook

from ..model import CheckRowStatus, DossierResult, ShipmentDoc


def _cell(v: object) -> object:
    """Prefix-quote strings that spreadsheets would treat as formulas."""
    if isinstance(v, str) and v and v[0] in "=+-@":
        return "'" + v
    return v


def export_xlsx(
    result: DossierResult, docs: list[ShipmentDoc], path: Path
) -> str:
    wb = Workbook()
    ws = wb.active
    ws.title = "checks"
    ws.append(["check", "status", "detail", "documents"])
    for r in result.rows:
        ws.append(
            [
                _cell(r.check),
                _cell(r.status.value),
                _cell(r.detail),
                _cell(", ".join(r.doc_refs)),
            ]
        )
    ws2 = wb.create_sheet("documents")
    ws2.append(["file", "doc_type", "sha256", "fields"])
    for d in docs:
        ws2.append(
            [
                _cell(d.source_file),
                _cell(getattr(d.doc_type, "value", str(d.doc_type))),
                _cell(d.source_sha256),
                _cell(json.dumps(d.fields, ensure_ascii=False)),
            ]
        )
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
    return hashlib.sha256(path.read_bytes()).hexdigest()


def export_json(
    result: DossierResult, docs: list[ShipmentDoc], path: Path
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {
                "verdict": result.verdict,
                "rows": [
                    {
                        "check": r.check,
                        "status": r.status.value,
                        "detail": r.detail,
                        "doc_refs": list(r.doc_refs),
                    }
                    for r in result.rows
                ],
                "documents": [
                    {
                        "file": d.source_file,
                        "doc_type": getattr(
                            d.doc_type, "value", str(d.doc_type)
                        ),
                        "sha256": d.source_sha256,
                        "fields": d.fields,
                    }
                    for d in docs
                ],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


def export_exceptions(result: DossierResult, path: Path) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# Exceptions — dossier_check",
        "",
        f"Verdict: **{result.verdict}**",
        "",
    ]
    problems = [
        r for r in result.rows if r.status is not CheckRowStatus.PASS
    ]
    if not problems:
        lines.append("Không có exception.")
    for r in problems:
        lines.append(
            f"- [{r.status.value.upper()}] **{r.check}** — {r.detail}"
        )
        lines.append(f"  - chứng từ: {', '.join(r.doc_refs) or '—'}")
    path.write_text("\n".join(lines))
    return hashlib.sha256(path.read_bytes()).hexdigest()
