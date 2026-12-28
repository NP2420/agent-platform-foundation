"""Safe, wrapped text for the terminal."""

import shutil
import sys
import textwrap
import unicodedata
from typing import NoReturn

import typer

_DIRECTION_MARKS = frozenset("\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069")


def _safe(text: str) -> str:
    """Removes control codes, which could move the cursor and hide the warning above."""
    return "".join(
        c
        for c in text
        if c == "\t"
        # Control codes, broken characters, and marks that reverse the reading direction.
        or (unicodedata.category(c) not in ("Cc", "Cs") and c not in _DIRECTION_MARKS)
    )


def one_line(text: str) -> str:
    """A name from a file, kept to one line so it can't pass for our own output."""
    return _safe(" ".join(text.split()))


def heading(text: str) -> None:
    typer.secho(f"\n{text}", fg="cyan", bold=True)


def indented(text: str, by: int, first: str = "") -> None:
    """Prints one line of text to the right of the margin, wrapped to fit the terminal."""
    # Unwrapped when the output goes to a file or another program.
    columns = shutil.get_terminal_size(fallback=(sys.maxsize, 0)).columns
    by = min(by, columns // 2)
    # Chinese letters and many symbols fill two columns, and textwrap counts one.
    wide = sum(unicodedata.east_asian_width(c) in "WF" for c in text)
    width = by + max(columns - by - wide, (columns - by) // 2)
    typer.echo(
        textwrap.fill(
            text,
            width=width,
            initial_indent=first.ljust(by),
            subsequent_indent=" " * by,
            # Keeps a path, an address, or an option such as --no-save whole.
            break_on_hyphens=False,
        )
    )


def print_theirs(text: str) -> None:
    """Prints a model's or a person's own words.

    In a terminal only our headings start at the margin, so nothing in here can pass for one.
    """
    for line in text.splitlines():
        words = _safe(line).expandtabs()
        own_indent = len(words) - len(words.lstrip(" "))
        indented(words.lstrip(" "), by=2 + own_indent)


def warn(text: str) -> None:
    typer.secho(text, fg="yellow", err=True)


def fail(text: str) -> NoReturn:
    typer.secho(f"Error: {text}", fg="red", err=True)
    raise typer.Exit(1)
