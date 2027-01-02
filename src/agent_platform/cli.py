"""The `agent` command: reads arguments, runs the pipeline, prints the result."""

import asyncio
import errno
import os
import shlex
import socket
from contextlib import suppress
from functools import partial
from pathlib import Path
from typing import Annotated

import httpx
import typer
from pydantic import SecretStr, TypeAdapter, ValidationError

# Loaded when the page is opened: every other command would start about twice as slowly.
lazy import uvicorn

from agent_platform.adapters.documents import (
    Blank,
    document_names,
    draw_source,
    read_documents,
)
from agent_platform.adapters.public_folders import PublicFolders, PublicFoldersError
from agent_platform.adapters.run_files import (
    UnreadableRunError,
    delete_old_content,
    newest_run,
    read_content,
    read_events,
    save_mark,
)
from agent_platform.adapters.system import SystemClock
from agent_platform.application.ports import NothingToSearchError, RunError
from agent_platform.asking import Asking, question_problem
from agent_platform.display import fail, one_line, print_answer, print_run, warn
from agent_platform.domain.events import BrokenHistoryError, ModelName, replay
from agent_platform.domain.ids import InvalidIdError, RunId, parse_run_id
from agent_platform.domain.runs import IllegalTransitionError
from agent_platform.models.hosted import hosted_key
from agent_platform.models.ollama import DEFAULT_ADDRESS, is_this_computer, ollama_address
from agent_platform.retrieval.ranking import KeywordSearch
lazy from agent_platform.web.app import HOSTS, Reply, create_app

app = typer.Typer(no_args_is_help=True)

RUNS = Path(".data/runs")


def settings_folder() -> Path:
    # An empty or relative one would mean the current folder, which can be a downloaded one.
    chosen = Path(os.environ.get("XDG_CONFIG_HOME", ""))
    return (chosen if chosen.is_absolute() else Path.home() / ".config") / "agent-platform"


PUBLIC_FOLDERS = settings_folder() / "public-folders.json"
# Enough to recognise a folder by.
SHOWN_NAMES = 20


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


def _load(folder: Path, inside: Path | None = None) -> KeywordSearch:
    """Search over every document in the folder. A file that can't be used is named on stderr.

    Raises NothingToSearchError if they hold no text.
    """
    documents = read_documents(folder, inside)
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
        address = ollama_address(ollama_url)
    except ValueError as exc:
        hint = "--ollama-url or OLLAMA_BASE_URL"
        raise typer.BadParameter(str(exc), param_hint=hint) from exc
    if not is_this_computer(address):
        open_to_all = ", without encryption" if address.scheme == "http" else ""
        where = one_line(address.host)
        warn(f"Your question and passages will be sent to the Ollama at {where}{open_to_all}.")
    return address


def _hosted_key() -> SecretStr:
    # Not an option: the shell would save the key in its history.
    try:
        return hosted_key(os.environ.get("HOSTED_API_KEY", ""))
    except ValueError as exc:
        fail(f"--hosted needs your key in HOSTED_API_KEY: {exc}")


def _public_folder(folder: Path) -> Path:
    """Where the folder really is. Stops if nobody marked it as public."""
    folders = PublicFolders(PUBLIC_FOLDERS)
    try:
        real = folders.locate(folder)
        covered = folders.covers(real)
    except PublicFoldersError as exc:
        fail(one_line(str(exc)))
    if not covered:
        shown = one_line(str(real))
        command = one_line(shlex.join(["uv", "run", "agent", "public", str(real)]))
        fail(
            f"{shown} isn't marked as public, so nothing was read or sent. "
            f"If everything in it is public, run: {command}"
        )
    return real


def _delete_old_content(clock: SystemClock) -> None:
    stuck = delete_old_content(RUNS, clock.now())
    if stuck:
        more = f" and {len(stuck) - 1} more" if len(stuck) > 1 else ""
        warn(f"Couldn't delete an old question: {one_line(str(stuck[0]))}{more}.")


@app.command()
def ask(
    context: typer.Context,
    question: str,
    docs: _Docs = Path("docs"),
    model: _Model = "qwen3:4b-q4_K_M",
    ollama_url: _OllamaUrl = DEFAULT_ADDRESS,
    save: Annotated[
        bool, typer.Option(help=f"Keep the question and answer in {RUNS} for 90 days.")
    ] = True,
    hosted: Annotated[
        bool,
        typer.Option(
            "--hosted",
            help="Use the bigger model at Purdue. Sends your question and the passages there, so "
            "it needs a folder marked with `agent public`.",
        ),
    ] = False,
) -> None:
    """Answer one question from the documents in a folder."""
    if problem := question_problem(question):
        raise typer.BadParameter(problem)
    asking = Asking(RUNS if save else None)
    if hosted:
        sources = map(context.get_parameter_source, ("model", "ollama_url"))
        # Settings for the local model may stay in the environment.
        if any(source is not None and source.name == "COMMANDLINE" for source in sources):
            raise typer.BadParameter("--hosted can't be used with --model or --ollama-url")
        folder, key = _public_folder(docs), _hosted_key()
        ask_it = partial(asking.ask_hosted, question, lambda: _load(folder, inside=folder), key)
    else:
        address = _checked_address(model, ollama_url)
        ask_it = partial(asking.ask, question, lambda: _load(docs), address, model)

    _delete_old_content(SystemClock())
    try:
        answer = asyncio.run(ask_it())
    except RunError as exc:
        fail(str(exc))
    finally:
        if asking.not_saved is not None:
            warn(f"This run wasn't fully saved: {asking.not_saved}.")
    print_answer(answer)


