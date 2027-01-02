"""Gets the text of each page of a file, or a picture of one, from a process of its own."""

import os
import signal
import subprocess
import sys

from pydantic import TypeAdapter, ValidationError

from agent_platform.adapters.worker import LOCKED

# Thousands of pages take one or two.
SECONDS = 10.0
# Where Python and its libraries are found, if that was set. The program that reads a file gets
# nothing else, so a key isn't handed to it. It could still find one: it runs as the same user.
_KEPT = ("PYTHONPATH", "LD_LIBRARY_PATH")
_PAGES = TypeAdapter(list[tuple[str, str]])
# Every control character but a tab and a line break. PDFium writes U+FFFE for a hyphen that ends
# a line.
_TIDY = {n: " " for n in (*range(32), 127) if chr(n) not in "\t\n"} | {0xFFFE: "-"}


UNUSABLE = "it's damaged, too big to read, or not the type its name says"


class UnreadablePagesError(Exception):
    """The message says why, in words a person can be shown."""


def _tidy(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n").translate(_TIDY)


def _run(content: bytes, module: str, *arguments: str) -> bytes:
    """What a module writes when it's run as a program with this file as its input."""
    # -P, or a file named json.py in the current folder would run in place of the real one.
    command = [sys.executable, "-P", "-m", module, *arguments]
    environment = {name: os.environ[name] for name in _KEPT if name in os.environ}
    try:
        done = subprocess.run(  # noqa: S603
            command,
            input=content,
            capture_output=True,
            timeout=SECONDS,
            check=False,
            env=environment,
        )
    except subprocess.TimeoutExpired as exc:
        raise UnreadablePagesError(f"reading it took longer than {SECONDS:g} seconds") from exc
    if done.returncode == -signal.SIGINT:
        # Ctrl-C reaches both processes, and here it only shows up as a reader that died.
        raise KeyboardInterrupt
    if done.returncode == LOCKED:
        raise UnreadablePagesError("it's locked with a password")
    if done.returncode != 0:
        # Never the worker's own words: they could quote the document.
        raise UnreadablePagesError(UNUSABLE)
    return done.stdout


def read_pages(content: bytes, module: str) -> list[tuple[str, str]]:
    """The heading and the text of each page, in order, from a module that calls worker.serve.

    Raises UnreadablePagesError if the file can't be read.
    """
    try:
        pages = _PAGES.validate_json(_run(content, module))
    except ValidationError as exc:
        raise UnreadablePagesError(UNUSABLE) from exc
    return [(_tidy(heading), _tidy(text)) for heading, text in pages]


def draw_page(content: bytes, page: int) -> bytes:
    """A PNG picture of one page of a PDF, counting from 1.

    Raises UnreadablePagesError if it can't be drawn.
    """
    return _run(content, "agent_platform.adapters.pdf_picture", str(page))
