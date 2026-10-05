"""OutcomeRegistry — GOVERNED_OUTCOME tasks name a registered outcome type.

Domain packs (invoice recon, legal dossier check, …) register an
OutcomeSpec here. The kernel stays domain-agnostic: the registry is the
only place outcome vocabulary lives, and the engine validates the type
at its boundary (M-A). A spec's `required_checks` is the outcome's
verification contract — the manifest must contain every named check.

The spec is also the pack contract the API layer dispatches on (P0
pack contract): a new pack needs NO edits to app.py/router.py outside a
register() line. The dispatch fields:

- `route` (RouteInfo) — keyword patterns + priority + the label/example
  the clarify question and the LLM prompt are built from.
- `extract_context(intent) -> dict` — pull pack-owned context keys out
  of the raw intent (e.g. ky/mst for recon). Registry-driven: the
  router calls it for the spec its keyword/LLM path picked.
- `required_context` — context keys intake must have (form fields or
  extract_context output) before running.
- `intent_template` — the intent text stamped on direct-run tasks.
- `pipeline_factory(task, run_input, out_parent, run_id=None)` — build
  the pack pipeline from the persisted input dir; used for fresh runs
  AND rebuild-after-restart. The pipeline object must expose:
  `steps()` (grant scopes derive from their `requires`), `ingest()`,
  `analyze()` (produce `self.result`), `export()`, `result`,
  `ingest_errors`, `skipped`, `deliverables`, `out_dir`.
- `ask_back(run, pipeline) -> list[HumanDecision]` — the questions a
  fresh candidate opens (option_choice/anomaly_confirm). Options carry
  kernel actions (await_input/set_context/exclude_rerun) — the API
  dispatches on the action, never on label text.
- `exclusion_context(pipeline) -> dict` — context patch for an
  "exclude_rerun" option (e.g. sources to drop on re-run).
- `build_checks(pipeline, run) -> list[StateCheck]` — the pack's
  contract checks for engine.close() (deliverable_integrity included).
- `summarize(pipeline) -> dict` — persisted run_summary.json fields
  (ingest_errors/skipped are added by the app for every pack).
- `correction_prompt` — missing_input prompt for "request_changes"
  approvals and the generic ingest-error "fix" option.
- `result_basename` — the deliverable filename /workruns/{id}/outcome
  serves as the structured result.
- `reset_context_keys` — task-context keys cleared on every fresh run
  (a disposition binds the attempt it answered, not the next one).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from .errors import UnregisteredOutcome


@dataclass(frozen=True)
class InputReq:
    """One declared input of an outcome — the router checks these to
    decide whether a task can run or must ask back (missing_input)."""

    name: str          # multipart field name, e.g. "invoices_zip"
    accept: str        # file filter, e.g. ".zip" or ".csv,.xlsx"
    label_vn: str      # ask-back prompt wording, Vietnamese
    required: bool = True
    slot: str = ""     # on-disk dir/file under input/ (derived when empty)
    entry_accept: str = ""  # zip-member suffixes, e.g. ".xml,.pdf,.txt"

    @property
    def is_zip(self) -> bool:
        return ".zip" in {
            a.strip().lower() for a in self.accept.split(",")
        }

    @property
    def slot_name(self) -> str:
        """Canonical on-disk slot: zip slots strip the `_zip` suffix and
        unpack into input/<name>; file slots land as input/<name>.<first
        non-zip accept ext>."""
        if self.slot:
            return self.slot
        if self.is_zip:
            return self.name[:-4] if self.name.endswith("_zip") else self.name
        exts = [a.strip() for a in self.accept.split(",") if a.strip() != ".zip"]
        ext = exts[0] if exts else ".bin"
        return f"{self.name}{ext}"

    @property
    def entry_suffixes(self) -> frozenset[str]:
        """Zip members accepted into the slot dir (lowercase)."""
        return frozenset(
            a.strip().lower()
            for a in self.entry_accept.split(",")
            if a.strip()
        )


@dataclass(frozen=True)
class RouteInfo:
    """How the router recognizes + describes this outcome."""

    patterns: tuple[str, ...] = ()   # regexes matched against the intent
    priority: int = 0                # higher wins when several match
    label: str = ""                  # short VN name for clarify prompts
    example: str = ""                # sample intent shown to the user
    description: str = ""            # one-liner for the LLM route prompt
    context_hint: str = ""           # extra LLM extraction instructions
    context_keys: tuple[str, ...] = ()  # context fields the LLM may emit


@dataclass(frozen=True)
class OutcomeSpec:
    """A governed outcome type: name + the checks its manifest must cover
    + the dispatch contract the API/router layer runs on (see module
    docstring for the field semantics)."""

    outcome_type: str
    required_checks: tuple[str, ...] = ()
    description: str = ""
    requires_inputs: tuple[InputReq, ...] = ()
    # --- pack contract (dispatch) ---
    route: RouteInfo | None = None
    extract_context: Callable[[str], dict] | None = None
    required_context: tuple[str, ...] = ()
    intent_template: str = ""
    pipeline_factory: Callable | None = None
    ask_back: Callable | None = None
    exclusion_context: Callable | None = None
    build_checks: Callable | None = None
    summarize: Callable | None = None
    correction_prompt: str = "Upload file đã sửa rồi chạy lại"
    result_basename: str = ""
    reset_context_keys: tuple[str, ...] = ()


class OutcomeRegistry:
    def __init__(self) -> None:
        self._specs: dict[str, OutcomeSpec] = {}

    def register(self, spec: OutcomeSpec) -> None:
        self._specs[spec.outcome_type] = spec

    def __contains__(self, outcome_type: object) -> bool:
        return outcome_type in self._specs

    def __iter__(self):
        return iter(self._specs.values())

    def get(self, outcome_type: str) -> OutcomeSpec:
        try:
            return self._specs[outcome_type]
        except KeyError:
            raise UnregisteredOutcome(
                f"unknown outcome_type {outcome_type!r} — register an "
                "OutcomeSpec before running governed work on it"
            ) from None

    def specs(self) -> list[OutcomeSpec]:
        """Registered specs in deterministic order: route priority
        descending (a more specific pack claims a multi-match intent
        first), outcome_type as tiebreak."""
        return sorted(
            self._specs.values(),
            key=lambda s: (
                -(s.route.priority if s.route else 0),
                s.outcome_type,
            ),
        )
