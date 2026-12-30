"""Runs a case set against one or more models: `python -m agent_platform.evals`."""

import asyncio
import hashlib
import re
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated

import typer
from pydantic import TypeAdapter

import agent_platform
from agent_platform.application.answering import MAX_PASSAGES
from agent_platform.application.ports import ModelError
from agent_platform.domain.passages import Passage
from agent_platform.evals.cases import load_cases
from agent_platform.evals.corpus import (
    Corpus,
    PublicCorpus,
    load_corpus,
    load_public,
    read_all,
    unknown_sources,
)
from agent_platform.evals.report import Run, passed, rate, report
from agent_platform.evals.runner import Result, Settings, run_case
from agent_platform.models.ollama import (
    DEFAULT_ADDRESS,
    OllamaModel,
    connect,
    ollama_address,
)
from agent_platform.models.prompt import PROMPT_VERSION, SEARCH_VERSION
from agent_platform.retrieval.ranking import KeywordSearch


def _git(folder: Path, *arguments: str) -> str:
    command = ["git", "-C", str(folder), *arguments]
    return subprocess.run(command, check=True, capture_output=True, text=True).stdout.strip()  # noqa: S603


def code_version(folder: Path) -> str:
    """The commit the code in this folder is from. "-dirty" means it has changed since."""
    commit = _git(folder, "describe", "--always", "--dirty", "--exclude=*")
    # A new file runs like any other, but describe doesn't look at files Git has never seen.
    new_files = _git(folder, "ls-files", "--others", "--exclude-standard")
    return f"{commit}-dirty" if new_files and not commit.endswith("-dirty") else commit


def _digest(passages: list[Passage]) -> str:
    # Only what a model is shown, so the same documents keep the label they had in older runs.
    content = "".join(p.model_dump_json(exclude={"page", "content_hash"}) for p in passages)
    return hashlib.sha256(content.encode()).hexdigest()[:12]


def _documents(dataset: Path) -> tuple[list[Passage], str]:
    """The documents a case set is asked about, and which version they are."""
    docs = dataset / "docs"
    if docs.is_dir():
        passages = read_all(docs)
        return passages, f"docs {_digest(passages)}"

    either = TypeAdapter[Corpus | PublicCorpus](Corpus | PublicCorpus)
    corpus = either.validate_json((dataset / "corpus.json").read_bytes())
    repo = Path(_git(dataset, "rev-parse", "--show-toplevel"))
    if isinstance(corpus, PublicCorpus):
        passages = load_public(corpus, repo)
        # Of the text, not the files: the program that reads them changes too.
        return passages, f"{corpus.manifest} {_digest(passages)}"
    return load_corpus(corpus, repo), f"{corpus.folder} at {corpus.commit[:12]}"


def _fail(message: str) -> typer.Exit:
    typer.secho(f"Error: {message}", fg="red", err=True)
    return typer.Exit(1)


def main(
    model: Annotated[list[str], typer.Option(help="Repeat to run more than one.")],
    dataset: Annotated[Path, typer.Option(exists=True, file_okay=False)] = Path("evals/repo-docs"),
    out: Path = Path("evals/results"),
    ollama_url: Annotated[str, typer.Option(envvar="OLLAMA_BASE_URL")] = DEFAULT_ADDRESS,
    passages_per_search: Annotated[int, typer.Option("--passages", min=1, max=50)] = MAX_PASSAGES,
    searches: Annotated[
        int, typer.Option(min=1, max=10, help="More than 1 lets the model search again.")
    ] = 1,
) -> None:
    """Ask every question in a case set, score the answers, and save a report per model."""
    try:
        address = ollama_address(ollama_url)
    except ValueError as exc:
        raise _fail(f"{exc}; check --ollama-url or OLLAMA_BASE_URL") from exc
    settings = Settings(passages=passages_per_search, searches=searches)
    cases_file = dataset / "cases.jsonl"
    cases = load_cases(cases_file)
    try:
        passages, version = _documents(dataset)
    except ValueError as exc:
        raise _fail(str(exc)) from exc
    if unknown := unknown_sources(cases, passages):
        raise _fail("sections that aren't in the documents:\n  " + "\n  ".join(unknown))
    search = KeywordSearch(passages)
    # Not the questions' folder: private questions are kept in another repository.
    code = code_version(Path(agent_platform.__file__).parent)

    async def run(name: str) -> Run:
        started = datetime.now(UTC)
        async with connect(address) as client:
            ollama = OllamaModel(client, name)
            details = await ollama.details()
            results: list[Result] = []
            for number, case in enumerate(cases, start=1):
                result = await run_case(case, search, ollama, settings)
                results.append(result)
                mark = "pass" if passed(result) else "FAIL"
                typer.echo(f"{number:3}/{len(cases)} {mark} {result.seconds:5.1f} s  {case.id}")
        return Run(
            started=started,
            model=name,
            model_digest=details.digest,
            server_version=details.server_version,
            options={setting.name: setting.value for setting in details.settings},
            prompt_version=PROMPT_VERSION,
            search_version=SEARCH_VERSION if searches > 1 else None,
            settings=settings,
            code=code,
            corpus=version,
            cases_digest=hashlib.sha256(cases_file.read_bytes()).hexdigest()[:12],
            results=tuple(results),
        )

    summary: list[str] = []
    out.mkdir(parents=True, exist_ok=True)
    for name in model:
        typer.echo(f"\n{name}")
        try:
            finished = asyncio.run(run(name))
        except ModelError as exc:
            raise _fail(str(exc)) from exc
        stem = f"{finished.started:%Y%m%dT%H%M%SZ}_{dataset.name}_{re.sub(r'[^\w.-]', '-', name)}"
        if settings != Settings():
            stem += f"_p{settings.passages}_s{settings.searches}"
        raw = finished.model_dump_json(indent=1) + "\n"
        (out / f"{stem}.json").write_text(raw, encoding="utf-8")
        (out / f"{stem}.md").write_text(report(finished), encoding="utf-8")
        score = rate(sum(map(passed, finished.results)), len(finished.results))
        summary.append(f"{name}: passed {score}\n  {out / stem}.md")
    typer.echo("\n" + "\n".join(summary))


if __name__ == "__main__":
    typer.run(main)
