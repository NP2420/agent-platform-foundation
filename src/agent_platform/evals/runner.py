"""Asks every case and scores the answers."""

import time
from collections.abc import Sequence

from agent_platform.application.answering import answer_question
from agent_platform.application.ports import AnswerModel, ModelError
from agent_platform.domain.answers import AnswerStatus, CheckedQuote
from agent_platform.domain.base import DomainModel
from agent_platform.domain.passages import Passage
from agent_platform.evals.cases import Case, section_name
from agent_platform.evals.scoring import Outcome, Score, outcome, score


class Reply(DomainModel):
    status: AnswerStatus
    text: str
    quotes: tuple[CheckedQuote, ...]
    # What the model was shown, in order, written as in section_name.
    sections: tuple[str, ...]
    score: Score
    outcome: Outcome


class Result(DomainModel):
    case: Case
    seconds: float
    # The model's reply, or why there wasn't one.
    reply: Reply | str


async def run_case(case: Case, passages: Sequence[Passage], model: AnswerModel) -> Result:
    started = time.perf_counter()
    try:
        answer = await answer_question(case.question, passages, model)
    except ModelError as exc:
        return Result(case=case, seconds=time.perf_counter() - started, reply=str(exc))
    seconds = time.perf_counter() - started

    checks = score(case, answer)
    reply = Reply(
        status=answer.status,
        text=answer.text,
        quotes=answer.quotes,
        sections=tuple(section_name(passage) for passage in answer.passages),
        score=checks,
        outcome=outcome(checks, answer),
    )
    return Result(case=case, seconds=seconds, reply=reply)
