"""Splits Markdown documents into passages along their headings."""

import re
from collections.abc import Iterable
from pathlib import Path

from agent_platform.domain.passages import Passage

MAX_WORDS = 350
# Three or more backticks or tildes. Backticks later in the line make it inline code instead.
_FENCE = re.compile(r"\s*(`{3,}(?=[^`]*$)|~{3,})(.*)")
_HEADING = re.compile(r"#{1,6}\s+(.*?)\s*#*\s*")
_STATUS = re.compile(r"^(?:- )?\*\*Status:\*\*\s*(.+?)\s*$", re.MULTILINE)


def split_markdown(file: str, source: str) -> list[Passage]:
    status = _STATUS.search(source)
    passages: list[Passage] = []
    heading, lines, words, fence = Path(file).stem, list[str](), 0, ""

    def close_passage() -> None:
        nonlocal words
        text = "\n".join(lines).strip()
        if text:
            passages.append(
                Passage(
                    file=file,
                    heading=heading,
                    status=status.group(1) if status else None,
                    text=text,
                )
            )
        lines.clear()
        words = 0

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
            heading = found.group(1) or heading
            continue

        line_words = len(line.split())
        if words and words + line_words > MAX_WORDS:
            close_passage()
        lines.append(line)
        words += line_words

    close_passage()
    return passages


def load_markdown(root: Path, files: Iterable[Path]) -> list[Passage]:
    return [
        passage
        for file in sorted(files)
        for passage in split_markdown(
            file.relative_to(root).as_posix(), file.read_text(encoding="utf-8")
        )
    ]
