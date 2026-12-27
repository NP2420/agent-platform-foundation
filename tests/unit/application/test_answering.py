import asyncio
from collections.abc import Sequence

from agent_platform.application.answering import MAX_CHARACTERS, MAX_PASSAGES, answer_question
from agent_platform.application.ports import AnswerModel
from agent_platform.domain.answers import Answer, AnswerStatus, Draft
from agent_platform.domain.evidence import Quote, QuoteProblem
from agent_platform.domain.passages import Passage


class ScriptedModel:
    """Gives a fixed reply and remembers which passages it was shown."""

    def __init__(self, *quotes: Quote, answered: bool = True, text: str = "A reply.") -> None:
        self._draft = Draft(answered=answered, text=text, quotes=quotes)
        self.shown: list[Passage] | None = None

    async def draft(self, question: str, passages: Sequence[Passage]) -> Draft:
        self.shown = list(passages)
        return self._draft


def passage(text: str, file: str = "a.md") -> Passage:
    return Passage(file=file, heading="H", status=None, text=text)


def ask(model: AnswerModel, *passages: Passage) -> Answer:
    return asyncio.run(answer_question("pump pressure", passages, model))


PUMP = passage("Pump pressure is 350 bar.")
REAL = Quote(passage=1, text="pressure is 350 bar")
INVENTED = Quote(passage=1, text="pressure is 900 bar")


def test_an_answer_with_real_quotes_is_answered() -> None:
    answer = ask(ScriptedModel(REAL), PUMP)

    assert answer.status is AnswerStatus.ANSWERED
    assert answer.text == "A reply."
    assert answer.passages == (PUMP,)
    assert [q.problem for q in answer.quotes] == [None]


def test_one_invented_quote_makes_the_answer_unverified() -> None:
    answer = ask(ScriptedModel(REAL, INVENTED), PUMP)

    assert answer.status is AnswerStatus.UNVERIFIED
    assert [q.problem for q in answer.quotes] == [None, QuoteProblem.NOT_FOUND]


def test_an_answer_without_quotes_is_unverified() -> None:
    assert ask(ScriptedModel(), PUMP).status is AnswerStatus.UNVERIFIED


def test_a_blank_answer_is_unverified() -> None:
    assert ask(ScriptedModel(REAL, text=" "), PUMP).status is AnswerStatus.UNVERIFIED


def test_the_model_can_decline() -> None:
    answer = ask(ScriptedModel(answered=False), PUMP)

    assert answer.status is AnswerStatus.DECLINED
    assert answer.text == "A reply."


def test_the_model_is_not_asked_when_search_finds_nothing() -> None:
    model = ScriptedModel(REAL)

    assert ask(model, passage("Unrelated.")).status is AnswerStatus.DECLINED
    assert model.shown is None


def test_the_model_sees_the_best_passages_and_no_more_than_the_limit() -> None:
    model = ScriptedModel(REAL)
    many = [passage("pump", file=f"{n}.md") for n in range(MAX_PASSAGES + 3)]
    ask(model, *many, PUMP)

    assert model.shown is not None
    assert len(model.shown) == MAX_PASSAGES
    assert model.shown[0] == PUMP


def test_a_passage_that_would_overflow_the_prompt_is_left_out() -> None:
    model = ScriptedModel(REAL)
    huge = passage("pump pressure " * (MAX_CHARACTERS // 10), file="huge.md")
    ask(model, huge, PUMP)

    assert model.shown == [PUMP]


def test_passages_may_fill_the_prompt_exactly() -> None:
    model = ScriptedModel(REAL)
    half = MAX_CHARACTERS // 2
    first, second = (passage(f"pump {n} ".ljust(half, "x")) for n in range(2))
    ask(model, first, second)

    assert model.shown == [first, second]
