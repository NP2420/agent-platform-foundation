"""Runs the reading of one file in a process of its own.

A damaged or hostile file can crash, hang, or exhaust the library that reads it. Here that ends
only this process, and the program carries on. It isn't a sandbox: a file made to take over the
library could still do whatever the person running it can.
"""

import json
import resource
import sys
from collections.abc import Callable, Sequence

MAX_MEMORY = 1_000_000_000
# Far more than any document holds. A small file can unpack to far more than this.
MAX_CHARACTERS = 10_000_000
# An exit code of our own. Any other but 0 means that the file couldn't be read.
LOCKED = 10


class LockedError(Exception):
    """The file needs a password."""


def set_limits() -> None:
    resource.setrlimit(resource.RLIMIT_AS, (MAX_MEMORY, MAX_MEMORY))
    # A crash would otherwise be able to leave the document's text in a file.
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))


def serve(read: Callable[[bytes], Sequence[tuple[str, str]]]) -> None:
    """Reads a file from standard input, and writes the heading and text of its pages as JSON."""
    set_limits()
    try:
        pages = read(sys.stdin.buffer.read())
    except LockedError:
        sys.exit(LOCKED)
    if sum(len(text) for _, text in pages) > MAX_CHARACTERS:
        sys.exit(1)
    # Half of a character pair can't be saved as UTF-8, and would spoil the whole file.
    whole = [[part.encode("utf-8", "replace").decode() for part in page] for page in pages]
    json.dump(whole, sys.stdout)
