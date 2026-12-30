"""Cuts long text into parts that each fit in a passage."""

from collections.abc import Iterable, Iterator

# The limit on Passage. A longer heading is cut, not refused.
MAX_HEADING = 512
MAX_WORDS = 350
# Ordinary sections stay well under this. It stops pasted data from filling the whole prompt.
MAX_CHARACTERS = 6_000


def _pieces(line: str) -> Iterator[str]:
    """The line, or parts of it that fit in a passage, cut at spaces where there are any."""
    start = 0
    while len(line) - start > MAX_CHARACTERS:
        space = line.rfind(" ", start + 1, start + MAX_CHARACTERS)
        end = space if space > 0 else start + MAX_CHARACTERS
        yield line[start:end]
        start = end
    yield line[start:]


def split_lines(lines: Iterable[str]) -> list[str]:
    """The lines joined into as few parts as fit, in order. Parts without text are left out."""
    parts: list[str] = []
    part, words, characters = list[str](), 0, 0

    for line in lines:
        for piece in _pieces(line):
            piece_words = len(piece.split())
            if words and (
                words + piece_words > MAX_WORDS or characters + len(piece) > MAX_CHARACTERS
            ):
                parts.append("\n".join(part))
                part, words, characters = [], 0, 0
            part.append(piece)
            words += piece_words
            # One more for the line break.
            characters += len(piece) + 1

    parts.append("\n".join(part))
    return [text for text in map(str.strip, parts) if text]
