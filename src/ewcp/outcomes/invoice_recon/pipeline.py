"""invoice_recon pipeline — ingest -> recon -> export as deterministic steps.

Steps share this pipeline object (constructed with real paths); each Step
implements the runtime `Step` protocol (name / requires / run). The export
step exposes `deliverables` so the executor can declare them.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from ewcp.kernel.models import Deliverable, TaskRequest

from .export.xlsx import export_exceptions, export_json, export_xlsx
from .ingest.books import parse_books_csv
from .ingest.xml_parser import parse_invoice_xml
from .model import Invoice, LedgerEntry
from .recon.match import ReconResult, reconcile


@dataclass
class PipelineStep:
    """Deterministic Step implementation bound to a pipeline callable."""

    name: str
    fn: Callable[[], None]
    requires: tuple[str, str] | None = None
    deliverables: tuple[Deliverable, ...] = ()

    def run(self, task: TaskRequest) -> None:
        self.fn()


class InvoiceReconPipeline:
    """Deterministic outcome pipeline. `run()` = ingest+recon+export; the
    same callables are exposed as kernel Steps for executor execution."""

    def __init__(self, invoices_dir: Path, books_file: Path, work_dir: Path) -> None:
        self.invoices_dir = Path(invoices_dir)
        self.books_file = Path(books_file)
        self.work_dir = Path(work_dir)
        self.invoices: list[Invoice] = []
        self.books: list[LedgerEntry] = []
        self.result: ReconResult | None = None
        self.input_hashes: dict[str, str] = {}
        self.deliverables: tuple[Deliverable, ...] = ()

    # -- stage callables ----------------------------------------------------
    def ingest(self) -> None:
        self.invoices = [
            parse_invoice_xml(p) for p in sorted(self.invoices_dir.glob("*.xml"))
        ]
        self.books = parse_books_csv(self.books_file, source_file=self.books_file.name)
        for i in self.invoices:
            self.input_hashes[i.source_file] = i.source_sha256
        for e in self.books:
            self.input_hashes[f"book_row_{e.row_id}"] = e.source_sha256

    def recon(self) -> None:
        self.result = reconcile(self.invoices, self.books)

    def export(self) -> None:
        assert self.result is not None, "export before recon"
        self.work_dir.mkdir(parents=True, exist_ok=True)
        xlsx = self.work_dir / "reconciliation.xlsx"
        js = self.work_dir / "reconciliation.json"
        exc = self.work_dir / "exceptions_report.md"
        h_xlsx = export_xlsx(self.result, self.invoices, self.books, xlsx)
        export_json(self.result, js)
        h_exc = export_exceptions(self.result, exc)
        self.deliverables = (
            Deliverable("recon-xlsx", h_xlsx, "reconciliation", str(xlsx)),
            Deliverable("recon-exceptions", h_exc, "exceptions_report", str(exc)),
            Deliverable(
                "recon-json",
                hashlib.sha256(js.read_bytes()).hexdigest(),
                "reconciliation_json",
                str(js),
            ),
        )

    def run(self) -> None:
        self.ingest()
        self.recon()
        self.export()

    def steps(self) -> list[PipelineStep]:
        export_step = PipelineStep("export", self.export)
        base_export = self.export

        def run_and_declare() -> None:
            base_export()
            export_step.deliverables = self.deliverables

        export_step.fn = run_and_declare
        return [
            PipelineStep("ingest", self.ingest),
            PipelineStep("recon", self.recon),
            export_step,
        ]
