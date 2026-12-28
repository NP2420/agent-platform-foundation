"""The `agent` command: reads arguments, runs the pipeline, prints the result."""

import asyncio
import unicodedata
from pathlib import Path
from typing import Annotated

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
from agent_platform.application.ports import NothingToSearchError, RunError
from agent_platform.application.recording import RecordedModel, RunLog, record_run
from agent_platform.display import fail, one_line, print_answer, print_run, warn
from agent_platform.domain.answers import Answer
from agent_platform.domain.events import BrokenHistoryError, ModelName, replay
from agent_platform.domain.ids import InvalidIdError, parse_run_id
from agent_platform.domain.passages import Passage
from agent_platform.domain.runs import IllegalTransitionError
from agent_platform.models.ollama import DEFAULT_ADDRESS, OllamaModel, connect, ollama_address
from agent_platform.models.prompt import PROMPT_VERSION
from agent_platform.retrieval.markdown import load_markdown

app = typer.Typer(no_args_is_help=True)

# Search and the prompt are sized for a question, not a pasted document.
MAX_QUESTION = 2_000
RUNS = Path(".data/runs")


@app.callback()
def main() -> None:
    """Answers questions about your documents, with quotes you can check."""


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
    warn(f"Skipped {one_line(name.as_posix())}: {why}.")


def _delete_old_content(clock: SystemClock) -> None:
    stuck = delete_old_content(RUNS, clock.now())
    if stuck:
        more = f" and {len(stuck) - 1} more" if len(stuck) > 1 else ""
        warn(f"Couldn't delete an old question: {one_line(str(stuck[0]))}{more}.")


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
        fail(str(exc))
    finally:
        if files.problem is not None:
            warn(f"This run wasn't fully saved: {files.problem}.")
    print_answer(answer)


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
        fail(f"there are no saved runs in {RUNS}, which is looked for in the current folder")
    try:
        events = read_events(RUNS, wanted)
        state = replay(events)
        content = read_content(RUNS, wanted)
    except FileNotFoundError:
        fail(f"there is no saved run {wanted} in {RUNS}")
    except (UnreadableRunError, BrokenHistoryError, IllegalTransitionError) as exc:
        fail(str(exc))
    print_run(events, state, content)
