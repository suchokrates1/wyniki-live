"""Finish time and duration on matches.

`updated_at` moves whenever a result is corrected. The end of the match does not:
`finished_at` is set once, from the latest linked history row when one exists.
"""
import sqlite3


def backfill_match_timing(cursor: sqlite3.Cursor) -> str:
    """Fill finished matches that do not yet have an end, and copy stored durations.

    The end is the latest history copy for that match (highest id), and
    `updated_at` only when the match was never written there. Duration is
    that same copy's `duration_seconds`. Migration 18 drops the copy; a database
    that no longer has it has already been filled.
    """
    cursor.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'match_history'")
    if cursor.fetchone() is None:
        return "no history table"
    cursor.execute("""
        UPDATE matches
        SET finished_at = (
            SELECT ended_ts FROM match_history
            WHERE match_history.match_id = matches.id
            ORDER BY match_history.id DESC
            LIMIT 1
        )
        WHERE status = 'finished'
          AND finished_at IS NULL
          AND EXISTS (SELECT 1 FROM match_history WHERE match_history.match_id = matches.id)
    """)
    from_history = cursor.rowcount
    cursor.execute("""
        UPDATE matches
        SET finished_at = updated_at
        WHERE status = 'finished' AND finished_at IS NULL
    """)
    from_updated = cursor.rowcount
    cursor.execute("""
        UPDATE matches
        SET duration_seconds = (
            SELECT duration_seconds FROM match_history
            WHERE match_history.match_id = matches.id
            ORDER BY match_history.id DESC
            LIMIT 1
        )
        WHERE duration_seconds IS NULL
          AND EXISTS (SELECT 1 FROM match_history WHERE match_history.match_id = matches.id)
    """)
    return f"finished_at from history {from_history}, from updated_at {from_updated}, duration {cursor.rowcount}"
