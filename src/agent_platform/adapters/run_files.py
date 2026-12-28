"""Keeps each run in two local files: its events, and its question and answer."""

from datetime import datetime, timedelta
from pathlib import Path

from agent_platform.application.ports import RunContent
from agent_platform.domain.events import Event

CONTENT_LIFETIME = timedelta(days=90)


class RunFiles:
    """Saves to a folder. If a write fails, it stops and says why, so the answer still arrives."""

    def __init__(self, folder: Path) -> None:
        self._folder = folder
        self.problem: str | None = None

    def add_event(self, event: Event) -> None:
        self._write(f"{event.run_id}.events.jsonl", event.model_dump_json() + "\n", mode="a")

    def save_content(self, content: RunContent) -> None:
        self._write(f"{content.run_id}.content.json", content.model_dump_json(indent=2) + "\n")

    def _write(self, name: str, text: str, mode: str = "w") -> None:
        # After one failure, later events would leave a gap in the history.
        if self.problem is not None:
            return
        try:
            self._prepare()
            with (self._folder / name).open(mode, encoding="utf-8", newline="\n") as file:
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


def delete_old_content(folder: Path, now: datetime) -> None:
    """Deletes questions and answers past their lifetime. The events stay."""
    for file in folder.glob("*.content.json"):
        if file.stat().st_mtime < (now - CONTENT_LIFETIME).timestamp():
            file.unlink()
