"""The `agent` command: reads arguments, runs the pipeline, prints the result."""

import asyncio
import shutil
import sys
import textwrap
import unicodedata
from collections.abc import Sequence
from pathlib import Path
from typing import Annotated, NoReturn

import typer
from pydantic import TypeAdapter, ValidationError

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
from agent_platform.application.ports import NothingToSearchError, RunContent, RunError
from agent_platform.application.recording import RecordedModel, RunLog, record_run
from agent_platform.domain.answers import Answer, AnswerStatus
from agent_platform.domain.events import (
    BrokenHistoryError,
    Event,
    ModelCompleted,
    ModelName,
    ModelRequested,
    replay,
)
from agent_platform.domain.evidence import QuoteProblem
from agent_platform.domain.ids import InvalidIdError, parse_run_id
from agent_platform.domain.passages import Passage
from agent_platform.domain.runs import (
    Active,
    ErrorFailure,
    Failed,
    IllegalTransitionError,
    Lifecycle,
)
from agent_platform.domain.timings import timings
from agent_platform.models.ollama import DEFAULT_ADDRESS, OllamaModel, connect, ollama_address
from agent_platform.models.prompt import PROMPT_VERSION
from agent_platform.retrieval.markdown import load_markdown

app = typer.Typer(no_args_is_help=True)

# Search and the prompt are sized for a question, not a pasted document.
MAX_QUESTION = 2_000
RUNS = Path(".data/runs")
_PROBLEMS = {
    QuoteProblem.NOT_FOUND: "these words aren't in this passage",
    QuoteProblem.UNKNOWN_PASSAGE: "there is no passage with this number",
    QuoteProblem.EMPTY: "the quote is empty",
}
_DIRECTION_MARKS = frozenset("\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069")


@app.callback()
def main() -> None:
    """Answers questions about your documents, with quotes you can check."""


def _safe(text: str) -> str:
    """Removes control codes, which could move the cursor and hide the warning above."""
    return "".join(
        c
        for c in text
        if c == "\t"
        # Control codes, broken characters, and marks that reverse the reading direction.
        or (unicodedata.category(c) not in ("Cc", "Cs") and c not in _DIRECTION_MARKS)
    )


def _line(text: str) -> str:
    """A name from a file, kept to one line so it can't pass for our own output."""
    return _safe(" ".join(text.split()))


def _heading(text: str) -> None:
    typer.secho(f"\n{text}", fg="cyan", bold=True)


