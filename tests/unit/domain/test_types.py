from datetime import UTC, datetime, timedelta, timezone

import pytest
from hypothesis import example, given
from hypothesis import strategies as st
from pydantic import ValidationError

from agent_platform.domain.base import DomainModel
from agent_platform.domain.types import UtcDatetime


class Stamped(DomainModel):
    at: UtcDatetime


def test_naive_datetime_is_rejected() -> None:
    naive = datetime(2026, 11, 28, 0, 0)  # noqa: DTZ001

    with pytest.raises(ValidationError) as exc_info:
        Stamped(at=naive)

    assert any(error["type"] == "timezone_aware" for error in exc_info.value.errors())


def test_naive_json_datetime_is_rejected() -> None:
    with pytest.raises(ValidationError):
        Stamped.model_validate_json('{"at":"2026-11-28T00:00:00"}')


def test_aware_datetime_is_converted_to_utc() -> None:
    original = datetime(
        2026,
        11,
        28,
        1,
        0,
        tzinfo=timezone(timedelta(hours=1)),
    )

    stamped = Stamped(at=original)

    assert stamped.at == datetime(2026, 11, 28, 0, 0, tzinfo=UTC)
    assert stamped.at.tzinfo is UTC


def test_datetime_serializes_with_z() -> None:
    stamped = Stamped(
        at=datetime(
            2026,
            11,
            28,
            1,
            0,
            tzinfo=timezone(timedelta(hours=1)),
        )
    )

    assert stamped.model_dump_json() == '{"at":"2026-11-28T00:00:00Z"}'


def test_json_offset_is_converted_to_utc() -> None:
    stamped = Stamped.model_validate_json('{"at":"2026-11-28T01:00:00+01:00"}')

    assert stamped.at == datetime(2026, 11, 28, 0, 0, tzinfo=UTC)
    assert stamped.at.tzinfo is UTC


@given(
    value=st.datetimes(
        timezones=st.timedeltas(
            min_value=timedelta(hours=-23, minutes=-59),
            max_value=timedelta(hours=23, minutes=59),
        ).map(timezone),
    ),
)
@example(
    value=datetime(
        9999,
        12,
        31,
        23,
        30,
        tzinfo=timezone(-timedelta(hours=1)),
    )
)
@example(
    value=datetime(
        1,
        1,
        1,
        0,
        30,
        tzinfo=timezone(timedelta(hours=1)),
    )
)
def test_aware_datetime_round_trip(value: datetime) -> None:
    try:
        expected_utc = value.astimezone(UTC)
    except OverflowError:
        with pytest.raises(ValidationError):
            Stamped(at=value)
    else:
        stamped = Stamped(at=value)

        assert stamped.at == expected_utc
        assert stamped.at.tzinfo is UTC

        restored = Stamped.model_validate_json(stamped.model_dump_json())

        assert restored.at == expected_utc
        assert restored.at.tzinfo is UTC
