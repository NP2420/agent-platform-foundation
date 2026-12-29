import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import TypeAdapter, ValidationError

from agent_platform.domain.events import (
    BrokenHistoryError,
    Event,
    EventType,
    replay,
)
from agent_platform.domain.runs import (
    Active,
    Cancelled,
    Completed,
    ErrorClass,
    ErrorDetails,
    ErrorFailure,
    Failed,
    IllegalTransitionError,
    Lifecycle,
    Outcome,
    RequestedBy,
    RunStatus,
)

EVENT: TypeAdapter[Event] = TypeAdapter(Event)

# One saved event of each version of each type. Real files look like this, so never edit a line
# here: a type whose fields change gets a new version and a new line.
SAVED = (Path(__file__).parent / "saved_events.jsonl").read_text(encoding="utf-8").splitlines()
# The newest version of each.
BY_TYPE: dict[str, dict[str, Any]] = {row["type"]: row for row in map(json.loads, SAVED)}

ERROR = ErrorDetails(
    error_class=ErrorClass.TRANSIENT, code="model_unavailable", message="Is Ollama running?"
)
OTHER_RUN = "01991f3a-0000-7000-8000-0000000000cc"

ANSWERED = [
    "run.accepted",
    "run.started",
    "model.requested",
    "model.completed",
    "run.completed",
]

CANCELLED = ["run.cancel_requested", "attempt.outcome_unknown", "run.cancelled"]


def history(*types: str) -> list[Event]:
    """Events of these types from one run, numbered from 1."""
    return [
        EVENT.validate_json(json.dumps(BY_TYPE[name] | {"seq": number}))
        for number, name in enumerate(types, start=1)
    ]


def changed(event: Event, **fields: object) -> Event:
    return EVENT.validate_json(json.dumps(json.loads(event.model_dump_json()) | fields))


@pytest.mark.parametrize(
    ("types", "expected"),
    [
        (["run.accepted"], Active(status=RunStatus.QUEUED)),
        (["run.accepted", "run.started"], Active(status=RunStatus.RUNNING)),
        # The program died during the model call: the history just stops.
        (ANSWERED[:3], Active(status=RunStatus.RUNNING)),
        (ANSWERED, Completed(outcome=Outcome.ANSWERED)),
        # Search found nothing, so the model was never asked.
        (["run.accepted", "run.started", "run.completed"], Completed(outcome=Outcome.ANSWERED)),
        (
            ["run.accepted", "run.started", "model.requested", "model.failed", "run.failed"],
            Failed(failure=ErrorFailure(error=ERROR)),
        ),
        (["run.accepted", "run.failed"], Failed(failure=ErrorFailure(error=ERROR))),
        # The run stopped waiting for the model, and then the program died.
        ([*ANSWERED[:3], "attempt.outcome_unknown"], Active(status=RunStatus.RUNNING)),
        ([*ANSWERED[:3], "run.cancel_requested"], Active(status=RunStatus.CANCELLING)),
        ([*ANSWERED[:3], *CANCELLED], Cancelled(requested_by=RequestedBy.USER)),
    ],
    ids=[
        *("accepted", "started", "crashed", "answered", "no model call", "failed"),
        *("never started", "stopped waiting", "cancelling", "cancelled"),
    ],
)
def test_replay_gives_the_state_after_the_last_event(types: list[str], expected: Lifecycle) -> None:
    assert replay(history(*types)) == expected


def test_no_events_is_not_a_history() -> None:
    with pytest.raises(BrokenHistoryError):
        replay([])


@pytest.mark.parametrize("first", [name for name in EventType if name != "run.accepted"])
def test_a_history_starts_with_run_accepted(first: str) -> None:
    with pytest.raises(BrokenHistoryError):
        replay(history(first))


def test_the_first_event_is_number_one() -> None:
    [accepted] = history("run.accepted")

    with pytest.raises(BrokenHistoryError):
        replay([changed(accepted, seq=2)])


