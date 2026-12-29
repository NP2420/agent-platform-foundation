"""A passage: one searchable, citable piece of a document."""

from typing import Annotated

from pydantic import Field

from agent_platform.domain.base import DomainModel


class Passage(DomainModel):
    file: Annotated[str, Field(min_length=1, max_length=1_024)]
    heading: Annotated[str, Field(min_length=1, max_length=512)]
    # The document's own status line, so an answer can tell current text from superseded text.
    status: Annotated[str, Field(min_length=1, max_length=1_024)] | None
    text: Annotated[str, Field(min_length=1, max_length=50_000)]
    # Where it is in a PDF or a slide deck, counting from 1. Markdown has no pages.
    page: Annotated[int, Field(ge=1)] | None = None
    # The SHA-256 of the file it came from. Runs saved before this was added don't have it.
    content_hash: Annotated[str, Field(pattern=r"\A[0-9a-f]{64}\z", max_length=64)] | None = None
