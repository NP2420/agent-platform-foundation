from pathlib import Path

import pytest

from agent_platform.evals.cases import load_cases
from agent_platform.evals.corpus import Corpus
from agent_platform.evals.report import Run, report

EVALS = Path(__file__).parents[2] / "evals"
SAVED_RUNS = sorted((EVALS / "results").glob("*_repo-docs_*.json"))


def test_there_are_saved_runs_to_check() -> None:
    assert SAVED_RUNS


@pytest.mark.parametrize("path", SAVED_RUNS, ids=lambda path: path.stem)
def test_every_saved_run_can_still_be_read(path: Path) -> None:
    run = Run.model_validate_json(path.read_bytes())

    assert run.results
    assert report(run).startswith(f"# {run.model}\n")


def test_the_committed_questions_are_valid() -> None:
    assert load_cases(EVALS / "repo-docs" / "cases.jsonl")
    Corpus.model_validate_json((EVALS / "repo-docs" / "corpus.json").read_bytes())
