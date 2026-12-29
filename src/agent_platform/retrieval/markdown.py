"""Splits Markdown documents into passages along their headings."""

import re
from collections.abc import Iterable, Iterator
from pathlib import Path

from agent_platform.domain.passages import Passage

MAX_WORDS = 350
# Ordinary sections stay well under this. It stops pasted data from filling the whole prompt.
MAX_CHARACTERS = 6_000
# The limits on Passage. A longer heading or status is cut, not refused.
_MAX_HEADING = 512
_MAX_STATUS = 1_024
# Three or more backticks or tildes. Backticks later in the line make it inline code instead.
_FENCE = re.compile(r"\s*(`{3,}(?=[^`]*$)|~{3,})(.*)")
# These two leave spaces at the end for rstrip. A pattern that also trims them tries every way to
# split a long run of spaces, and a few thousand can take minutes.
_HEADING = re.compile(r"#{1,6}\s+(.*)")
_STATUS = re.compile(r"^(?:- )?\*\*Status:\*\*\s*(\S.*)", re.MULTILINE)


def _pieces(line: str) -> Iterator[str]:
    """The line, or parts of it that fit in a passage, cut at spaces where there are any."""
    start = 0
    while len(line) - start > MAX_CHARACTERS:
        space = line.rfind(" ", start + 1, start + MAX_CHARACTERS)
        end = space if space > 0 else start + MAX_CHARACTERS
        yield line[start:end]
        start = end
    yield line[start:]


def split_markdown(file: str, source: str) -> list[Passage]:
    status = _STATUS.search(source)
    passages: list[Passage] = []
    heading, lines, words, characters, fence = Path(file).stem, list[str](), 0, 0, ""

    def close_passage() -> None:
        nonlocal words, characters
        text = "\n".join(lines).strip()
        if text:
            passages.append(
                Passage(
                    file=file,
                    heading=heading[:_MAX_HEADING],
                    status=status.group(1).rstrip()[:_MAX_STATUS] if status else None,
                    text=text,
                )
            )
        lines.clear()
        words = characters = 0

    for line in source.splitlines():
        # A "#" inside a code block is a comment, not a heading.
        found = None if fence else _HEADING.fullmatch(line)
        if marker := _FENCE.fullmatch(line):
            if not fence:
                fence = marker.group(1)
            # Only a bare marker of the same kind, at least as long, closes a block.
            elif marker.group(1).startswith(fence) and not marker.group(2).strip():
                fence = ""

        if found:
            close_passage()
            # A heading may end in "#" marks that aren't part of its name.
            heading = found.group(1).rstrip().rstrip("#").rstrip() or heading
            continue

        for piece in _pieces(line):
            piece_words = len(piece.split())
            if words and (
                words + piece_words > MAX_WORDS or characters + len(piece) > MAX_CHARACTERS
            ):
                close_passage()
            lines.append(piece)
            words += piece_words
            # One more for the line break.
            characters += len(piece) + 1

    close_passage()
    return passages


def load_markdown(root: Path, files: Iterable[Path]) -> list[Passage]:
    return [
        passage
        for file in sorted(files)
        for passage in split_markdown(
            file.relative_to(root).as_posix(), file.read_text(encoding="utf-8-sig")
        )
    ]
