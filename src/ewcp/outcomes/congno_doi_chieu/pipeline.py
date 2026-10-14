"""congno_doi_chieu pipeline — ingest (2 slots) -> match -> export.

Same shape as the other packs: deterministic Steps whose `requires`
declare grant scopes; per-file quarantine so one corrupt doc can't kill
the run; both slots are REQUIRED (a one-sided statement is not a
reconciliation — the kernel's missing_input ask-back handles absence).
"""
from __future__ import annotations

import hashlib
import json
import re
import uuid
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Callable

from ewcp.kernel.models import Deliverable, TaskRequest

from .export.xlsx import export_json, export_xlsx
from .ingest.statement import parse_statement_file
from .match.match import CongnoResult, MatchParams, run_match

_QUOTED = re.compile(r"'[^']*'")


def _quarantine(errors: list[str], name: str, exc: Exception) -> None:
    """Per-file failure for the user-facing ingest_errors list: filename
    + structural error stay, quoted values are stripped — raw cell
    contents from customer files never reach prompts or run views."""
    msg = _QUOTED.sub("'…'", str(exc))
    errors.append(msg if msg.startswith(name) else f"{name}: {msg}")


def _res(p: Path) -> str:
    """Canonical resource form for capability checks."""
    return p.as_posix().lstrip("/")


def _sha_or_none(p: Path) -> str | None:
    try:
        return hashlib.sha256(p.read_bytes()).hexdigest()
    except OSError:
        return None


@dataclass
class PipelineStep:
    """Deterministic Step implementation bound to a pipeline callable."""

    name: str
    fn: Callable[[], None]
    requires: tuple[str, str] | None = None
    deliverables: tuple[Deliverable, ...] = ()

    def run(self, task: TaskRequest) -> None:
        self.fn()


class CongnoPipeline:
    """Deterministic pipeline over two statement slots:

    - `ours_dir` (required): our công nợ statement(s) — xlsx/csv
    - `cp_dir` (required): the counterparty's statement(s) — xlsx/csv
    """

    def __init__(
        self,
        ours_dir: Path,
        cp_dir: Path,
        work_dir: Path,
        run_id: str | None = None,
        ky: str = "",
        partner_name: str = "",
        mst_doi_tac: str = "",
        amount_tolerance: float = 0.0,
        counterparty_same_direction: bool = False,
    ) -> None:
        self.ours_dir = Path(ours_dir)
        self.cp_dir = Path(cp_dir)
        self.work_dir = Path(work_dir)
        self.run_id = run_id or uuid.uuid4().hex[:8]
        self.params = MatchParams(
            amount_tolerance=Decimal(str(amount_tolerance or 0)),
            ky=ky,
            partner_name=partner_name,
            mst_doi_tac=mst_doi_tac,
            cp_same_direction=bool(counterparty_same_direction),
        )
        self.out_dir = self.work_dir / self.run_id
        self.ours = []
        self.counterparty = []
        self.result: CongnoResult | None = None
        self.input_hashes: dict[str, str] = {}
        self.ingest_errors: list[str] = []
        self.skipped: list[str] = []
        self.quarantined_files: list[dict[str, str | None]] = []
        self.skipped_files: list[dict[str, str | None]] = []
        self.deliverables: tuple[Deliverable, ...] = ()

    # -- ingest ---------------------------------------------------------------

    def _files(self, d: Path, suffixes: set[str]) -> list[Path]:
        if not d.is_dir():
            return []
        return sorted(
            p
            for p in d.iterdir()
            if p.is_file() and p.suffix.lower() in suffixes
        )

    def _ingest_side(self, d: Path) -> list:
        rows = []
        # suffixes outside the declared accept land in `skipped` — a
        # silently-ignored file would seal a report missing inputs
        for p in sorted(d.iterdir()) if d.is_dir() else []:
            if p.suffix.lower() not in {".xlsx", ".csv"}:
                self.skipped.append(p.name)
                self.skipped_files.append(
                    {"name": p.name, "sha256": _sha_or_none(p)}
                )
                continue
            try:
                rows.extend(parse_statement_file(p))
            except OSError:
                # an unreadable input is not "zero rows" — fail loud
                raise
            except Exception as exc:  # content errors quarantine
                _quarantine(self.ingest_errors, p.name, exc)
                self.quarantined_files.append(
                    {"name": p.name, "sha256": _sha_or_none(p)}
                )
        for r in rows:
            self.input_hashes[r.source_file] = r.source_sha256
        return rows

    def ingest_ours(self) -> None:
        self.ours = self._ingest_side(self.ours_dir)

    def ingest_counterparty(self) -> None:
        self.counterparty = self._ingest_side(self.cp_dir)

    def ingest(self) -> None:
        self.ingest_ours()
        self.ingest_counterparty()

    # -- analysis + export -----------------------------------------------------

    def match(self) -> None:
        self.result = run_match(self.ours, self.counterparty, self.params)

    def analyze(self) -> None:
        """Pack-contract name for the analysis stage."""
        self.match()

    def canonicals(self) -> dict:
        """Slot-keyed canonical inputs for build_checks (G2)."""
        return {"ours": self.ours, "counterparty": self.counterparty}

    def documents(self) -> list[dict]:
        """Recorded input manifest for the sealed result: file -> sha256
        + which slot it arrived under (traceability re-hashes by slot)."""
        return [
            {"file": r.source_file, "sha256": r.source_sha256,
             "slot": "our_statement", "kind": "ours_statement"}
            for r in self.ours
        ] + [
            {"file": r.source_file, "sha256": r.source_sha256,
             "slot": "counterparty_statement", "kind": "cp_statement"}
            for r in self.counterparty
        ]

    def export(self) -> None:
        assert self.result is not None, "export before match"
        self.out_dir.mkdir(parents=True, exist_ok=True)
        xlsx = self.out_dir / "doi_chieu.xlsx"
        js = self.out_dir / "congno_result.json"
        h_xlsx = export_xlsx(self.result, xlsx)
        export_json(self.result, self.documents(), js)
        ingest_report = self.out_dir / "ingest_report.json"
        ingest_report.write_text(
            json.dumps(
                {
                    "ingest_errors": self.ingest_errors,
                    "skipped": self.skipped,
                    "quarantined_files": self.quarantined_files,
                    "skipped_files": self.skipped_files,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        self.deliverables = (
            Deliverable(
                "doichieu-xlsx", h_xlsx, "doi_chieu_xlsx", str(xlsx)
            ),
            Deliverable(
                "congno-json",
                hashlib.sha256(js.read_bytes()).hexdigest(),
                "congno_json",
                str(js),
            ),
            Deliverable(
                "congno-ingest",
                hashlib.sha256(ingest_report.read_bytes()).hexdigest(),
                "ingest_report",
                str(ingest_report),
            ),
        )

    def run(self) -> None:
        self.ingest()
        self.match()
        self.export()

    def steps(self) -> list[PipelineStep]:
        export_step = PipelineStep(
            "export", self.export, requires=("write", _res(self.out_dir))
        )
        base_export = self.export

        def run_and_declare() -> None:
            base_export()
            export_step.deliverables = self.deliverables

        export_step.fn = run_and_declare
        return [
            PipelineStep(
                "ingest-ours", self.ingest_ours,
                requires=("read", _res(self.ours_dir)),
            ),
            PipelineStep(
                "ingest-counterparty", self.ingest_counterparty,
                requires=("read", _res(self.cp_dir)),
            ),
            PipelineStep("match", self.match),
            export_step,
        ]
