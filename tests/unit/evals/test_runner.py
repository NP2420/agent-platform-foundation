import asyncio
from collections.abc import Sequence

from agent_platform.application.ports import ModelError, ModelReply
from agent_platform.domain.answers import AnswerStatus, Draft
from agent_platform.domain.evidence import Quote
from agent_platform.domain.passages import Passage
from agent_platform.evals.cases import Case, Category
from agent_platform.evals.runner import Reply, Result, run_case
from agent_platform.evals.scoring import Outcome, Score

PASSAGES = [Passage(file="pump.md", heading="Limits", status=None, text="The limit is 350 bar.")]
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

    async def draft(self, question: str, passages: Sequence[Passage]) -> ModelReply:
        if isinstance(self._reply, ModelError):
            raise self._reply
        return ModelReply(draft=self._reply)


def run(reply: Draft | ModelError) -> Result:
    return asyncio.run(run_case(CASE, PASSAGES, ScriptedModel(reply)))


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


def test_a_model_failure_is_recorded_so_the_run_can_go_on() -> None:
    result = run(ModelError("took too long"))

    assert result.reply == "took too long"
    assert 0 <= result.seconds < 60
