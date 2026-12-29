import asyncio
from collections.abc import Mapping, Sequence

import pytest

from agent_platform.application.answering import MAX_CHARACTERS, MAX_PASSAGES
from agent_platform.application.loop import Gathered, StopReason, gather
from agent_platform.application.ports import ModelError, NextSearch, UnusableReplyError
from agent_platform.domain.passages import Passage


def passage(name: str) -> Passage:
    return Passage(file=f"{name}.md", heading="Limits", status=None, text=f"About {name}.")


PUMP, VALVE, HOSE = passage("pump"), passage("valve"), passage("hose")
# Each fits the prompt alone, and the two don't fit together.
BIG, BIGGER = (
    Passage(file=f"{n}.md", heading="All", status=None, text="x" * (MAX_CHARACTERS // 2 + n))
    for n in (1, 2)
)
FOUND = {
    "pump and valve?": [PUMP],
    "valve": [VALVE, PUMP],
    "hose": [HOSE],
    "again": [PUMP],
    "big": [BIG],
    "bigger": [BIGGER, HOSE],
}


class ScriptedModel:
    """Gives these replies in order, and remembers what it was shown."""

    def __init__(self, *replies: str | ModelError | None) -> None:
        self._replies = list(replies)
        self.questions: list[str] = []
        self.shown: list[tuple[tuple[str, ...], tuple[Passage, ...]]] = []

    async def next_search(
        self, question: str, searches: Sequence[str], passages: Sequence[Passage]
    ) -> NextSearch:
        self.questions.append(question)
        self.shown.append((tuple(searches), tuple(passages)))
        reply = self._replies.pop(0)
        if isinstance(reply, ModelError):
            raise reply
        return NextSearch(query=reply)


class Search:
    """Finds these passages, and remembers what it was asked."""

    def __init__(self, found: Mapping[str, Sequence[Passage]] = FOUND) -> None:
        self._found = found
        self.asked: list[str] = []
        self.limits: set[int] = set()

    async def search(self, query: str, limit: int) -> Sequence[Passage]:
        self.asked.append(query)
        self.limits.add(limit)
        return self._found.get(query, [])


def run(model: ScriptedModel, search: Search | None = None, max_searches: int = 5) -> Gathered:
    return asyncio.run(gather("pump and valve?", search or Search(), model, max_searches))


def test_the_first_search_is_the_question_itself() -> None:
    assert run(ScriptedModel(None)) == Gathered(
        passages=(PUMP,), searches=("pump and valve?",), stopped=StopReason.ENOUGH
    )


def test_a_passage_too_long_for_the_prompt_is_left_out() -> None:
    huge = Passage(file="huge.md", heading="All", status=None, text="x" * (MAX_CHARACTERS + 1))
    found = asyncio.run(gather("pump?", Search({"pump?": [huge, PUMP]}), ScriptedModel(None)))

    assert found.passages == (PUMP,)


def test_a_second_search_adds_only_what_is_new() -> None:
    assert run(ScriptedModel("valve", None)) == Gathered(
        passages=(PUMP, VALVE), searches=("pump and valve?", "valve"), stopped=StopReason.ENOUGH
    )


def test_the_model_sees_every_search_and_every_passage_so_far() -> None:
    model = ScriptedModel("valve", "hose", None)
    run(model)

    assert model.shown == [
        (("pump and valve?",), (PUMP,)),
        (("pump and valve?", "valve"), (PUMP, VALVE)),
        (("pump and valve?", "valve", "hose"), (PUMP, VALVE, HOSE)),
    ]
    assert model.questions == ["pump and valve?"] * 3


def test_the_model_can_help_when_the_question_finds_nothing() -> None:
    found = asyncio.run(gather("nothing?", Search(), ScriptedModel("valve", None), 5))

    assert (found.passages, found.stopped) == ((VALVE, PUMP), StopReason.ENOUGH)


def test_the_prompt_never_overflows_over_several_searches() -> None:
    assert run(ScriptedModel("big", "bigger", None)).passages == (PUMP, BIG, HOSE)


@pytest.mark.parametrize("repeat", ["valve", "VALVE", "  valve ", "Pump  and valve?"])
def test_a_search_is_never_made_twice(repeat: str) -> None:
    search = Search()
    result = run(ScriptedModel("valve", repeat), search)

    assert search.asked == ["pump and valve?", "valve"]
    assert (result.searches, result.stopped) == (("pump and valve?", "valve"), StopReason.REPEATED)


def test_an_earlier_search_counts_as_a_repeat_too() -> None:
    assert run(ScriptedModel("valve", "hose", "valve")).stopped is StopReason.REPEATED


@pytest.mark.parametrize("limit", [2, 5], ids=["last search", "searches left"])
@pytest.mark.parametrize("query", ["again", "Nonsense"], ids=["only old passages", "no passages"])
def test_a_search_that_adds_nothing_ends_the_loop(query: str, limit: int) -> None:
    search = Search()

    assert run(ScriptedModel(query), search, max_searches=limit) == Gathered(
        passages=(PUMP,), searches=("pump and valve?", query), stopped=StopReason.NOTHING_NEW
    )
    # The words are searched for just as the model wrote them.
    assert search.asked == ["pump and valve?", query]


def test_two_searches_are_allowed_unless_told_otherwise() -> None:
    model, search = ScriptedModel("valve", "hose"), Search()

    assert asyncio.run(gather("pump and valve?", search, model)).stopped is StopReason.LIMIT
    assert len(model.shown) == 1
    assert search.limits == {MAX_PASSAGES}


@pytest.mark.parametrize("limit", [1, 2, 3])
def test_a_model_that_always_wants_more_is_stopped_at_the_limit(limit: int) -> None:
    model, search = ScriptedModel("valve", "hose", "again"), Search()
    result = run(model, search, max_searches=limit)

    assert len(search.asked) == limit
    assert result.stopped is StopReason.LIMIT
    # Its answer couldn't be used any more, so the model isn't asked after the last search.
    assert len(model.shown) == limit - 1


def test_an_unusable_reply_keeps_what_was_found() -> None:
    assert run(ScriptedModel("valve", UnusableReplyError("Sure!"))) == Gathered(
        passages=(PUMP, VALVE), searches=("pump and valve?", "valve"), stopped=StopReason.UNUSABLE
    )


def test_a_model_that_cannot_be_reached_stops_everything() -> None:
    error = ModelError("Can't reach Ollama")

    with pytest.raises(ModelError) as caught:
        run(ScriptedModel(error))
    assert caught.value is error
