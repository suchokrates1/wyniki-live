"""Stamp the finish onto the match: duration, end, class and counting mode.

The tablet used to copy the match aside. The match itself keeps the duration,
the end (once), the class both players shared, and the stats mode the court
was counting in.
"""
from typing import Any

from ..config import logger

from .connection import db_conn

__all__ = ["stamp_finished_match"]


def stamp_finished_match(entry: dict[str, Any]) -> None:
    """Write duration, end, category and stats mode onto the finished match."""
    match_id = entry.get("match_id")
    if not match_id:
        return
    try:
        with db_conn() as conn:
            conn.execute(
                """
                UPDATE matches
                SET duration_seconds = ?,
                    finished_at = COALESCE(finished_at, ?),
                    category = COALESCE(?, category),
                    stats_mode = COALESCE(?, stats_mode)
                WHERE id = ?
                """,
                (
                    entry.get("duration_seconds") or 0,
                    entry.get("ended_ts"),
                    entry.get("category"),
                    entry.get("stats_mode"),
                    match_id,
                ),
            )
            conn.commit()
        logger.info("match_finish_stamped", match_id=match_id)
    except Exception as e:
        logger.error("stamp_finished_match_error", error=str(e), match_id=match_id)
