"""Keeps each run in two local files: its events, and its question and answer."""

from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path
from typing import Annotated

from pydantic import Field, TypeAdapter, ValidationError

from agent_platform.application.ports import RunContent
from agent_platform.domain.base import DomainModel
from agent_platform.domain.events import Event
from agent_platform.domain.ids import InvalidIdError, RunId, parse_run_id

CONTENT_LIFETIME = timedelta(days=90)
_EVENT: TypeAdapter[Event] = TypeAdapter(Event)
_EVENTS = ".events.jsonl"


class UnreadableRunError(Exception):
    """A saved file can't be opened, is damaged, or is from a version with another format."""

    def __init__(self, file: Path, cause: OSError | ValidationError) -> None:
        why = "is damaged, or was saved by another version of this program"
        if isinstance(cause, OSError):
            why = f"can't be read: {cause.strerror}"
        super().__init__(f"{file} {why}")


def _events_file(folder: Path, run_id: RunId) -> Path:
    return folder / f"{run_id}{_EVENTS}"


def _content_file(folder: Path, run_id: RunId) -> Path:
    return folder / f"{run_id}.content.json"


class RunFiles:
    """Saves to a folder. If a write fails, it stops and says why, so the answer still arrives."""

    def __init__(self, folder: Path) -> None:
        self._folder = folder
        self.problem: str | None = None

    def add_event(self, event: Event) -> None:
        self._write(
            _events_file(self._folder, event.run_id), event.model_dump_json() + "\n", _append
        )

    def save_content(self, content: RunContent) -> None:
        path = _content_file(self._folder, content.run_id)
        self._write(path, content.model_dump_json(indent=2) + "\n", replace_file)

    def _write(self, path: Path, text: str, write: Callable[[Path, str], None]) -> None:
        # After one failure, later events would leave a gap in the history.
        if self.problem is not None:
            return
        try:
            self._prepare()
            write(path, text)
        except OSError as exc:
            self.problem = exc.strerror or "the files can't be written"

    def _prepare(self) -> None:
        # Private text is saved here, so only the owner gets in (Windows drives in WSL ignore
        # this), and Git ignores all of it whichever project the command is run from.
        self._folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        ignore = self._folder / ".gitignore"
        if not ignore.exists():
            replace_file(ignore, "*\n")


class Mark(DomainModel):
    """What the person thought of an answer. Bad ones become draft questions for the evals."""

    good: bool
    note: Annotated[str, Field(max_length=2_000)] = ""


def save_mark(folder: Path, run_id: RunId, mark: Mark) -> str | None:
    """Saves it beside the question and answer, over any earlier mark. The reason if it can't."""
    if not _content_file(folder, run_id).is_file():
        return "this question and answer are no longer saved"
    try:
        replace_file(folder / f"{run_id}.mark.json", mark.model_dump_json() + "\n")
    except OSError as exc:
        return exc.strerror or "the file can't be written"
    return None


def _append(path: Path, text: str) -> None:
    with path.open("a", encoding="utf-8", newline="\n") as file:
        file.write(text)


def replace_file(path: Path, text: str) -> None:
    """Swaps in a finished file. A full disk, or killing the program, can't damage the old one."""
    unfinished = path.with_name(f"{path.name}.tmp")
    try:
        unfinished.write_text(text, encoding="utf-8", newline="\n")
        unfinished.replace(path)
    finally:
        unfinished.unlink(missing_ok=True)


class NoRunFiles:
    """Keeps nothing."""

    problem: str | None = None

    def add_event(self, event: Event) -> None:
        pass

    def save_content(self, content: RunContent) -> None:
        pass


def newest_run(folder: Path) -> RunId | None:
    files = [file for file in folder.glob(f"*{_EVENTS}") if file.is_file()]
    for file in sorted(files, key=lambda file: file.stat().st_mtime, reverse=True):
        try:
            return parse_run_id(file.name.removesuffix(_EVENTS))
        except InvalidIdError:
            # Something else is in the folder, such as a copy someone made.
            continue
    return None


def read_events(folder: Path, run_id: RunId) -> list[Event]:
    """Raises FileNotFoundError if there is no such run."""
    file = _events_file(folder, run_id)
    try:
        lines = file.read_bytes().splitlines(keepends=True)
        # A last line with no end was cut off by a full disk. The run then shows as not finished.
        return [_EVENT.validate_json(line) for line in lines if line.endswith(b"\n")]
    except FileNotFoundError:
        raise
    except (OSError, ValidationError) as exc:
        raise UnreadableRunError(file, exc) from exc


def read_content(folder: Path, run_id: RunId) -> RunContent | None:
    """None if it has been deleted, which happens to every question and answer in time."""
    file = _content_file(folder, run_id)
    try:
        return RunContent.model_validate_json(file.read_bytes())
    except FileNotFoundError:
        return None
    except (OSError, ValidationError) as exc:
        raise UnreadableRunError(file, exc) from exc


def delete_old_content(folder: Path, now: datetime) -> list[Path]:
    """Deletes questions, answers, and marks past their lifetime, and returns any that wouldn't go.

    The events stay.
    """
    stuck: list[Path] = []
    # The last star finds an unfinished copy, which holds the same private text. Marks come last,
    # so one whose answer has just been deleted goes too, even if it was given later.
    for file in [*sorted(folder.glob("*.content.json*")), *sorted(folder.glob("*.mark.json*"))]:
        try:
            old = file.stat().st_mtime < (now - CONTENT_LIFETIME).timestamp()
            run, kind, *_ = file.name.split(".")
            alone = kind == "mark" and not file.with_name(f"{run}.content.json").exists()
            if old or alone:
                file.unlink()
        except FileNotFoundError:
            # Another run deleted it first.
            continue
        except OSError:
            stuck.append(file)
    return stuck
