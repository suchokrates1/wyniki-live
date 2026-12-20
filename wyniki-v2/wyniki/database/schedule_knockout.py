"""Create and refresh knockout rows on the tournament plan."""
import sqlite3
from typing import Any

from ..config import logger
from .connection import _utc_now
from .errors import StorageError
from .knockout_draw import _knockout_schedule_player_names
from .phase_columns import category_label, refresh_phase_codes
from .schedule_days import _knockout_schedule_day_for_tournament
from .schedule_read import fetch_tournament_schedule
from .schedule_removed import _knockout_fixture_key, load_removed_fixtures
from .write_conn import join_conn


def ensure_knockout_schedule_entries(
    tournament_id: int,
    *,
    schedule_day: str | None = None,
    conn: sqlite3.Connection | None = None,
) -> list[dict[str, Any]]:
    """Ensure every relevant knockout slot has a schedule entry for office assignment."""
    removed = load_removed_fixtures(tournament_id)
    shared = conn
    owns = shared is None
    try:
        with join_conn(shared) as conn:
            cursor = conn.cursor()
            default_day = (
                str(schedule_day).strip()
                if schedule_day
                else _knockout_schedule_day_for_tournament(cursor, tournament_id)
            )
            now = _utc_now()
            cursor.execute("SELECT COALESCE(MAX(sort_order), 0) AS max_order FROM tournament_schedule WHERE tournament_id = ?", (tournament_id,))
            next_order = int(cursor.fetchone()["max_order"] or 0) + 1
            refresh_phase_codes(cursor, ("bracket_knockout",))
            cursor.execute(
                """
                SELECT id, phase, position, player1_name, player2_name, winner_name,
                       stage, draw, round, category_id
                FROM bracket_knockout
                WHERE tournament_id = ?
                ORDER BY phase, position
                """,
                (tournament_id,),
            )
            for slot in cursor.fetchall():
                player1_name, player2_name = _knockout_schedule_player_names(slot)
                if not player1_name or not player2_name:
                    continue
                category_name = category_label(cursor, slot["category_id"])
                phase_label = slot["phase"] or "Pucharowa"
                cursor.execute(
                    """
                    SELECT id, status, match_id, scheduled_time, court_id, court_label
                    FROM tournament_schedule
                    WHERE tournament_id = ? AND source_type = 'knockout' AND source_ref_id = ?
                    """,
                    (tournament_id, slot["id"]),
                )
                existing = cursor.fetchone()
                status = "completed" if slot["winner_name"] else "draft"
                if existing:
                    corrected_status: str | None = None
                    if slot["winner_name"]:
                        corrected_status = "completed"
                    elif existing["status"] == "completed" and not existing["match_id"]:
                        corrected_status = "planned" if (
                            (existing["scheduled_time"] or "").strip()
                            or (existing["court_id"] or "").strip()
                            or (existing["court_label"] or "").strip()
                        ) else "draft"
                    cursor.execute(
                        """
                        UPDATE tournament_schedule
                        SET category_name = ?, phase = ?, player1_name = ?, player2_name = ?,
                            status = CASE
                                WHEN ? IS NOT NULL THEN ?
                                WHEN ? = 'completed' THEN 'completed'
                                ELSE status
                            END,
                            updated_at = ?
                        WHERE id = ?
                        """,
                        (
                            category_name or phase_label,
                            phase_label,
                            player1_name,
                            player2_name,
                            corrected_status,
                            corrected_status,
                            status,
                            now,
                            existing["id"],
                        ),
                    )
                    continue
                if _knockout_fixture_key(slot["id"]) in removed:
                    continue
                cursor.execute(
                    """
                    INSERT INTO tournament_schedule (
                        tournament_id, day_date, category_name, phase, player1_name, player2_name,
                        status, source_type, source_ref_id, sort_order, notes_public, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, 'knockout', ?, ?, ?, ?, ?)
                    """,
                    (
                        tournament_id, default_day, category_name or phase_label, phase_label,
                        player1_name, player2_name, status, slot["id"], next_order,
                        '', now, now,
                    ),
                )
                next_order += 1
            refresh_phase_codes(cursor, ("tournament_schedule",))
            if owns:
                conn.commit()
        if not owns:
            return []
        return fetch_tournament_schedule(tournament_id)
    except Exception as e:
        logger.error("ensure_knockout_schedule_error", error=str(e), tournament_id=tournament_id)
        raise StorageError("ensure_knockout_schedule_entries") from e
