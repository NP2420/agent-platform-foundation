"""Reads the documents in the folder a person chose, and nothing outside it."""

import hashlib
import os
import re
import stat
from pathlib import Path

from pydantic import ValidationError

from agent_platform.domain.base import DomainModel
from agent_platform.domain.passages import Passage
from agent_platform.retrieval.markdown import split_markdown

# Far more than any document needs, and little enough to hold in memory.
MAX_BYTES = 10_000_000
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

NAME_SUGGESTS_SECRETS = "its name suggests passwords or keys; rename it if it's safe to read"


class Skipped(DomainModel):
    file: str
    why: str


class Documents(DomainModel):
    passages: tuple[Passage, ...]
    skipped: tuple[Skipped, ...]


def _suggests_secrets(path: Path) -> bool:
    """Whether the name of the file, or of a folder it's in, suggests passwords or keys."""
    # "myAPIKeys_2024" is read as "my api keys".
    between = r"(?<=[a-z])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])|[\W\d_]+"
    names = (re.sub(between, " ", part).strip().lower() for part in path.with_suffix("").parts)
    return any(map(_SECRET.search, names))


class _NotAllowedError(Exception):
    """The message says why, in words a person can be shown."""


def read_documents(folder: Path) -> Documents:
    """Every passage in the folder, and the files that couldn't be used."""
    try:
        opened = os.open(folder, os.O_RDONLY)
    except OSError:
        # It's gone, or its files can't be listed.
        return Documents(passages=(), skipped=())
    try:
        # Not folder.resolve(): a Windows drive could spell the same folder in another case.
        inside = _location(opened)
    finally:
        os.close(opened)
    passages: list[Passage] = []
    skipped: list[Skipped] = []
    for path in sorted(folder.rglob("*.md")):
        name = path.relative_to(folder)
        # Hidden folders such as .venv and .git hold other people's documents.
        if not path.is_file() or any(part.startswith(".") for part in name.parts):
            continue
        try:
            content = _read(path, inside)
            content_hash = hashlib.sha256(content).hexdigest()
            text = content.decode("utf-8-sig")
            # Every kind of line break, the way opening it as text would.
            text = text.replace("\r\n", "\n").replace("\r", "\n")
            passages += split_markdown(name.as_posix(), text, content_hash)
        except _NotAllowedError as exc:
            why = str(exc)
        except UnicodeDecodeError:
            why = "it isn't UTF-8 text"
        except OSError as exc:
            why = exc.strerror or "it can't be read"
        except ValidationError:
            why = "its name can't be used"
        else:
            continue
        skipped.append(Skipped(file=name.as_posix(), why=why))
    return Documents(passages=tuple(passages), skipped=tuple(skipped))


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
        content = file.read(MAX_BYTES + 1)
    if len(content) > MAX_BYTES:
        raise _NotAllowedError(f"it's larger than {MAX_BYTES // 1_000_000} MB")
    return content
