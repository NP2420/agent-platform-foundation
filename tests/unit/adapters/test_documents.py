import hashlib
import os
from pathlib import Path

import pytest

from agent_platform.adapters import documents
from agent_platform.adapters.documents import Skipped, read_documents

LINKS_OUT = "it links to a file outside the folder"


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    """A chosen folder with one document, next to one that must never be read."""
    # The names start the same, which fools a check that only compares the start of a path.
    (tmp_path / "docs-private").mkdir()
    (tmp_path / "docs-private" / "secret.md").write_text("# Door\nThe code is 7741.\n")
    chosen = tmp_path / "docs"
    chosen.mkdir()
    (chosen / "pump.md").write_text("# Limits\nThe limit is 350 bar.\n")
    return chosen


def texts(folder: Path) -> list[str]:
    return [passage.text for passage in read_documents(folder).passages]


def test_documents_in_the_folder_are_read(folder: Path) -> None:
    (folder / "more").mkdir()
    (folder / "more" / "oil.md").write_bytes(b"\xef\xbb\xbf# Oil\r\n\r\nUse ISO 46.\r\n")
    found = read_documents(folder)

    assert [(p.file, p.heading, p.text) for p in found.passages] == [
        ("more/oil.md", "Oil", "Use ISO 46."),
        ("pump.md", "Limits", "The limit is 350 bar."),
    ]
    assert found.skipped == ()


@pytest.mark.parametrize("target", ["../docs-private/secret.md", "/etc/hostname"])
def test_a_link_out_of_the_folder_is_refused(folder: Path, target: str) -> None:
    (folder / "link.md").symlink_to(target)
    found = read_documents(folder)

    assert [p.file for p in found.passages] == ["pump.md"]
    assert found.skipped == (Skipped(file="link.md", why=LINKS_OUT),)


def test_a_folder_that_links_out_is_not_searched(folder: Path) -> None:
    (folder / "more").symlink_to("../docs-private")

    assert texts(folder) == ["The limit is 350 bar."]


def test_a_link_that_stays_inside_is_read(folder: Path) -> None:
    (folder / "again.md").symlink_to("pump.md")

    assert texts(folder) == ["The limit is 350 bar."] * 2


def test_the_chosen_folder_may_be_a_link_itself(folder: Path) -> None:
    chosen = folder.parent / "shortcut"
    chosen.symlink_to(folder)

    assert texts(chosen) == ["The limit is 350 bar."]


@pytest.mark.parametrize("moment", ["before", "after"])
def test_swapping_a_file_for_a_link_as_it_is_opened_does_not_help(
    folder: Path, monkeypatch: pytest.MonkeyPatch, moment: str
) -> None:
    swapped = folder / "swap.md"
    swapped.write_text("# Harmless\nNothing to see.\n")
    really_open = os.open

    def link(target: str) -> None:
        swapped.unlink()
        swapped.symlink_to(target)

    def open_and_swap(path: Path, flags: int) -> int:
        if path != swapped:
            return really_open(path, flags)
        link("../docs-private/secret.md")
        opened = really_open(path, flags)
        if moment == "after":
            # Harmless again by the time anyone looks.
            link("pump.md")
        return opened

    monkeypatch.setattr(documents.os, "open", open_and_swap)
    found = read_documents(folder)

    assert [p.file for p in found.passages] == ["pump.md"]
    assert found.skipped == (Skipped(file="swap.md", why=LINKS_OUT),)


@pytest.mark.parametrize("target", [".env", ".git/config", "../docs/.env"])
def test_a_link_to_a_hidden_file_is_refused(folder: Path, target: str) -> None:
    (folder / ".git").mkdir()
    for name in (".env", ".git/config"):
        (folder / name).write_text("password=7741\n")
    (folder / "link.md").symlink_to(target)

    assert read_documents(folder).skipped == (
        Skipped(file="link.md", why="it links to a hidden file"),
    )


def test_a_pipe_that_replaces_a_file_does_not_hang_the_search(
    folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    os.mkfifo(folder / "pipe.md")

    def yes(_: Path) -> bool:
        return True

    monkeypatch.setattr(Path, "is_file", yes)

    assert read_documents(folder).skipped == (
        Skipped(file="pipe.md", why="it isn't an ordinary file"),
    )


def test_a_folder_that_vanishes_holds_no_documents(folder: Path) -> None:
    assert read_documents(folder / "gone").passages == ()


def test_old_line_breaks_are_understood(folder: Path) -> None:
    (folder / "pump.md").write_bytes(b"# Limits\r**Status:** Accepted\rThe limit is 350 bar.\r")
    [passage] = read_documents(folder).passages

    assert (passage.heading, passage.status) == ("Limits", "Accepted")


def test_a_passage_has_the_hash_of_the_file_it_came_from(folder: Path) -> None:
    source = b"\xef\xbb\xbf# One\r\nFirst.\r\n# Two\r\nSecond.\r\n"
    (folder / "pump.md").write_bytes(source)
    (folder / "same-text.md").write_bytes(b"# One\nFirst.\n# Two\nSecond.\n")
    first, second, *others = read_documents(folder).passages

    # Of the file as it is on disk, so anyone can check it with sha256sum.
    assert first.content_hash == second.content_hash == hashlib.sha256(source).hexdigest()
    assert first.content_hash not in {passage.content_hash for passage in others}


def test_a_huge_file_is_skipped(folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(documents, "MAX_BYTES", 1_000_000)
    (folder / "fits.md").write_bytes(b"x" * 1_000_000)
    (folder / "huge.md").write_bytes(b"x" * 1_000_001)

    assert read_documents(folder).skipped == (Skipped(file="huge.md", why="it's larger than 1 MB"),)


def test_things_that_are_not_documents_are_passed_over(folder: Path) -> None:
    (folder / "folder.md").mkdir()
    # Opening a pipe would wait for ever.
    os.mkfifo(folder / "pipe.md")
    (folder / ".git").mkdir()
    (folder / ".git" / "notes.md").write_text("# Hidden\nNot yours.\n")

    assert read_documents(folder).skipped == ()
    assert texts(folder) == ["The limit is 350 bar."]
