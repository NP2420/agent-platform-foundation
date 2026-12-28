from datetime import UTC, datetime, timedelta, timezone

import pytest
from fakes import FakeClock, SequentialIds

from agent_platform.application.ports import Clock, IdFactory
from agent_platform.domain.ids import parse_run_id

START = datetime(2026, 1, 1, tzinfo=UTC)


def test_fake_clock_fits_the_clock_port() -> None:
    clock: Clock = FakeClock()
    assert clock.now().tzinfo is UTC


def test_fake_clock_stands_still_until_advanced() -> None:
    clock = FakeClock(START)
    assert clock.now() == clock.now() == START

    clock.advance(timedelta(seconds=30))

    assert clock.now() == START + timedelta(seconds=30)


def test_fake_clock_never_moves_backwards() -> None:
    clock = FakeClock(START)

    with pytest.raises(ValueError, match="backwards"):
        clock.advance(timedelta(seconds=-1))

    assert clock.now() == START


@pytest.mark.parametrize(
    "start",
    [
        datetime(2026, 1, 1),  # noqa: DTZ001
        datetime(2026, 1, 1, tzinfo=timezone(timedelta(hours=1))),
        datetime(2026, 1, 1, tzinfo=timezone(timedelta(0), name="not UTC")),
    ],
    ids=["naive", "offset", "zero-offset-non-UTC"],
)
def test_fake_clock_only_starts_at_a_utc_time(start: datetime) -> None:
    with pytest.raises(ValueError, match="UTC"):
        FakeClock(start)


def test_sequential_ids_fit_the_id_port_and_are_valid_v7() -> None:
    ids: IdFactory = SequentialIds()
    made = [ids.new_id() for _ in range(3)]

    assert all(parse_run_id(str(made_id)) == made_id for made_id in made)
    assert len(set(made)) == len(made)


def test_sequential_ids_count_up_and_repeat_from_a_fresh_instance() -> None:
    first = SequentialIds()
    made = [first.new_id() for _ in range(3)]

    assert made == sorted(made)
    assert len(set(made)) == len(made)

    second = SequentialIds()
    assert [second.new_id() for _ in range(3)] == made
