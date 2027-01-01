"""The `agent` command: reads arguments, runs the pipeline, prints the result."""

import asyncio
from pathlib import Path
from typing import Annotated

import httpx
import typer
from pydantic import TypeAdapter, ValidationError

from agent_platform.adapters.documents import Blank, read_documents
from agent_platform.adapters.run_files import (
    UnreadableRunError,
    delete_old_content,
    newest_run,
    read_content,
    read_events,
)
from agent_platform.adapters.system import SystemClock
from agent_platform.application.ports import NothingToSearchError, RunError
from agent_platform.asking import Asking, question_problem
from agent_platform.display import fail, one_line, print_answer, print_run, warn
from agent_platform.domain.events import BrokenHistoryError, ModelName, replay
from agent_platform.domain.ids import InvalidIdError, parse_run_id
from agent_platform.domain.runs import IllegalTransitionError
from agent_platform.models.ollama import DEFAULT_ADDRESS, ollama_address
from agent_platform.retrieval.ranking import KeywordSearch

app = typer.Typer(no_args_is_help=True)

RUNS = Path(".data/runs")


_Docs = Annotated[
    Path,
    typer.Option(
        exists=True, file_okay=False, help="Folder of Markdown, PDF, and PowerPoint files."
    ),
]
_Model = Annotated[str, typer.Option(envvar="AGENT_MODEL")]
_OllamaUrl = Annotated[str, typer.Option(envvar="OLLAMA_BASE_URL")]


@app.callback()
def main() -> None:
    """Answers questions about your documents, with quotes you can check."""


def _pages(blank: Blank) -> str:
    numbers = blank.pages
    kind = "slide" if blank.file.lower().endswith(".pptx") else "page"
    shown = ", ".join(map(str, numbers[:10]))
    more = f" and {len(numbers) - 10} more" if len(numbers) > 10 else ""
    return f"{kind}{'s' if len(numbers) > 1 else ''} {shown}{more}"


def _load(folder: Path) -> KeywordSearch:
    """Search over every document in the folder. A file that can't be used is named on stderr.

    Raises NothingToSearchError if they hold no text.
    """
    documents = read_documents(folder)
    for skipped in documents.skipped:
        warn(f"Skipped {one_line(skipped.file)}: {skipped.why}.")
    for blank in documents.blank:
        warn(f"No text on {_pages(blank)} of {one_line(blank.file)}: pictures, charts, or damaged.")
    if not documents.passages:
        raise NothingToSearchError
    return KeywordSearch(documents.passages)


def _checked_address(model: str, ollama_url: str) -> httpx.URL:
    """Ollama's address, once both options are known to be usable."""
    try:
        TypeAdapter(ModelName).validate_python(model)
    except ValidationError as exc:
        why = "a model's name can't be empty, very long, or unreadable"
        raise typer.BadParameter(why, param_hint="--model or AGENT_MODEL") from exc
    try:
        return ollama_address(ollama_url)
    except ValueError as exc:
        hint = "--ollama-url or OLLAMA_BASE_URL"
        raise typer.BadParameter(str(exc), param_hint=hint) from exc


def _delete_old_content(clock: SystemClock) -> None:
    stuck = delete_old_content(RUNS, clock.now())
    if stuck:
        more = f" and {len(stuck) - 1} more" if len(stuck) > 1 else ""
        warn(f"Couldn't delete an old question: {one_line(str(stuck[0]))}{more}.")


@app.command()
def ask(
    question: str,
    docs: _Docs = Path("docs"),
    model: _Model = "qwen3:4b-q4_K_M",
    ollama_url: _OllamaUrl = DEFAULT_ADDRESS,
    save: Annotated[
        bool, typer.Option(help=f"Keep the question and answer in {RUNS} for 90 days.")
    ] = True,
) -> None:
    """Answer one question from the documents in a folder."""
    if problem := question_problem(question):
        raise typer.BadParameter(problem)
    address = _checked_address(model, ollama_url)

    _delete_old_content(SystemClock())
    asking = Asking(RUNS if save else None)
    try:
        answer = asyncio.run(asking.ask(question, lambda: _load(docs), address, model))
    except RunError as exc:
        fail(str(exc))
    finally:
        if asking.not_saved is not None:
            warn(f"This run wasn't fully saved: {asking.not_saved}.")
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
