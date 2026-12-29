import asyncio
from collections.abc import Sequence

import pytest

from agent_platform.application.answering import MAX_CHARACTERS, MAX_PASSAGES, answer_question
from agent_platform.application.ports import AnswerModel, ModelReply
from agent_platform.domain.answers import Answer, AnswerStatus, CheckedQuote, Draft
from agent_platform.domain.evidence import Quote, QuoteProblem
from agent_platform.domain.passages import Passage
from agent_platform.retrieval.ranking import KeywordSearch


class ScriptedModel:
    """Gives a fixed reply and remembers which passages it was shown."""

    def __init__(self, *quotes: Quote, answered: bool = True, text: str = "A reply.") -> None:
        self._draft = Draft(answered=answered, text=text, quotes=quotes)
        self.shown: list[Passage] | None = None

    async def draft(self, question: str, passages: Sequence[Passage]) -> ModelReply:
        self.shown = list(passages)
        return ModelReply(draft=self._draft)


def passage(text: str, file: str = "a.md") -> Passage:
    return Passage(file=file, heading="H", status=None, text=text)


def ask(model: AnswerModel, *passages: Passage) -> Answer:
    return asyncio.run(answer_question("pump pressure", KeywordSearch(passages), model))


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


@pytest.mark.parametrize("number", [2, 7, 127, 0])
def test_a_wrong_passage_number_is_corrected_and_remembered(number: int) -> None:
    miscited = Quote(passage=number, text=REAL.text)
    answer = ask(ScriptedModel(miscited), PUMP, passage("The pump is blue."))

    assert answer.passages[0] == PUMP
    assert answer.status is AnswerStatus.ANSWERED
    assert answer.quotes == (CheckedQuote(quote=REAL, problem=None, miscited_as=number),)


def test_a_right_passage_number_is_left_alone() -> None:
    twin = passage(f"Note: {PUMP.text}", file="b.md")
    [checked] = ask(ScriptedModel(REAL), PUMP, twin).quotes

    assert checked == CheckedQuote(quote=REAL, problem=None)


def test_a_quote_that_could_be_from_two_passages_stays_rejected() -> None:
    twin = passage(f"Note: {PUMP.text}", file="b.md")
    miscited = Quote(passage=9, text=REAL.text)
    answer = ask(ScriptedModel(miscited), PUMP, twin)

    assert answer.status is AnswerStatus.UNVERIFIED
    assert answer.quotes == (CheckedQuote(quote=miscited, problem=QuoteProblem.UNKNOWN_PASSAGE),)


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


def test_any_kind_of_search_will_do() -> None:
    class Search:
        async def search(self, query: str, limit: int) -> Sequence[Passage]:
            self.asked = (query, limit)
            return [PUMP]

    search, model = Search(), ScriptedModel(REAL)
    asyncio.run(answer_question("How hard does it push?", search, model, limit=3))

    assert search.asked == ("How hard does it push?", 3)
    assert model.shown == [PUMP]
