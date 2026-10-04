"""Canonical dossier model — one extracted doc + the check report rows."""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


@dataclass(frozen=True)
class ShipmentDoc:
    """One shipment-dossier document with its extracted cross-doc fields.

    `fields` holds only what consistency checks compare — hawb/ci refs,
    quantities, weights, parties. Raw text stays in the file, never in
    the canonical model.
    """

    source_file: str
    source_sha256: str
    doc_type: object  # invoice_recon.ingest.classify.DocType
    fields: dict[str, str] = field(default_factory=dict)


class CheckRowStatus(Enum):
    PASS = "pass"
    WARN = "warn"
    FAIL = "fail"


@dataclass(frozen=True)
class CheckRow:
    """One consistency-check outcome + the docs it measured."""

    check: str
    status: CheckRowStatus
    detail: str = ""
    doc_refs: tuple[str, ...] = ()


@dataclass
class DossierResult:
    rows: list[CheckRow] = field(default_factory=list)
    verdict: str = "pass"  # pass | fail — WARN does not fail the dossier
