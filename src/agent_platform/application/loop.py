"""The agent loop: the model decides whether to search again before the question is answered."""

from enum import StrEnum

from agent_platform.application.answering import MAX_PASSAGES, that_fit
from agent_platform.application.ports import PassageSearch, SearchModel, UnusableReplyError
from agent_platform.domain.base import DomainModel
from agent_platform.domain.passages import Passage


class StopReason(StrEnum):
    """Why the loop stopped searching."""

    # The model says nothing is missing.
    ENOUGH = "enough"
    # It asked for a search that was already made.
    REPEATED = "repeated"
    # The search added nothing: what it found was already there, or didn't fit.
    NOTHING_NEW = "nothing_new"
    # That was the last search allowed.
    LIMIT = "limit"
    # The model's reply made no sense.
    UNUSABLE = "unusable"


class Gathered(DomainModel):
    passages: tuple[Passage, ...]
    # In the order they were made. The first is always the question.
    searches: tuple[str, ...]
    stopped: StopReason


def _tidy(query: str) -> str:
    return " ".join(query.split()).lower()


async def gather(
    question: str,
    search: PassageSearch,
    model: SearchModel,
    max_searches: int = 2,
    limit: int = MAX_PASSAGES,
) -> Gathered:
    """Searches for the question, then for whatever the model says is missing.

    max_searches counts the first search too, and is at least 1. Each search finds at most `limit`
    passages.

    An unusable reply only ends the search, because what was found can still be answered from.
    Raises ModelError if the model can't be reached.
    """
    searches = [question]
    passages = that_fit(await search.search(question, limit))

    def stop(reason: StopReason) -> Gathered:
        return Gathered(passages=tuple(passages), searches=tuple(searches), stopped=reason)

    while len(searches) < max_searches:
        try:
            reply = await model.next_search(question, searches, passages)
        except UnusableReplyError:
            return stop(StopReason.UNUSABLE)

        if reply.query is None:
            return stop(StopReason.ENOUGH)
        if any(_tidy(reply.query) == _tidy(previous) for previous in searches):
            return stop(StopReason.REPEATED)

        searches.append(reply.query)
        found = await search.search(reply.query, limit)
        new = [passage for passage in found if passage not in passages]
        fitted = that_fit([*passages, *new])
        if len(fitted) == len(passages):
            return stop(StopReason.NOTHING_NEW)
        passages = fitted

    return stop(StopReason.LIMIT)
