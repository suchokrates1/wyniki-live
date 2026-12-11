"""Pace, the delay forecast and reminders read the match, not match_history.

A history row whose match_id points at a match is left in place and never read.
These three readers are about the tournament being played, so a history row
with no match (an old tournament) is not read either.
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


def test_pace_uses_the_match_duration_and_ignores_a_stale_history_duration(full_app_with_temp_db):
    """Thirty sane samples: the umpire clock, or duration_seconds when there is no clock.

    The history row says eight hours. That used to be long enough to hide the
    real pace, and it must not count.
    """
    from wyniki import database
    from wyniki.services import match_pace

    tournament_id = _cup(database)
    started = "2026-12-05T09:00:00+00:00"
    ended = "2026-12-05T09:40:00+00:00"
    stale = "2026-12-05T17:00:00+00:00"
    with database.db_conn() as conn:
        for _ in range(29):
            # The stored duration disagrees with the clock. The clock is the match.
            _insert_match(
                conn, tournament_id, duration_seconds=10 * 60, started=started, ended=ended,
                updated=stale, clock_ms=MATCH_SECONDS * 1000,
            )
        _insert_match(
            conn, tournament_id, duration_seconds=MATCH_SECONDS, started=started, ended=ended,
            updated=stale, clock_ms=None,
        )
        conn.commit()
        stale_durations = {
            row[0]
            for row in conn.execute("SELECT duration_seconds FROM match_history").fetchall()
        }

    assert stale_durations == {STALE_HISTORY_SECONDS}
    match_pace.reset_pace_cache()
    # 40 minutes over 6 games is about 6.7. The fallback is 3.78, and 10 minutes
    # over the same games is about 1.7: either of those means the match lost.
    pace = match_pace.measure_pace()
    assert 6 < pace < 8, pace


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


def test_a_reminder_duration_comes_from_the_match_not_a_stale_history_row(full_app_with_temp_db):
    """The duration reminders feed to the pace is the match's, not the history row's."""
    from wyniki import database
    from wyniki.database import reminders as reminders_db

    tournament_id = _cup(database)
    with database.db_conn() as conn:
        _insert_match(
            conn, tournament_id, duration_seconds=MATCH_SECONDS,
            started="2026-12-05T09:00:00+00:00", ended="2026-12-05T09:40:00+00:00",
            updated="2026-12-05T17:00:00+00:00", clock_ms=None,
        )
        conn.commit()

    durations = reminders_db.measured_match_durations()
    assert durations == [(MATCH_SECONDS * 1000, SETS)]
    assert STALE_HISTORY_SECONDS * 1000 not in {item[0] for item in durations}
