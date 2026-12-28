"""The `agent` command: reads arguments, runs the pipeline, prints the result."""

import asyncio
import unicodedata
from collections.abc import Sequence
from pathlib import Path
from typing import Annotated, NoReturn
from uuid import UUID

import httpx
import typer
from pydantic import ValidationError

from agent_platform.adapters.run_files import (
    NoRunFiles,
    RunFiles,
    UnreadableRunError,
    delete_old_content,
    newest_run,
    read_content,
    read_events,
)
from agent_platform.adapters.system import SystemClock, Uuid7Factory
from agent_platform.application.ports import ModelError, RunContent
from agent_platform.application.recording import RecordedModel, RunLog, record_run
from agent_platform.domain.answers import Answer, AnswerStatus
from agent_platform.domain.events import (
    BrokenHistoryError,
    Event,
    ModelCompleted,
    ModelRequested,
    replay,
)
from agent_platform.domain.ids import RunId
from agent_platform.domain.passages import Passage
from agent_platform.domain.runs import (
    Active,
    ErrorFailure,
    Failed,
    IllegalTransitionError,
    Lifecycle,
)
from agent_platform.domain.timings import timings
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


def _print_answer(answer: Answer) -> None:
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


def _print_run(events: Sequence[Event], state: Lifecycle, content: RunContent | None) -> None:
    asked_at = events[0].recorded_at.astimezone()
    typer.echo(f"Run {events[0].run_id}, {asked_at:%Y-%m-%d %H:%M}")
    if content is None:
        typer.echo("The question and answer are no longer saved.")
    else:
        typer.echo(f"Question: {_safe(content.question)}\n")
        if content.answer is not None:
            _print_answer(content.answer)

    if isinstance(state, Active):
        typer.echo("Not finished: it's still running, or it was cut short.")
    elif isinstance(state, Failed) and isinstance(state.failure, ErrorFailure):
        typer.echo(f"Failed: {_line(state.failure.error.message)}")

    if content is not None and content.answer is not None and content.answer.passages:
        typer.echo("\nPassages the model was given:")
        for number, passage in enumerate(content.answer.passages, start=1):
            typer.echo(f"  {number}. {_line(f'{passage.file} > {passage.heading}')}")
    _print_times(events)


def _print_times(events: Sequence[Event]) -> None:
    took = timings(events)
    typer.echo(f"\nTime: {_seconds(took.total_ms)}")
    typer.echo(f"  {_seconds(took.search_ms)}  search")
    for event in events:
        if isinstance(event, ModelRequested) and took.model_ms is not None:
            typer.echo(f"  {_seconds(took.model_ms)}  model, {_line(event.model)}")
        if isinstance(event, ModelCompleted):
            # The server may leave any of these out.
            for name, ms, tokens in (
                ("loading it", event.load_ms, None),
                ("reading the prompt", event.prompt_ms, event.prompt_tokens),
                ("writing the answer", event.answer_ms, event.answer_tokens),
            ):
                if ms is not None:
                    count = "" if tokens is None else f", {tokens:,} tokens"
                    typer.echo(f"    {_seconds(ms)}  {name}{count}")


def _seconds(ms: int) -> str:
    return f"{ms / 1_000:5.1f} s"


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


def _fail(text: str) -> NoReturn:
    typer.secho(f"Error: {text}", fg="red", err=True)
    raise typer.Exit(1)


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
        _fail(str(exc))
    finally:
        if files.problem is not None:
            _warn(f"This run wasn't fully saved: {files.problem}.")
    _print_answer(answer)


@app.command()
def show(
    run_id: Annotated[UUID | None, typer.Argument(help="The newest run, if left out.")] = None,
) -> None:
    """Show a saved run: the question, the answer, what the model was given, and the times."""
    wanted = newest_run(RUNS) if run_id is None else RunId(run_id)
    if wanted is None:
        _fail(f"there are no saved runs in {RUNS}, which is looked for in the current folder")
    try:
        events = read_events(RUNS, wanted)
        state = replay(events)
        content = read_content(RUNS, wanted)
    except FileNotFoundError:
        _fail(f"there is no saved run {wanted} in {RUNS}")
    except (UnreadableRunError, BrokenHistoryError, IllegalTransitionError) as exc:
        _fail(str(exc))
    _print_run(events, state, content)
