"""The states of a run, how it can end, and which moves between them are allowed."""

from collections.abc import Mapping
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import Field

from agent_platform.domain.base import DomainModel


class RunStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    # Asked to stop while work was in flight; nothing new starts while it settles.
    CANCELLING = "cancelling"
    # The last three are endings, and never change.
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class Outcome(StrEnum):
    """How a completed run concluded. Only ANSWERED means the request was fulfilled."""

    ANSWERED = "answered"
    # The evidence wasn't enough to support an answer.
    ABSTAINED = "abstained"
    # The model deliberately declined.
    REFUSED = "refused"
    # A policy prevented the answer or the action.
    POLICY_BLOCKED = "policy_blocked"


class FailureReason(StrEnum):
    ERROR = "error"
    DEADLINE_EXCEEDED = "deadline_exceeded"
    BUDGET_EXHAUSTED = "budget_exhausted"


class RequestedBy(StrEnum):
    USER = "user"
    ADMIN = "admin"
    SYSTEM = "system"


class ErrorClass(StrEnum):
    INVALID = "invalid"
    UNAUTHORIZED = "unauthorized"
    TRANSIENT = "transient"
    PROVIDER_TIMEOUT = "provider_timeout"
    TOOL_ERROR = "tool_error"
    TOOL_TIMEOUT = "tool_timeout"
    INTERNAL = "internal"


class ErrorDetails(DomainModel):
    error_class: ErrorClass
    # Stable, so code and reports can match on it; the message can change.
    code: Annotated[str, Field(pattern=r"\A[a-z][a-z0-9_]*\z", max_length=64)]
    # Safe to show to a person: no secrets and no file contents.
    message: Annotated[str, Field(min_length=1, max_length=1_024)]


class ErrorFailure(DomainModel):
    reason: Literal[FailureReason.ERROR] = FailureReason.ERROR
    error: ErrorDetails


class LimitFailure(DomainModel):
    reason: Literal[FailureReason.DEADLINE_EXCEEDED, FailureReason.BUDGET_EXHAUSTED]


class Active(DomainModel):
    status: Literal[RunStatus.QUEUED, RunStatus.RUNNING, RunStatus.CANCELLING]


class Completed(DomainModel):
    status: Literal[RunStatus.COMPLETED] = RunStatus.COMPLETED
    outcome: Outcome


class Failed(DomainModel):
    status: Literal[RunStatus.FAILED] = RunStatus.FAILED
    failure: Annotated[ErrorFailure | LimitFailure, Field(discriminator="reason")]


class Cancelled(DomainModel):
    status: Literal[RunStatus.CANCELLED] = RunStatus.CANCELLED
    requested_by: RequestedBy


Lifecycle = Annotated[Active | Completed | Failed | Cancelled, Field(discriminator="status")]


class IllegalTransitionError(Exception):
    """A move the rules below don't allow."""

    def __init__(self, current: Lifecycle, new: Lifecycle) -> None:
        reason = f" ({new.failure.reason})" if isinstance(new, Failed) else ""
        super().__init__(f"A run can't go from {current.status} to {new.status}{reason}")


NEXT_STATES: Mapping[RunStatus, frozenset[RunStatus]] = {
    RunStatus.QUEUED: frozenset(
        {
            RunStatus.RUNNING,
            RunStatus.CANCELLED,
            RunStatus.FAILED,
        }
    ),
    RunStatus.RUNNING: frozenset(
        {
            RunStatus.CANCELLING,
            RunStatus.COMPLETED,
            RunStatus.FAILED,
        }
    ),
    RunStatus.CANCELLING: frozenset(
        {
            RunStatus.CANCELLED,
            RunStatus.FAILED,
        }
    ),
    RunStatus.COMPLETED: frozenset(),
    RunStatus.FAILED: frozenset(),
    RunStatus.CANCELLED: frozenset(),
}


FAILURE_REASONS: Mapping[RunStatus, frozenset[FailureReason]] = {
    # A queued run has spent nothing, so it can't run out of budget.
    RunStatus.QUEUED: frozenset(
        {
            FailureReason.DEADLINE_EXCEEDED,
            FailureReason.ERROR,
        }
    ),
    RunStatus.RUNNING: frozenset(
        {
            FailureReason.ERROR,
            FailureReason.DEADLINE_EXCEEDED,
            FailureReason.BUDGET_EXHAUSTED,
        }
    ),
    RunStatus.CANCELLING: frozenset(
        {
            FailureReason.ERROR,
        }
    ),
}


def transition(current: Lifecycle, new: Lifecycle) -> Lifecycle:
    """The new state, if the run may move to it. Raises IllegalTransitionError if not."""

    if new.status not in NEXT_STATES[current.status]:
        raise IllegalTransitionError(current, new)

    if isinstance(new, Failed):
        allowed_reasons = FAILURE_REASONS.get(
            current.status,
            frozenset(),
        )

        if new.failure.reason not in allowed_reasons:
            raise IllegalTransitionError(current, new)

    return new
