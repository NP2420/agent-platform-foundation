"""Checks that the quotes in an answer really are in the passages they cite."""

import re
from collections.abc import Sequence
from enum import StrEnum
from typing import Annotated

from pydantic import Field

from agent_platform.domain.base import DomainModel
from agent_platform.domain.passages import Passage

# A number is one word, with its sign, point and thousands: "40" isn't "-40", nor "350" "1,350".
# A dash after a value joins two words, as in "steps 3-4" and "40%-60%".
WORD = re.compile(r"(?:(?<![\w.%°)\]])-?\.?(?=\d))?\w+(?:(?<=\d)(?:\.(?=\d)|,(?=\d{3}(?!\d)))\w+)*")
# Hyphens that don't break a line, the typeset minus sign, and the longer dash used in its place.
DASHES = str.maketrans("\u2010\u2011\u2212\u2013", "----")


class Quote(DomainModel):
    # As the model sees it: the first passage is 1. It may be a number that was never given.
    passage: int
    text: Annotated[str, Field(max_length=4_000)]


class QuoteProblem(StrEnum):
    UNKNOWN_PASSAGE = "unknown_passage"
    EMPTY = "empty"
    NOT_FOUND = "not_found"


def _words(text: str) -> list[str]:
    return WORD.findall(text.lower().translate(DASHES))


def quote_problem(quote: Quote, passages: Sequence[Passage]) -> QuoteProblem | None:
    """What is wrong with the quote, or None if its words are in the passage it cites.

    Capitals, punctuation, and spacing may differ; words and numbers may not. Parts joined by
    "..." or "…" must all appear, in order. This shows that a quote exists, not that it supports
    the answer.
    """
    if quote.passage < 1 or quote.passage > len(passages):
        return QuoteProblem.UNKNOWN_PASSAGE

    passage = passages[quote.passage - 1]

    parts = re.split(r"\.\.\.|…", quote.text)

    quote_parts = [_words(part) for part in parts]
    source = _words(passage.text)

    quote_parts = [part for part in quote_parts if part]

    if not quote_parts:
        return QuoteProblem.EMPTY

    position = 0

    for part in quote_parts:
        for i in range(position, len(source) - len(part) + 1):
            if source[i : i + len(part)] == part:
                position = i + len(part)
                break
        else:
            return QuoteProblem.NOT_FOUND

    return None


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