def _listen(port: int) -> socket.socket:
    """Takes the port, on this computer only. Anyone who can reach the page can read the documents,
    so the address is never an option.
    """
    try:
        return socket.create_server((HOSTS[0], port))
    except OSError as exc:
        taken = exc.errno == errno.EADDRINUSE
        why = "is already in use" if taken else f"can't be used: {exc.strerror}"
        fail(f"port {port} {why}; choose another with --port")


@app.command()
def web(
    docs: _Docs = Path("docs"),
    model: _Model = "qwen3:4b-q4_K_M",
    ollama_url: _OllamaUrl = DEFAULT_ADDRESS,
    port: Annotated[int, typer.Option(min=1024, max=65_535)] = 8000,
) -> None:
    """Ask questions in the browser, on this computer only. The documents are read once."""
    address = _checked_address(model, ollama_url)
    _delete_old_content(SystemClock())
    try:
        search = _load(docs)
    except NothingToSearchError as exc:
        fail(str(exc))
    listening = _listen(port)

    async def answer(question: str) -> Reply:
        asking = Asking(RUNS)
        answered = await asking.ask(question, lambda: search, address, model)
        return Reply(run_id=asking.run_id, answer=answered, not_saved=asking.not_saved)

    def picture(run_id: RunId, number: int) -> bytes | None:
        try:
            content = read_content(RUNS, run_id)
        except UnreadableRunError:
            return None
        passages = content.answer.passages if content and content.answer else ()
        if not 1 <= number <= len(passages):
            return None
        return draw_source(docs, passages[number - 1])

    # Not "localhost", which another program can have taken for IPv6.
    typer.echo(f"Open http://{HOSTS[0]}:{port} in your browser. Ctrl+C stops it.")
    config = uvicorn.Config(
        create_app(answer, picture, partial(save_mark, RUNS)),
        log_level="error",
        # Ctrl+C gives an answer that is still being written three seconds.
        timeout_graceful_shutdown=3,
    )
    with suppress(KeyboardInterrupt), listening:
        uvicorn.Server(config).run(sockets=[listening])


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


@app.command()
def public(
    folder: Path,
    remove: Annotated[bool, typer.Option("--remove", help="Take the mark away again.")] = False,
) -> None:
    """Mark a folder as public, so its text may be sent to a hosted model."""
    folders = PublicFolders(PUBLIC_FOLDERS)
    try:
        if remove:
            _unmark(folders, folder)
            return
        # Found once, so the folder that is shown is the one that is marked.
        real = folders.locate(folder)
        shown = one_line(str(real))
        if folders.covers(real):
            typer.echo(f"{shown} is already marked as public.")
            return
        if not _agreed(real, shown):
            typer.echo("Nothing was marked.")
            raise typer.Exit(1)
        folders.add(real)
    except PublicFoldersError as exc:
        fail(one_line(str(exc)))
    typer.echo(f"{shown} is marked as public. To undo it, add --remove.")


def _unmark(folders: PublicFolders, folder: Path) -> None:
    shown = one_line(str(folder))
    if not folders.remove(folder):
        fail(f"{shown} isn't marked itself")
    covered = folder.exists() and folders.covers(folders.locate(folder))
    still = " It's still inside another marked folder." if covered else ""
    typer.echo(f"{shown} is no longer marked.{still}")


def _agreed(real: Path, shown: str) -> bool:
    names = document_names(real)
    if not names:
        fail(f"found no .md, .pdf, or .pptx files in {shown}")
    typer.echo(f"{shown} holds {len(names)} document{'s' if len(names) > 1 else ''}:")
    for name in names[:SHOWN_NAMES]:
        typer.echo(f"  {one_line(name)}")
    if len(names) > SHOWN_NAMES:
        typer.echo(f"  and {len(names) - SHOWN_NAMES} more")
    typer.echo(
        "Once it's marked, text from this folder can be sent to a hosted model. That includes "
        "anything you add to it later."
    )
    return typer.confirm("Is everything in it public?")