def _indented(text: str, by: int, first: str = "") -> None:
    """Prints one line of text to the right of the margin, wrapped to fit the terminal."""
    # Unwrapped when the output goes to a file or another program.
    columns = shutil.get_terminal_size(fallback=(sys.maxsize, 0)).columns
    by = min(by, columns // 2)
    # Chinese letters and many symbols fill two columns, and textwrap counts one.
    wide = sum(unicodedata.east_asian_width(c) in "WF" for c in text)
    width = by + max(columns - by - wide, (columns - by) // 2)
    typer.echo(
        textwrap.fill(
            text,
            width=width,
            initial_indent=first.ljust(by),
            subsequent_indent=" " * by,
            # Keeps a path, an address, or an option such as --no-save whole.
            break_on_hyphens=False,
        )
    )


def _print_theirs(text: str) -> None:
    """Prints a model's or a person's own words.

    In a terminal only our headings start at the margin, so nothing in here can pass for one.
    """
    for line in text.splitlines():
        words = _safe(line).expandtabs()
        own_indent = len(words) - len(words.lstrip(" "))
        _indented(words.lstrip(" "), by=2 + own_indent)


def _print_answer(answer: Answer) -> None:
    if answer.status is AnswerStatus.DECLINED:
        typer.echo("The documents don't answer this.")
        _print_theirs(answer.text)
        return

    if answer.status is AnswerStatus.UNVERIFIED:
        typer.secho(
            "UNVERIFIED: this answer isn't fully backed by quotes from the documents.",
            fg="yellow",
            bold=True,
        )
    _print_theirs(answer.text)
    if answer.quotes:
        _heading("QUOTES")
    for checked in answer.quotes:
        number = f"  [{checked.quote.passage}]"
        words = _line(f'"{checked.quote.text}"')
        if checked.problem is None:
            source = answer.passages[checked.quote.passage - 1]
            _indented(_line(f"{source.file} > {source.heading}"), by=6, first=number)
            _indented(words, by=6)
            if source.status:
                _indented(_line(f"Document status: {source.status}"), by=6)
        else:
            _indented(f"NOT VERIFIED: {_PROBLEMS[checked.problem]}", by=6, first=number)
            _indented(words, by=6)


def _print_run(events: Sequence[Event], state: Lifecycle, content: RunContent | None) -> None:
    answer = content.answer if content else None
    if content is None:
        typer.echo("The question and answer are no longer saved.")
    else:
        typer.secho("QUESTION", fg="cyan", bold=True)
        _print_theirs(content.question)
    if answer is not None:
        _heading("ANSWER")
        _print_answer(answer)

    if isinstance(state, Active):
        _heading("NOT FINISHED")
        typer.echo("It's still running, was cut short, or couldn't be fully saved.")
    elif isinstance(state, Failed) and isinstance(state.failure, ErrorFailure):
        _heading("FAILED")
        typer.echo(_line(state.failure.error.message))

    if answer is not None and answer.passages:
        _heading("PASSAGES THE MODEL WAS GIVEN")
        quoted = {checked.quote.passage for checked in answer.quotes if checked.problem is None}
        for number, passage in enumerate(answer.passages, start=1):
            mark = " (quoted)" if number in quoted else ""
            _indented(
                _line(f"{passage.file} > {passage.heading}{mark}"), by=6, first=f"  [{number}]"
            )
    _print_times(events)

    # The computer's own time zone, which WSL can have set differently from Windows.
    asked_at = events[0].recorded_at.astimezone()
    typer.echo(f"\nRun {events[0].run_id}, {asked_at:%Y-%m-%d %H:%M %Z}")


def _print_times(events: Sequence[Event]) -> None:
    took = timings(events)
    _heading("TIME")
    _print_time("search", took.search_ms)
    for event in events:
        if isinstance(event, ModelRequested) and took.model_ms is not None:
            _print_time("model", took.model_ms, _line(event.model))
        if isinstance(event, ModelCompleted):
            _print_time("  loading it", event.load_ms)
            _print_time("  reading the prompt", event.prompt_ms, _tokens(event.prompt_tokens))
            _print_time("  writing the answer", event.answer_ms, _tokens(event.answer_tokens))
    _print_time("total", took.total_ms)


def _print_time(name: str, ms: int | None, note: str = "") -> None:
    # The model server may leave a time out.
    if ms is not None:
        typer.echo(f"  {name:<20}{ms / 1_000:6.1f} s   {note}".rstrip())


def _tokens(count: int | None) -> str:
    return "" if count is None else f"{count:,} tokens"


def _load(folder: Path) -> list[Passage]:
    """Every passage in the folder. A file that can't be used is named on stderr.

    Raises NothingToSearchError if there are none.
    """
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
    if not passages:
        raise NothingToSearchError
    return passages


def _skipped(name: Path, why: str) -> None:
    _warn(f"Skipped {_line(name.as_posix())}: {why}.")


def _warn(text: str) -> None:
    typer.secho(text, fg="yellow", err=True)


def _fail(text: str) -> NoReturn:
    typer.secho(f"Error: {text}", fg="red", err=True)
    raise typer.Exit(1)


def _delete_old_content(clock: SystemClock) -> None:
    stuck = delete_old_content(RUNS, clock.now())
    if stuck:
        more = f" and {len(stuck) - 1} more" if len(stuck) > 1 else ""
        _warn(f"Couldn't delete an old question: {_line(str(stuck[0]))}{more}.")


@app.command()
def ask(
    question: str,
    docs: Annotated[
        Path, typer.Option(exists=True, file_okay=False, help="Folder of Markdown files.")
    ] = Path("docs"),
    model: Annotated[str, typer.Option(envvar="AGENT_MODEL")] = "qwen3:4b-q4_K_M",
    ollama_url: Annotated[str, typer.Option(envvar="OLLAMA_BASE_URL")] = DEFAULT_ADDRESS,
    save: Annotated[
        bool, typer.Option(help=f"Keep the question and answer in {RUNS} for 90 days.")
    ] = True,
) -> None:
    """Answer one question from the documents in a folder."""
    if not question.strip():
        raise typer.BadParameter("the question is empty")
    if len(question) > MAX_QUESTION:
        raise typer.BadParameter(f"keep the question to {MAX_QUESTION:,} characters")
    if any(unicodedata.category(c) == "Cs" for c in question):
        raise typer.BadParameter("the question has characters that aren't readable text")
    try:
        TypeAdapter(ModelName).validate_python(model)
    except ValidationError as exc:
        why = "a model's name can't be empty, very long, or unreadable"
        raise typer.BadParameter(why, param_hint="--model or AGENT_MODEL") from exc
    try:
        address = ollama_address(ollama_url)
    except ValueError as exc:
        hint = "--ollama-url or OLLAMA_BASE_URL"
        raise typer.BadParameter(str(exc), param_hint=hint) from exc

    clock = SystemClock()
    _delete_old_content(clock)
    files = RunFiles(RUNS) if save else NoRunFiles()
    log = RunLog(files, clock, Uuid7Factory())

    async def run() -> Answer:
        async with connect(address) as client:
            recorded = RecordedModel(OllamaModel(client, model), log, model, PROMPT_VERSION)
            return await record_run(question, lambda: _load(docs), recorded, log)

    try:
        answer = asyncio.run(run())
    except RunError as exc:
        _fail(str(exc))
    finally:
        if files.problem is not None:
            _warn(f"This run wasn't fully saved: {files.problem}.")
    _print_answer(answer)


@app.command()
def show(
    run_id: Annotated[str | None, typer.Argument(help="The newest run, if left out.")] = None,
) -> None:
    """Show a saved run: the question, the answer, what the model was given, and the times."""
    try:
        wanted = newest_run(RUNS) if run_id is None else parse_run_id(run_id)
    except InvalidIdError as exc:
        raise typer.BadParameter(f"a run's ID is the start of its file names in {RUNS}") from exc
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
