"""dossier_check pipeline — ingest -> check -> export as deterministic
steps over one directory of shipment documents."""
from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from ewcp.kernel.models import Deliverable, TaskRequest
from ewcp.outcomes.invoice_recon.ingest.classify import (
    DocType,
    classify,
)

from .checks import check_dossier
from .export.xlsx import export_exceptions, export_json, export_xlsx
from .ingest.extract import extract_fields
from .model import DossierResult, ShipmentDoc


def _res(p: Path) -> str:
    return p.as_posix().lstrip("/")


@dataclass
class PipelineStep:
    name: str
    fn: Callable[[], None]
    requires: tuple[str, str] | None = None
    deliverables: tuple[Deliverable, ...] = ()

    def run(self, task: TaskRequest) -> None:
        self.fn()


def _doc_text(p: Path) -> str:
    if p.suffix.lower() == ".pdf":
        from pypdf import PdfReader

        return "\n".join(
            pg.extract_text() or "" for pg in PdfReader(p).pages
        )
    return p.read_text(errors="replace")


class DossierCheckPipeline:
    """Deterministic outcome pipeline for a shipment dossier directory.

    Every file is classified + hashed; unreadable docs land in
    `ingest_errors`, unknown-but-readable docs keep DocType.UNKNOWN —
    both surfaced in the report, never silently dropped.
    """

    def __init__(
        self,
        dossier_dir: Path,
        work_dir: Path,
        run_id: str | None = None,
    ) -> None:
        self.dossier_dir = Path(dossier_dir)
        self.work_dir = Path(work_dir)
        self.run_id = run_id or uuid.uuid4().hex[:8]
        self.out_dir = self.work_dir / self.run_id
        self.docs: list[ShipmentDoc] = []
        self.result: DossierResult | None = None
        self.input_hashes: dict[str, str] = {}
        self.ingest_errors: list[str] = []
        self.quarantined_files: list[dict[str, str | None]] = []
        self.deliverables: tuple[Deliverable, ...] = ()

    def ingest(self) -> None:
        docs = sorted(
            p for p in self.dossier_dir.iterdir()
            if p.is_file()
            and p.suffix.lower() in {".txt", ".pdf", ".xml"}
        )
        for p in docs:
            sha = hashlib.sha256(p.read_bytes()).hexdigest()
            try:
                text = _doc_text(p)
            except Exception as exc:  # unreadable -> reported, not dropped
                self.ingest_errors.append(f"{p.name}: {exc}")
                self.quarantined_files.append({"name": p.name, "sha256": sha})
                self.docs.append(
                    ShipmentDoc(
                        source_file=p.name,
                        source_sha256=sha,
                        doc_type=DocType.UNKNOWN,
                        fields={},
                    )
                )
                continue
            dt = classify(text)
            self.docs.append(
                ShipmentDoc(
                    source_file=p.name,
                    source_sha256=sha,
                    doc_type=dt,
                    fields=extract_fields(text, dt),
                )
            )
        for d in self.docs:
            self.input_hashes[d.source_file] = d.source_sha256

    def analyze(self) -> None:
        """Pack-contract name for the analysis stage (check) — the API
        rebuild path calls analyze() without knowing the method name."""
        self.check()

    def check(self) -> None:
        self.result = check_dossier(self.docs)

    def canonicals(self) -> dict:
        """Pack-contract canonical inputs for build_checks — keyed by
        the pack's own vocabulary, not pipeline attrs (G2)."""
        return {"dossier": self.docs}

    def export(self) -> None:
        assert self.result is not None, "export before check"
        self.out_dir.mkdir(parents=True, exist_ok=True)
        xlsx = self.out_dir / "dossier_report.xlsx"
        js = self.out_dir / "dossier_result.json"
        exc = self.out_dir / "dossier_exceptions.md"
        h_xlsx = export_xlsx(self.result, self.docs, xlsx)
        export_json(self.result, self.docs, js)
        h_exc = export_exceptions(self.result, exc)
        # sealed evidence attests exclusions too — an unreadable doc kept
        # as UNKNOWN is declared inside the seal, not just in run_summary
        ingest_report = self.out_dir / "ingest_report.json"
        ingest_report.write_text(
            json.dumps(
                {
                    "ingest_errors": self.ingest_errors,
                    "quarantined_files": self.quarantined_files,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        self.deliverables = (
            Deliverable("dossier-xlsx", h_xlsx, "dossier_report", str(xlsx)),
            Deliverable("dossier-exceptions", h_exc, "exceptions_report", str(exc)),
            Deliverable(
                "dossier-json",
                hashlib.sha256(js.read_bytes()).hexdigest(),
                "dossier_json",
                str(js),
            ),
            Deliverable(
                "dossier-ingest",
                hashlib.sha256(ingest_report.read_bytes()).hexdigest(),
                "ingest_report",
                str(ingest_report),
            ),
        )

    def run(self) -> None:
        self.ingest()
        self.check()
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
                "ingest",
                self.ingest,
                requires=("read", _res(self.dossier_dir)),
            ),
            PipelineStep("check", self.check),
            export_step,
        ]
