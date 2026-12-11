"""The delay forecast reads the match end. The pace reads only the umpire clock.

A history row whose match_id points at a match is left in place and never read.
`matches.duration_seconds` is a copy of that history clock, so a finished match
with no statistics row is not a pace sample.
"""
from __future__ import annotations

import json

from wyniki.services.schedule_forecast import VENUE_TZ, forecast_day, planned_start

DAY = "2026-12-05"
SETS = json.dumps([{"player1_games": 4, "player2_games": 2}])
STALE_HISTORY_SECONDS = 8 * 3600
MATCH_SECONDS = 40 * 60


def _at(hhmm: str):
    return planned_start(DAY, hhmm, VENUE_TZ)


def _cup(database) -> int:
    with database.db_conn() as conn:
        conn.execute("UPDATE tournaments SET active = 0")
        conn.commit()
    return database.insert_tournament("Pace Cup", "2026-12-05", "2026-12-06", active=True)


def _insert_match(conn, tournament_id: int, *, duration_seconds: int, started: str, ended: str,
                  updated: str, clock_ms: int | None) -> int:
    cursor = conn.execute(
        """
        INSERT INTO matches (
            court_id, player1_name, player2_name, status, tournament_id, phase,
            finish_reason, winner_name, sets_history, player1_sets, player2_sets,
            created_at, updated_at, started_at, finished_at, duration_seconds
        ) VALUES ('c1', 'Klara Bork', 'Nina Pasek', 'finished', ?, 'Grupowa',
                  'normal', 'Klara Bork', ?, 1, 0, ?, ?, ?, ?, ?)
        """,
        (tournament_id, SETS, started, updated, started, ended, duration_seconds),
    )
    match_id = int(cursor.lastrowid)
    if clock_ms is not None:
        conn.execute(
            "INSERT INTO match_statistics (match_id, match_duration_ms) VALUES (?, ?)",
            (match_id, clock_ms),
        )
    conn.execute(
        """
        INSERT INTO match_history (
            kort_id, ended_ts, duration_seconds, player_a, player_b, match_id, tournament_id
        ) VALUES ('c1', ?, ?, 'Klara Bork', 'Nina Pasek', ?, ?)
        """,
        (updated, STALE_HISTORY_SECONDS, match_id, tournament_id),
    )
    return match_id


def test_a_stored_duration_without_the_umpire_clock_is_not_a_pace_sample(full_app_with_temp_db):
    """A finished match with only matches.duration_seconds does not calibrate the pace.

    The history row on the same match says eight hours. Neither number is a sample.
    """
    from wyniki import database
    from wyniki.database import reminders as reminders_db
    from wyniki.services import match_pace

    tournament_id = _cup(database)
    with database.db_conn() as conn:
        _insert_match(
            conn, tournament_id, duration_seconds=MATCH_SECONDS,
            started="2026-12-05T09:00:00+00:00", ended="2026-12-05T09:40:00+00:00",
            updated="2026-12-05T17:00:00+00:00", clock_ms=None,
        )
        conn.commit()

    assert reminders_db.measured_match_durations() == []
    match_pace.reset_pace_cache()
    assert match_pace.measure_pace() == match_pace.FALLBACK_PACE_MINUTES_PER_GAME


def _schedule(day_time: str, court: str, p1: str, p2: str, **extra) -> dict:
    hour, minute = day_time.split(":")
    return {
        "day_date": DAY, "scheduled_time": f"{hour}:{minute}", "court_id": court, "court_label": court[-1],
        "player1_name": p1, "player2_name": p2, "phase": "Grupowa", "status": "planned", **extra,
    }


def test_a_court_frees_at_the_match_end_not_a_stale_history_end(full_app_with_temp_db):
    """No umpire clock: the court is free at matches.finished_at.

    The history row's ended_ts, and the match's updated_at, were both moved by
    a later correction. The forecast used to follow updated_at. A match the
    referee timed still ends at its start plus that clock, even when finished_at
    and the history end both say something else: that clock is what it used before.
    """
    from wyniki import database
    from wyniki.database import schedule_forecast as queries

    tournament_id = _cup(database)
    stale = _at("11:00").isoformat()
    with database.db_conn() as conn:
        quiet = _insert_match(
            conn, tournament_id, duration_seconds=0, started=_at("09:00").isoformat(),
            ended=_at("09:40").isoformat(), updated=stale, clock_ms=None,
        )
        timed = _insert_match(
            conn, tournament_id, duration_seconds=25 * 60, started=_at("09:30").isoformat(),
            ended=stale, updated=stale, clock_ms=25 * 60 * 1000,
        )
        conn.execute(
            "UPDATE matches SET player1_name = ?, player2_name = ? WHERE id = ?",
            ("Inga Pol", "Roma Lech", timed),
        )
        conn.commit()
        history_end = conn.execute(
            "SELECT ended_ts FROM match_history WHERE match_id = ?", (quiet,),
        ).fetchone()[0]

    assert history_end == stale
    database.upsert_tournament_schedule_entries(tournament_id, [
        _schedule("09:00", "c1", "Klara Bork", "Nina Pasek", status="completed", match_id=quiet),
        _schedule("10:00", "c1", "Hania Mroz", "Ola Kret"),
        _schedule("09:30", "c2", "Inga Pol", "Roma Lech", status="completed", match_id=timed),
        _schedule("10:30", "c2", "Daria Sun", "Ela Not"),
    ])
    fixtures = queries.fixtures_for_day(tournament_id, DAY)
    result = forecast_day(fixtures, {}, _at("09:50"), prior_pace=lambda _match: 4.0, tz=VENUE_TZ)

    def shift_for(name: str) -> int:
        row = next(item for item in fixtures if item["player1_name"] == name)
        return int(result[int(row["id"])]["shift"])

    # Free at 09:40, five minutes' changeover, and the clock is already 09:50:
    # the next match is ten minutes early. The stale 11:00 end would make it 65 late.
    assert shift_for("Hania Mroz") == -10
    # Started 09:30, timed 25 minutes: free at 09:55, next one at 10:00, half an hour early.
    assert shift_for("Daria Sun") == -30

