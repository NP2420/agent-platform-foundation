"""The expected moves are written out here, not read from the code, so a wrong table fails."""

from functools import reduce

import pytest
from pydantic import TypeAdapter, ValidationError

from agent_platform.domain.runs import (
    FAILURE_REASONS,
    NEXT_STATES,
    Active,
    Cancelled,
    Completed,
    ErrorClass,
    ErrorDetails,
    ErrorFailure,
    Failed,
    FailureReason,
    IllegalTransitionError,
    Lifecycle,
    LimitFailure,
    Outcome,
    RequestedBy,
    RunStatus,
    transition,
)

LIFECYCLE: TypeAdapter[Lifecycle] = TypeAdapter(Lifecycle)

QUEUED = Active(status=RunStatus.QUEUED)
RUNNING = Active(status=RunStatus.RUNNING)
CANCELLING = Active(status=RunStatus.CANCELLING)
ERROR = Failed(
    failure=ErrorFailure(
        error=ErrorDetails(
            error_class=ErrorClass.TRANSIENT, code="model_unavailable", message="Is Ollama running?"
        )
    )
)
DEADLINE = Failed(failure=LimitFailure(reason=FailureReason.DEADLINE_EXCEEDED))
BUDGET = Failed(failure=LimitFailure(reason=FailureReason.BUDGET_EXHAUSTED))

STATES: dict[str, Lifecycle] = {
    "queued": QUEUED,
    "running": RUNNING,
    "cancelling": CANCELLING,
    **{f"completed: {outcome}": Completed(outcome=outcome) for outcome in Outcome},
    "failed: error": ERROR,
    "failed: deadline": DEADLINE,
    "failed: budget": BUDGET,
    **{f"cancelled by {who}": Cancelled(requested_by=who) for who in RequestedBy},
}

COMPLETED = {name for name in STATES if name.startswith("completed")}
CANCELLED = {name for name in STATES if name.startswith("cancelled")}

# docs/design/runtime.md, "Transitions". A state that isn't here can't go anywhere.
ALLOWED: dict[str, set[str]] = {
    "queued": {"running", "failed: error", "failed: deadline", *CANCELLED},
    "running": {
        "cancelling",
        "failed: error",
        "failed: deadline",
        "failed: budget",
        *COMPLETED,
    },
    "cancelling": {"failed: error", *CANCELLED},
}


def is_allowed(current: Lifecycle, new: Lifecycle) -> bool:
    try:
        return transition(current, new) == new
    except IllegalTransitionError:
        return False


@pytest.mark.parametrize("start", STATES)
def test_each_state_goes_exactly_where_the_design_says(start: str) -> None:
    allowed = {name for name, new in STATES.items() if is_allowed(STATES[start], new)}
    expected = ALLOWED.get(start, set())

    assert {"wrongly allowed": allowed - expected, "wrongly refused": expected - allowed} == {
        "wrongly allowed": set(),
        "wrongly refused": set(),
    }


def test_an_allowed_move_returns_the_new_state() -> None:
    assert transition(RUNNING, DEADLINE) is DEADLINE


def test_a_whole_run_can_be_replayed_from_its_moves() -> None:
    answered = Completed(outcome=Outcome.ANSWERED)
    moves: list[Lifecycle] = [RUNNING, answered]

    assert reduce(transition, moves, QUEUED) == answered


def test_a_refused_move_says_what_was_tried() -> None:
    with pytest.raises(IllegalTransitionError) as caught:
        transition(QUEUED, BUDGET)

    assert str(caught.value) == "A run can't go from queued to failed (budget_exhausted)"


def test_a_refused_move_does_not_repeat_the_error_message() -> None:
    with pytest.raises(IllegalTransitionError) as caught:
        transition(Completed(outcome=Outcome.ANSWERED), ERROR)

    assert str(caught.value) == "A run can't go from completed to failed (error)"


def test_every_state_has_a_row() -> None:
    assert set(NEXT_STATES) == set(RunStatus)


def test_failure_reasons_cover_exactly_the_states_that_can_fail() -> None:
    can_fail = {state for state, targets in NEXT_STATES.items() if RunStatus.FAILED in targets}

    assert set(FAILURE_REASONS) == can_fail


@pytest.mark.parametrize("state", STATES.values(), ids=STATES)
def test_a_saved_state_loads_back_the_same(state: Lifecycle) -> None:
    assert repr(LIFECYCLE.validate_json(state.model_dump_json())) == repr(state)
    assert repr(LIFECYCLE.validate_python(state.model_dump())) == repr(state)


@pytest.mark.parametrize(
    "saved",
    [
        '{"status": "completed"}',
        '{"status": "running", "outcome": "answered"}',
        '{"status": "failed"}',
        '{"status": "failed", "failure": {"reason": "error"}}',
        '{"status": "failed", "failure": {"reason": "budget_exhausted", "error": null}}',
        '{"status": "cancelled"}',
        '{"status": "paused"}',
    ],
)
def test_a_state_that_contradicts_itself_cannot_be_loaded(saved: str) -> None:
    with pytest.raises(ValidationError):
        LIFECYCLE.validate_json(saved)


@pytest.mark.parametrize("code", ["", "Model Down", "1st", "model_down\n", "a" * 65])
def test_an_error_code_is_a_short_plain_name(code: str) -> None:
    with pytest.raises(ValidationError):
        ErrorDetails(error_class=ErrorClass.INTERNAL, code=code, message="x")


def test_saved_values_never_change() -> None:
    """Saved runs hold these strings. Add new ones freely, but never edit or remove one."""
    saved = {
        enum.__name__: [member.value for member in enum]
        for enum in (RunStatus, Outcome, FailureReason, RequestedBy, ErrorClass)
    }

    assert saved == {
        "RunStatus": ["queued", "running", "cancelling", "completed", "failed", "cancelled"],
        "Outcome": ["answered", "abstained", "refused", "policy_blocked"],
        "FailureReason": ["error", "deadline_exceeded", "budget_exhausted"],
        "RequestedBy": ["user", "admin", "system"],
        "ErrorClass": [
            "invalid",
            "unauthorized",
            "transient",
            "provider_timeout",
            "tool_error",
            "tool_timeout",
            "internal",
        ],
    }
