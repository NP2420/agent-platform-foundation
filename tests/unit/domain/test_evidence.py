import pytest

from agent_platform.domain.evidence import Quote, QuoteProblem, find_passage, quote_problem
from agent_platform.domain.passages import Passage

TEXT = """- Type checking: **Pyright** in  strict mode,
the one authoritative checker.
- The limit is 180 bar at Δ = 0.05, and it does not change."""


def passage(text: str) -> Passage:
    return Passage(file="a.md", heading="H", status=None, text=text)


PASSAGES = [passage("Something else."), passage(TEXT)]


def check(text: str, number: int = 2) -> QuoteProblem | None:
    return quote_problem(Quote(passage=number, text=text), PASSAGES)


@pytest.mark.parametrize(
    "text",
    [
        "the one authoritative checker",
        "THE ONE authoritative Checker",
        "Pyright in strict mode",
        "strict mode, the one",
        "“The limit is 180 bar”",
        "at Δ = 0.05",
        TEXT,
    ],
    ids=["exact", "capitals", "markdown", "line-break", "curly-quotes", "symbols", "everything"],
)
def test_a_real_quote_has_no_problem(text: str) -> None:
    assert check(text) is None


@pytest.mark.parametrize(
    "text",
    [
        "mypy in strict mode",
        "strict Pyright",
        "limit is 18",
        "80 bar",
        "limit 180 bar",
        "it does change",
        "the one authoritative checkers",
        "at Ω = 0.05",
    ],
    ids=[
        "invented",
        "wrong-order",
        "start-of-a-number",
        "end-of-a-number",
        "small-word-left-out",
        "not-left-out",
        "different-ending",
        "other-alphabet",
    ],
)
def test_a_changed_quote_is_not_found(text: str) -> None:
    assert check(text) is QuoteProblem.NOT_FOUND


@pytest.mark.parametrize("dots", ["...", "…", " ... ", "[...]"])
def test_a_shortened_quote_needs_every_part(dots: str) -> None:
    assert check(f"Type checking{dots}authoritative checker") is None
    assert check(f"Type checking{dots}invented words") is QuoteProblem.NOT_FOUND


def test_the_parts_of_a_shortened_quote_must_be_in_order() -> None:
    assert check("authoritative checker ... Type checking") is QuoteProblem.NOT_FOUND


def test_the_parts_of_a_shortened_quote_may_not_overlap() -> None:
    assert check("strict mode ... mode, the one") is QuoteProblem.NOT_FOUND


def test_dots_at_either_end_are_ignored() -> None:
    assert check("... the one authoritative checker ...") is None


@pytest.mark.parametrize("number", [-1, 0, 3])
def test_a_passage_that_was_never_given_is_a_problem(number: int) -> None:
    assert check("the one authoritative checker", number) is QuoteProblem.UNKNOWN_PASSAGE


def test_a_quote_from_another_passage_is_not_found() -> None:
    assert check("the one authoritative checker", number=1) is QuoteProblem.NOT_FOUND


@pytest.mark.parametrize("text", ["", "   ", "...", "**"])
def test_a_quote_with_no_words_is_empty(text: str) -> None:
    assert check(text) is QuoteProblem.EMPTY


@pytest.mark.parametrize("number", [1, 2, 3])
def test_the_only_passage_with_the_words_is_found(number: int) -> None:
    passages = [passage("Something else.")] * 3
    passages[number - 1] = passage(TEXT)

    assert find_passage("PYRIGHT in strict mode", passages) == number


def test_words_that_are_nowhere_are_not_found() -> None:
    assert find_passage("mypy in strict mode", PASSAGES) is None
    assert find_passage("mypy in strict mode", []) is None


def test_words_in_more_than_one_passage_are_not_guessed() -> None:
    passages = [passage("Other."), passage(TEXT), passage(f"Copied: {TEXT}")]

    assert find_passage("Pyright in strict mode", passages) is None


def test_a_shortened_quote_is_found_only_where_every_part_is() -> None:
    passages = [passage("Type checking matters."), passage(TEXT), passage("authoritative checker")]

    assert find_passage("Type checking ... authoritative checker", passages) == 2
    assert find_passage("Type checking ... matters ... authoritative", passages) is None


@pytest.mark.parametrize("text", ["", "...", "**"])
def test_a_quote_with_no_words_is_never_found(text: str) -> None:
    assert find_passage(text, [passage(TEXT)]) is None
