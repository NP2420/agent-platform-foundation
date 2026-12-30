"""Splits a document into passages along its pages."""

from collections.abc import Sequence

from agent_platform.domain.passages import Passage
from agent_platform.retrieval.splitting import MAX_HEADING, split_lines


def split_pages(file: str, pages: Sequence[tuple[str, str]], content_hash: str) -> list[Passage]:
    """One passage for each page, given as its heading and text, or more for a long page.

    A page without text gives none.
    """
    return [
        Passage(
            file=file,
            heading=heading[:MAX_HEADING],
            status=None,
            text=text,
            page=number,
            content_hash=content_hash,
        )
        for number, (heading, page) in enumerate(pages, start=1)
        for text in split_lines(page.splitlines())
    ]
