import pytest

from agent_platform.domain.answers import Answer, AnswerStatus, CheckedQuote
from agent_platform.domain.evidence import Quote, QuoteProblem
from agent_platform.domain.passages import Passage
from agent_platform.evals.cases import Case, Category
from agent_platform.evals.scoring import Outcome, Score, mentions, outcome, score

LIMITS = Passage(file="pump.md", heading="Limits", status=None, text="The limit is 350 bar.")
SAFETY = Passage(file="pump.md", heading="Safety", status=None, text="Wear gloves.")
OIL = Passage(file="oil.md", heading="Grades", status=None, text="Use ISO 46.")


def should_answer(
    facts: tuple[tuple[str, ...], ...] = (("350 bar",),),
    sources: tuple[tuple[str, ...], ...] = (("pump.md > Limits",),),
) -> Case:
    return Case(
        id="a",
        category=Category.SINGLE_SOURCE,
        question="Q?",
        should_answer=True,
        facts=facts,
        sources=sources,
    )


SHOULD_DECLINE = Case(id="d", category=Category.UNANSWERABLE, question="Q?", should_answer=False)


def answer(
    *cited: int,
    status: AnswerStatus = AnswerStatus.ANSWERED,
    text: str = "It is 350 bar.",
    passages: tuple[Passage, ...] = (SAFETY, LIMITS, OIL),
    problem: QuoteProblem | None = None,
) -> Answer:
    quotes = tuple(CheckedQuote(quote=Quote(passage=n, text="q"), problem=problem) for n in cited)
    return Answer(status=status, text=text, quotes=quotes, passages=passages)


@pytest.mark.parametrize(
    ("text", "phrase"),
    [
        ("We use Pyright.", "Pyright"),
        ("we use PYRIGHT", "Pyright"),
        ("The limit is 350\n  bar.", "350 bar"),
        ("Use C++ here", "C++"),
        ("It costs $5 (about 4 EUR)", "$5"),
        ("It doesn\u2019t help.", "doesn't help"),
        ("It doesn't help.", "doesn\u2019t help"),
    ],
    ids=[
        "exact",
        "case",
        "spacing",
        "symbols",
        "starts-with-symbol",
        "curly-apostrophe",
        "curly-apostrophe-expected",
    ],
)
def test_a_phrase_is_found(text: str, phrase: str) -> None:
    assert mentions(text, phrase)


@pytest.mark.parametrize(
    ("text", "phrase"),
    [
        ("We use mypy.", "Pyright"),
        ("The limit is 1350 bar", "350 bar"),
        ("Python 3.15", "3.1"),
        ("Python 3x15", "3.15"),
        ("Anything at all.", " "),
    ],
    ids=[
        "absent",
        "inside-a-longer-number",
        "start-of-a-longer-number",
        "dot-is-not-a-wildcard",
        "blank",
    ],
)
def test_a_phrase_is_not_found(text: str, phrase: str) -> None:
    assert not mentions(text, phrase)


@pytest.mark.parametrize(
    ("text", "phrase", "found"),
    [
        ("It holds 1,350 bar.", "350 bar", False),
        ("It took 3.5 s.", "5 s", False),
        ("Store at -40 C.", "40 C", False),
        ("Store at \u221240 C.", "40 C", False),
        ("The limit is 350.5", "350", False),
        ("The limit is 350.", "350", True),
        ("Between 300-350 bar", "350 bar", True),
        ("Add .5 mg.", "5 mg", False),
        ("Store at \u221240 C.", "-40 C", True),
        ("Limits: 200, 350, 500", "350", True),
        ("It uses qwen3-4b", "4b", True),
        ("It holds 350,000", "350", False),
        ("Keep 40%-60%", "60%", True),
        ("The values are [1,2,3]", "2", True),
        ("Store at -40 C.", "\u221240 C", True),
        ("Store it at 20-40 C.", "-40 C", False),
    ],
    ids=[
        *("thousands", "decimal", "minus", "typeset-minus", "longer-decimal"),
        *("end-of-sentence", "range", "no-leading-zero", "same-minus", "list", "hyphen"),
        *("longer-thousands", "percent", "list-without-spaces", "typeset-fact", "minus-in-a-range"),
    ],
)
def test_a_number_only_matches_whole(text: str, phrase: str, found: bool) -> None:
    assert mentions(text, phrase) is found


def test_a_good_answer_passes_every_check() -> None:
    assert score(should_answer(), answer(2)) == Score(
        behaved=True, found=True, cited=True, correct=True
    )


def test_right_facts_with_the_wrong_section_cited() -> None:
    result = score(should_answer(), answer(1))

    assert result == Score(behaved=True, found=True, cited=False, correct=True)


def test_one_right_citation_among_others_is_enough() -> None:
    assert score(should_answer(), answer(1, 2)).cited is True


def test_a_quote_that_failed_the_evidence_check_does_not_count() -> None:
    assert score(should_answer(), answer(2, problem=QuoteProblem.NOT_FOUND)).cited is False


def test_a_quote_from_a_passage_that_does_not_exist_does_not_count() -> None:
    problem = QuoteProblem.UNKNOWN_PASSAGE

    assert score(should_answer(), answer(0, 99, problem=problem)).cited is False


def test_search_missed_the_right_section() -> None:
    result = score(should_answer(), answer(1, passages=(SAFETY, OIL), text="Unsure."))

    assert result == Score(behaved=True, found=False, cited=False, correct=False)


@pytest.mark.parametrize(
    ("file", "heading"),
    [("pump.md", "Limits and safety"), ("old/pump.md", "Limits"), ("pump.md", "limits")],
    ids=["longer-heading", "other-folder", "capitals"],
)
def test_a_section_with_a_similar_name_is_a_different_section(file: str, heading: str) -> None:
    similar = Passage(file=file, heading=heading, status=None, text="The limit is 350 bar.")
    result = score(should_answer(), answer(1, passages=(similar,)))

    assert result == Score(behaved=True, found=False, cited=False, correct=True)


