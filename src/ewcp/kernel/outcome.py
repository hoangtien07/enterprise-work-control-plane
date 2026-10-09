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
  `canonicals()` (slot-keyed input entities for build_checks),
  `ingest_errors`, `skipped`, `deliverables`, `out_dir`.
- `ask_back(run, pipeline) -> list[HumanDecision]` — the questions a
  fresh candidate opens (option_choice/anomaly_confirm). Options carry
  kernel actions (await_input/set_context/exclude_rerun) — the API
  dispatches on the action, never on label text.
- `exclusion_context(pipeline) -> dict` — context patch for an
  "exclude_rerun" option (e.g. sources to drop on re-run).
- `build_checks(canonicals, result, deliverables, context)` — the
  pack's contract checks for engine.close() (deliverable_integrity
  included). `canonicals` is the pipeline's `canonicals()` mapping —
  pack-named input entities per slot, not pipeline internals (G2);
  `context` is a CheckContext carrying the bound task context, input
  slot paths and the run's out_dir.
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

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Mapping

from .errors import KernelError, UnregisteredOutcome

# The general-agent lane's reserved outcome key — never registerable:
# the kernel builds its spec via build_general_spec (spec 005 §2.2).
GENERAL_OUTCOME_TYPE = "general"
# Internal namespace — specs starting "__" are kernel-synthesized.
_RESERVED_OUTCOME_PREFIX = "__"

# Side-effect classes a capability may declare (WP-A5a descriptor):
# `read_only` touches nothing outside compute, `workspace_write` (the
# default) only writes the task's own inputs/work dir + store rows,
# `external_write` reaches outside systems (ERP posts, emails). The
# A5a contract admits the first two; `external_write` constructs fine
# but register() rejects it unless the spec's outcome_type is on the
# deployment's external-write allowlist (A5b §7 — a founder-set config
# gate, fail-closed by default, never a deleted check).
SIDE_EFFECT_CLASSES = frozenset(
    {"read_only", "workspace_write", "external_write"}
)
SIDE_EFFECT_DENIED = frozenset({"external_write"})


@dataclass(frozen=True)
class InputReq:
    """One declared input of an outcome — the router checks these to
    decide whether a task can run or must ask back (missing_input).

    `required` gates ask-back; `on_missing` says what happens to an
    OPTIONAL slot left empty: "proceed" (default — ignored) or "flag"
    (stamp `flag_value` into run context `input_flags` so the result
    and the sealed manifest record the omission — e.g. a three-way
    match run without receipts binds NO_RECEIPT). Required slots are
    always "ask" — an optional-only semantics on a required slot is
    contradictory and rejected at spec definition time.

    `multiple` accepts several files under one field name; they land
    in a dir slot (same NNNN-basename scheme as zip slots)."""

    name: str          # multipart field name, e.g. "invoices_zip"
    accept: str        # file filter, e.g. ".zip" or ".csv,.xlsx"
    label_vn: str      # ask-back prompt wording, Vietnamese
    required: bool = True
    slot: str = ""     # on-disk dir/file under input/ (derived when empty)
    entry_accept: str = ""  # zip-member suffixes, e.g. ".xml,.pdf,.txt"
    multiple: bool = False  # field carries N files -> dir slot
    on_missing: str = ""    # "ask"|"flag"|"proceed" ("" = derive from required)
    missing_flag: str = ""  # flag value for on_missing="flag" (derived when empty)

    def __post_init__(self) -> None:
        if self.on_missing not in ("", "ask", "flag", "proceed"):
            raise ValueError(
                f"input {self.name}: bad on_missing {self.on_missing!r}"
            )
        if self.required and self.on_missing in ("flag", "proceed"):
            raise ValueError(
                f"input {self.name}: required slots must ask back — "
                "flag/proceed only applies to optional inputs"
            )
        if self.missing_flag and self.on_missing != "flag":
            raise ValueError(
                f"input {self.name}: missing_flag without on_missing='flag'"
            )

    @property
    def missing_semantics(self) -> str:
        """Effective on_missing: required slots always ask; optional
        defaults to proceed unless the spec says flag."""
        if self.on_missing:
            return self.on_missing
        return "ask" if self.required else "proceed"

    @property
    def flag_value(self) -> str:
        """The flag stamped when the slot is missing and semantics are
        'flag' — explicit `missing_flag` or derived `MISSING_<NAME>`."""
        return self.missing_flag or f"MISSING_{self.name.upper()}"

    @property
    def is_zip(self) -> bool:
        return ".zip" in {
            a.strip().lower() for a in self.accept.split(",")
        }

    @property
    def is_multi(self) -> bool:
        """Slot lands as a directory: zip slots unpack; `multiple`
        slots hold N uploaded files."""
        return self.is_zip or self.multiple

    @property
    def slot_name(self) -> str:
        """Canonical on-disk slot: zip slots strip the `_zip` suffix and
        unpack into input/<name>; multiple slots land as input/<name>/
        holding each uploaded file; file slots land as
        input/<name>.<first non-zip accept ext>."""
        if self.slot:
            return self.slot
        if self.is_zip:
            return self.name[:-4] if self.name.endswith("_zip") else self.name
        if self.multiple:
            return self.name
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
class ContextField:
    """One declared business parameter of an outcome (G6 — e.g. a
    tolerance or a period). Intake coerces the form string to `type`
    (str|int|float|bool), fills `default` when absent, and 422s when a
    `required` field is missing or the value does not coerce."""

    name: str
    type: str = "str"          # str | int | float | bool
    required: bool = False
    default: Any = None        # applied when absent; None = no default
    label_vn: str = ""

    def __post_init__(self) -> None:
        if self.type not in ("str", "int", "float", "bool"):
            raise ValueError(
                f"context field {self.name}: bad type {self.type!r}"
            )


