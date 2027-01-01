import json
from pathlib import Path

import pytest

from agent_platform.adapters.public_folders import PublicFolders, PublicFoldersError


@pytest.fixture
def folders(tmp_path: Path) -> PublicFolders:
    return PublicFolders(tmp_path / "settings" / "public-folders.json")


@pytest.fixture
def slides(tmp_path: Path) -> Path:
    folder = tmp_path / "slides"
    (folder / "week-1").mkdir(parents=True)
    return folder


def test_a_mark_covers_what_is_inside_and_nothing_else(
    folders: PublicFolders, slides: Path
) -> None:
    assert not folders.covers(slides)
    folders.add(slides)

    assert folders.covers(slides)
    assert folders.covers(slides / "week-1")
    assert not folders.covers(slides.parent)
    assert not folders.covers(slides.with_name("slides-private"))


@pytest.mark.parametrize("name", [".hidden", "passwords", ".git/week-1", "secrets/week-1"])
def test_what_is_never_read_needs_a_mark_of_its_own(
    folders: PublicFolders, slides: Path, name: str
) -> None:
    folders.add(slides)
    assert not folders.covers(slides / name)

    folders.add(slides / name)
    assert folders.covers(slides / name)


def test_a_folder_is_found_through_links_and_relative_paths(
    folders: PublicFolders, slides: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (slides / "link").symlink_to(tmp_path)
    monkeypatch.chdir(slides / "week-1")

    assert folders.locate(slides / "link") == tmp_path
    assert folders.locate(Path("..")) == slides
    with pytest.raises(PublicFoldersError, match="can't be opened"):
        folders.locate(slides / "gone")


def test_a_mark_can_be_taken_away(folders: PublicFolders, slides: Path, tmp_path: Path) -> None:
    (tmp_path / "shortcut").symlink_to(slides)
    folders.add(slides)

    assert not folders.remove(slides / "week-1")
    assert folders.remove(tmp_path / "shortcut")
    assert not folders.covers(slides)
    assert not folders.remove(slides)


def test_a_mark_on_a_deleted_folder_can_be_taken_away(
    folders: PublicFolders, slides: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folders.add(slides / "week-1")
    (slides / "week-1").rmdir()
    monkeypatch.chdir(slides)

    assert folders.remove(Path("week-1"))


@pytest.mark.parametrize("text", ["", "{}", "[1]", '["/"'])
def test_a_damaged_list_makes_nothing_public(tmp_path: Path, slides: Path, text: str) -> None:
    file = tmp_path / "public-folders.json"
    file.write_text(text, encoding="utf-8")

    with pytest.raises(PublicFoldersError, match="damaged"):
        PublicFolders(file).covers(slides)


def test_a_list_that_cannot_be_opened_is_explained(tmp_path: Path) -> None:
    with pytest.raises(PublicFoldersError, match="can't be read"):
        PublicFolders(tmp_path).covers(tmp_path)


def test_a_name_that_cannot_be_saved_leaves_the_list_alone(tmp_path: Path, slides: Path) -> None:
    file = tmp_path / "public-folders.json"
    folders = PublicFolders(file)
    folders.add(slides)

    with pytest.raises(PublicFoldersError, match="can't be changed"):
        folders.add(slides / "\udcff")
    assert json.loads(file.read_bytes()) == [str(slides)]
