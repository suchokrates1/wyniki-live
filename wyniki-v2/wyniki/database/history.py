"""Stamp the finish onto the match: duration, end, class and counting mode.

The tablet used to copy the match aside. The match itself keeps the duration,
the end (once), the class both players shared, and the stats mode the court
was counting in.
"""
import sqlite3
from typing import Any

from ..config import logger

from .connection import db_conn

__all__ = ["stamp_finished_match"]

_STAMP = """
    UPDATE matches
    SET duration_seconds = ?,
        finished_at = COALESCE(finished_at, ?),
        category = COALESCE(?, category),
        stats_mode = COALESCE(?, stats_mode)
    WHERE id = ?
"""


def _stamp_values(entry: dict[str, Any]) -> tuple[Any, ...] | None:
    match_id = entry.get("match_id")
    if not match_id:
        return None
    return (
        entry.get("duration_seconds") or 0,
        entry.get("ended_ts"),
        entry.get("category"),
        entry.get("stats_mode"),
        match_id,
    )


def stamp_finished_match(entry: dict[str, Any], *, cursor: sqlite3.Cursor | None = None) -> None:
    """Write duration, end, category and stats mode onto the finished match.

    Pass ``cursor`` to stay inside the caller's transaction. The tablet finish
    leaves it empty and this function commits on its own connection.
    """
    values = _stamp_values(entry)
    if values is None:
        return
    if cursor is not None:
        cursor.execute(_STAMP, values)
        return
    try:
        with db_conn() as conn:
            conn.execute(_STAMP, values)
            conn.commit()
        logger.info("match_finish_stamped", match_id=values[-1])
    except Exception as e:
        logger.error("stamp_finished_match_error", error=str(e), match_id=values[-1])
