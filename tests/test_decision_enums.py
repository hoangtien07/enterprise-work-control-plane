"""M-EA5: DecisionOption.action / HumanDecision.kind were free strings —
the closed vocabulary lived only in a comment (council finding §5.1 #12).
Typed enums now pin both, and construction/load paths validate against
them: an unknown kind or action raises instead of silently dispatching
on a string nobody owns.
"""
import pytest

from ewcp.kernel.models import (
    DecisionKind,
    DecisionOption,
    HumanDecision,
    OptionAction,
    _as_option,
)
from ewcp.kernel.persistence import SqliteStore


def test_option_action_coerced_to_enum():
    opt = DecisionOption(id="a", label="A", action="set_context")
    assert opt.action is OptionAction.SET_CONTEXT
    # str-enum keeps wire/serialization compatibility with plain strings
    assert opt.action == "set_context"
    assert isinstance(opt.action, str)


def test_decision_kind_coerced_to_enum():
    d = HumanDecision(workrun_id="w", prompt="p", kind="option_choice")
    assert d.kind is DecisionKind.OPTION_CHOICE
    assert d.kind == "option_choice"


def test_default_kind_and_action_are_enum_members():
    d = HumanDecision(workrun_id="w", prompt="p")
    assert d.kind is DecisionKind.APPROVAL
    opt = DecisionOption(id="x", label="x")
    assert opt.action is OptionAction.RECORD


@pytest.mark.parametrize("kind", [
    "contract_approval",
    "resume_interrupted",
    "missing_input",
    "anomaly_confirm",
])
def test_every_pinned_kind_accepted(kind):
    assert HumanDecision(workrun_id="w", prompt="p", kind=kind).kind.value == kind


@pytest.mark.parametrize("action", [
    "await_input",
    "exclude_rerun",
    "approve_contract",
    "resume_run",
])
def test_every_pinned_action_accepted(action):
    opt = DecisionOption(id="x", label="x", action=action)
    assert opt.action is OptionAction(action)


def test_unknown_decision_kind_rejected():
    with pytest.raises(ValueError, match="bogus"):
        HumanDecision(workrun_id="w", prompt="p", kind="bogus_kind")


def test_unknown_option_action_rejected():
    with pytest.raises(ValueError, match="bogus"):
        DecisionOption(id="x", label="x", action="bogus")


def test_dict_option_unknown_action_rejected():
    """The registry validates on the deserialize path too — a stored or
    model-originated dict carrying a foreign action must not coerce."""
    with pytest.raises(ValueError):
        _as_option({"id": "x", "action": "bogus"})


def test_dict_option_round_trips_typed_action():
    opt = _as_option({"id": "x", "label": "X", "action": "resume_run"})
    assert opt.action is OptionAction.RESUME_RUN


def test_legacy_string_and_enum_inputs_both_work():
    d = HumanDecision(
        workrun_id="w",
        prompt="p",
        kind=DecisionKind.OPTION_CHOICE,
        options=("provided", DecisionOption(id="a", label="A")),
    )
    assert [o.id for o in d.options] == ["provided", "a"]


def test_persistence_round_trip_preserves_typed_fields(tmp_path):
    store = SqliteStore(tmp_path / "runs.db")
    d = HumanDecision(
        workrun_id="w",
        prompt="p",
        kind="contract_approval",
        options=(
            DecisionOption(
                id="approve_contract",
                label="duyệt",
                action="approve_contract",
            ),
        ),
    )
    store.save_decision(d)
    loaded = store.load_decision(d.decision_id)
    assert loaded.kind is DecisionKind.CONTRACT_APPROVAL
    assert loaded.options[0].action is OptionAction.APPROVE_CONTRACT


def test_stored_unknown_kind_fails_loudly_on_load(tmp_path):
    """A row written by a newer binary (or hand-edited) with a kind this
    binary does not know must surface, not silently pass."""
    store = SqliteStore(tmp_path / "runs.db")
    d = HumanDecision(workrun_id="w", prompt="p")
    store.save_decision(d)
    store._conn.execute(
        "UPDATE decisions SET kind='future_kind' WHERE decision_id=?",
        (d.decision_id,),
    )
    store._conn.commit()
    with pytest.raises(ValueError):
        store.load_decision(d.decision_id)


def test_enum_members_serialize_as_plain_strings():
    import json

    opt = DecisionOption(id="x", label="x", action="await_input")
    assert json.dumps({"action": opt.action, "kind": DecisionKind.APPROVAL})
