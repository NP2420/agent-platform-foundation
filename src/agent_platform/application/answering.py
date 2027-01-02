"""The fixed pipeline: search, ask the model, check its evidence."""

from collections.abc import Sequence

from agent_platform.application.ports import AnswerModel, PassageSearch
from agent_platform.domain.answers import Answer, AnswerStatus, CheckedQuote
from agent_platform.domain.evidence import Quote, find_passage, quote_problem
from agent_platform.domain.passages import Passage

MAX_PASSAGES = 6
# A bigger model uses more of them well. They still have to fit MAX_CHARACTERS.
HOSTED_PASSAGES = 15
# About 6,000 tokens, to fit num_ctx in models/ollama.py: a longer prompt is refused.
MAX_CHARACTERS = 20_000


def that_fit(passages: Sequence[Passage]) -> list[Passage]:
    """The passages in order, without any that would overflow the prompt."""
    chosen: list[Passage] = []
    left = MAX_CHARACTERS
    for passage in passages:
        if len(passage.text) <= left:
            chosen.append(passage)
            left -= len(passage.text)
    return chosen


def _check(quote: Quote, passages: Sequence[Passage]) -> CheckedQuote:
    problem = quote_problem(quote, passages)
    # Models copy the words well and the passage number badly, so the words decide.
    number = find_passage(quote.text, passages) if problem else None
    if number is None:
        return CheckedQuote(quote=quote, problem=problem)
    corrected = Quote(passage=number, text=quote.text)
    return CheckedQuote(quote=corrected, problem=None, miscited_as=quote.passage)


async def answer_question(
    question: str, search: PassageSearch, model: AnswerModel, limit: int = MAX_PASSAGES
) -> Answer:
    found = that_fit(await search.search(question, limit))
    return await answer_from(question, found, model)


async def answer_from(question: str, found: Sequence[Passage], model: AnswerModel) -> Answer:
    """Answers from these passages alone, and checks every quote against them."""
    if not found:
        return Answer(status=AnswerStatus.DECLINED, text="", quotes=(), passages=())

    draft = (await model.draft(question, found)).draft
    quotes = tuple(_check(quote, found) for quote in draft.quotes)
    if not draft.answered:
        status = AnswerStatus.DECLINED
    elif draft.text.strip() and quotes and all(checked.problem is None for checked in quotes):
        status = AnswerStatus.ANSWERED
    else:
        status = AnswerStatus.UNVERIFIED
    return Answer(status=status, text=draft.text, quotes=quotes, passages=tuple(found))
