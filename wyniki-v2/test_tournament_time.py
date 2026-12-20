"""Each tournament keeps its own clock: zone, today, wall-clock time, the active one.

These tests pass whatever the process time zone is; CI runs them under Europe/Warsaw,
UTC and Australia/Perth.
"""
from __future__ import annotations

from datetime import datetime, UTC
from zoneinfo import ZoneInfo

import pytest

from wyniki.database import tournament_time as tt

PERTH = ZoneInfo("Australia/Perth")
WARSAW = ZoneInfo("Europe/Warsaw")


@pytest.fixture()
def db(tmp_path, monkeypatch):
    db_path = tmp_path / "tournament-time.sqlite3"
    monkeypatch.setenv("DATABASE_PATH", str(db_path))
    from wyniki.config import settings

    settings.database_path = str(db_path)
    from wyniki import database

    database.init_db()
    return database


def test_an_unknown_zone_becomes_the_default():
    assert tt.zone_name("Australia/Perth") == "Australia/Perth"
    assert tt.zone_name("UTC") == "UTC"
    for bad in ("", None, "Mars/Olympus", "UTC+2", "../etc/passwd"):
        assert tt.zone_name(bad) == "Europe/Warsaw"


def test_every_offered_zone_exists():
    assert all(tt.zone_name(name) == name for name in tt.ZONE_CHOICES)


def test_today_turns_at_the_venue_midnight_not_the_servers():
    moment = datetime(2026, 9, 26, 17, 0, tzinfo=UTC)  # 19:00 Warsaw, 01:00 next day Perth
    assert tt.today_in(WARSAW, moment) == "2026-09-26"
    assert tt.today_in(PERTH, moment) == "2026-09-27"
    assert tt.wall_clock_in(PERTH, moment) == datetime(2026, 9, 27, 1, 0)


def test_a_new_tournament_keeps_its_zone_and_an_edit_without_one_leaves_it(db):
    tid = db.insert_tournament("Perth Open", "2026-09-26", "2026-09-27", timezone="Australia/Perth")
    assert db.fetch_tournament(tid)["timezone"] == "Australia/Perth"
    db.update_tournament(tid, "Perth Open", "2026-09-26", "2026-09-28", False)
    assert db.fetch_tournament(tid)["timezone"] == "Australia/Perth"
    db.update_tournament(tid, "Perth Open", "2026-09-26", "2026-09-28", False, timezone="nonsense")
    assert db.fetch_tournament(tid)["timezone"] == "Europe/Warsaw"
    assert db.fetch_tournament(db.insert_tournament("Home", "2026-09-26", "2026-09-27"))["timezone"] == "Europe/Warsaw"


def _row(tid, start, end, zone="Europe/Warsaw"):
    return {"id": tid, "start_date": start, "end_date": end, "timezone": zone}


def test_the_running_tournament_is_judged_on_its_own_calendar():
    moment = datetime(2026, 9, 26, 17, 0, tzinfo=UTC)
    home_ended = _row(1, "2026-09-25", "2026-09-26")  # its last day, still running in Warsaw
    perth_starts = _row(2, "2026-09-27", "2026-09-28", "Australia/Perth")  # already the 27th there
    picked = tt.pick_active([home_ended, perth_starts], public_only=False, grace_days=7, now=moment)
    assert picked["id"] == 2, "both run; the newer start wins"
    later = datetime(2026, 9, 26, 23, 30, tzinfo=UTC)  # the 27th in Warsaw too: home has ended
    assert tt.pick_active([home_ended, _row(3, "2026-10-10", "2026-10-11")], public_only=False,
                          grace_days=7, now=later)["id"] == 3, "nothing runs: the newest start"


def test_the_result_week_ends_on_the_venue_calendar_not_the_process_clock(db, monkeypatch):
    """22:30 UTC is still the 19th in UTC and already the 20th in Warsaw and Perth.

    June 12 is eight days before the 20th and seven days before the 19th, so only
    the venue day closes the window.
    """
    moment = datetime(2026, 6, 19, 22, 30, tzinfo=UTC)
    monkeypatch.setattr(tt, "_now", lambda now=None: moment if now is None else now)
    warsaw = db.insert_tournament("Warsaw Cup", "2026-06-01", "2026-06-12", timezone="Europe/Warsaw")
    perth = db.insert_tournament("Perth Cup", "2026-06-01", "2026-06-12", timezone="Australia/Perth")
    assert tt.today_for(warsaw) == "2026-06-20"
    assert tt.today_for(perth) == "2026-06-20"
    assert tt.tournament_result_window_closed(warsaw) is True
    assert tt.tournament_result_window_closed(perth) is True


def test_the_public_page_keeps_a_finished_tournament_for_the_grace_days():
    moment = datetime(2026, 9, 30, 10, 0, tzinfo=UTC)
    finished = _row(1, "2026-09-25", "2026-09-26")
    upcoming = _row(2, "2026-10-20", "2026-10-21")
    assert tt.pick_active([finished, upcoming], public_only=True, grace_days=7, now=moment)["id"] == 1
    assert tt.pick_active([finished, upcoming], public_only=False, grace_days=7, now=moment)["id"] == 2
    assert tt.pick_active([], public_only=True, grace_days=7, now=moment) is None


def test_the_tablet_suggestion_reads_a_utc_time_on_the_venue_clock():
    from wyniki.database.schedule_read import _parse_schedule_reference_datetime

    assert _parse_schedule_reference_datetime("2026-09-26T17:00:00Z", PERTH) == datetime(2026, 9, 27, 1, 0)
    assert _parse_schedule_reference_datetime("2026-09-26T10:15:00", PERTH) == datetime(2026, 9, 26, 10, 15)


def test_the_panels_offer_the_same_zones_as_the_server():
    import re
    from pathlib import Path

    js = (Path(__file__).parent / "frontend" / "src" / "shared" / "timezones.js").read_text(encoding="utf-8")
    listed = re.search(r"TOURNAMENT_ZONES = \[(.*?)\];", js, re.S)
    assert listed and tuple(re.findall(r"'([^']+)'", listed.group(1))) == tt.ZONE_CHOICES
