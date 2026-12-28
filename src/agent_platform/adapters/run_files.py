"""Keeps each run in two local files: its events, and its question and answer."""

from datetime import datetime, timedelta
from pathlib import Path
from uuid import UUID

from pydantic import TypeAdapter, ValidationError

from agent_platform.application.ports import RunContent
from agent_platform.domain.events import Event
from agent_platform.domain.ids import RunId

CONTENT_LIFETIME = timedelta(days=90)
_EVENT: TypeAdapter[Event] = TypeAdapter(Event)


class UnreadableRunError(Exception):
    """A saved file is damaged, or from a version with another format."""

    def __init__(self, file: Path) -> None:
        super().__init__(f"{file} is damaged, or was saved by another version of this program")


def _events_file(folder: Path, run_id: RunId) -> Path:
    return folder / f"{run_id}.events.jsonl"


def _content_file(folder: Path, run_id: RunId) -> Path:
    return folder / f"{run_id}.content.json"


class RunFiles:
    """Saves to a folder. If a write fails, it stops and says why, so the answer still arrives."""

    def __init__(self, folder: Path) -> None:
        self._folder = folder
        self.problem: str | None = None

    def add_event(self, event: Event) -> None:
        self._write(
            _events_file(self._folder, event.run_id), event.model_dump_json() + "\n", mode="a"
        )

    def save_content(self, content: RunContent) -> None:
        self._write(
            _content_file(self._folder, content.run_id), content.model_dump_json(indent=2) + "\n"
        )

    def _write(self, path: Path, text: str, mode: str = "w") -> None:
        # After one failure, later events would leave a gap in the history.
        if self.problem is not None:
            return
        try:
            self._prepare()
            with path.open(mode, encoding="utf-8", newline="\n") as file:
                file.write(text)
        except OSError as exc:
            self.problem = exc.strerror or "the files can't be written"

    def _prepare(self) -> None:
        # Private text is saved here, so only the owner gets in (Windows drives in WSL ignore
        # this), and Git ignores all of it whichever project the command is run from.
        self._folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        ignore = self._folder / ".gitignore"
        if not ignore.exists():
            ignore.write_text("*\n", encoding="utf-8")


class NoRunFiles:
    """Keeps nothing."""

    problem: str | None = None

    def add_event(self, event: Event) -> None:
        pass

    def save_content(self, content: RunContent) -> None:
        pass


def newest_run(folder: Path) -> RunId | None:
    files = folder.glob("*.events.jsonl")
    newest = max(files, key=lambda file: file.stat().st_mtime, default=None)
    return RunId(UUID(newest.name.partition(".")[0])) if newest else None


def read_events(folder: Path, run_id: RunId) -> list[Event]:
    """Raises FileNotFoundError if there is no such run."""
    file = _events_file(folder, run_id)
    try:
        return [_EVENT.validate_json(line) for line in file.read_bytes().splitlines()]
    except ValidationError as exc:
        raise UnreadableRunError(file) from exc


def read_content(folder: Path, run_id: RunId) -> RunContent | None:
    """None if it has been deleted, which happens to every question and answer in time."""
    file = _content_file(folder, run_id)
    try:
        return RunContent.model_validate_json(file.read_bytes())
    except FileNotFoundError:
        return None
    except ValidationError as exc:
        raise UnreadableRunError(file) from exc


def delete_old_content(folder: Path, now: datetime) -> None:
    """Deletes questions and answers past their lifetime. The events stay."""
    for file in folder.glob("*.content.json"):
        if file.stat().st_mtime < (now - CONTENT_LIFETIME).timestamp():
            file.unlink()
