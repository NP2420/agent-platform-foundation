"""Asks every case and scores the answers."""

import time
from typing import Annotated, Protocol

from pydantic import Field

from agent_platform.application.answering import MAX_PASSAGES, answer_from, answer_question
from agent_platform.application.loop import Gathered, StopReason, gather
from agent_platform.application.ports import AnswerModel, ModelError, PassageSearch, SearchModel
from agent_platform.domain.answers import Answer, AnswerStatus, CheckedQuote
from agent_platform.domain.base import DomainModel
from agent_platform.evals.cases import Case, section_name
from agent_platform.evals.scoring import Outcome, Score, outcome, score


class Settings(DomainModel):
    """How a question is answered. One search is the fixed pipeline, and more is the loop."""

    passages: Annotated[int, Field(ge=1, le=50)] = MAX_PASSAGES
    searches: Annotated[int, Field(ge=1, le=10)] = 1


class Model(AnswerModel, SearchModel, Protocol):
    pass


class Reply(DomainModel):
    status: AnswerStatus
    text: str
    quotes: tuple[CheckedQuote, ...]
    # What the model was shown, in order, written as in section_name.
    sections: tuple[str, ...]
    # What the loop searched for, and why it stopped. Empty for the fixed pipeline.
    searches: tuple[str, ...] = ()
    stopped: StopReason | None = None
    score: Score
    outcome: Outcome


class Result(DomainModel):
    case: Case
    seconds: float
    # The model's reply, or why there wasn't one.
    reply: Reply | str


async def _answer(
    question: str, search: PassageSearch, model: Model, settings: Settings
) -> tuple[Answer, Gathered | None]:
    if settings.searches == 1:
        return await answer_question(question, search, model, settings.passages), None

    gathered = await gather(question, search, model, settings.searches, settings.passages)
    return await answer_from(question, gathered.passages, model), gathered


async def run_case(case: Case, search: PassageSearch, model: Model, settings: Settings) -> Result:
    started = time.perf_counter()
    try:
        answer, gathered = await _answer(case.question, search, model, settings)
    except ModelError as exc:
        return Result(case=case, seconds=time.perf_counter() - started, reply=str(exc))
    seconds = time.perf_counter() - started

    checks = score(case, answer)
    reply = Reply(
        status=answer.status,
        text=answer.text,
        quotes=answer.quotes,
        sections=tuple(section_name(passage) for passage in answer.passages),
        searches=gathered.searches if gathered else (),
        stopped=gathered.stopped if gathered else None,
        score=checks,
        outcome=outcome(checks, answer.status),
    )
    return Result(case=case, seconds=seconds, reply=reply)
