"""Where a run's time went, worked out from when its events were recorded."""

from collections.abc import Sequence

from agent_platform.domain.base import DomainModel
from agent_platform.domain.events import (
    AttemptOutcomeUnknown,
    Event,
    ModelCompleted,
    ModelFailed,
    ModelRequested,
    RunStarted,
)


class Timings(DomainModel):
    total_ms: int
    # Reading the documents and ranking their passages.
    search_ms: int
    # Ends when the run stopped waiting. None if the model was never asked, or the history was cut.
    model_ms: int | None


def _between(start: Event, end: Event) -> int:
    # The computer's clock can be set back during a run.
    return max(0, round((end.recorded_at - start.recorded_at).total_seconds() * 1_000))


def timings(events: Sequence[Event]) -> Timings:
    """Expects one run's history, as accepted by replay, with at most one model call."""
    last = events[-1]
    started = next((e for e in events if isinstance(e, RunStarted)), last)
    asked = next((e for e in events if isinstance(e, ModelRequested)), None)
    ends = ModelCompleted | ModelFailed | AttemptOutcomeUnknown
    replied = next((e for e in events if isinstance(e, ends)), None)
    return Timings(
        total_ms=_between(events[0], last),
        search_ms=_between(started, asked or last),
        model_ms=_between(asked, replied) if asked and replied else None,
    )
