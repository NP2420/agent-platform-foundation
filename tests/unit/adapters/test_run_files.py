import os
import stat
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fakes import SequentialIds
from pydantic import TypeAdapter

from agent_platform.adapters.run_files import CONTENT_LIFETIME, RunFiles, delete_old_content
from agent_platform.application.ports import RunContent
from agent_platform.domain.events import Event, RunAccepted, RunStarted
from agent_platform.domain.ids import EventId, RunId

EVENT: TypeAdapter[Event] = TypeAdapter(Event)
NOW = datetime(2026, 12, 27, tzinfo=UTC)

_ids = SequentialIds()
RUN = RunId(_ids.new_id())
ACCEPTED = RunAccepted(event_id=EventId(_ids.new_id()), run_id=RUN, seq=1, recorded_at=NOW)
STARTED = RunStarted(event_id=EventId(_ids.new_id()), run_id=RUN, seq=2, recorded_at=NOW)
CONTENT = RunContent(run_id=RUN, question="Qu'est-ce que l'été ?\nLigne deux")


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    return tmp_path / "new" / "runs"


def test_each_event_is_on_disk_as_soon_as_it_is_added(folder: Path) -> None:
    files = RunFiles(folder)
    file = folder / f"{RUN}.events.jsonl"

    files.add_event(ACCEPTED)
    assert [EVENT.validate_json(line) for line in file.read_bytes().splitlines()] == [ACCEPTED]
    files.add_event(STARTED)
    assert [EVENT.validate_json(line) for line in file.read_bytes().splitlines()] == [
        ACCEPTED,
        STARTED,
    ]


def test_saving_content_again_replaces_it(folder: Path) -> None:
    files = RunFiles(folder)
    files.save_content(CONTENT)
    files.save_content(RunContent(run_id=RUN, question="shorter"))

    saved = (folder / f"{RUN}.content.json").read_bytes()
    assert RunContent.model_validate_json(saved).question == "shorter"


def test_accents_and_line_breaks_come_back_the_same(folder: Path) -> None:
    RunFiles(folder).save_content(CONTENT)

    saved = (folder / f"{RUN}.content.json").read_bytes()
    assert RunContent.model_validate_json(saved) == CONTENT


def test_git_never_sees_the_files_in_any_project(tmp_path: Path) -> None:
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)  # noqa: S607
    RunFiles(tmp_path / "runs").save_content(CONTENT)
    status = ["git", "status", "--porcelain", "--untracked-files=all"]
    seen = subprocess.run(status, cwd=tmp_path, check=True, capture_output=True)  # noqa: S603

    assert (tmp_path / "runs" / f"{RUN}.content.json").exists()
    assert seen.stdout == b""


def test_only_the_owner_can_open_a_new_folder(folder: Path) -> None:
    RunFiles(folder).add_event(ACCEPTED)

    assert stat.S_IMODE(folder.stat().st_mode) == 0o700


def test_a_failed_write_is_reported_and_nothing_more_is_saved(folder: Path) -> None:
    files = RunFiles(folder)
    files.add_event(ACCEPTED)
    file = folder / f"{RUN}.events.jsonl"
    before = file.read_bytes()
    # A folder in the way, so this write fails whoever runs the test.
    (folder / f"{RUN}.content.json").mkdir()

    files.save_content(CONTENT)
    assert files.problem == "Is a directory"
    files.add_event(STARTED)
    assert file.read_bytes() == before


def test_old_content_is_deleted_and_events_stay(folder: Path) -> None:
    files = RunFiles(folder)
    files.add_event(ACCEPTED)
    files.save_content(CONTENT)
    old, fresh = (folder / f"{name}.content.json" for name in ("old", "fresh"))
    other = folder / "notes.txt"
    for file, age in (
        (old, CONTENT_LIFETIME + timedelta(seconds=1)),
        (fresh, CONTENT_LIFETIME - timedelta(seconds=1)),
        (other, CONTENT_LIFETIME * 2),
        (folder / f"{RUN}.events.jsonl", CONTENT_LIFETIME * 2),
        (folder / f"{RUN}.content.json", CONTENT_LIFETIME * 2),
    ):
        file.touch()
        saved_at = (NOW - age).timestamp()
        os.utime(file, times=(saved_at, saved_at))

    delete_old_content(folder, NOW)

    kept = {file.name for file in folder.iterdir()}
    assert kept == {".gitignore", "fresh.content.json", "notes.txt", f"{RUN}.events.jsonl"}


def test_there_may_be_nothing_to_delete_yet(folder: Path) -> None:
    delete_old_content(folder, NOW)

    assert not folder.exists()
