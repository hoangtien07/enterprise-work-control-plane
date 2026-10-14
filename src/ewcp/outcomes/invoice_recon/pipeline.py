"""invoice_recon pipeline — ingest -> recon -> export as deterministic steps.

Steps share this pipeline object (constructed with real paths); each Step
implements the runtime `Step` protocol (name / requires / run). The export
step exposes `deliverables` so the executor can declare them.
"""
from __future__ import annotations

import hashlib
import json
import re
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from ewcp.kernel.models import Deliverable, TaskRequest

from .export.xlsx import export_exceptions, export_json, export_xlsx
from .ingest.books import parse_books
from .ingest.pdf_parser import parse_pdf_text
from .ingest.xml_parser import parse_invoice_xml
from .model import Invoice, LedgerEntry
from .recon.match import ReconResult, reconcile

_QUOTED = re.compile(r"'[^']*'")


def _quarantine(errors: list[str], name: str, exc: Exception) -> None:
    """Record a per-file failure for the user-facing ingest_errors list:
    the filename and structural error stay, but quoted values are
    stripped — raw cell contents from customer files never reach
    prompts or run views."""
    msg = _QUOTED.sub("'…'", str(exc))
    errors.append(msg if msg.startswith(name) else f"{name}: {msg}")


def _res(p: Path) -> str:
    """Canonical resource form for capability checks (no leading slash,
    no wildcards — those are only legal in grant patterns)."""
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


