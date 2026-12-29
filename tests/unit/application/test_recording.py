import asyncio
import time
from collections.abc import Callable, Sequence
from datetime import timedelta

import pytest
from fakes import FakeClock, SequentialIds
from pydantic import ValidationError

from agent_platform.application.ports import (
    ModelError,
    ModelReply,
    ModelUsage,
    RunContent,
    RunError,
    TimeLimitError,
)
from agent_platform.application.recording import RecordedModel, RunLog, record_run
from agent_platform.domain.answers import Answer, AnswerStatus, Draft
from agent_platform.domain.events import (
    AttemptOutcomeUnknown,
    Event,
    ModelCompleted,
    ModelDetails,
    ModelFailed,
    ModelRequested,
    RunFailed,
    Setting,
    replay,
)
from agent_platform.domain.evidence import Quote
from agent_platform.domain.passages import Passage
from agent_platform.domain.runs import (
    Cancelled,
    Completed,
    ErrorClass,
    ErrorDetails,
    ErrorFailure,
    Failed,
    FailureReason,
    LimitFailure,
    Outcome,
    RequestedBy,
)
from agent_platform.retrieval.ranking import KeywordSearch

QUESTION = "pump pressure?"
PUMP = Passage(file="a.md", heading="H", status=None, text="Pump pressure is 350 bar.")
REAL = Quote(passage=1, text="pressure is 350 bar")
DETAILS = ModelDetails(
    digest="abc", server_version="0.40.18", settings=(Setting(name="seed", value=42),)
)
USAGE = ModelUsage(load_ms=1, prompt_ms=2, prompt_tokens=3, answer_ms=4, answer_tokens=5)
INVENTED = Quote(passage=1, text="pressure is 900 bar")


class MemoryStore:
    """Keeps everything it's given, in order."""

    def __init__(self) -> None:
        self.kept: list[Event | RunContent] = []

    def add_event(self, event: Event) -> None:
        self.kept.append(event)

    def save_content(self, content: RunContent) -> None:
        self.kept.append(content)

    @property
    def events(self) -> list[Event]:
        return [item for item in self.kept if not isinstance(item, RunContent)]

    @property
    def content(self) -> RunContent:
        return [item for item in self.kept if isinstance(item, RunContent)][-1]


class Model:
    """Takes 4 seconds, then gives this reply or error. With no reply, it hangs."""

    def __init__(
        self, reply: Draft | BaseException | None, clock: FakeClock, store: MemoryStore
    ) -> None:
        self._reply = reply
        self._clock = clock
        self._store = store
        self.known: ModelDetails | ModelError = DETAILS
        self.kept_before_the_call: list[str] = []

    async def details(self) -> ModelDetails:
        self._clock.advance(timedelta(seconds=1))
        if isinstance(self.known, ModelError):
            raise self.known
        return self.known

    async def draft(self, question: str, passages: Sequence[Passage]) -> ModelReply:
        self.kept_before_the_call = [event.type for event in self._store.events]
        self._clock.advance(timedelta(seconds=4))
        if self._reply is None:
            await asyncio.sleep(5)
            raise AssertionError("the time limit didn't stop it")
        if isinstance(self._reply, BaseException):
            raise self._reply
        return ModelReply(draft=self._reply, usage=USAGE)


class Recorded:
    """One recorded run: what it kept, and the answer or error it gave."""

    def __init__(
        self,
        reply: Draft | BaseException | None,
        load: Callable[[], Sequence[Passage]] = lambda: [PUMP],
        name: str = "small:4b",
        seconds: float = 5,
        known: ModelDetails | ModelError = DETAILS,
    ) -> None:
        self.store = MemoryStore()
        self.clock = FakeClock()
        self.model = Model(reply, self.clock, self.store)
        self.model.known = known
        self.log = RunLog(self.store, self.clock, SequentialIds())
        self.answer: Answer | None = None
        self.error: BaseException | None = None
        model = RecordedModel(self.model, self.log, name, "abc123")
        try:
            run = record_run(QUESTION, lambda: KeywordSearch(load()), model, self.log, seconds)
            self.answer = asyncio.run(run)
        except (RunError, OSError, RuntimeError, ValidationError) as exc:
            self.error = exc
        except (asyncio.CancelledError, KeyboardInterrupt) as exc:
            self.error = exc

    @property
    def types(self) -> list[str]:
        return [event.type for event in self.store.events]


