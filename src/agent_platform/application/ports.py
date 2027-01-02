"""Interfaces for capabilities required by the application layer."""

from collections.abc import Sequence
from datetime import datetime
from typing import Annotated, Protocol
from uuid import UUID

from pydantic import AfterValidator, Field

from agent_platform.domain.answers import Answer, Draft
from agent_platform.domain.base import DomainModel
from agent_platform.domain.events import Count, Event, ModelDetails
from agent_platform.domain.ids import RunIdField
from agent_platform.domain.passages import Passage
from agent_platform.domain.runs import ErrorClass


class Clock(Protocol):
    def now(self) -> datetime:
        """Return the current time as a timezone-aware UTC datetime."""
        ...


class IdFactory(Protocol):
    def new_id(self) -> UUID:
        """A new, unique UUIDv7. Its order means nothing: event sequence numbers give order."""
        ...


class RunError(Exception):
    """Something we expected could stop a run. The message is safe to show, and to save."""

    def __init__(
        self,
        message: str,
        code: str = "run_failed",
        error_class: ErrorClass = ErrorClass.INTERNAL,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.error_class = error_class


class ModelError(RunError):
    """The model gave no usable reply."""


class UnusableReplyError(ModelError):
    """The model answered, but not with anything we can use."""


class NothingToSearchError(RunError):
    """The folder holds no text to search, so any answer would be untrue."""

    def __init__(self) -> None:
        super().__init__(
            "nothing to search: found no text in .md, .pdf, or .pptx files in the --docs folder "
            "(hidden files and linked folders are skipped)",
            "nothing_to_search",
            ErrorClass.INVALID,
        )


class TimeLimitError(RunError):
    """The whole run took too long."""

    def __init__(self, seconds: float) -> None:
        super().__init__(
            f"stopped, because this took longer than {seconds:g} seconds; "
            "a very large folder, a large model, or a stuck model server can cause it",
            "deadline_exceeded",
        )


class PassageSearch(Protocol):
    async def search(self, query: str, limit: int) -> Sequence[Passage]:
        """The best passages first, at most `limit`, or none if nothing matches."""
        ...


class ModelUsage(DomainModel):
    """The model server's own times and token counts. It may leave some out."""

    load_ms: Count | None = None
    prompt_ms: Count | None = None
    prompt_tokens: Count | None = None
    answer_ms: Count | None = None
    answer_tokens: Count | None = None


class ModelReply(DomainModel):
    draft: Draft
    usage: ModelUsage = ModelUsage()


class AnswerModel(Protocol):
    async def draft(self, question: str, passages: Sequence[Passage]) -> ModelReply:
        """An unchecked reply using only these passages. Raises ModelError if there is none."""
        ...


class DescribedModel(AnswerModel, Protocol):
    async def details(self) -> ModelDetails:
        """What will answer the next draft. Raises ModelError if the server can't say."""
        ...


def _printable(text: str) -> str:
    if not text.isprintable():
        raise ValueError("search words can't hold control or invisible characters")
    return text


class NextSearch(DomainModel):
    # The words to search for, or None if the model says nothing is missing.
    query: Annotated[str, Field(min_length=1, max_length=500), AfterValidator(_printable)] | None
    usage: ModelUsage = ModelUsage()


class SearchModel(Protocol):
    async def next_search(
        self, question: str, searches: Sequence[str], passages: Sequence[Passage]
    ) -> NextSearch:
        """What to search for next, given the searches so far and what they found.

        Raises UnusableReplyError if the reply makes no sense, and ModelError if there is none.
        """
        ...


class RunContent(DomainModel):
    """The private half of a saved run: what was asked, and what came back."""

    format_version: Annotated[int, Field(ge=1, le=1)] = 1
    run_id: RunIdField
    question: str
    # None until the run completes, so a run that failed or was cut short still has its question.
    answer: Answer | None = None


class RunStore(Protocol):
    def add_event(self, event: Event) -> None:
        """Keep this event, after the ones already added."""
        ...

    def save_content(self, content: RunContent) -> None:
        """Keep this content, in place of any saved for the same run."""
        ...
