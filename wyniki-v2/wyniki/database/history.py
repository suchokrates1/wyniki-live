"""Match history writes, the legacy history read, and the archive read.

The court page, the tournament history page and email reports do not use
fetch_match_history. They read finished matches and call
fetch_archive_match_history for rows that have no match.
"""
import json
from typing import Any

from ..config import logger
from ..services.phase_codes import GROUP_PHASE

from .errors import StorageError
from .connection import db_conn, website_visible_sql
from .history_shape import _history_timing, shape_match_history_rows

__all__ = [
    "insert_match_history",
    "delete_latest_history_entry",
    "fetch_match_history",
    "fetch_archive_match_history",
    "_history_timing",
]

def insert_match_history(entry: dict[str, Any]) -> None:
    """Insert a match history entry."""
    try:
        with db_conn() as conn:
            cursor = conn.cursor()
            values = (
                entry.get("kort_id"),
                entry.get("ended_ts"),
                entry.get("duration_seconds", 0),
                entry.get("player_a"),
                entry.get("player_b"),
                json.dumps(entry.get("score_a", [])),
                json.dumps(entry.get("score_b", [])),
                entry.get("category"),
                entry.get("phase", GROUP_PHASE),
                entry.get("match_id"),
                entry.get("stats_mode"),
                json.dumps(entry.get("sets_history")) if entry.get("sets_history") else None,
                entry.get("tournament_id"),
                entry.get("finish_reason", "normal"),
                entry.get("winner_name"),
                entry.get("injured_player_name"),
                entry.get("result_note"),
            )
            existing_id = None
            if entry.get("match_id"):
                cursor.execute(
                    "SELECT id FROM match_history WHERE match_id = ? LIMIT 1",
                    (entry.get("match_id"),),
                )
                existing = cursor.fetchone()
                existing_id = existing["id"] if existing else None
            if existing_id:
                cursor.execute("""
                    UPDATE match_history
                    SET kort_id = ?, ended_ts = ?, duration_seconds = ?,
                        player_a = ?, player_b = ?, score_a = ?, score_b = ?,
                        category = ?, phase = ?, match_id = ?, stats_mode = ?, sets_history = ?,
                        tournament_id = ?, finish_reason = ?, winner_name = ?,
                        injured_player_name = ?, result_note = ?
                    WHERE id = ?
                """, (*values, existing_id))
            else:
                cursor.execute("""
                    INSERT INTO match_history (
                        kort_id, ended_ts, duration_seconds,
                        player_a, player_b, score_a, score_b,
                        category, phase, match_id, stats_mode, sets_history,
                        tournament_id, finish_reason, winner_name, injured_player_name, result_note
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, values)
            if entry.get("match_id"):
                # The end sticks. Duration follows this write, as it does on the history row.
                cursor.execute("""
                    UPDATE matches
                    SET duration_seconds = ?,
                        finished_at = COALESCE(finished_at, ?)
                    WHERE id = ?
                """, (entry.get("duration_seconds") or 0, entry.get("ended_ts"), entry.get("match_id")))
            conn.commit()
        logger.info("match_history_inserted", kort_id=entry.get("kort_id"))
    except Exception as e:
        logger.error("insert_match_history_error", error=str(e), entry=entry)

def delete_latest_history_entry() -> dict | None:
    """Delete the most recent history entry."""
    try:
        with db_conn() as conn:
            cursor = conn.cursor()
            
            # Get latest entry
            cursor.execute("""
                SELECT * FROM match_history
                ORDER BY id DESC
                LIMIT 1
            """)
            row = cursor.fetchone()
            
            if not row:
                return None
            
            deleted = dict(row)
            
            # Delete it
            cursor.execute("DELETE FROM match_history WHERE id = ?", (row["id"],))
            conn.commit()
            
        logger.info("history_entry_deleted", id=deleted["id"])
        return deleted
    except Exception as e:
        logger.error("delete_history_entry_error", error=str(e))
        raise StorageError("delete_latest_history_entry") from e

def fetch_match_history(
    limit: int = 100,
    tournament_id: int | None = None,
    public_only: bool = False,
    stats_enabled_only: bool = False,
    offset: int = 0,
) -> list[dict]:
    """Legacy full-table read. No request path calls it.

    The court page, the tournament history page and email reports read finished
    matches. The office and the group-completion counts still read match_history
    themselves.
    """
    try:
        with db_conn() as conn:
            cursor = conn.cursor()
            conditions = []
            params: list[Any] = []
            if tournament_id is not None:
                conditions.append("mh.tournament_id = ?")
                params.append(tournament_id)
            if public_only:
                conditions.append(f"(mh.tournament_id IS NULL OR ({website_visible_sql('t')}))")
            if stats_enabled_only:
                conditions.append("(mh.tournament_id IS NULL OR COALESCE(t.stats_enabled, 1) = 1)")

            where_clause = f"WHERE {' AND '.join(conditions)}" if conditions else ""
            cursor.execute(f"""
                SELECT mh.* FROM match_history mh
                LEFT JOIN tournaments t ON t.id = mh.tournament_id
                {where_clause}
                ORDER BY mh.ended_ts DESC, mh.id DESC
                LIMIT ? OFFSET ?
            """, (*params, limit, max(0, int(offset or 0))))
            return shape_match_history_rows(cursor, cursor.fetchall())
    except Exception as e:
        logger.error("fetch_match_history_error", error=str(e))
        return []


def fetch_archive_match_history(
    tournament_id: int | None = None,
    public_only: bool = False,
) -> list[dict]:
    """History rows that have no match. The only court-history read of this table.

    A row is archive when its match_id is null, or when that id is not a match.
    A row whose match_id points at a match is left out: the match itself is the result.
    """
    try:
        with db_conn() as conn:
            cursor = conn.cursor()
            conditions = [
                "(match_history.match_id IS NULL OR match_history.match_id NOT IN (SELECT id FROM matches))",
            ]
            params: list[Any] = []
            if tournament_id is not None:
                conditions.append("match_history.tournament_id = ?")
                params.append(tournament_id)
            if public_only:
                conditions.append(f"(match_history.tournament_id IS NULL OR ({website_visible_sql('t')}))")
            cursor.execute(f"""
                SELECT match_history.* FROM match_history
                LEFT JOIN tournaments t ON t.id = match_history.tournament_id
                WHERE {' AND '.join(conditions)}
                ORDER BY match_history.ended_ts DESC, match_history.id DESC
            """, params)
            return shape_match_history_rows(cursor, cursor.fetchall())
    except Exception as e:
        logger.error("fetch_archive_match_history_error", error=str(e))
        return []
