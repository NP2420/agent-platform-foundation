"""Reads the documents in the folder a person chose, and nothing outside it."""

import hashlib
import os
import re
import stat
from collections.abc import Iterator
from pathlib import Path

from pydantic import ValidationError

from agent_platform.adapters.page_reader import UnreadablePagesError, draw_page, read_pages
from agent_platform.domain.base import DomainModel
from agent_platform.domain.passages import Passage
from agent_platform.retrieval.markdown import split_markdown
from agent_platform.retrieval.pages import split_pages

# Far more than any document needs, and little enough to hold in memory.
MAX_BYTES = 10_000_000
# Slides are mostly pictures.
MAX_PAGED_BYTES = 100_000_000
# The files that have pages, and the program that reads each kind.
_PAGED = {
    ".pdf": "agent_platform.adapters.pdf",
    ".pptx": "agent_platform.adapters.powerpoint",
}
# Names that end in words for passwords or keys. Hidden files and other file types are never read at
# all, which already covers .env, SSH keys, and exported password files. Only the end of a name
# counts, so notes on "Passwords and authentication" are still read.
_SECRET = re.compile(
    r"\b(?:passwords?|passcodes?|passphrases?|credentials?|(?:api|access|private|secret|ssh) ?keys?"
    r"|(?:app|client) ?secrets?|(?:backup|recovery) ?codes?|(?:recovery|seed) ?phrases?)"
    r"(?: (?:backup|copy|export|list|old|new|final|pem|v))?$"
    r"|^secrets?$"
    # 1Password puts an account code after these words.
    r"|\bemergency kit\b"
)
# The characters that show nothing (Unicode's Default_Ignorable_Code_Point). A model reads them, so
# they can hide instructions from a person. Two stay: U+200C and U+200D join letters in Persian and
# Indian languages.
_INVISIBLE = re.compile(
    "[\\u00ad\\u034f\\u061c\\u115f\\u1160\\u17b4\\u17b5\\u180b-\\u180f\\u200b\\u200e\\u200f\\u202a-\\u202e"
    "\\u2060-\\u206f\\u3164\\ufe00-\\ufe0f\\ufeff\\uffa0\\ufff0-\\ufff8\\U0001bca0-\\U0001bca3"
    "\\U0001d173-\\U0001d17a\\U000e0000-\\U000e0fff]"
)
HIDDEN_IN_NAME = "its name has characters that nobody can see; rename it"
NAME_SUGGESTS_SECRETS = "its name suggests passwords or keys; rename it if it's safe to read"


class Skipped(DomainModel):
    file: str
    why: str


class Blank(DomainModel):
    """The pages of a file that gave no text: usually pictures, sometimes damaged."""

    file: str
    pages: tuple[int, ...]


class Documents(DomainModel):
    passages: tuple[Passage, ...]
    skipped: tuple[Skipped, ...]
    blank: tuple[Blank, ...] = ()


def _suggests_secrets(path: Path) -> bool:
    """Whether the name of the file, or of a folder it's in, suggests passwords or keys."""
    # "myAPIKeys_2024" is read as "my api keys".
    between = r"(?<=[a-z])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])|[\W\d_]+"
    names = (re.sub(between, " ", part).strip().lower() for part in path.with_suffix("").parts)
    return any(map(_SECRET.search, names))


class _NotAllowedError(Exception):
    """The message says why, in words a person can be shown."""


def _split(file: str, content: bytes) -> tuple[list[Passage], tuple[int, ...]]:
    """The passages in a file, and the numbers of its pages that have no text."""
    # The model is shown the name too. U+FE0F only gives an emoji its colour.
    if _INVISIBLE.search(file.replace("\ufe0f", "")):
        raise _NotAllowedError(HIDDEN_IN_NAME)
    content_hash = hashlib.sha256(content).hexdigest()
    if reader := _PAGED.get(Path(file).suffix.lower()):
        pages = [
            (_INVISIBLE.sub("", heading), _INVISIBLE.sub("", text))
            for heading, text in read_pages(content, reader)
        ]
        if not pages:
            raise _NotAllowedError("it has no pages")
        blank = tuple(number for number, (_, text) in enumerate(pages, start=1) if not text.strip())
        if len(blank) == len(pages):
            raise _NotAllowedError("it has no text, so its pages are probably pictures")
        return split_pages(file, pages, content_hash), blank
    # Every kind of line break, the way opening it as text would.
    text = content.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
    return split_markdown(file, _INVISIBLE.sub("", text), content_hash), ()


