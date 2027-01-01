"""The folders a person has marked as public, kept in one file outside all of them."""

import os
from pathlib import Path

from pydantic import TypeAdapter, ValidationError

from agent_platform.adapters.documents import passed_over, real_folder
from agent_platform.adapters.run_files import replace_file

_FOLDERS = TypeAdapter(list[str])


class PublicFoldersError(Exception):
    """The message says what went wrong, in words a person can be shown."""


class PublicFolders:
    """A mark covers everything inside its folder, also what is added later.

    It isn't kept in the folder itself: a downloaded folder could then mark itself.
    """

    def __init__(self, file: Path) -> None:
        self._file = file

    def locate(self, folder: Path) -> Path:
        """Where a folder really is, with every link followed."""
        try:
            return real_folder(folder)
        except OSError as exc:
            raise PublicFoldersError(f"{folder} can't be opened: {exc.strerror}") from exc

    def covers(self, real: Path) -> bool:
        """Whether a mark covers this folder, given where it really is."""
        marked = self._read()
        # What is never read when the marked folder is chosen needs a mark of its own.
        return any(
            str(each) in marked and not passed_over(real.relative_to(each))
            for each in (real, *real.parents)
        )

    def add(self, real: Path) -> None:
        """Marks the folder that is really there, so show a person this path, not a link to it."""
        self._write(sorted({*self._read(), str(real)}))

    def remove(self, folder: Path) -> bool:
        """False if this folder itself wasn't marked. It may be gone by now."""
        marked = self._read()
        kept = [each for each in marked if not _same(Path(each), folder)]
        self._write(kept)
        return len(kept) < len(marked)

    def _read(self) -> list[str]:
        try:
            return _FOLDERS.validate_json(self._file.read_bytes())
        except FileNotFoundError:
            return []
        except OSError as exc:
            raise PublicFoldersError(f"{self._file} can't be read: {exc.strerror}") from exc
        except ValidationError as exc:
            raise PublicFoldersError(f"{self._file} is damaged; delete it and mark again") from exc

    def _write(self, folders: list[str]) -> None:
        try:
            self._file.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            replace_file(self._file, _FOLDERS.dump_json(folders, indent=1).decode() + "\n")
        except (OSError, ValueError) as exc:
            raise PublicFoldersError(f"{self._file} can't be changed") from exc


def _same(marked: Path, folder: Path) -> bool:
    # A Windows drive can spell the same folder in two ways.
    both_exist = marked.exists() and folder.exists()
    return marked.samefile(folder) if both_exist else str(marked) == os.path.abspath(folder)
