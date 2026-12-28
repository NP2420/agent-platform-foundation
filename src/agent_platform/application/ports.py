"""Interfaces for capabilities required by the application layer."""

from collections.abc import Sequence
from datetime import datetime
from typing import Annotated, Protocol
from uuid import UUID

from pydantic import Field

from agent_platform.domain.answers import Answer, Draft
from agent_platform.domain.base import DomainModel
from agent_platform.domain.events import Count, Event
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


class ModelError(Exception):
    """The model gave no usable reply. The message is safe to show to a person, and to save."""

    def __init__(
        self,
        message: str,
        code: str = "model_failed",
        error_class: ErrorClass = ErrorClass.INTERNAL,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.error_class = error_class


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
