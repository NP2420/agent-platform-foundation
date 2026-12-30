"""Checks that the quotes in an answer really are in the passages they cite."""

import re
from collections.abc import Sequence
from enum import StrEnum
from typing import Annotated
from unicodedata import decomposition

from pydantic import Field

from agent_platform.domain.base import DomainModel
from agent_platform.domain.passages import Passage

# A number is one word, with its sign, point and thousands: "40" isn't "-40", nor "350" "1,350".
# A dash after a value joins two words, as in "steps 3-4" and "40%-60%".
WORD = re.compile(r"(?:(?<![\w.%°)\]])-?\.?(?=\d))?\w+(?:(?<=\d)(?:\.(?=\d)|,(?=\d{3}(?!\d)))\w+)*")
# Hyphens that don't break a line, the typeset minus sign, and the longer dash used in its place.
DASHES = str.maketrans("\u2010\u2011\u2212\u2013", "----")
# A header, a line such as |---|:-:|, and rows. Other lines can start with "|" too, as in code.
TABLE = re.compile(r"^[ \t]*\|.*\n[ \t]*\|[ \t:|-]*-[ \t:|-]*(?:\n[ \t]*\|.*)*", re.MULTILINE)


class Quote(DomainModel):
    # As the model sees it: the first passage is 1. It may be a number that was never given.
    passage: int
    text: Annotated[str, Field(max_length=4_000)]


class QuoteProblem(StrEnum):
    UNKNOWN_PASSAGE = "unknown_passage"
    EMPTY = "empty"
    NOT_FOUND = "not_found"


def _plain_letters(text: str) -> str:
    """Undoes the slanted, bold, and double-struck letters and digits that slides use in maths.

    Nothing else is changed: normalising the text would also turn "10²" into "102".
    """
    if text.isascii():
        return text
    plain: list[str] = []
    for char in text:
        kind, _, code = decomposition(char).partition(" ")
        plain.append(chr(int(code, 16)) if kind == "<font>" else char)
    return "".join(plain)


def _words(text: str) -> list[str]:
    return WORD.findall(_plain_letters(text).lower().translate(DASHES))


def _in_order(parts: Sequence[list[str]], source: list[str]) -> bool:
    """Whether every part is in the source, each one after the last."""
    position = 0
    for part in parts:
        for i in range(position, len(source) - len(part) + 1):
            if source[i : i + len(part)] == part:
                position = i + len(part)
                break
        else:
            return False
    return True


def _cells(row: str) -> list[list[str]]:
    # Empty cells count, or a value could seem to be in the column next to its own. A cell without
    # words is compared as it is, because a tick isn't a cross. The line under a header may differ.
    cells = row.strip().removeprefix("|").removesuffix("|").split("|")
    return [_words(cell) or [cell.strip(" \t:-")] for cell in cells]


def _is_from_a_table(quote: str, source: str) -> bool:
    """Whether every line of the quote is a whole row of one table, in order.

    Rows in between may be left out, so a row can be quoted with its header.
    """
    lines = [line for line in quote.splitlines() if line.strip()]
    for table in TABLE.findall(source):
        rows = iter([_cells(row) for row in table.splitlines()])
        # Each search goes on from the row after the last one found.
        if all(_cells(line) in rows for line in lines):
            return True
    return False


def quote_problem(quote: Quote, passages: Sequence[Passage]) -> QuoteProblem | None:
    """What is wrong with the quote, or None if its words are in the passage it cites.

    Capitals, punctuation, spacing, and the style of maths letters may differ; words and numbers may
    not. Parts joined by "..." or "…" must all appear, in order. Rows of a table must be whole, and
    in order. This shows that a quote exists, not that it supports the answer.
    """
    if quote.passage < 1 or quote.passage > len(passages):
        return QuoteProblem.UNKNOWN_PASSAGE

    parts = [words for part in re.split(r"\.\.\.|…", quote.text) if (words := _words(part))]
    if not parts:
        return QuoteProblem.EMPTY

    source = passages[quote.passage - 1].text
    if _in_order(parts, _words(source)) or _is_from_a_table(quote.text, source):
        return None
    return QuoteProblem.NOT_FOUND


def find_passage(text: str, passages: Sequence[Passage]) -> int | None:
    """The number of the only passage these words are in, counting from 1.

    None if no passage has them, or if more than one does: then we can't tell which was meant.
    Words match by the same rules as quote_problem.
    """
    matches = [
        i
        for i in range(1, len(passages) + 1)
        if quote_problem(Quote(passage=i, text=text), passages) is None
    ]

    return matches[0] if len(matches) == 1 else None
