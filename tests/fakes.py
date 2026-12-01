"""Shared fake implementations of application ports for testing."""

from datetime import UTC, datetime, timedelta
from uuid import UUID


class FakeClock:
    """A controllable clock that advances only when explicitly requested."""

    def __init__(
        self,
        start: datetime = datetime(2026, 1, 1, tzinfo=UTC),
    ) -> None:
        if start.tzinfo is not UTC:
            raise ValueError("start must be a timezone-aware UTC datetime")

        self._current_time = start

    def now(self) -> datetime:
        return self._current_time

    def advance(self, by: timedelta) -> None:
        if by < timedelta(0):
            raise ValueError("FakeClock cannot move backwards")

        self._current_time += by


class SequentialIds:
    """A deterministic UUIDv7 factory for testing."""

    _START = UUID("00000000-0000-7000-8000-000000000001")

    def __init__(self) -> None:
        self._next_value = self._START.int

    def new_id(self) -> UUID:
        result = UUID(int=self._next_value)
        self._next_value += 1
        return result