@dataclass(frozen=True)
class CheckContext:
    """Runtime evidence handed to `spec.build_checks` at seal time —
    what the kernel binds rather than what the pipeline re-derives.

    - `task_context`: the task's context dict as bound for this attempt
      (typed context_schema values, input_flags, dispositions) — checks
      verify the run actually used what it claims.
    - `input_paths`: slot_name -> on-disk path (dir or file) under the
      task's input/ — a check re-hashes CURRENT bytes, not re-ingested
      objects.
    - `out_dir`: the run's export dir — a check reads the persisted
      result (e.g. recorded input hashes) instead of trusting memory."""

    task_context: Mapping[str, Any] = field(default_factory=dict)
    input_paths: Mapping[str, Path] = field(default_factory=dict)
    out_dir: Path | None = None
    # general-lane extras (spec 005): contract validators need the
    # run's workspace + the run/store to measure decision-bound
    # criteria — packs never set these (None by default).
    workspace: Any = None
    run: Any = None
    store: Any = None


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
    context_schema: tuple[ContextField, ...] = ()  # typed ctx fields (G6)
    intent_template: str = ""
    pipeline_factory: Callable | None = None
    ask_back: Callable | None = None
    exclusion_context: Callable | None = None
    build_checks: Callable | None = None
    summarize: Callable | None = None
    correction_prompt: str = "Upload file đã sửa rồi chạy lại"
    result_basename: str = ""
    reset_context_keys: tuple[str, ...] = ()
    # crash policy at boot reconcile (kernel-council): "fail" (default)
    # closes the run FAILED honestly — deterministic packs keep this;
    # "interrupt" pauses the run INTERRUPTED so a later attempt can
    # re-drive it (the general-agent slice needs resumability)
    on_crash: str = "fail"
    # declared blast radius (WP-A5a CapabilityDescriptor): see
    # SIDE_EFFECT_CLASSES — "workspace_write" is the honest default for
    # today's packs (their only effects are slot reads + workspace
    # deliverables + store rows); "external_write" is rejected at
    # register() unless the outcome_type sits on the deployment's
    # external-write allowlist (A5b)
    side_effect_class: str = "workspace_write"
    # A5b governed write: callable(spec) -> WriteClient — the thin
    # bridge boundary the pack supplies (a stub in tests, the Frappe
    # bridge in the deployment). The kernel calls it ONLY on the
    # execute path, after the bound approval re-verifies; a spec
    # without it may propose but cannot dispatch
    write_client_factory: Callable | None = None

    def __post_init__(self) -> None:
        if self.side_effect_class not in SIDE_EFFECT_CLASSES:
            raise ValueError(
                f"outcome {self.outcome_type}: bad side_effect_class "
                f"{self.side_effect_class!r} "
                f"(one of {sorted(SIDE_EFFECT_CLASSES)})"
            )


class OutcomeRegistry:
    def __init__(
        self, external_write_allowlist: frozenset[str] | set[str] = ()
    ) -> None:
        self._specs: dict[str, OutcomeSpec] = {}
        # the A5b unlock (plan §7): a deployment-set admission list of
        # outcome_types allowed to register as external_write. Empty =
        # today's deny-all; revoking the env re-denies at next boot
        # because specs register at construction (kill-switch).
        self._external_write_allowlist = frozenset(external_write_allowlist)

    def register(self, spec: OutcomeSpec) -> None:
        name = spec.outcome_type
        if name == GENERAL_OUTCOME_TYPE or name.startswith(
            _RESERVED_OUTCOME_PREFIX
        ):
            raise KernelError(
                f"outcome_type {name!r} is reserved — the kernel "
                "owns the general lane and the '__' namespace"
            )
        if (
            spec.side_effect_class in SIDE_EFFECT_DENIED
            and name not in self._external_write_allowlist
        ):
            raise KernelError(
                f"outcome_type {name!r}: side_effect_class "
                f"{spec.side_effect_class!r} is not invocable "
                "— externally write-capable capabilities stay "
                "unregistered unless the deployment allowlists them "
                "(EWCP_EXTERNAL_WRITE_ALLOWLIST, founder-gated)"
            )
        self._specs[name] = spec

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
