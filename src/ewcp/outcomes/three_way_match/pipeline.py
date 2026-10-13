"""three_way_match pipeline — ingest (3 slots) -> match -> export.

Same shape as the other packs: deterministic Steps whose `requires`
declare grant scopes; per-file quarantine so one corrupt doc can't kill
the run; a missing OPTIONAL slot (receipts) is a business flag
(NO_RECEIPT on every PO line), never a crash.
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

from ewcp.outcomes.invoice_recon.ingest.pdf_parser import parse_pdf_text
from ewcp.outcomes.invoice_recon.ingest.xml_parser import parse_invoice_xml

from .export.xlsx import export_json, export_xlsx
from .ingest.po import parse_po_doc, parse_po_file
from .ingest.receipts import parse_receipt_file
from .match.match import MatchParams, MatchResult, run_match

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


class ThreeWayMatchPipeline:
    """Deterministic pipeline over three input slots:

    - `po_dir` (required): PO xlsx/csv (+ pdf/txt best-effort)
    - `invoices_dir` (required): NCC invoices — xml direct, pdf/txt via
      the invoice_recon text parser
    - `receipts_dir` (optional): phiếu nhập kho xlsx/csv — absent is a
      match flag, not an ingest error
    """

    def __init__(
        self,
        po_dir: Path,
        invoices_dir: Path,
        receipts_dir: Path,
        work_dir: Path,
        run_id: str | None = None,
        qty_tolerance_pct: float = 0.0,
        price_tolerance_pct: float = 0.0,
        invoice_lead_days: int = 0,
        expected_buyer_mst: str = "",
        ky: str = "",
    ) -> None:
        self.po_dir = Path(po_dir)
        self.invoices_dir = Path(invoices_dir)
        self.receipts_dir = Path(receipts_dir)
        self.work_dir = Path(work_dir)
        self.run_id = run_id or uuid.uuid4().hex[:8]
        self.params = MatchParams(
            qty_tolerance_pct=qty_tolerance_pct,
            price_tolerance_pct=price_tolerance_pct,
            invoice_lead_days=invoice_lead_days,
            buyer_mst=expected_buyer_mst,
            ky=ky,
        )
        self.out_dir = self.work_dir / self.run_id
        self.pos = []
        self.receipts = []
        self.invoices = []
        self.result: MatchResult | None = None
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

    def ingest_pos(self) -> None:
        pos = []
        for p in self._files(self.po_dir, {".xlsx", ".csv", ".pdf", ".txt"}):
            try:
                if p.suffix.lower() in {".pdf", ".txt"}:
                    parsed, errs = parse_po_doc(p)
                    self.ingest_errors.extend(
                        _QUOTED.sub("'…'", e) for e in errs
                    )
                    if not parsed:
                        self.skipped.append(p.name)
                        self.skipped_files.append(
                            {"name": p.name, "sha256": _sha_or_none(p)}
                        )
                    pos.extend(parsed)
                else:
                    pos.extend(parse_po_file(p))
            except OSError:
                # an unreadable input is not "zero POs" — fail loud
                raise
            except Exception as exc:  # content errors quarantine
                _quarantine(self.ingest_errors, p.name, exc)
                self.quarantined_files.append(
                    {"name": p.name, "sha256": _sha_or_none(p)}
                )
        self.pos = pos
        for po in pos:
            self.input_hashes[po.source_file] = po.source_sha256

    def ingest_invoices(self) -> None:
        """Reuse invoice_recon's parsers wholesale — xml via
        parse_invoice_xml, pdf/txt via parse_pdf_text."""
        invoices = []
        docs = self._files(self.invoices_dir, {".xml", ".pdf", ".txt"})
        for p in (d for d in docs if d.suffix.lower() == ".xml"):
            try:
                invoices.append(parse_invoice_xml(p))
            except Exception as exc:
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
        self.invoices = invoices
        for i in invoices:
            self.input_hashes[i.source_file] = i.source_sha256

    def ingest_receipts(self) -> None:
        """Optional slot: a missing dir is the NO_RECEIPT business case —
        zero receipts, zero ingest errors (the flag rides input_flags,
        not the error list)."""
        receipts = []
        for p in self._files(self.receipts_dir, {".xlsx", ".csv"}):
            try:
                receipts.extend(parse_receipt_file(p))
            except OSError:
                raise
            except Exception as exc:
                _quarantine(self.ingest_errors, p.name, exc)
                self.quarantined_files.append(
                    {"name": p.name, "sha256": _sha_or_none(p)}
                )
        self.receipts = receipts
        for gr in receipts:
            self.input_hashes[gr.source_file] = gr.source_sha256

    def ingest(self) -> None:
        self.ingest_pos()
        self.ingest_invoices()
        self.ingest_receipts()

    # -- analysis + export -----------------------------------------------------

    def match(self) -> None:
        self.result = run_match(
            self.pos, self.receipts, self.invoices, self.params
        )

    def analyze(self) -> None:
        """Pack-contract name for the analysis stage."""
        self.match()

    def canonicals(self) -> dict:
        """Slot-keyed canonical inputs for build_checks (G2)."""
        return {
            "pos": self.pos,
            "receipts": self.receipts,
            "invoices": self.invoices,
        }

    def documents(self) -> list[dict]:
        """Recorded input manifest for the sealed result: file -> sha256
        + which slot it arrived under (traceability re-hashes by slot)."""
        docs = [
            {"file": po.source_file, "sha256": po.source_sha256,
             "slot": "po_files", "kind": "po"}
            for po in self.pos
        ]
        docs += [
            {"file": i.source_file, "sha256": i.source_sha256,
             "slot": "invoices", "kind": "invoice"}
            for i in self.invoices
        ]
        docs += [
            {"file": gr.source_file, "sha256": gr.source_sha256,
             "slot": "receipts", "kind": "receipt"}
            for gr in self.receipts
        ]
        return docs

    def export(self) -> None:
        assert self.result is not None, "export before match"
        self.out_dir.mkdir(parents=True, exist_ok=True)
        xlsx = self.out_dir / "matching.xlsx"
        js = self.out_dir / "three_way_result.json"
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
            Deliverable("match-xlsx", h_xlsx, "matching_xlsx", str(xlsx)),
            Deliverable(
                "match-json",
                hashlib.sha256(js.read_bytes()).hexdigest(),
                "three_way_json",
                str(js),
            ),
            Deliverable(
                "match-ingest",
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
                "ingest-po", self.ingest_pos,
                requires=("read", _res(self.po_dir)),
            ),
            PipelineStep(
                "ingest-invoices", self.ingest_invoices,
                requires=("read", _res(self.invoices_dir)),
            ),
            PipelineStep(
                "ingest-receipts", self.ingest_receipts,
                requires=("read", _res(self.receipts_dir)),
            ),
            PipelineStep("match", self.match),
            export_step,
        ]