class InvoiceReconPipeline:
    """Deterministic outcome pipeline. `run()` = ingest+recon+export; the
    same callables are exposed as kernel Steps for executor execution.

    Outputs land in `work_dir/<run_id>/` — concurrent runs over the same
    work_dir never overwrite each other's reports.
    """

    def __init__(
        self,
        invoices_dir: Path,
        books_file: Path,
        work_dir: Path,
        run_id: str | None = None,
        exclude_sources: frozenset[str] = frozenset(),
        expected_buyer_mst: str = "",
        ky: str = "",
    ) -> None:
        self.invoices_dir = Path(invoices_dir)
        self.books_file = Path(books_file)
        self.work_dir = Path(work_dir)
        self.run_id = run_id or uuid.uuid4().hex[:8]
        # sources the user chose to drop on a re-run (ask-back option
        # "bỏ qua dòng lệch") — excluded at ingest so recon only sees
        # the kept rows
        self.exclude_sources = exclude_sources
        # task context the recon step enforces: buyer identity (the
        # company whose books these are) + the accounting period
        self.expected_buyer_mst = expected_buyer_mst
        self.ky = ky
        self.out_dir = self.work_dir / self.run_id
        self.invoices: list[Invoice] = []
        self.books: list[LedgerEntry] = []
        self.result: ReconResult | None = None
        self.input_hashes: dict[str, str] = {}
        self.ingest_errors: list[str] = []
        self.skipped: list[str] = []
        # name+sha of every input the run dropped — the ingest report
        # seals these so a verifier can identify excluded bytes/rows
        self.quarantined_files: list[dict[str, str | None]] = []
        self.skipped_files: list[dict[str, str | None]] = []
        self.excluded_sources_detail: list[dict[str, str | None]] = []
        self.deliverables: tuple[Deliverable, ...] = ()

    # -- stage callables ----------------------------------------------------
    def ingest_invoices(self) -> None:
        """Load every invoice-like doc: .xml direct, .pdf/.txt through the
        text-layer parser. Non-invoice docs land in `skipped` — never
        silently dropped."""
        invoices: list[Invoice] = []
        # suffix filter is case-insensitive — uploads from Windows/macOS
        # arrive as .XML/.PDF as often as lowercase
        docs = sorted(
            p for p in self.invoices_dir.iterdir()
            if p.is_file() and p.suffix.lower() in {".xml", ".pdf", ".txt"}
        )
        # per-file quarantine: a corrupt document is reported, not
        # allowed to kill the whole run — the caller decides whether
        # the partial result is usable (error-depth ask-back)
        for p in (d for d in docs if d.suffix.lower() == ".xml"):
            try:
                invoices.append(parse_invoice_xml(p))
            except Exception as exc:  # untrusted input — quarantine, never abort
                _quarantine(self.ingest_errors, p.name, exc)
                self.quarantined_files.append(
                    {"name": p.name, "sha256": _sha_or_none(p)}
                )
        for p in (d for d in docs if d.suffix.lower() != ".xml"):
            try:
                sha = hashlib.sha256(p.read_bytes()).hexdigest()
                if p.suffix.lower() == ".pdf":
                    from pypdf import PdfReader

                    text = "\n".join(
                        pg.extract_text() or ""
                        for pg in PdfReader(p).pages
                    )
                else:
                    text = p.read_text()
                doc = parse_pdf_text(text, p.name, sha)
            except Exception as exc:
                _quarantine(self.ingest_errors, p.name, exc)
                self.quarantined_files.append(
                    {"name": p.name, "sha256": _sha_or_none(p)}
                )
                continue
            self.ingest_errors.extend(
                _QUOTED.sub("'…'", e) for e in doc.errors
            )
            if doc.invoice is not None:
                invoices.append(doc.invoice)
            else:
                self.skipped.append(p.name)
                self.skipped_files.append({"name": p.name, "sha256": sha})
        self.excluded_sources_detail.extend(
            {"name": i.source_file, "sha256": i.source_sha256, "kind": "invoice"}
            for i in invoices
            if i.source_file in self.exclude_sources
        )
        self.invoices = [
            i for i in invoices if i.source_file not in self.exclude_sources
        ]
        for i in self.invoices:
            self.input_hashes[i.source_file] = i.source_sha256

    def ingest_books(self) -> None:
        try:
            entries = parse_books(
                self.books_file, source_file=self.books_file.name
            )
        except OSError:
            # a ledger that cannot be read is not "zero rows" — failing
            # loud beats a sealed report claiming every book row missing
            raise
        except Exception as exc:
            # unparseable ledger (bad rows, wrong encoding, …) => every
            # invoice reconciles as missing-book; still surfaced via
            # ingest_errors for the fix-or-continue question, never 422
            _quarantine(self.ingest_errors, self.books_file.name, exc)
            self.quarantined_files.append(
                {"name": self.books_file.name, "sha256": _sha_or_none(self.books_file)}
            )
            entries = []
        self.excluded_sources_detail.extend(
            {
                "name": f"book_row_{e.row_id}",
                "sha256": e.source_sha256,
                "kind": "book_row",
            }
            for e in entries
            if e.row_id in self.exclude_sources
        )
        self.books = [
            e for e in entries if e.row_id not in self.exclude_sources
        ]
        for e in self.books:
            self.input_hashes[f"book_row_{e.row_id}"] = e.source_sha256

    def ingest(self) -> None:
        """Convenience single-shot (kept for callers/tests not going
        through Steps)."""
        self.ingest_invoices()
        self.ingest_books()

    def analyze(self) -> None:
        """Pack-contract name for the analysis stage (recon) — the API
        rebuild path calls analyze() without knowing the method name."""
        self.recon()

    def canonicals(self) -> dict:
        """Pack-contract canonical inputs for build_checks — keyed by
        the pack's own vocabulary, not pipeline attrs (G2)."""
        return {"invoices": self.invoices, "books": self.books}

    def recon(self) -> None:
        self.result = reconcile(
            self.invoices,
            self.books,
            expected_buyer_mst=self.expected_buyer_mst,
            ky=self.ky,
        )

    def export(self) -> None:
        assert self.result is not None, "export before recon"
        self.out_dir.mkdir(parents=True, exist_ok=True)
        xlsx = self.out_dir / "reconciliation.xlsx"
        js = self.out_dir / "reconciliation.json"
        exc = self.out_dir / "exceptions_report.md"
        h_xlsx = export_xlsx(self.result, self.invoices, self.books, xlsx)
        export_json(self.result, js)
        h_exc = export_exceptions(self.result, exc)
        # a sealed result must also attest what it EXCLUDED — a submitted
        # file dropped by ingest quarantine is part of what the seal covers
        ingest_report = self.out_dir / "ingest_report.json"
        ingest_report.write_text(
            json.dumps(
                {
                    "ingest_errors": self.ingest_errors,
                    "skipped": self.skipped,
                    "quarantined_files": self.quarantined_files,
                    "skipped_files": self.skipped_files,
                    "excluded_sources": self.excluded_sources_detail,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        self.deliverables = (
            Deliverable("recon-xlsx", h_xlsx, "reconciliation", str(xlsx)),
            Deliverable("recon-exceptions", h_exc, "exceptions_report", str(exc)),
            Deliverable(
                "recon-json",
                hashlib.sha256(js.read_bytes()).hexdigest(),
                "reconciliation_json",
                str(js),
            ),
            Deliverable(
                "recon-ingest",
                hashlib.sha256(ingest_report.read_bytes()).hexdigest(),
                "ingest_report",
                str(ingest_report),
            ),
        )

    def run(self) -> None:
        self.ingest()
        self.recon()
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
                "ingest", self.ingest_invoices,
                requires=("read", _res(self.invoices_dir)),
            ),
            PipelineStep(
                "ingest-books", self.ingest_books,
                requires=("read", _res(self.books_file)),
            ),
            PipelineStep("recon", self.recon),
            export_step,
        ]
