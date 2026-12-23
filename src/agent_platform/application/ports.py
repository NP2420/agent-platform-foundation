"""Interfaces for capabilities required by the application layer."""

from collections.abc import Sequence
from datetime import datetime
from typing import Protocol
from uuid import UUID

from agent_platform.domain.answers import Draft
from agent_platform.domain.passages import Passage


class Clock(Protocol):
    def now(self) -> datetime:
        """Return the current time as a timezone-aware UTC datetime."""
        ...


class IdFactory(Protocol):
    def new_id(self) -> UUID:
        """A new, unique UUIDv7. Its order means nothing: event sequence numbers give order."""
        ...


class ModelError(Exception):
    """The model gave no usable reply. The message is safe to show to a person."""


class AnswerModel(Protocol):
    async def draft(self, question: str, passages: Sequence[Passage]) -> Draft:
        """An unchecked reply using only these passages. Raises ModelError if there is none."""
        ...
