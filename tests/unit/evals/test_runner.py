import asyncio
from collections.abc import Sequence

import pytest

from agent_platform.application.loop import StopReason
from agent_platform.application.ports import ModelError, ModelReply, NextSearch
from agent_platform.domain.answers import AnswerStatus, Draft
from agent_platform.domain.evidence import Quote
from agent_platform.domain.passages import Passage
from agent_platform.evals.cases import Case, Category
from agent_platform.evals.runner import Reply, Result, Settings, run_case
from agent_platform.evals.scoring import Outcome, Score
from agent_platform.retrieval.ranking import KeywordSearch

PUMP = Passage(file="pump.md", heading="Limits", status=None, text="The limit is 350 bar.")
OIL = Passage(file="oil.md", heading="Grade", status=None, text="Use ISO 46 oil.")
VALVE = Passage(file="valve.md", heading="Type", status=None, text="It is a gate valve.")
PASSAGES = [PUMP, VALVE, OIL]
CASE = Case(
    id="limit",
    category=Category.SINGLE_SOURCE,
    question="What is the limit?",
    should_answer=True,
    facts=(("350 bar",),),
    sources=(("pump.md > Limits",),),
)


class ScriptedModel:
    def __init__(self, reply: Draft | ModelError) -> None:
        self._reply = reply
        self.shown: Sequence[Passage] = ()

    async def next_search(
        self, question: str, searches: Sequence[str], passages: Sequence[Passage]
    ) -> NextSearch:
        return NextSearch(query=["gate valve", "oil grade"][len(searches) - 1])

    async def draft(self, question: str, passages: Sequence[Passage]) -> ModelReply:
        self.shown = passages
        if isinstance(self._reply, ModelError):
            raise self._reply
        return ModelReply(draft=self._reply)


def run(reply: Draft | ModelError, settings: Settings | None = None) -> Result:
    search = KeywordSearch(PASSAGES)
    return asyncio.run(run_case(CASE, search, ScriptedModel(reply), settings or Settings()))


def test_a_reply_is_scored_and_kept_with_what_the_model_saw() -> None:
    quote = Quote(passage=1, text="limit is 350 bar")
    result = run(Draft(answered=True, text="350 bar.", quotes=(quote,)))

    assert result.case == CASE
    assert 0 <= result.seconds < 60
    assert isinstance(result.reply, Reply)
    assert result.reply.status is AnswerStatus.ANSWERED
    assert result.reply.sections == ("pump.md > Limits",)
    assert result.reply.score == Score(behaved=True, found=True, cited=True, correct=True)
    assert result.reply.outcome is Outcome.PASSED
    assert (result.reply.searches, result.reply.stopped) == ((), None)


def test_with_more_searches_the_answer_uses_what_the_model_looked_for() -> None:
    quote = Quote(passage=2, text="a gate valve")
    draft = Draft(answered=True, text="350 bar.", quotes=(quote,))
    result = run(draft, Settings(searches=2))

    assert isinstance(result.reply, Reply)
    assert result.reply.sections == ("pump.md > Limits", "valve.md > Type")
    assert result.reply.searches == ("What is the limit?", "gate valve")
    assert result.reply.stopped is StopReason.LIMIT
    assert result.reply.quotes[0].problem is None


@pytest.mark.parametrize("searches", [1, 2, 3])
def test_the_number_of_passages_applies_to_every_search(searches: int) -> None:
    model = ScriptedModel(Draft(answered=False, text="", quotes=()))
    pump, valve = (p.model_copy(update={"file": f"b-{p.file}"}) for p in (PUMP, VALVE))
    search = KeywordSearch([PUMP, pump, VALVE, valve, OIL])
    asyncio.run(run_case(CASE, search, model, Settings(passages=1, searches=searches)))

    assert list(model.shown) == [PUMP, VALVE, OIL][:searches]


def test_a_model_failure_is_recorded_so_the_run_can_go_on() -> None:
    result = run(ModelError("took too long"))

    assert result.reply == "took too long"
    assert 0 <= result.seconds < 60
