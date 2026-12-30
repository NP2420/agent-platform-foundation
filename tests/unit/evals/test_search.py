import asyncio
from pathlib import Path

import pytest
import typer
from typer.testing import CliRunner, Result

from agent_platform.application.answering import MAX_CHARACTERS, MAX_PASSAGES
from agent_platform.domain.passages import Passage
from agent_platform.evals import search as command
from agent_platform.evals.cases import Case, Category
from agent_platform.evals.search import Found, find_all


def passage(heading: str, text: str) -> Passage:
    return Passage(file="pump.md", heading=heading, status=None, text=text)


def case(name: str, question: str, *sources: tuple[str, ...]) -> Case:
    return Case(
        id=name,
        category=Category.SINGLE_SOURCE if sources else Category.UNANSWERABLE,
        question=question,
        should_answer=bool(sources),
        facts=(("x",),) if sources else (),
        sources=tuple(tuple(f"pump.md > {s}" for s in group) for group in sources),
    )


PASSAGES = [
    passage("Limits", "pressure pressure limit"),
    passage("Valves", "pressure valve"),
    passage("Colour", "blue paint"),
]


def test_each_thing_a_question_needs_has_its_own_place() -> None:
    cases = [
        case("one", "pressure limit?", ("Limits",)),
        case("both", "pressure limit?", ("Limits",), ("Valves",)),
        case("either", "pressure limit?", ("Valves", "Limits")),
        case("missed", "pressure limit?", ("Limits",), ("Colour",)),
        case("no-answer", "pressure limit?"),
    ]

    assert asyncio.run(find_all(cases, PASSAGES)) == [
        Found(case="one", places=(1,), shown=True),
        Found(case="both", places=(1, 2), shown=True),
        Found(case="either", places=(1,), shown=True),
        Found(case="missed", places=(1, None), shown=False),
    ]


def test_a_page_that_was_found_but_does_not_fit_is_not_shown() -> None:
    long = [passage("Long", "limit " + "x" * MAX_CHARACTERS)]

    assert asyncio.run(find_all([case("a", "limit?", ("Long",))], long)) == [
        Found(case="a", places=(1,), shown=False)
    ]


def test_only_as_many_pages_as_the_model_is_given_count_as_shown() -> None:
    better = [passage(f"Better {n}", "limit limit limit") for n in range(MAX_PASSAGES)]
    passages = [*better, passage("Needed", "limit and other words")]

    assert asyncio.run(find_all([case("a", "limit?", ("Needed",))], passages)) == [
        Found(case="a", places=(MAX_PASSAGES + 1,), shown=False)
    ]


def run(monkeypatch: pytest.MonkeyPatch, folder: Path, cases: list[Case], *extra: str) -> Result:
    def documents(dataset: Path) -> tuple[list[Passage], str]:
        return PASSAGES, "docs v1"

    monkeypatch.setattr(command, "documents", documents)
    lines = "".join(each.model_dump_json() + "\n" for each in cases)
    (folder / "cases.jsonl").write_text(lines, encoding="utf-8")
    app = typer.Typer()
    app.command()(command.main)
    return CliRunner().invoke(app, ["--dataset", str(folder), *extra])


@pytest.mark.parametrize(
    ("known", "code", "said"),
    [
        ("missed\n", 0, "shown for 1 of 2, MRR 0.50"),
        ("", 1, "missed no longer gets every page it needs"),
        # The total is the same, and it still fails.
        ("one\n", 1, "one isn't a miss any more"),
    ],
)
def test_it_fails_when_the_misses_are_not_the_known_ones(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, known: str, code: int, said: str
) -> None:
    cases = [case("one", "limit?", ("Limits",)), case("missed", "limit?", ("Colour",))]
    (tmp_path / "known.txt").write_text(known, encoding="utf-8")

    result = run(monkeypatch, tmp_path, cases, "--known-misses", str(tmp_path / "known.txt"))

    assert result.exit_code == code
    assert said in result.output
    assert "missed: not found" in result.output


def test_a_source_that_does_not_exist_is_an_error(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    result = run(monkeypatch, tmp_path, [case("typo", "limit?", ("Limit",))])

    assert result.exit_code == 1
    assert "pump.md > Limit" in result.output
