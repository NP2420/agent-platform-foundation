"""The fixed pipeline: search, ask the model, check its evidence."""

from collections.abc import Sequence

from agent_platform.application.ports import AnswerModel
from agent_platform.domain.answers import Answer, AnswerStatus, CheckedQuote
from agent_platform.domain.evidence import quote_problem
from agent_platform.domain.passages import Passage
from agent_platform.retrieval.ranking import rank

MAX_PASSAGES = 6
# About 6,000 tokens, to fit num_ctx in models/ollama.py: Ollama silently cuts a longer prompt.
MAX_CHARACTERS = 20_000


def _that_fit(passages: Sequence[Passage]) -> list[Passage]:
    chosen: list[Passage] = []
    left = MAX_CHARACTERS
    for passage in passages:
        if len(passage.text) <= left:
            chosen.append(passage)
            left -= len(passage.text)
    return chosen


async def answer_question(question: str, passages: Sequence[Passage], model: AnswerModel) -> Answer:
    found = _that_fit(rank(question, passages, limit=MAX_PASSAGES))
    if not found:
        return Answer(status=AnswerStatus.DECLINED, text="", quotes=(), passages=())

    draft = await model.draft(question, found)
    quotes = tuple(CheckedQuote(quote=q, problem=quote_problem(q, found)) for q in draft.quotes)
    if not draft.answered:
        status = AnswerStatus.DECLINED
    elif draft.text.strip() and quotes and all(checked.problem is None for checked in quotes):
        status = AnswerStatus.ANSWERED
    else:
        status = AnswerStatus.UNVERIFIED
    return Answer(status=status, text=draft.text, quotes=quotes, passages=tuple(found))