ANSWERED = Draft(answered=True, text="350 bar.", quotes=(REAL,))


def test_an_answered_run_leaves_its_whole_history() -> None:
    run = Recorded(ANSWERED)

    assert run.types == [
        "run.accepted",
        "run.started",
        "model.requested",
        "model.completed",
        "run.completed",
    ]
    assert replay(run.store.events) == Completed(outcome=Outcome.ANSWERED)
    assert {event.run_id for event in run.store.events} == {run.log.run_id}


def test_the_question_and_answer_are_kept_apart_from_the_events() -> None:
    run = Recorded(ANSWERED)

    assert run.answer is not None
    assert run.answer.status is AnswerStatus.ANSWERED
    assert run.store.content == RunContent(
        run_id=run.log.run_id, question=QUESTION, answer=run.answer
    )
    saved = "".join(event.model_dump_json() for event in run.store.events).lower()
    assert "pump" not in saved
    assert "350" not in saved


def test_the_model_call_is_recorded_before_it_is_made() -> None:
    run = Recorded(ANSWERED)
    [asked] = [e for e in run.store.events if isinstance(e, ModelRequested)]
    [replied] = [e for e in run.store.events if isinstance(e, ModelCompleted)]

    assert run.model.kept_before_the_call == ["run.accepted", "run.started", "model.requested"]
    assert (asked.model, asked.prompt_version, asked.passages) == ("small:4b", "abc123", 1)
    assert asked.details == DETAILS
    assert replied.attempt_id == asked.attempt_id
    assert ModelUsage(**replied.model_dump(include=set(ModelUsage.model_fields))) == USAGE
    # The lookup and the answer.
    assert replied.recorded_at - asked.recorded_at == timedelta(seconds=5)


@pytest.mark.parametrize(
    ("reply", "outcome"),
    [
        (Draft(answered=False, text="", quotes=()), Outcome.ABSTAINED),
        # The person was shown an answer, with a warning.
        (Draft(answered=True, text="900 bar.", quotes=(INVENTED,)), Outcome.ANSWERED),
    ],
    ids=["declined", "unverified"],
)
def test_the_outcome_says_whether_there_was_an_answer(reply: Draft, outcome: Outcome) -> None:
    assert replay(Recorded(reply).store.events) == Completed(outcome=outcome)


def test_the_question_is_asked_even_if_the_details_are_unknown() -> None:
    run = Recorded(ANSWERED, known=ModelError("Ollama doesn't have small:4b"))
    [asked] = [e for e in run.store.events if isinstance(e, ModelRequested)]

    assert run.answer is not None
    assert (asked.model, asked.details) == ("small:4b", None)
    assert replay(run.store.events) == Completed(outcome=Outcome.ANSWERED)


def test_a_run_that_never_needs_the_model_says_so() -> None:
    run = Recorded(ANSWERED, load=lambda: [])

    assert run.types == ["run.accepted", "run.started", "run.completed"]
    assert replay(run.store.events) == Completed(outcome=Outcome.ABSTAINED)


def test_a_model_failure_ends_the_run_and_still_reaches_the_caller() -> None:
    error = ModelError("Can't reach Ollama", "unreachable", ErrorClass.TRANSIENT)
    run = Recorded(error)
    details = ErrorDetails(
        error_class=ErrorClass.TRANSIENT, code="unreachable", message="Can't reach Ollama"
    )

    assert run.error is error
    assert run.types[2:] == ["model.requested", "model.failed", "run.failed"]
    [failed] = [e for e in run.store.events if isinstance(e, ModelFailed)]
    assert failed.error == details
    assert replay(run.store.events) == Failed(failure=ErrorFailure(error=details))
    assert run.store.content == RunContent(run_id=run.log.run_id, question=QUESTION)


