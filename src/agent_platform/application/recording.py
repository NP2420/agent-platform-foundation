"""Records a run as it happens, around the same pipeline that answers the question."""

from collections.abc import Callable, Sequence
from datetime import datetime
from typing import TypedDict

from agent_platform.application.answering import answer_question
from agent_platform.application.ports import (
    AnswerModel,
    Clock,
    IdFactory,
    ModelError,
    ModelReply,
    RunContent,
    RunStore,
)
from agent_platform.domain.answers import Answer, AnswerStatus
from agent_platform.domain.events import (
    Event,
    ModelCompleted,
    ModelFailed,
    ModelRequested,
    RunAccepted,
    RunCompleted,
    RunFailed,
    RunStarted,
)
from agent_platform.domain.ids import AttemptId, EventId, RunId
from agent_platform.domain.passages import Passage
from agent_platform.domain.runs import ErrorClass, ErrorDetails, ErrorFailure, Outcome


class Stamp(TypedDict):
    event_id: EventId
    run_id: RunId
    seq: int
    recorded_at: datetime


class RunLog:
    """One run's events, numbered and timed, each handed to the store as it happens."""

    def __init__(self, store: RunStore, clock: Clock, ids: IdFactory) -> None:
        self.store = store
        self.run_id = RunId(ids.new_id())
        self._clock = clock
        self._ids = ids
        self._last = 0

    def stamp(self) -> Stamp:
        return Stamp(
            event_id=EventId(self._ids.new_id()),
            run_id=self.run_id,
            seq=self._last + 1,
            recorded_at=self._clock.now(),
        )

    def add(self, event: Event) -> None:
        # Counted here, so an event that couldn't be made leaves no gap in the numbers.
        self._last = event.seq
        self.store.add_event(event)

    def new_attempt(self) -> AttemptId:
        return AttemptId(self._ids.new_id())


def _details(error: Exception) -> ErrorDetails:
    if not isinstance(error, ModelError):
        # Never the error's own words: they could quote a document.
        return ErrorDetails(
            error_class=ErrorClass.INTERNAL,
            code="internal_error",
            message="An unexpected error stopped this run",
        )
    # The message can hold a model name of any length.
    return ErrorDetails(
        error_class=error.error_class, code=error.code, message=str(error)[:1_024] or error.code
    )


class RecordedModel:
    """Passes each call on to the real model, and records it before and after."""

    def __init__(self, model: AnswerModel, log: RunLog, name: str, prompt_version: str) -> None:
        self._model = model
        self._log = log
        self._name = name
        self._prompt_version = prompt_version

    async def draft(self, question: str, passages: Sequence[Passage]) -> ModelReply:
        attempt = self._log.new_attempt()
        self._log.add(
            ModelRequested(
                **self._log.stamp(),
                attempt_id=attempt,
                model=self._name,
                prompt_version=self._prompt_version,
                passages=len(passages),
            )
        )
        try:
            reply = await self._model.draft(question, passages)
        except Exception as exc:
            self._log.add(ModelFailed(**self._log.stamp(), attempt_id=attempt, error=_details(exc)))
            raise
        self._log.add(
            ModelCompleted(**self._log.stamp(), attempt_id=attempt, **reply.usage.model_dump())
        )
        return reply


async def record_run(
    question: str, load: Callable[[], Sequence[Passage]], model: RecordedModel, log: RunLog
) -> Answer:
    """Answers the question, leaving a history that says how the run ended.

    If the program is killed, or stopped with Ctrl+C, the history ends where the run did.
    """
    log.store.save_content(RunContent(run_id=log.run_id, question=question))
    log.add(RunAccepted(**log.stamp()))
    log.add(RunStarted(**log.stamp()))
    try:
        answer = await answer_question(question, load(), model)
        log.store.save_content(RunContent(run_id=log.run_id, question=question, answer=answer))
    except Exception as exc:
        log.add(RunFailed(**log.stamp(), failure=ErrorFailure(error=_details(exc))))
        raise
    # An unverified answer is still an answer; the content says that its quotes didn't check out.
    declined = answer.status is AnswerStatus.DECLINED
    outcome = Outcome.ABSTAINED if declined else Outcome.ANSWERED
    log.add(RunCompleted(**log.stamp(), outcome=outcome))
    return answer
