"""How well search finds the pages each question needs: `python -m agent_platform.evals.search`.

No model answers, so it takes seconds and always gives the same result.
"""

import asyncio
from collections.abc import Sequence
from pathlib import Path
from typing import Annotated

import typer

from agent_platform.application.answering import MAX_PASSAGES, that_fit
from agent_platform.application.ports import PassageSearch
from agent_platform.domain.base import DomainModel
from agent_platform.domain.passages import Passage
from agent_platform.evals.__main__ import documents
from agent_platform.evals.cases import Case, load_cases, section_name
from agent_platform.evals.corpus import unknown_sources
from agent_platform.retrieval.ranking import KeywordSearch


class Found(DomainModel):
    """Where the needed pages of one question came in the search results, counting from 1."""

    case: str
    # One for each thing the question needs, or None if no page that has it was found.
    places: tuple[int | None, ...]
    # Every needed page is among the passages the model is given.
    shown: bool


async def find(case: Case, search: PassageSearch, everything: int) -> Found:
    async def places(limit: int, *, fitting: bool) -> list[int | None]:
        passages = await search.search(case.question, limit)
        names = [section_name(p) for p in (that_fit(passages) if fitting else passages)]
        # Any one source of a group will do.
        return [
            next((place for place, name in enumerate(names, 1) if name in group), None)
            for group in case.sources
        ]

    return Found(
        case=case.id,
        places=tuple(await places(everything, fitting=False)),
        shown=None not in await places(MAX_PASSAGES, fitting=True),
    )


def _reciprocal_rank(found: Found) -> float:
    """1 if a needed page came first, 0.5 if the best one came second, and 0 if none was found."""
    return max(1 / place if place else 0 for place in found.places)


def changes(results: Sequence[Found], known: set[str]) -> list[str]:
    """Where the results differ from the questions already known to miss a page.

    A total isn't enough: it stays the same when one question is fixed and another breaks.
    """
    missed = {found.case for found in results if not found.shown}
    return [
        *(f"{case} no longer gets every page it needs" for case in sorted(missed - known)),
        *(
            f"{case} isn't a miss any more, so take it off the list"
            for case in sorted(known - missed)
        ),
    ]


async def find_all(cases: Sequence[Case], passages: Sequence[Passage]) -> list[Found]:
    """One result for each question that needs a page."""
    search = KeywordSearch(passages)
    return [await find(case, search, len(passages)) for case in cases if case.sources]


def main(
    dataset: Annotated[Path, typer.Option(exists=True, file_okay=False)] = Path("evals/repo-docs"),
    known_misses: Annotated[
        Path | None,
        typer.Option(exists=True, dir_okay=False, help="Fail if other questions miss a page."),
    ] = None,
) -> None:
    """Count the questions whose pages search finds, without asking a model."""
    try:
        passages, version = documents(dataset)
    except ValueError as exc:
        typer.secho(f"Error: {exc}", fg="red", err=True)
        raise typer.Exit(1) from exc
    cases = load_cases(dataset / "cases.jsonl")
    if unknown := unknown_sources(cases, passages):
        typer.secho("Error: unknown sections:\n  " + "\n  ".join(unknown), fg="red", err=True)
        raise typer.Exit(1)

    results = asyncio.run(find_all(cases, passages))
    shown = sum(found.shown for found in results)
    rank = sum(map(_reciprocal_rank, results)) / max(1, len(results))
    typer.echo(f"{version}: every needed page shown for {shown} of {len(results)}, MRR {rank:.2f}")
    for found in results:
        if not found.shown:
            places = ", ".join(str(place or "not found") for place in found.places)
            typer.echo(f"  {found.case}: {places}")
    if known_misses is None:
        return
    if different := changes(results, set(known_misses.read_text(encoding="utf-8").split())):
        typer.secho("Error: " + "\n  ".join(different), fg="red", err=True)
        raise typer.Exit(1)


if __name__ == "__main__":
    typer.run(main)
