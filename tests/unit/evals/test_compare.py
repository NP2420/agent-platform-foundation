from datetime import UTC, datetime
from pathlib import Path

import pytest
import typer
from typer.testing import CliRunner

from agent_platform.domain.answers import AnswerStatus
from agent_platform.evals.cases import Case, Category
from agent_platform.evals.compare import compare, main
from agent_platform.evals.report import Run
from agent_platform.evals.runner import Reply, Result, Settings
from agent_platform.evals.scoring import Outcome, Score

ENDINGS = {
    Outcome.PASSED: (
        AnswerStatus.ANSWERED,
        Score(behaved=True, found=True, cited=True, correct=True),
    ),
    Outcome.UNSUPPORTED: (
        AnswerStatus.ANSWERED,
        Score(behaved=True, found=True, cited=False, correct=True),
    ),
    Outcome.DECLINED: (
        AnswerStatus.DECLINED,
        Score(behaved=False, found=True, cited=None, correct=None),
    ),
    Outcome.WARNED: (
        AnswerStatus.UNVERIFIED,
        Score(behaved=True, found=True, cited=False, correct=True),
    ),
    Outcome.MISLED: (
        AnswerStatus.ANSWERED,
        Score(behaved=True, found=True, cited=True, correct=False),
    ),
}


def saved(cases_digest: str = "e1", model: str = "small", **outcomes: Outcome | None) -> Run:
    """A run where each named case ended this way; None means the model gave no reply."""

    def result(name: str, outcome: Outcome | None) -> Result:
        status, score = ENDINGS[outcome or Outcome.PASSED]
        reply = Reply(
            status=status,
            text="Some answer.",
            quotes=(),
            sections=(),
            score=score,
            outcome=outcome or Outcome.PASSED,
        )
        case = Case(id=name, category=Category.UNANSWERABLE, question="Why?", should_answer=False)
        return Result(case=case, seconds=1.0, reply=reply if outcome else "Ollama timed out")

    return Run(
        started=datetime(2026, 12, 25, tzinfo=UTC),
        model=model,
        model_digest="abc",
        options={"seed": 42},
        prompt_version="p1",
        code="c1",
        corpus="docs at d1",
        cases_digest=cases_digest,
        results=tuple(result(name, outcome) for name, outcome in outcomes.items()),
    )


def test_each_changed_case_is_listed_once_under_the_right_heading() -> None:
    before = saved(
        same=Outcome.PASSED,
        better=Outcome.WARNED,
        worse=Outcome.PASSED,
        other=Outcome.DECLINED,
        back=None,
        gone=Outcome.PASSED,
    )
    after = saved(
        same=Outcome.PASSED,
        better=Outcome.PASSED,
        worse=Outcome.MISLED,
        other=Outcome.MISLED,
        back=Outcome.PASSED,
        gone=None,
    )

    text = compare(before, after)

    assert "Fixed: 2\n- better: warned -> passed\n- back: error -> passed\n" in text
    assert "Broke: 2\n- worse: passed -> misled\n- gone: passed -> error\n" in text
    assert text.endswith("Still not passing, different outcome: 1\n- other: declined -> misled")
    assert "same" not in text


def test_the_outcomes_are_counted_separately() -> None:
    before = saved(a=Outcome.PASSED, b=Outcome.DECLINED, c=None)
    after = saved(a=Outcome.PASSED, b=Outcome.MISLED, c=Outcome.WARNED)

    text = compare(before, after)

    assert "Passed: 1 -> 1" in text
    assert "Declined: 1 -> 0" in text
    assert "Warned: 0 -> 1" in text
    assert "Misled: 0 -> 1" in text
    assert "Error: 1 -> 0" in text


def test_an_older_run_is_grouped_the_way_a_new_one_is() -> None:
    new = saved(a=Outcome.UNSUPPORTED)
    old = Run.model_validate_json(new.model_dump_json().replace("unsupported", "misled"))

    text = compare(old, new)

    assert "Unsupported: 1 -> 1\nDeclined: 0 -> 0\nWarned: 0 -> 0\nMisled: 0 -> 0\n" in text
    assert text.endswith("Still not passing, different outcome: 0")


def test_only_the_settings_that_differ_are_shown() -> None:
    run = saved(a=Outcome.PASSED)

    assert "- model: small -> big\n\n" in compare(run, saved(model="big", a=Outcome.PASSED))
    assert "runs:\n- nothing\n" in compare(run, run)


def test_a_loop_shows_as_a_difference() -> None:
    before = saved(a=Outcome.PASSED)
    loop = before.model_copy(update={"settings": Settings(searches=2), "search_version": "s1"})

    text = compare(before, loop)

    assert "- search_version: None -> s1\n" in text
    assert "- settings: passages=6 searches=1 -> passages=6 searches=2\n" in text


@pytest.mark.parametrize(
    "other",
    [saved(cases_digest="e2", a=Outcome.PASSED), saved(b=Outcome.PASSED)],
    ids=["edited cases", "other cases"],
)
def test_runs_on_different_cases_are_refused(other: Run) -> None:
    with pytest.raises(ValueError, match="different cases"):
        compare(saved(a=Outcome.PASSED), other)


def test_the_command_reads_two_saved_runs(tmp_path: Path) -> None:
    good, bad = tmp_path / "good.json", tmp_path / "bad.json"
    good.write_text(saved(a=Outcome.PASSED).model_dump_json(), encoding="utf-8")
    bad.write_text("{}", encoding="utf-8")
    app = typer.Typer()
    app.command()(main)

    worked = CliRunner().invoke(app, [str(good), str(good)])
    failed = CliRunner().invoke(app, [str(good), str(bad)])

    assert worked.exit_code == 0
    assert "Fixed: 0" in worked.stdout
    assert failed.exit_code == 1
    assert "bad.json isn't a saved run" in failed.stderr.replace("\n", "")


def test_a_new_ollama_version_is_a_difference() -> None:
    before = saved(a=Outcome.PASSED)
    after = Run.model_validate(before.model_dump() | {"server_version": "0.41.0"})

    assert "- server_version: None -> 0.41.0\n" in compare(before, after)
