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


NUMBERS = (
    "Store below -40 °C. The dose is 1.5 mg, or .5 mg. Hold 1,350 bar in steps 3-4 of qwen3-4b. "
    "Humidity 40%-60%, tilt 5°-7° (2)-3. Freeze at \u201320 °C. Call resize(20,3000)."
)


@pytest.mark.parametrize(
    "text",
    [
        "below -40 °C",
        "below \u221240 °C",
        "dose is 1.5 mg,",
        "or .5 mg",
        "1,350 bar",
        "3\u20134 of qwen3-4b",
        "below \u201140 °C",
        "4 of qwen3",
        "4b",
        "60%",
        "7°",
        "3. Freeze",
        "at -20 °C",
        "resize(20, 3000)",
    ],
    ids=[
        *("minus", "typeset-minus", "decimal", "no-leading-zero", "thousands", "hyphens"),
        *("minus-that-stays-on-the-line", "range", "name", "percent", "degrees", "brackets"),
        *("long-dash", "list"),
    ],
)
def test_a_number_is_quoted_whole(text: str) -> None:
    assert quote_problem(Quote(passage=1, text=text), [passage(NUMBERS)]) is None


@pytest.mark.parametrize(
    "text",
    [
        "below 40 °C",
        "dose is 1 5 mg",
        "dose is 5 mg",
        "or 5 mg",
        "350 bar",
        "1 350 bar",
        "steps -3",
        "at 20 °C",
    ],
    ids=[
        *("no-minus", "no-point", "end", "no-leading-point", "no-thousands", "no-comma", "minus"),
        "no-long-dash",
    ],
)
def test_part_of_a_number_is_not_a_quote(text: str) -> None:
    problem = quote_problem(Quote(passage=1, text=text), [passage(NUMBERS)])

    assert problem is QuoteProblem.NOT_FOUND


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


# Slanted alpha, m, a, and b, a bold 2 and N, a double-struck N, and one of the two epsilons.
MATHS = (
    "Set \U0001d6fc=1/2 and \U0001d45a=(\U0001d44e+\U0001d44f)/\U0001d7d0, with \U0001d40d in "
    "\u2115. Use 10² samples, ½ of them for x₁, until \U0001d716=0."
)


@pytest.mark.parametrize(
    "text",
    [
        "Set \u03b1=1/2",
        "m=(a+b)/2",
        "with N in N",
        "\U0001d6c2=\U0001d7cf/2",
        "10² samples",
        "\u03f5=0",
    ],
    ids=[
        *("greek", "latin-and-a-digit", "bold-and-double", "bold-in-the-quote", "unchanged"),
        "same-epsilon",
    ],
)
def test_maths_letters_match_plain_ones(text: str) -> None:
    assert quote_problem(Quote(passage=1, text=text), [passage(MATHS)]) is None


@pytest.mark.parametrize(
    "text",
    ["102 samples", "1/2 of them", "12 of them", "for x1", "Set β=1/2", "\u03b5=0"],
    ids=["power", "fraction", "fraction-as-digits", "subscript", "letter", "other-epsilon"],
)
def test_characters_that_mean_something_else_stay_different(text: str) -> None:
    problem = quote_problem(Quote(passage=1, text=text), [passage(MATHS)])

    assert problem is QuoteProblem.NOT_FOUND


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


TABLE = """| Tier | Meaning |
|---|---|
| `read` | No side effects |
| `write` | Can be undone |
| `external` | Can't be undone |

A second table:

| Name | Limit |
|---|---|
| Searches | 2 |
"""
HEADER = "| Tier | Meaning |\n|---|---|\n"


@pytest.mark.parametrize(
    "text",
    [
        f"{HEADER}| `external` | Can't be undone |",
        f"{HEADER}\n| `read` | No side effects |\n| `external` | Can't be undone |",
        "| `external` | Can't be undone |",
    ],
    ids=["header-and-a-later-row", "rows-left-out", "one-row"],
)
def test_rows_of_a_table_may_be_left_out(text: str) -> None:
    assert quote_problem(Quote(passage=1, text=text), [passage(TABLE)]) is None


@pytest.mark.parametrize(
    "rows",
    ["| `read` |\n| Can't be undone |", "| `external` | Can |\n| undone |", "| `write` |"],
    ids=["two-rows-mixed", "word-dropped", "half-a-row"],
)
def test_a_row_of_a_table_is_quoted_whole(rows: str) -> None:
    problem = quote_problem(Quote(passage=1, text=HEADER + rows), [passage(TABLE)])

    assert problem is QuoteProblem.NOT_FOUND


def test_a_value_may_not_move_to_another_column() -> None:
    header = "| Plan | SSO | Audit |\n|---|---|---|\n"
    source = passage(f"{header}| Free | | Yes |\n| Team | Yes | |")

    assert quote_problem(Quote(passage=1, text=f"{header}| Team | Yes | |"), [source]) is None
    assert quote_problem(Quote(passage=1, text=f"{header}|Team|Yes||"), [source]) is None
    moved = Quote(passage=1, text=f"{header}| Team | | Yes |")
    assert quote_problem(moved, [source]) is QuoteProblem.NOT_FOUND


def test_a_tick_in_a_table_is_not_a_cross() -> None:
    header = "| Plan | SSO |\n|:---|:-:|\n"
    source = passage(f"{header}| Free | \u274c |\n| Team | \u2705 |")

    text = "| Plan | SSO |\n|---|---|\n| Team | \u2705 |"
    assert quote_problem(Quote(passage=1, text=text), [source]) is None
    changed = Quote(passage=1, text=text.replace("\u2705", "\u274c"))
    assert quote_problem(changed, [source]) is QuoteProblem.NOT_FOUND


def test_other_lines_that_start_with_a_bar_are_not_a_table() -> None:
    source = passage("cat users.txt\n| grep inactive\n| grep -v admin\n| xargs userdel")
    quote = Quote(passage=1, text="| grep inactive\n| xargs userdel")

    assert quote_problem(quote, [source]) is QuoteProblem.NOT_FOUND


def test_indents_and_outer_bars_may_differ() -> None:
    source = passage(
        "- In a list:\n\n  | Name | Limit |\n  |---|---|\n  | Searches | 2 |\n  | Hits | 6 |"
    )
    for text in ("| Name | Limit |\n| Hits | 6 |", "Name | Limit\n|---|---|\nHits | 6"):
        assert quote_problem(Quote(passage=1, text=text), [source]) is None


@pytest.mark.parametrize(
    "text",
    [
        f"{HEADER}| Searches | 2 |",
        f"{HEADER}| `external` | Can be undone |",
        "| `external` | Can't be undone |\n| `read` | No side effects |",
        "Tier, Meaning\n`external`, Can't be undone",
        f"{HEADER}A second table",
    ],
    ids=["another-table", "changed-row", "wrong-order", "not-written-as-a-table", "text-in-it"],
)
def test_other_mixtures_from_a_table_are_not_quotes(text: str) -> None:
    problem = quote_problem(Quote(passage=1, text=text), [passage(TABLE)])

    assert problem is QuoteProblem.NOT_FOUND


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