@pytest.mark.parametrize("missing", range(4))
def test_a_missing_event_is_noticed(missing: int) -> None:
    events = history(*ANSWERED)
    del events[missing]

    with pytest.raises(BrokenHistoryError):
        replay(events)


def test_a_repeated_event_is_noticed() -> None:
    events = history(*ANSWERED)

    with pytest.raises(BrokenHistoryError):
        replay([*events[:3], events[2], *events[3:]])


def test_events_out_of_order_are_noticed() -> None:
    events = history(*ANSWERED)
    events[2], events[3] = events[3], events[2]

    with pytest.raises(BrokenHistoryError):
        replay(events)


def test_an_event_from_another_run_is_noticed() -> None:
    events = history(*ANSWERED)
    events[2] = changed(events[2], run_id=OTHER_RUN)

    with pytest.raises(BrokenHistoryError):
        replay(events)


@pytest.mark.parametrize(
    "late", ["model.requested", "model.completed", "model.failed", "attempt.outcome_unknown"]
)
def test_the_model_is_only_used_while_the_run_is_running(late: str) -> None:
    with pytest.raises(BrokenHistoryError):
        replay(history("run.accepted", late))
    with pytest.raises(BrokenHistoryError):
        replay(history(*ANSWERED, late))
    with pytest.raises(BrokenHistoryError):
        replay(history(*ANSWERED[:3], *CANCELLED, late))


@pytest.mark.parametrize("late", ["model.requested", "model.completed", "model.failed"])
def test_the_model_is_not_used_while_the_run_is_being_cancelled(late: str) -> None:
    with pytest.raises(BrokenHistoryError):
        replay(history(*ANSWERED[:3], "run.cancel_requested", late))


@pytest.mark.parametrize(
    "types",
    [
        ["run.accepted", "run.accepted"],
        ["run.accepted", "run.completed"],
        ["run.accepted", "run.started", "run.started"],
        [*ANSWERED, "run.started"],
        [*ANSWERED, "run.failed"],
        [*ANSWERED, "run.cancel_requested"],
        # Work could still be in flight, so the request is recorded first.
        ["run.accepted", "run.started", "run.cancelled"],
    ],
    ids=[
        *("accepted twice", "not started", "started twice", "restarted", "ended twice"),
        *("cancelled too late", "cancelled without a request"),
    ],
)
def test_a_move_the_run_cannot_make_is_refused(types: list[str]) -> None:
    with pytest.raises(IllegalTransitionError):
        replay(history(*types))


def test_there_is_a_saved_event_of_every_type() -> None:
    assert set(BY_TYPE) == set(EventType)


@pytest.mark.parametrize("line", SAVED)
def test_a_saved_event_loads_and_saves_back_the_same(line: str) -> None:
    # A field that came later is empty in an older event.
    saved = EVENT.validate_json(line).model_dump_json(exclude_none=True)

    assert json.loads(saved) == json.loads(line)


@pytest.mark.parametrize("name", EventType)
def test_an_event_from_newer_code_is_refused(name: str) -> None:
    newer = {"schema_version": BY_TYPE[name]["schema_version"] + 1}

    with pytest.raises(ValidationError):
        EVENT.validate_json(json.dumps(BY_TYPE[name] | newer))


def test_an_unknown_type_or_field_is_refused() -> None:
    with pytest.raises(ValidationError):
        EVENT.validate_json(json.dumps(BY_TYPE["run.started"] | {"type": "run.paused"}))
    with pytest.raises(ValidationError):
        EVENT.validate_json(json.dumps(BY_TYPE["run.started"] | {"question": "a private one"}))


def test_the_largest_event_stays_small() -> None:
    """ADR 0024 allows 16 KiB. A control character takes the most room in JSON."""
    [event] = history("model.failed")
    error = {"error_class": "provider_timeout", "code": "a" * 64, "message": "\x01" * 1_024}

    assert len(changed(event, error=error).model_dump_json().encode()) < 16 * 1024
