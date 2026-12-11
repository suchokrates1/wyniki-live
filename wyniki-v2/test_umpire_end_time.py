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


def test_apply_overwrites_only_when_asked_and_never_clears_a_refused_value():
    match = SimpleNamespace(started_at=STARTED, finished_at="arrival", duration_seconds=None)
    apply_tablet_finish_clock(
        match, {"ended_at": _ended(timedelta(minutes=-5)), "duration_seconds": 2228}, overwrite=False, now=NOW,
    )
    assert match.finished_at == "arrival"
    assert match.duration_seconds == 2228

    filled = SimpleNamespace(started_at=STARTED, finished_at=None, duration_seconds=0)
    apply_tablet_finish_clock(filled, {"ended_at": _ended(timedelta(minutes=-5)), "duration_seconds": 0}, overwrite=False, now=NOW)
    assert filled.finished_at == _ended(timedelta(minutes=-5))
    assert filled.duration_seconds == 0

    replaced = SimpleNamespace(started_at=STARTED, finished_at="arrival", duration_seconds=10)
    apply_tablet_finish_clock(
        replaced, {"ended_at": _ended(timedelta(minutes=30)), "duration_seconds": 2228}, overwrite=True, now=NOW,
    )
    assert replaced.finished_at == "arrival"
    assert replaced.duration_seconds == 2228
