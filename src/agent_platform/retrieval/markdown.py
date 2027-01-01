"""Splits Markdown documents into passages along their headings."""

import re
from pathlib import Path

from agent_platform.domain.passages import Passage
from agent_platform.retrieval.splitting import MAX_HEADING, split_lines

# The limit on Passage. A longer status is cut, not refused.
_MAX_STATUS = 1_024
# Three or more backticks or tildes. Backticks later in the line make it inline code instead.
_FENCE = re.compile(r"\s*(`{3,}(?=[^`]*$)|~{3,})(.*)")
# These two leave spaces at the end for rstrip. A pattern that also trims them tries every way to
# split a long run of spaces, and a few thousand can take minutes.
_HEADING = re.compile(r"#{1,6}\s+(.*)")
# On the same line, or wrapped onto the next one, unless that starts something else, such as a list
# or a bold label.
_STATUS = re.compile(
    r"^(?:- )?\*\*Status:\*\*[^\S\n]*(?:\n[^\S\n]*(?![-+*#>|]))?(\S.*)", re.MULTILINE
)


def split_markdown(file: str, source: str, content_hash: str | None = None) -> list[Passage]:
    # Each heading, with the lines under it.
    heading, lines, fence = Path(file).stem, list[str](), ""
    sections = [(heading, lines)]
    # The lines, with code blocks blanked out: a status in one is only an example.
    outside: list[str] = []

    for line in source.splitlines():
        # A "#" inside a code block is a comment, not a heading.
        found = None if fence else _HEADING.fullmatch(line)
        if marker := _FENCE.fullmatch(line):
            if not fence:
                fence = marker.group(1)
            # Only a bare marker of the same kind, at least as long, closes a block.
            elif marker.group(1).startswith(fence) and not marker.group(2).strip():
                fence = ""
        outside.append("" if fence else line)

        if found:
            # A heading may end in "#" marks that aren't part of its name.
            heading = found.group(1).rstrip().rstrip("#").rstrip() or heading
            lines = list[str]()
            sections.append((heading, lines))
        else:
            lines.append(line)

    status = _STATUS.search("\n".join(outside))
    return [
        Passage(
            file=file,
            heading=heading[:MAX_HEADING],
            status=status.group(1).rstrip()[:_MAX_STATUS] if status else None,
            text=text,
            content_hash=content_hash,
        )
        for heading, lines in sections
        for text in split_lines(lines)
    ]
