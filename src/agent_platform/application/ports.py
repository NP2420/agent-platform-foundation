"""Interfaces for capabilities required by the application layer."""

from datetime import datetime
from typing import Protocol
from uuid import UUID


class Clock(Protocol):
    def now(self) -> datetime:
        """Return the current time as a timezone-aware UTC datetime."""
        ...


class IdFactory(Protocol):
    def new_id(self) -> UUID:
        """A new, unique UUIDv7. Its order means nothing: event sequence numbers give order."""
        ...
