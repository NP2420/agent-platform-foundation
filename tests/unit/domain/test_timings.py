import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from pydantic import TypeAdapter

from agent_platform.domain.events import Event
from agent_platform.domain.timings import Timings, timings

EVENT: TypeAdapter[Event] = TypeAdapter(Event)
SAVED = (Path(__file__).parent / "saved_events.jsonl").read_text(encoding="utf-8").splitlines()
BY_TYPE = {row["type"]: row for row in map(json.loads, SAVED)}
START = datetime(2026, 12, 27, tzinfo=UTC)


def at(*moments: tuple[float, str]) -> list[Event]:
    """Events of these types, each recorded this many seconds after the start."""
    events: list[Event] = []
    for number, (seconds, name) in enumerate(moments, start=1):
        recorded_at = (START + timedelta(seconds=seconds)).isoformat()
        row = BY_TYPE[name] | {"seq": number, "recorded_at": recorded_at.replace("+00:00", "Z")}
        events.append(EVENT.validate_json(json.dumps(row)))
    return events


ASKED = [(0, "run.accepted"), (0.5, "run.started"), (2, "model.requested")]


@pytest.mark.parametrize(
    ("moments", "expected"),
    [
        (
            [*ASKED, (22, "model.completed"), (22.25, "run.completed")],
            Timings(total_ms=22_250, search_ms=1_500, model_ms=20_000),
        ),
        (
            [*ASKED, (5, "model.failed"), (6, "run.failed")],
            Timings(total_ms=6_000, search_ms=1_500, model_ms=3_000),
        ),
        # The time limit ended the wait for the model.
        (
            [*ASKED, (60, "attempt.outcome_unknown"), (60, "run.failed")],
            Timings(total_ms=60_000, search_ms=1_500, model_ms=58_000),
        ),
        (ASKED, Timings(total_ms=2_000, search_ms=1_500, model_ms=None)),
        (
            [*ASKED[:2], (3, "run.completed")],
            Timings(total_ms=3_000, search_ms=2_500, model_ms=None),
        ),
        (ASKED[:1], Timings(total_ms=0, search_ms=0, model_ms=None)),
        # The clock was set back an hour during the search.
        (
            [*ASKED[:2], (-3_600, "model.requested")],
            Timings(total_ms=0, search_ms=0, model_ms=None),
        ),
    ],
    ids=[
        "answered",
        "failed",
        "out-of-time",
        "cut-short",
        "no-model",
        "accepted",
        "clock-set-back",
    ],
)
def test_the_time_goes_to_the_right_stage(
    moments: list[tuple[float, str]], expected: Timings
) -> None:
    assert timings(at(*moments)) == expected
