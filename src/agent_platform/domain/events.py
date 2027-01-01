"""What happened during a run, one event per step, and how to work out its state from them."""

from collections.abc import Sequence
from enum import StrEnum
from typing import Annotated, Literal, assert_never

from pydantic import Field

from agent_platform.domain.base import DomainModel
from agent_platform.domain.ids import AttemptIdField, EventIdField, RunIdField
from agent_platform.domain.runs import (
    Active,
    Cancelled,
    Completed,
    ErrorDetails,
    ErrorFailure,
    Failed,
    Lifecycle,
    LimitFailure,
    Outcome,
    RequestedBy,
    RunStatus,
    transition,
)
from agent_platform.domain.types import UtcDatetime

Count = Annotated[int, Field(ge=0, le=1_000_000_000)]

ModelName = Annotated[str, Field(min_length=1, max_length=200)]


class Setting(DomainModel):
    name: Annotated[str, Field(min_length=1, max_length=50)]
    # Some settings use -1 for "no limit".
    value: Annotated[int, Field(ge=-1, le=1_000_000_000)]


class ModelDetails(DomainModel):
    """What a model's name leaves out, and what can change its answers."""

    # Of the model's whole package, so it can change even when the weights didn't. A hosted
    # service tells neither its digest nor its version.
    digest: Annotated[str, Field(min_length=1, max_length=200)] | None = None
    server_version: Annotated[str, Field(min_length=1, max_length=100)] | None = None
    settings: Annotated[tuple[Setting, ...], Field(max_length=20)]


class EventType(StrEnum):
    RUN_ACCEPTED = "run.accepted"
    RUN_STARTED = "run.started"
    MODEL_REQUESTED = "model.requested"
    MODEL_COMPLETED = "model.completed"
    MODEL_FAILED = "model.failed"
    ATTEMPT_OUTCOME_UNKNOWN = "attempt.outcome_unknown"
    RUN_CANCEL_REQUESTED = "run.cancel_requested"
    RUN_COMPLETED = "run.completed"
    RUN_FAILED = "run.failed"
    RUN_CANCELLED = "run.cancelled"


class EventBase(DomainModel):
    """What every event has. Events hold IDs, counts and times, never the question or answer."""

    event_id: EventIdField
    run_id: RunIdField
    # The event's place in its run: 1, 2, 3, with no gaps.
    seq: Annotated[int, Field(ge=1, le=1_000_000)]
    recorded_at: UtcDatetime
    # Saved events are kept, so changing a type's fields means a new version, never an edit.
    schema_version: Annotated[int, Field(ge=1, le=1)] = 1


class RunAccepted(EventBase):
    type: Literal[EventType.RUN_ACCEPTED] = EventType.RUN_ACCEPTED


class RunStarted(EventBase):
    type: Literal[EventType.RUN_STARTED] = EventType.RUN_STARTED


class ModelRequested(EventBase):
    """Saved before the call, so a crash during it still leaves a trace."""

    type: Literal[EventType.MODEL_REQUESTED] = EventType.MODEL_REQUESTED
    schema_version: Annotated[int, Field(ge=1, le=3)] = 3
    attempt_id: AttemptIdField
    model: ModelName
    prompt_version: Annotated[str, Field(min_length=1, max_length=64)]
    passages: Count
    # None if the server couldn't say, and in version 1, which didn't ask.
    details: ModelDetails | None = None


class ModelCompleted(EventBase):
    """The times and token counts are the server's own, and it may leave some out."""

    type: Literal[EventType.MODEL_COMPLETED] = EventType.MODEL_COMPLETED
    attempt_id: AttemptIdField
    load_ms: Count | None = None
    prompt_ms: Count | None = None
    prompt_tokens: Count | None = None
    answer_ms: Count | None = None
    answer_tokens: Count | None = None


class ModelFailed(EventBase):
    type: Literal[EventType.MODEL_FAILED] = EventType.MODEL_FAILED
    attempt_id: AttemptIdField
    error: ErrorDetails


class AttemptOutcomeUnknown(EventBase):
    """The run stopped waiting for this call. The model server may still have finished it."""

    type: Literal[EventType.ATTEMPT_OUTCOME_UNKNOWN] = EventType.ATTEMPT_OUTCOME_UNKNOWN
    attempt_id: AttemptIdField


class RunCancelRequested(EventBase):
    type: Literal[EventType.RUN_CANCEL_REQUESTED] = EventType.RUN_CANCEL_REQUESTED
    requested_by: RequestedBy


class RunCompleted(EventBase):
    type: Literal[EventType.RUN_COMPLETED] = EventType.RUN_COMPLETED
    outcome: Outcome


class RunFailed(EventBase):
    type: Literal[EventType.RUN_FAILED] = EventType.RUN_FAILED
    failure: Annotated[ErrorFailure | LimitFailure, Field(discriminator="reason")]


class RunCancelled(EventBase):
    type: Literal[EventType.RUN_CANCELLED] = EventType.RUN_CANCELLED
    requested_by: RequestedBy


Event = Annotated[
    RunAccepted
    | RunStarted
    | ModelRequested
    | ModelCompleted
    | ModelFailed
    | AttemptOutcomeUnknown
    | RunCancelRequested
    | RunCompleted
    | RunFailed
    | RunCancelled,
    Field(discriminator="type"),
]


class BrokenHistoryError(Exception):
    """A list of events that can't be the history of one run."""


def new_state(event: Event) -> Lifecycle | None:
    """The state this event moves the run to, or None if it doesn't move it."""
    match event:
        case RunAccepted():
            return Active(status=RunStatus.QUEUED)
        case RunStarted():
            return Active(status=RunStatus.RUNNING)
        case ModelRequested() | ModelCompleted() | ModelFailed() | AttemptOutcomeUnknown():
            return None
        case RunCancelRequested():
            return Active(status=RunStatus.CANCELLING)
        case RunCompleted(outcome=outcome):
            return Completed(outcome=outcome)
        case RunFailed(failure=failure):
            return Failed(failure=failure)
        case RunCancelled(requested_by=requested_by):
            return Cancelled(requested_by=requested_by)
        case _:
            assert_never(event)


def replay(events: Sequence[Event]) -> Lifecycle:
    """The run's state after all of its events, in order.

    Raises BrokenHistoryError if they can't be one run's history, and IllegalTransitionError if
    one of them makes a move the run can't make.
    """
    if not events:
        raise BrokenHistoryError("A run's history cannot be empty.")

    run_id = events[0].run_id

    if not isinstance(events[0], RunAccepted) or events[0].seq != 1:
        raise BrokenHistoryError("A run's history must start with run.accepted, numbered 1.")

    state: Lifecycle = Active(status=RunStatus.QUEUED)

    for expected_seq, event in enumerate(events[1:], start=2):
        if event.run_id != run_id:
            raise BrokenHistoryError("Events belong to different runs.")

        if event.seq != expected_seq:
            raise BrokenHistoryError("Event sequence numbers must be consecutive, starting at 1.")

        next_lifecycle = new_state(event)

        if next_lifecycle is not None:
            state = transition(state, next_lifecycle)
        elif state.status is RunStatus.CANCELLING and isinstance(event, AttemptOutcomeUnknown):
            continue
        elif state.status is not RunStatus.RUNNING:
            raise BrokenHistoryError("Model events are only allowed while the run is running.")

    return state
