"""Gets the text of each page of a file, from a process of its own."""

import signal
import subprocess
import sys

from pydantic import TypeAdapter, ValidationError

from agent_platform.adapters.worker import LOCKED

# Thousands of pages take one or two.
SECONDS = 10.0
_PAGES = TypeAdapter(list[tuple[str, str]])
# Every control character but a tab and a line break. PDFium writes U+FFFE for a hyphen that ends
# a line.
_TIDY = {n: " " for n in (*range(32), 127) if chr(n) not in "\t\n"} | {0xFFFE: "-"}


UNUSABLE = "it's damaged, too big to read, or not the type its name says"


class UnreadablePagesError(Exception):
    """The message says why, in words a person can be shown."""


def _tidy(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n").translate(_TIDY)


def read_pages(content: bytes, module: str) -> list[tuple[str, str]]:
    """The heading and the text of each page, in order, from a module that calls worker.serve.

    Raises UnreadablePagesError if the file can't be read.
    """
    # -P, or a file named json.py in the current folder would run in place of the real one.
    command = [sys.executable, "-P", "-m", module]
    try:
        done = subprocess.run(command, input=content, capture_output=True, timeout=SECONDS)  # noqa: S603
    except subprocess.TimeoutExpired as exc:
        raise UnreadablePagesError(f"reading it took longer than {SECONDS:g} seconds") from exc
    if done.returncode == -signal.SIGINT:
        # Ctrl-C reaches both processes, and here it only shows up as a reader that died.
        raise KeyboardInterrupt
    if done.returncode == LOCKED:
        raise UnreadablePagesError("it's locked with a password")
    try:
        if done.returncode == 0:
            pages = _PAGES.validate_json(done.stdout)
            return [(_tidy(heading), _tidy(text)) for heading, text in pages]
    except ValidationError:
        pass
    # Never the worker's own words: they could quote the document.
    raise UnreadablePagesError(UNUSABLE)