def _files(folder: Path) -> Iterator[Path]:
    for path in sorted(folder.rglob("*")):
        # Hidden folders such as .venv and .git hold other people's documents. PowerPoint keeps a
        # "~$" file beside each one that is open.
        hidden = any(part.startswith((".", "~$")) for part in path.relative_to(folder).parts)
        if path.suffix.lower() in {".md", *_PAGED} and not hidden and path.is_file():
            yield path


def read_documents(folder: Path, inside: Path | None = None) -> Documents:
    """Every passage in the folder, and the files that couldn't be used.

    Only files that really are in `inside` are read: the folder itself, unless it was checked
    earlier. A link that has replaced it since then leads somewhere else.
    """
    try:
        inside = inside or real_folder(folder)
    except OSError:
        # It's gone, or its files can't be listed.
        return Documents(passages=(), skipped=())
    passages: list[Passage] = []
    skipped: list[Skipped] = []
    without_text: list[Blank] = []
    for path in _files(folder):
        name = path.relative_to(folder)
        try:
            found, blank = _split(name.as_posix(), _read(path, inside))
        except (_NotAllowedError, UnreadablePagesError) as exc:
            why = str(exc)
        except UnicodeDecodeError:
            why = "it isn't UTF-8 text"
        except OSError as exc:
            why = exc.strerror or "it can't be read"
        except ValidationError:
            why = "its name can't be used"
        else:
            passages += found
            if blank:
                without_text.append(Blank(file=name.as_posix(), pages=blank))
            continue
        skipped.append(Skipped(file=name.as_posix(), why=why))
    return Documents(passages=tuple(passages), skipped=tuple(skipped), blank=tuple(without_text))


def draw_source(folder: Path, passage: Passage) -> bytes | None:
    """A picture of the PDF page a passage came from.

    None if it isn't from a PDF, or if the file has changed, moved, or can't be read.
    """
    if passage.page is None or Path(passage.file).suffix.lower() != ".pdf":
        return None
    try:
        content = _read(folder / passage.file, real_folder(folder))
        if hashlib.sha256(content).hexdigest() != passage.content_hash:
            return None
        return draw_page(content, passage.page)
    except OSError, _NotAllowedError, UnreadablePagesError:
        return None


def passed_over(path: Path) -> bool:
    """Whether a folder at this path inside the chosen folder is never read."""
    hidden = any(part.startswith(".") for part in path.parts)
    return hidden or (path != Path() and _suggests_secrets(path))


def document_names(folder: Path) -> list[str]:
    """The documents that would be read, without opening them."""
    return [path.relative_to(folder).as_posix() for path in _files(folder)]


def real_folder(folder: Path) -> Path:
    """Where a folder really is. Raises OSError if it can't be opened."""
    opened = os.open(folder, os.O_RDONLY | os.O_DIRECTORY)
    try:
        # Not folder.resolve(): a Windows drive could spell the same folder in another case.
        return _location(opened)
    finally:
        os.close(opened)


def _location(opened: int) -> Path:
    """Where an open file or folder really is, with every link followed.

    Linux is asked about what is already open. A path checked before opening, or looked up again
    afterwards, could be swapped for a link in between.
    """
    return Path(f"/proc/self/fd/{opened}").readlink()


def _read(path: Path, inside: Path) -> bytes:
    # Without O_NONBLOCK, opening a pipe would wait for ever.
    with open(os.open(path, os.O_RDONLY | os.O_NONBLOCK), "rb") as file:
        if not stat.S_ISREG(os.fstat(file.fileno()).st_mode):
            raise _NotAllowedError("it isn't an ordinary file")
        real = _location(file.fileno())
        if not real.is_relative_to(inside):
            raise _NotAllowedError("it links to a file outside the folder")
        if any(part.startswith(".") for part in real.relative_to(inside).parts):
            raise _NotAllowedError("it links to a hidden file")
        if _suggests_secrets(real.relative_to(inside)):
            raise _NotAllowedError(NAME_SUGGESTS_SECRETS)
        if real.suffix.lower() != path.suffix.lower():
            raise _NotAllowedError("it links to a file of another type")
        limit = MAX_PAGED_BYTES if path.suffix.lower() in _PAGED else MAX_BYTES
        content = file.read(limit + 1)
    if len(content) > limit:
        raise _NotAllowedError(f"it's larger than {limit // 1_000_000} MB")
    return content
