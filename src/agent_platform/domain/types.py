"""Field types shared by domain models (ADR 0016)."""

from datetime import UTC, datetime
from typing import Annotated

from pydantic import AfterValidator, AwareDatetime


def _to_utc(value: datetime) -> datetime:
    try:
        return value.astimezone(UTC)
    except OverflowError as exc:
        # Pydantic converts ValueError into a ValidationError, but not OverflowError.
        raise ValueError("UTC datetime is outside the supported datetime range") from exc


UtcDatetime = Annotated[
    AwareDatetime,
    AfterValidator(_to_utc),
]
