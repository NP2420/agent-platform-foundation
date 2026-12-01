from datetime import UTC, datetime, timedelta

from agent_platform.adapters.system import SystemClock, Uuid7Factory
from agent_platform.application.ports import Clock, IdFactory
from agent_platform.domain.ids import parse_run_id


def test_system_clock_is_aware_utc_and_current() -> None:
    clock: Clock = SystemClock()
    now = clock.now()

    assert now.tzinfo is UTC
    # The wall clock can step backwards (NTP), so check closeness, not order.
    assert abs(now - datetime.now(UTC)) < timedelta(seconds=5)


def test_uuid7_factory_makes_distinct_canonical_v7_ids() -> None:
    ids: IdFactory = Uuid7Factory()
    made = [ids.new_id() for _ in range(1_000)]

    assert all(parse_run_id(str(made_id)) == made_id for made_id in made)
    assert len(set(made)) == len(made)
