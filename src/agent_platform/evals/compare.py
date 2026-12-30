"""Shows which cases two runs disagree on: `python -m agent_platform.evals.compare`."""

from pathlib import Path
from typing import Annotated

import typer
from pydantic import ValidationError

from agent_platform.evals.report import Run, passed
from agent_platform.evals.runner import Result
from agent_platform.evals.scoring import Outcome, outcome

SETTINGS = (
    *("model", "model_digest", "server_version", "options", "prompt_version"),
    *("search_version", "settings", "code", "corpus"),
)


def _outcome(result: Result) -> str:
    if isinstance(result.reply, str):
        return "error"
    # Worked out again, because runs before 2026-12-30 were saved with fewer groups.
    return outcome(result.reply.score, result.reply.status)


def _differences(before: Run, after: Run) -> list[str]:
    return [
        f"- {name}: {old} -> {new}"
        for name in SETTINGS
        if (old := getattr(before, name)) != (new := getattr(after, name))
    ]


def compare(before: Run, after: Run) -> str:
    """Lists the cases that were fixed, that broke, and that failed in a different way."""
    ids = [result.case.id for result in before.results]
    if before.cases_digest != after.cases_digest or ids != [r.case.id for r in after.results]:
        raise ValueError("the runs used different cases, so they can't be compared")

    fixed: list[str] = []
    broke: list[str] = []
    changed: list[str] = []
    for old, new in zip(before.results, after.results, strict=True):
        if _outcome(old) == _outcome(new):
            continue
        group = fixed if passed(new) else broke if passed(old) else changed
        group.append(f"- {old.case.id}: {_outcome(old)} -> {_outcome(new)}")

    lines = ["What differs between the runs:", *(_differences(before, after) or ["- nothing"]), ""]
    for name in (*Outcome, "error"):
        counts = [[_outcome(r) for r in run.results].count(name) for run in (before, after)]
        lines.append(f"{name.capitalize()}: {counts[0]} -> {counts[1]}")
    for title, group in (
        ("Fixed", fixed),
        ("Broke", broke),
        ("Still not passing, different outcome", changed),
    ):
        lines += ["", f"{title}: {len(group)}", *group]
    return "\n".join(lines)


def load_run(path: Path) -> Run:
    try:
        return Run.model_validate_json(path.read_bytes())
    except ValidationError as exc:
        raise ValueError(f"{path} isn't a saved run") from exc


def main(
    before: Annotated[Path, typer.Argument(exists=True, dir_okay=False)],
    after: Annotated[Path, typer.Argument(exists=True, dir_okay=False)],
) -> None:
    """Compare two saved runs, case by case."""
    try:
        typer.echo(compare(load_run(before), load_run(after)))
    except ValueError as exc:
        typer.secho(f"Error: {exc}", fg="red", err=True)
        raise typer.Exit(1) from exc


if __name__ == "__main__":
    typer.run(main)
