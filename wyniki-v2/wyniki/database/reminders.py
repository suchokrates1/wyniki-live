"""Reads behind match reminders and the delay estimate.

Kept here rather than in the services that use them so raw SQL stays inside the
database layer, which `test_database_layering` enforces.
"""

from __future__ import annotations

from typing import Any

from .connection import db_conn
from .history_shape import _history_timing


def published_fixtures_with_times() -> list[dict[str, Any]]:
    """Published fixtures that have a day and a time and have not started.

    `match_id IS NULL` is what "has not started yet" means here: the umpire's
    app fills it in the moment the match is created on the court.
    """
    with db_conn() as conn:
        rows = conn.execute("""
            SELECT id, tournament_id, day_date, scheduled_time, court_id, court_label,
                   player1_name, player2_name
            FROM tournament_schedule
            WHERE status = 'planned'
              AND IFNULL(scheduled_time, '') <> ''
              AND IFNULL(day_date, '') <> ''
              AND match_id IS NULL
        """).fetchall()
    return [
        {
            "id": r[0], "tournament_id": r[1], "day_date": r[2], "scheduled_time": r[3],
            "court_id": r[4], "court_label": r[5], "player1_name": r[6], "player2_name": r[7],
        }
        for r in rows
    ]


def live_match_on_court(court_id: str) -> dict[str, Any] | None:
    """The match currently occupying a court, with what the estimate needs."""
    if not court_id:
        return None
    with db_conn() as conn:
        row = conn.execute("""
            SELECT live_state, match_config, player1_sets, player2_sets
            FROM matches
            WHERE court_id = ? AND status = 'in_progress'
            ORDER BY id DESC LIMIT 1
        """, (court_id,)).fetchone()
    if not row:
        return None
    return {
        "live_state": row[0], "match_config": row[1],
        "player1_sets": row[2] or 0, "player2_sets": row[3] or 0,
    }


def measured_match_durations() -> list[tuple[int, str]]:
    """(duration in ms, sets history) for the pace of a match.

    The umpire clock wins, in whole milliseconds, as it did before. A finished
    match with no clock uses `matches.duration_seconds` through `_history_timing`,
    the same helper as court history. `match_history` is not read. A row there
    whose match still exists can hold a duration a correction never copied back,
    and a row with no match is an old tournament: this pace is for the one
    being played.
    """
    with db_conn() as conn:
        rows = conn.execute("""
            SELECT s.match_duration_ms, m.duration_seconds, m.sets_history,
                   m.started_at, m.created_at, m.finished_at, m.updated_at
            FROM matches m
            LEFT JOIN match_statistics s ON s.match_id = m.id
            WHERE IFNULL(s.match_duration_ms, 0) > 0
               OR (
                    m.status = 'finished'
                    AND LOWER(COALESCE(m.finish_reason, 'normal')) != 'test'
                    AND IFNULL(m.duration_seconds, 0) > 0
               )
        """).fetchall()
    found: list[tuple[int, str]] = []
    for row in rows:
        clock_ms = int(row["match_duration_ms"] or 0)
        if clock_ms > 0:
            found.append((clock_ms, row["sets_history"]))
            continue
        seconds, _started = _history_timing(
            row["duration_seconds"],
            None,
            row["started_at"],
            row["created_at"],
            row["finished_at"] or row["updated_at"],
        )
        if seconds:
            found.append((int(seconds) * 1000, row["sets_history"]))
    return found
