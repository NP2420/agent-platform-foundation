import json
import os
import stat
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fakes import SequentialIds
from pydantic import TypeAdapter

from agent_platform.adapters.run_files import (
    CONTENT_LIFETIME,
    Mark,
    RunFiles,
    delete_old_content,
    newest_run,
    read_content,
    read_events,
    save_mark,
)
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


def test_a_run_saved_before_passages_had_pages_can_still_be_read(folder: Path) -> None:
    passage = {"file": "a.md", "heading": "H", "status": None, "text": "350 bar."}
    answer = {"status": "declined", "text": "", "quotes": [], "passages": [passage]}
    saved = {"format_version": 1, "run_id": str(RUN), "question": "Q?", "answer": answer}
    folder.mkdir(parents=True)
    (folder / f"{RUN}.content.json").write_text(json.dumps(saved), encoding="utf-8")
    content = read_content(folder, RUN)

    assert content is not None
    assert content.answer is not None
    [kept] = content.answer.passages
    assert (kept.text, kept.page, kept.content_hash) == ("350 bar.", None, None)


def test_saving_content_again_replaces_it(folder: Path) -> None:
    files = RunFiles(folder)
    files.save_content(CONTENT)
    first = (folder / f"{RUN}.content.json").stat().st_ino
    files.save_content(RunContent(run_id=RUN, question="shorter"))

    saved = (folder / f"{RUN}.content.json").read_bytes()
    assert RunContent.model_validate_json(saved).question == "shorter"
    # A new file took its place. Written over, it could be left damaged.
    assert (folder / f"{RUN}.content.json").stat().st_ino != first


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


def test_a_full_disk_leaves_what_was_already_saved(folder: Path) -> None:
    files = RunFiles(folder)
    files.save_content(CONTENT)
    file = folder / f"{RUN}.content.json"
    unfinished = folder / f"{RUN}.content.json.tmp"
    # Linux's own stand-in for a full disk: every write to it fails with the real error.
    unfinished.symlink_to("/dev/full")

    files.save_content(RunContent(run_id=RUN, question="the answer would go here"))

    assert files.problem == "No space left on device"
    assert RunContent.model_validate_json(file.read_bytes()) == CONTENT
    assert sorted(folder.iterdir()) == [folder / ".gitignore", file]


def test_a_line_cut_off_by_a_full_disk_is_left_out(folder: Path) -> None:
    RunFiles(folder).add_event(ACCEPTED)
    with (folder / f"{RUN}.events.jsonl").open("a") as file:
        file.write('{"seq": 2, "ty')

    assert read_events(folder, RUN) == [ACCEPTED]


def make_old(*files: Path) -> None:
    long_ago = (NOW - CONTENT_LIFETIME * 2).timestamp()
    for file in files:
        os.utime(file, times=(long_ago, long_ago))


def test_the_newest_run_is_found_among_other_files(folder: Path) -> None:
    RunFiles(folder).add_event(ACCEPTED)
    make_old(folder / f"{RUN}.events.jsonl")
    # All of these are newer, and none of them is a run.
    (folder / f"copy of {RUN}.events.jsonl").touch()
    (folder / f"{RUN}.backup.events.jsonl").touch()
    (folder / "01a2ba62-b893-7051-882f-e4069bced10f.events.jsonl").mkdir()
    (folder / "gone.events.jsonl").symlink_to("nowhere")

    assert newest_run(folder) == RUN


def test_no_run_is_newest_when_there_are_none(folder: Path) -> None:
    folder.mkdir(parents=True)
    (folder / "notes.events.jsonl").touch()

    assert newest_run(folder) is None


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


def test_one_stuck_file_does_not_save_the_others(folder: Path) -> None:
    folder.mkdir(parents=True)
    # A folder can't be deleted like a file, so it stands in for one that won't go.
    stuck = folder / "b.content.json"
    stuck.mkdir()
    others = [folder / name for name in ("a.content.json", "c.content.json", "d.content.json.tmp")]
    for file in others:
        file.touch()
    make_old(stuck, *others)

    assert delete_old_content(folder, NOW) == [stuck]
    assert list(folder.iterdir()) == [stuck]


def test_there_may_be_nothing_to_delete_yet(folder: Path) -> None:
    assert delete_old_content(folder, NOW) == []
    assert not folder.exists()

    # A file that another run deletes first looks like this: it's listed, but not there.
    folder.mkdir(parents=True)
    (folder / "gone.content.json").symlink_to("nowhere")
    assert delete_old_content(folder, NOW) == []


def test_a_mark_is_kept_beside_its_run_and_deleted_with_it(folder: Path) -> None:
    mark = Mark(good=False, note="It's 351.")
    RunFiles(folder).save_content(CONTENT)

    assert save_mark(folder, RUN, Mark(good=True)) is None
    assert save_mark(folder, RUN, mark) is None
    file = folder / f"{RUN}.mark.json"
    assert Mark.model_validate_json(file.read_bytes()) == mark

    assert delete_old_content(folder, NOW) == []
    assert file.exists()

    # The mark itself is new.
    make_old(folder / f"{RUN}.content.json")
    assert delete_old_content(folder, NOW) == []
    assert not file.exists()


def test_a_run_that_was_not_saved_cannot_be_marked(folder: Path) -> None:
    RunFiles(folder).save_content(CONTENT)
    unknown = RunId(_ids.new_id())

    assert save_mark(folder, unknown, Mark(good=True)) is not None
    assert not list(folder.glob("*.mark.json*"))


def test_a_mark_that_cannot_be_written_says_why(folder: Path) -> None:
    RunFiles(folder).save_content(CONTENT)
    (folder / f"{RUN}.mark.json").mkdir()

    assert save_mark(folder, RUN, Mark(good=True)) == "Is a directory"
