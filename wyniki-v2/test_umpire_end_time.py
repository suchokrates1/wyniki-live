"""The tablet end is kept only inside the window. Outside it, the arrival time stands."""
from datetime import datetime, timedelta, UTC
from types import SimpleNamespace

from wyniki.services.umpire_end_time import (
    accepted_duration_seconds,
    accepted_ended_at,
    apply_tablet_finish_clock,
)

NOW = datetime(2026, 12, 11, 18, 0, tzinfo=UTC)
STARTED = (NOW - timedelta(hours=1)).isoformat()


def _ended(delta: timedelta) -> str:
    return (NOW + delta).isoformat()


def test_ended_at_is_kept_only_inside_the_window():
    assert accepted_ended_at(_ended(timedelta(minutes=-10)), STARTED, NOW) == _ended(timedelta(minutes=-10))
    assert accepted_ended_at(_ended(timedelta(minutes=2)), STARTED, NOW) == _ended(timedelta(minutes=2))
    assert accepted_ended_at(_ended(-timedelta(days=14)), (NOW - timedelta(days=14)).isoformat(), NOW) == _ended(-timedelta(days=14))
    assert accepted_ended_at(STARTED, STARTED, NOW) == STARTED
    assert accepted_ended_at("2026-12-11T17:00:00Z", STARTED, NOW) == "2026-12-11T17:00:00+00:00"

    assert accepted_ended_at(_ended(timedelta(minutes=2, seconds=1)), STARTED, NOW) is None
    assert accepted_ended_at(_ended(timedelta(minutes=-61)), STARTED, NOW) is None
    assert accepted_ended_at(_ended(-timedelta(days=14, seconds=1)), (NOW - timedelta(days=20)).isoformat(), NOW) is None
    assert accepted_ended_at(_ended(timedelta(minutes=-10)), None, NOW) is None
    assert accepted_ended_at("2026-12-11T17:50:00", STARTED, NOW) is None
    assert accepted_ended_at(None, STARTED, NOW) is None
    assert accepted_ended_at("", STARTED, NOW) is None


def test_duration_uses_the_history_limit():
    """Same ceiling as court history: 4 hours is kept, anything past it is not."""
    four_hours = 4 * 60 * 60
    assert accepted_duration_seconds(1) == 1
    assert accepted_duration_seconds(four_hours) == four_hours
    assert accepted_duration_seconds(3 * 60 * 60 + 59 * 60) == 3 * 60 * 60 + 59 * 60
    assert accepted_duration_seconds(four_hours + 30 * 60) is None
    assert accepted_duration_seconds(0) is None
    assert accepted_duration_seconds(-5) is None
    assert accepted_duration_seconds(True) is None
    assert accepted_duration_seconds(2228.0) is None
    assert accepted_duration_seconds("2228") is None
    assert accepted_duration_seconds(None) is None


def test_an_earlier_tablet_end_replaces_the_stored_one_and_a_later_one_does_not():
    started = (NOW - timedelta(hours=2)).isoformat()
    upload = (NOW - timedelta(minutes=10)).isoformat()
    earlier = (NOW - timedelta(minutes=50)).isoformat()
    later = (NOW - timedelta(minutes=5)).isoformat()

    pulled = SimpleNamespace(started_at=started, finished_at=upload, duration_seconds=600)
    assert apply_tablet_finish_clock(pulled, {"ended_at": earlier, "duration_seconds": 2400}, now=NOW)
    assert pulled.finished_at == earlier
    assert pulled.duration_seconds == 2400

    kept = SimpleNamespace(started_at=started, finished_at=earlier, duration_seconds=2400)
    assert apply_tablet_finish_clock(kept, {"ended_at": later, "duration_seconds": 1000}, now=NOW) is False
    assert kept.finished_at == earlier
    assert kept.duration_seconds == 2400

    # An unreadable stored end is not a null, so a device end does not replace it.
    opaque = SimpleNamespace(started_at=STARTED, finished_at="arrival", duration_seconds=None)
    apply_tablet_finish_clock(opaque, {"ended_at": _ended(timedelta(minutes=-5)), "duration_seconds": 2228}, now=NOW)
    assert opaque.finished_at == "arrival"
    assert opaque.duration_seconds == 2228

    filled = SimpleNamespace(started_at=STARTED, finished_at=None, duration_seconds=0)
    apply_tablet_finish_clock(filled, {"ended_at": _ended(timedelta(minutes=-5)), "duration_seconds": 0}, now=NOW)
    assert filled.finished_at == _ended(timedelta(minutes=-5))
    assert filled.duration_seconds == 0
