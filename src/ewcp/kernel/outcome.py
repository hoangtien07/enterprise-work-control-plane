"""OutcomeRegistry — GOVERNED_OUTCOME tasks name a registered outcome type.

Domain packs (invoice recon, legal dossier check, …) register an
OutcomeSpec here. The kernel stays domain-agnostic: the registry is the
only place outcome vocabulary lives, and the engine validates the type
at its boundary (M-A). A spec's `required_checks` is the outcome's
verification contract — the manifest must contain every named check.
"""

from __future__ import annotations

from dataclasses import dataclass

from .errors import UnregisteredOutcome


@dataclass(frozen=True)
class InputReq:
    """One declared input of an outcome — the router checks these to
    decide whether a task can run or must ask back (missing_input)."""

    name: str          # multipart field / slot name
    accept: str        # file filter, e.g. ".zip" or ".csv,.xlsx"
    label_vn: str      # ask-back prompt wording, Vietnamese
    required: bool = True


@dataclass(frozen=True)
class OutcomeSpec:
    """A governed outcome type: name + the checks its manifest must cover."""

    outcome_type: str
    required_checks: tuple[str, ...] = ()
    description: str = ""
    requires_inputs: tuple[InputReq, ...] = ()


class OutcomeRegistry:
    def __init__(self) -> None:
        self._specs: dict[str, OutcomeSpec] = {}

    def register(self, spec: OutcomeSpec) -> None:
        self._specs[spec.outcome_type] = spec

    def __contains__(self, outcome_type: object) -> bool:
        return outcome_type in self._specs

    def get(self, outcome_type: str) -> OutcomeSpec:
        try:
            return self._specs[outcome_type]
        except KeyError:
            raise UnregisteredOutcome(
                f"unknown outcome_type {outcome_type!r} — register an "
                "OutcomeSpec before running governed work on it"
            ) from None