@pytest.mark.parametrize("message", ["", "x" * 5_000], ids=["empty", "long"])
def test_any_error_message_can_be_recorded(message: str) -> None:
    [ended] = [e for e in Recorded(ModelError(message)).store.events if isinstance(e, RunFailed)]

    assert isinstance(ended.failure, ErrorFailure)
    assert ended.failure.error.message == (message[:1_024] or "run_failed")


UNEXPECTED = ErrorDetails(
    error_class=ErrorClass.INTERNAL,
    code="internal_error",
    message="An unexpected error stopped this run",
)


def test_a_bug_ends_the_run_as_failed_without_repeating_its_words() -> None:
    bug = RuntimeError("pump pressure is 350")
    run = Recorded(bug)

    assert run.error is bug
    assert run.types[2:] == ["model.requested", "model.failed", "run.failed"]
    assert replay(run.store.events) == Failed(failure=ErrorFailure(error=UNEXPECTED))
    assert run.store.content.question == QUESTION


def test_an_event_that_cannot_be_made_leaves_no_gap() -> None:
    run = Recorded(ANSWERED, name="m" * 201)

    assert isinstance(run.error, ValidationError)
    assert run.types == ["run.accepted", "run.started", "run.failed"]
    assert replay(run.store.events) == Failed(failure=ErrorFailure(error=UNEXPECTED))


@pytest.mark.parametrize("stop", [asyncio.CancelledError(), KeyboardInterrupt()], ids=["1", "2"])
def test_stopping_during_the_call_ends_the_run_as_cancelled(stop: BaseException) -> None:
    run = Recorded(stop)

    assert run.error is stop
    assert run.types[2:] == [
        "model.requested",
        "run.cancel_requested",
        "attempt.outcome_unknown",
        "run.cancelled",
    ]
    assert replay(run.store.events) == Cancelled(requested_by=RequestedBy.USER)
    assert run.store.content == RunContent(run_id=run.log.run_id, question=QUESTION)


def test_stopping_before_the_call_leaves_no_call_in_the_history() -> None:
    def load() -> Sequence[Passage]:
        raise KeyboardInterrupt

    run = Recorded(ANSWERED, load=load)

    assert run.types[2:] == ["run.cancel_requested", "run.cancelled"]


def test_a_run_past_its_time_limit_ends_and_says_why() -> None:
    run = Recorded(None, seconds=0.01)

    assert isinstance(run.error, TimeLimitError)
    assert "longer than 0.01 seconds" in str(run.error)
    assert run.types[2:] == ["model.requested", "attempt.outcome_unknown", "run.failed"]
    [asked] = [e for e in run.store.events if isinstance(e, ModelRequested)]
    [unknown] = [e for e in run.store.events if isinstance(e, AttemptOutcomeUnknown)]
    assert unknown.attempt_id == asked.attempt_id
    out_of_time = LimitFailure(reason=FailureReason.DEADLINE_EXCEEDED)
    assert replay(run.store.events) == Failed(failure=out_of_time)
    assert run.store.content == RunContent(run_id=run.log.run_id, question=QUESTION)


def test_the_model_is_not_asked_once_reading_has_used_up_the_time() -> None:
    def load() -> Sequence[Passage]:
        time.sleep(0.05)
        return [PUMP]

    run = Recorded(ANSWERED, load=load, seconds=0.01)

    assert isinstance(run.error, TimeLimitError)
    assert run.types == ["run.accepted", "run.started", "run.failed"]


def test_the_limit_is_the_one_in_the_service_objectives() -> None:
    assert record_run.__defaults__ == (60,)


def test_a_slow_folder_is_not_blamed_on_the_time_limit() -> None:
    def load() -> Sequence[Passage]:
        raise TimeoutError("the network folder didn't answer")

    run = Recorded(ANSWERED, load=load)

    assert type(run.error) is TimeoutError
    assert replay(run.store.events) == Failed(failure=ErrorFailure(error=UNEXPECTED))
