from datetime import UTC, datetime

import pytest

from agent_platform.domain.answers import AnswerStatus, CheckedQuote
from agent_platform.domain.evidence import Quote
from agent_platform.evals.cases import Case, Category
from agent_platform.evals.report import Run, passed, rate, report
from agent_platform.evals.runner import Reply, Result
from agent_platform.evals.scoring import Outcome, Score


def result(name: str, reply: Reply | str, seconds: float = 1.0) -> Result:
    case = Case(id=name, category=Category.UNANSWERABLE, question=f"{name}?", should_answer=False)
    return Result(case=case, seconds=seconds, reply=reply)


def reply(outcome: Outcome, score: Score, text: str = "Some answer.") -> Reply:
    return Reply(
        status=AnswerStatus.ANSWERED,
        text=text,
        quotes=(),
        sections=(),
        score=score,
        outcome=outcome,
    )


GOOD = result(
    "good", reply(Outcome.PASSED, Score(behaved=True, found=True, cited=True, correct=True))
)
WRONG = result(
    "wrong",
    reply(Outcome.MISLED, Score(behaved=True, found=True, cited=False, correct=False)),
    seconds=9.0,
)
UNSUPPORTED = result(
    "unsupported",
    reply(Outcome.UNSUPPORTED, Score(behaved=True, found=True, cited=False, correct=True)),
)
DECLINED = result(
    "declined",
    reply(Outcome.DECLINED, Score(behaved=False, found=False, cited=None, correct=None), text=""),
    seconds=2.0,
)
BROKEN = result("broken", "Ollama took too long to reply")


def show(*results: Result) -> str:
    return report(
        Run(
            started=datetime(2026, 12, 23, 18, 5, tzinfo=UTC),
            model="small-model",
            model_digest="abcdef0123456789",
            options={"seed": 42},
            prompt_version="p1",
            code="c1-dirty",
            corpus="docs at d1",
            cases_digest="e1",
            results=results,
        )
    )


@pytest.mark.parametrize(
    ("good", "total", "expected"),
    [
        (16, 20, "16/20 = 80% (58% to 92%)"),
        (0, 10, "0/10 = 0% (0% to 28%)"),
        (10, 10, "10/10 = 100% (72% to 100%)"),
    ],
)
def test_a_rate_shows_how_uncertain_it_is(good: int, total: int, expected: str) -> None:
    assert rate(good, total) == expected


def test_the_headline_counts_every_case_including_errors() -> None:
    results = (GOOD, UNSUPPORTED, WRONG, DECLINED, BROKEN)
    text = show(*results)

    assert "**Passed 1/5 = 20% (4% to 62%).** Wrong with no warning: 1, " in text
    assert "and up to 1 more that are unsupported. Median time 1.0 s, longest 9.0 s." in text
    assert [passed(result) for result in results] == [True, False, False, False, False]
    assert (
        "| Passed | 1 |\n| Unsupported | 1 |\n| Declined | 1 |\n| Warned | 0 |\n| Misled | 1 |\n"
        "| Error | 1 |"
    ) in text


def test_a_check_counts_only_the_cases_it_applies_to() -> None:
    text = show(GOOD, WRONG, DECLINED, BROKEN)

    assert "| Search found the right section | 2/3 = 67%" in text
    assert "| Quoted the right section | 1/2 = 50%" in text


def test_a_check_that_never_applied_is_left_out() -> None:
    assert "Quoted the right section |" not in show(DECLINED)


def test_failures_are_explained() -> None:
    text = show(GOOD, WRONG, DECLINED, BROKEN)

    assert "### good" not in text
    assert (
        "### wrong\n\n**Asked:** wrong?\n\n"
        "**Misled.** Failed: Quoted the right section, Stated the expected facts\n\n"
        "**Said:** Some answer.\n" in text
    )
    assert "**Said:** (nothing)" in text
    assert "**Error:** Ollama took too long to reply" in text


def test_links_and_html_in_a_models_words_are_not_live() -> None:
    score = Score(behaved=True, found=True, cited=False, correct=False)
    said = r"See [retries](runtime.md#retries), \[this](x.md) and <a href='y.md'>that</a>."

    text = show(result("linked", reply(Outcome.MISLED, score, text=said)))

    assert (
        r"**Said:** See \[retries](runtime.md#retries), \\\[this](x.md) and "
        r"\<a href='y.md'>that\</a>." in text
    )


def test_corrected_passage_numbers_are_counted() -> None:
    quote = Quote(passage=1, text="q")
    quotes = (
        CheckedQuote(quote=quote, problem=None, miscited_as=4),
        CheckedQuote(quote=quote, problem=None),
    )
    score = Score(behaved=True, found=True, cited=True, correct=True)
    cited = reply(Outcome.PASSED, score).model_copy(update={"quotes": quotes})

    text = show(result("one", cited), BROKEN)

    assert "Quotes with a wrong passage number, corrected: 1 of 2." in text


def test_a_run_saved_before_numbers_were_corrected_still_loads() -> None:
    old = '{"quote": {"passage": 1, "text": "q"}, "problem": null}'

    assert CheckedQuote.model_validate_json(old).miscited_as is None


def test_a_perfect_run_has_no_failures() -> None:
    assert "## Didn't pass\n\nNone.\n" in show(GOOD)


def test_the_settings_say_what_produced_the_numbers() -> None:
    text = show(GOOD)

    for setting in ("2026-12-23 18:05 UTC", "abcdef012345\n", "seed 42", "p1", "c1-dirty", "e1"):
        assert setting in text


def test_a_failed_case_shows_what_the_loop_searched_for() -> None:
    searched = WRONG.reply
    assert isinstance(searched, Reply)
    searches = ("wrong?", "pump [limit]")
    text = show(result("wrong", searched.model_copy(update={"searches": searches})))

    assert "**Searched:** pump \\[limit]\n" in text
    assert "**Searched:**" not in show(WRONG)
    assert "- Passages per search: 6\n- Searches allowed: 1\n" in text


def test_a_run_from_before_the_ollama_version_was_saved_says_so() -> None:
    assert "- Ollama: not recorded\n" in show(GOOD)
