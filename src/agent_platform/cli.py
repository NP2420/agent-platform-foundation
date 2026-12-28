"""The `agent` command: reads arguments, runs the pipeline, prints the result."""

import asyncio
import unicodedata
from pathlib import Path
from typing import Annotated

import httpx
import typer
from pydantic import ValidationError

from agent_platform.adapters.run_files import NoRunFiles, RunFiles, delete_old_content
from agent_platform.adapters.system import SystemClock, Uuid7Factory
from agent_platform.application.ports import ModelError
from agent_platform.application.recording import RecordedModel, RunLog, record_run
from agent_platform.domain.answers import Answer, AnswerStatus
from agent_platform.domain.passages import Passage
from agent_platform.models.ollama import OllamaModel
from agent_platform.models.prompt import PROMPT_VERSION
from agent_platform.retrieval.markdown import load_markdown

app = typer.Typer(no_args_is_help=True)

# Search and the prompt are sized for a question, not a pasted document.
MAX_QUESTION = 2_000
MAX_MODEL_NAME = 200
RUNS = Path(".data/runs")
_DIRECTION_MARKS = frozenset("\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069")


@app.callback()
def main() -> None:
    """Answers questions about your documents, with quotes you can check."""


def _safe(text: str) -> str:
    """Removes control codes, which could move the cursor and hide the warning above."""
    return "".join(
        c
        for c in text
        if c in "\n\t"
        # Control codes, broken characters, and marks that reverse the reading direction.
        or (unicodedata.category(c) not in ("Cc", "Cs") and c not in _DIRECTION_MARKS)
    )


def _line(text: str) -> str:
    """A name from a file, kept to one line so it can't pass for our own output."""
    return " ".join(_safe(text).split())


def _show(answer: Answer) -> None:
    if answer.status is AnswerStatus.DECLINED:
        typer.echo("The documents don't answer this.")
        if answer.text:
            typer.echo(_safe(answer.text))
        return

    if answer.status is AnswerStatus.UNVERIFIED:
        typer.secho(
            "UNVERIFIED: this answer isn't fully backed by quotes from the documents.",
            fg="yellow",
            bold=True,
        )
    typer.echo(_safe(answer.text))
    for checked in answer.quotes:
        number = checked.quote.passage
        if checked.problem is None:
            source = answer.passages[number - 1]
            typer.echo(f"\n  {_line(f'{source.file} > {source.heading}')}")
            if source.status:
                typer.echo(f"  Document status: {_line(source.status)}")
            typer.echo(_safe(f'  "{checked.quote.text}"'))
        else:
            typer.echo(_safe(f'\n  {checked.problem} (passage {number})\n  "{checked.quote.text}"'))


def _load(folder: Path) -> list[Passage]:
    """Every passage in the folder. A file that can't be used is named on stderr."""
    passages: list[Passage] = []
    inside = folder.resolve()
    for file in sorted(folder.rglob("*.md")):
        name = file.relative_to(folder)
        # Hidden folders such as .venv and .git hold other people's documents.
        if not file.is_file() or any(part.startswith(".") for part in name.parts):
            continue
        if not file.resolve().is_relative_to(inside):
            _skipped(name, "it links to a file outside the folder")
            continue
        try:
            passages += load_markdown(folder, [file])
        except UnicodeDecodeError:
            _skipped(name, "it isn't UTF-8 text")
        except OSError as exc:
            _skipped(name, exc.strerror or "it can't be read")
        except ValidationError:
            _skipped(name, "its name can't be used")
    return passages


def _skipped(name: Path, why: str) -> None:
    _warn(f"Skipped {_line(name.as_posix())}: {why}.")


def _warn(text: str) -> None:
    typer.secho(text, fg="yellow", err=True)


def _delete_old_content(clock: SystemClock) -> None:
    try:
        delete_old_content(RUNS, clock.now())
    except OSError as exc:
        _warn(f"Couldn't delete old questions in {RUNS}: {exc.strerror}.")


@app.command()
def ask(
    question: str,
    docs: Annotated[
        Path, typer.Option(exists=True, file_okay=False, help="Folder of Markdown files.")
    ] = Path("docs"),
    model: Annotated[str, typer.Option(envvar="AGENT_MODEL")] = "qwen3:4b-q4_K_M",
    ollama_url: Annotated[str, typer.Option(envvar="OLLAMA_BASE_URL")] = "http://127.0.0.1:11434",
    save: Annotated[
        bool, typer.Option(help=f"Keep the question and answer in {RUNS} for 90 days.")
    ] = True,
) -> None:
    """Answer one question from the documents in a folder."""
    if len(question) > MAX_QUESTION:
        raise typer.BadParameter(f"keep the question to {MAX_QUESTION:,} characters")
    if any(unicodedata.category(c) == "Cs" for c in question):
        raise typer.BadParameter("the question has characters that aren't readable text")
    if not 0 < len(model) <= MAX_MODEL_NAME:
        raise typer.BadParameter(f"a model name has 1 to {MAX_MODEL_NAME} characters")

    clock = SystemClock()
    _delete_old_content(clock)
    files = RunFiles(RUNS) if save else NoRunFiles()
    log = RunLog(files, clock, Uuid7Factory())

    async def run() -> Answer:
        # The first call also loads the model into memory. Proxy settings are ignored, so
        # documents only ever go to the address given.
        async with httpx.AsyncClient(base_url=ollama_url, timeout=180, trust_env=False) as client:
            recorded = RecordedModel(OllamaModel(client, model), log, model, PROMPT_VERSION)
            return await record_run(question, lambda: _load(docs), recorded, log)

    try:
        answer = asyncio.run(run())
    except ModelError as exc:
        typer.secho(f"Error: {exc}", fg="red", err=True)
        raise typer.Exit(1) from exc
    finally:
        if files.problem is not None:
            _warn(f"This run wasn't fully saved: {files.problem}.")
    _show(answer)