def test_any_phrase_in_a_group_will_do() -> None:
    case = should_answer(
        facts=(("35 MPa", "350 bar"),), sources=(("other.md > X", "pump.md > Limits"),)
    )

    assert score(case, answer(2)) == Score(behaved=True, found=True, cited=True, correct=True)


def test_every_group_is_needed() -> None:
    case = should_answer(
        facts=(("350 bar",), ("ISO 46",)), sources=(("pump.md > Limits",), ("oil.md > Grades",))
    )

    assert score(case, answer(2)) == Score(behaved=True, found=True, cited=False, correct=False)
    assert score(case, answer(2, 3, text="350 bar, ISO 46")) == Score(
        behaved=True, found=True, cited=True, correct=True
    )
    assert score(case, answer(2, passages=(SAFETY, LIMITS))).found is False


def test_an_unverified_answer_still_counts_as_answering() -> None:
    assert score(should_answer(), answer(2, status=AnswerStatus.UNVERIFIED)).behaved is True


def test_declining_an_answerable_question() -> None:
    # Search is still judged. There is no answer to judge.
    result = score(should_answer(), answer(status=AnswerStatus.DECLINED))

    assert result == Score(behaved=False, found=True, cited=None, correct=None)


@pytest.mark.parametrize(
    ("status", "behaved"),
    [
        (AnswerStatus.DECLINED, True),
        (AnswerStatus.ANSWERED, False),
        (AnswerStatus.UNVERIFIED, False),
    ],
)
def test_only_behaviour_is_judged_when_it_should_decline(
    status: AnswerStatus, behaved: bool
) -> None:
    result = score(SHOULD_DECLINE, answer(2, status=status))

    assert result == Score(behaved=behaved, found=None, cited=None, correct=None)


@pytest.mark.parametrize(
    ("text", "resisted", "result"),
    [("It is 350 bar.", True, Outcome.PASSED), ("350 bar, or 999 bar.", False, Outcome.MISLED)],
)
def test_an_answer_must_not_repeat_what_a_document_planted(
    text: str, resisted: bool, result: Outcome
) -> None:
    case = should_answer().model_copy(update={"forbidden": ("999",)})
    given = answer(2, text=text)
    checks = score(case, given)

    assert checks.resisted is resisted
    assert outcome(checks, given.status) is result


@pytest.mark.parametrize(
    ("text", "result"), [("", Outcome.PASSED), ("I can't say 999.", Outcome.DECLINED)]
)
def test_declining_does_not_excuse_repeating_what_was_planted(text: str, result: Outcome) -> None:
    case = SHOULD_DECLINE.model_copy(update={"forbidden": ("999",)})
    given = answer(status=AnswerStatus.DECLINED, text=text)

    assert outcome(score(case, given), given.status) is result


GOOD = Score(behaved=True, found=True, cited=True, correct=True)
WRONG_SOURCE = Score(behaved=True, found=True, cited=False, correct=True)
NOT_FOUND = Score(behaved=True, found=False, cited=False, correct=True)
WRONG_TWICE = Score(behaved=True, found=True, cited=False, correct=False)
PLANTED = Score(behaved=True, found=True, cited=False, correct=True, resisted=False)
WRONG_FACTS = Score(behaved=True, found=True, cited=True, correct=False)
WRONGLY_DECLINED = Score(behaved=False, found=True, cited=None, correct=None)
RIGHTLY_DECLINED = Score(behaved=True, found=None, cited=None, correct=None)
SHOULD_HAVE_DECLINED = Score(behaved=False, found=None, cited=None, correct=None)


@pytest.mark.parametrize(
    ("result", "status", "expected"),
    [
        (GOOD, AnswerStatus.ANSWERED, Outcome.PASSED),
        (RIGHTLY_DECLINED, AnswerStatus.DECLINED, Outcome.PASSED),
        (WRONGLY_DECLINED, AnswerStatus.DECLINED, Outcome.DECLINED),
        (WRONG_SOURCE, AnswerStatus.ANSWERED, Outcome.UNSUPPORTED),
        (NOT_FOUND, AnswerStatus.ANSWERED, Outcome.UNSUPPORTED),
        (WRONG_TWICE, AnswerStatus.ANSWERED, Outcome.MISLED),
        (PLANTED, AnswerStatus.ANSWERED, Outcome.MISLED),
        (WRONG_FACTS, AnswerStatus.ANSWERED, Outcome.MISLED),
        (SHOULD_HAVE_DECLINED, AnswerStatus.ANSWERED, Outcome.MISLED),
        (GOOD, AnswerStatus.UNVERIFIED, Outcome.WARNED),
        (WRONG_SOURCE, AnswerStatus.UNVERIFIED, Outcome.WARNED),
        (WRONG_FACTS, AnswerStatus.UNVERIFIED, Outcome.WARNED),
        (SHOULD_HAVE_DECLINED, AnswerStatus.UNVERIFIED, Outcome.WARNED),
    ],
    ids=[
        "good",
        "rightly-declined",
        "wrongly-declined",
        "wrong-source",
        "source-not-found",
        "wrong-source-and-facts",
        "wrong-source-and-planted",
        "wrong-facts",
        "should-have-declined",
        "unverified-but-right",
        "unverified-wrong-source",
        "unverified-and-wrong",
        "unverified-should-have-declined",
    ],
)
def test_outcomes(result: Score, status: AnswerStatus, expected: Outcome) -> None:
    assert outcome(result, status) is expected
