"""Create, patch, and delete tournament plan rows."""
from typing import Any

from ..config import logger
from .bracket_phase import GROUP_PHASE
from .connection import _utc_now, db_conn
from .entrant_reads import _as_id, pair_clause_for
from .errors import StorageError
from .schedule_days import _schedule_day_for_tournament
from .schedule_prune import _prune_duplicate_schedule_entries
from .schedule_read import fetch_tournament_schedule
from .schedule_removed import _remember_removed_fixtures


def _coerce_schedule_entry(tournament_id: int, data: dict[str, Any], default_order: int = 0) -> dict[str, Any]:
    return {
        "tournament_id": tournament_id,
        "day_date": str(data.get("day_date") or data.get("date") or "").strip(),
        "scheduled_time": str(data.get("scheduled_time") or data.get("time") or "").strip(),
        "court_id": str(data.get("court_id") or "").strip(),
        "court_label": str(data.get("court_label") or "").strip(),
        "category_name": str(data.get("category_name") or data.get("category") or "").strip(),
        "bracket_group_id": data.get("bracket_group_id"),
        "group_name": str(data.get("group_name") or "").strip(),
        "phase": str(data.get("phase") or GROUP_PHASE).strip(),
        "player1_name": str(data.get("player1_name") or data.get("player_a") or "").strip(),
        "player2_name": str(data.get("player2_name") or data.get("player_b") or "").strip(),
        "status": str(data.get("status") or "draft").strip(),
        "source_type": str(data.get("source_type") or "manual").strip(),
        "source_ref_id": data.get("source_ref_id"),
        "match_id": data.get("match_id"),
        "sort_order": int(data.get("sort_order") or default_order),
        "notes_public": str(data.get("notes_public") or "").strip(),
        "notes_internal": str(data.get("notes_internal") or "").strip(),
    }

def upsert_tournament_schedule_entries(tournament_id: int, entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Create or update schedule entries and return the refreshed schedule."""
    if not entries:
        return fetch_tournament_schedule(tournament_id)
    with db_conn() as conn:
        cursor = conn.cursor()
        default_day = _schedule_day_for_tournament(cursor, tournament_id)
        now = _utc_now()
        for index, raw_entry in enumerate(entries):
            entry = _coerce_schedule_entry(tournament_id, raw_entry, default_order=index)
            if not entry["day_date"]:
                entry["day_date"] = default_day
            if not entry["player1_name"] or not entry["player2_name"]:
                raise ValueError("Two player names are required for schedule entry")
            schedule_id = raw_entry.get("id")
            values = (
                entry["day_date"], entry["scheduled_time"], entry["court_id"], entry["court_label"],
                entry["category_name"], entry["bracket_group_id"], entry["group_name"], entry["phase"],
                entry["player1_name"], entry["player2_name"], entry["status"], entry["source_type"],
                entry["source_ref_id"], entry["match_id"], entry["sort_order"], entry["notes_public"],
                entry["notes_internal"], now,
            )
            if schedule_id:
                cursor.execute(
                    """
                    UPDATE tournament_schedule
                    SET day_date = ?, scheduled_time = ?, court_id = ?, court_label = ?, category_name = ?,
                        bracket_group_id = ?, group_name = ?, phase = ?, player1_name = ?, player2_name = ?,
                        status = ?, source_type = ?, source_ref_id = ?, match_id = ?, sort_order = ?,
                        notes_public = ?, notes_internal = ?, updated_at = ?
                    WHERE id = ? AND tournament_id = ?
                    """,
                    (*values, schedule_id, tournament_id),
                )
            else:
                pair_clause, pair_params = pair_clause_for(raw_entry.get("entrant1_id"), raw_entry.get("entrant2_id"))
                cursor.execute(
                    f"""
                    SELECT id FROM tournament_schedule
                    WHERE tournament_id = ? AND phase = ? AND {pair_clause}
                    ORDER BY id
                    LIMIT 1
                    """,
                    (tournament_id, entry["phase"], *pair_params),
                )
                existing = cursor.fetchone()
                if existing:
                    schedule_id = int(existing["id"])
                    side1, side2 = _as_id(raw_entry.get("entrant1_id")), _as_id(raw_entry.get("entrant2_id"))
                    entrant_sql = ", entrant1_id = ?, entrant2_id = ?" if side1 and side2 else ""
                    entrant_params = (side1, side2) if side1 and side2 else ()
                    cursor.execute(
                        f"""
                        UPDATE tournament_schedule
                        SET day_date = ?, scheduled_time = ?, court_id = ?, court_label = ?, category_name = ?,
                            bracket_group_id = COALESCE(?, bracket_group_id), group_name = CASE
                                WHEN COALESCE(?, '') != '' THEN ? ELSE group_name END,
                            phase = ?, player1_name = ?, player2_name = ?{entrant_sql},
                            status = ?, source_type = ?, source_ref_id = ?, match_id = COALESCE(?, match_id),
                            sort_order = ?, notes_public = ?, notes_internal = ?, updated_at = ?
                        WHERE id = ? AND tournament_id = ?
                        """,
                        (
                            entry["day_date"], entry["scheduled_time"], entry["court_id"], entry["court_label"],
                            entry["category_name"], entry["bracket_group_id"], entry["group_name"], entry["group_name"],
                            entry["phase"], entry["player1_name"], entry["player2_name"], *entrant_params,
                            entry["status"], entry["source_type"], entry["source_ref_id"], entry["match_id"],
                            entry["sort_order"], entry["notes_public"], entry["notes_internal"], now,
                            schedule_id, tournament_id,
                        ),
                    )
                else:
                    cursor.execute(
                        """
                        INSERT INTO tournament_schedule (
                            tournament_id, day_date, scheduled_time, court_id, court_label, category_name,
                            bracket_group_id, group_name, phase, player1_name, player2_name, status, source_type,
                            source_ref_id, match_id, sort_order, notes_public, notes_internal, entrant1_id, entrant2_id,
                            created_at, updated_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (tournament_id, *values[:-1], raw_entry.get("entrant1_id"), raw_entry.get("entrant2_id"), now, now),
                    )
        conn.commit()
        cursor = conn.cursor()
        _prune_duplicate_schedule_entries(cursor, tournament_id)
        conn.commit()
    return fetch_tournament_schedule(tournament_id)

def set_schedule_entry_court(schedule_id: int, court_id: str, court_label: str) -> None:
    """Point one schedule entry at another court (director move)."""
    with db_conn() as conn:
        conn.execute(
            """
            UPDATE tournament_schedule
            SET court_id = ?, court_label = ?, updated_at = ?
            WHERE id = ?
            """,
            (court_id, court_label, _utc_now(), int(schedule_id)),
        )
        conn.commit()


def update_tournament_schedule_entry(tournament_id: int, schedule_id: int, data: dict[str, Any]) -> dict[str, Any] | None:
    """Patch one schedule entry."""
    allowed_fields = {
        "day_date", "scheduled_time", "court_id", "court_label", "category_name", "bracket_group_id",
        "group_name", "phase", "player1_name", "player2_name", "status", "source_type", "source_ref_id",
        "match_id", "sort_order", "notes_public", "notes_internal",
    }
    updates = {key: value for key, value in data.items() if key in allowed_fields}
    if not updates:
        return next((entry for entry in fetch_tournament_schedule(tournament_id) if int(entry["id"]) == int(schedule_id)), None)
    if "sort_order" in updates:
        updates["sort_order"] = int(updates.get("sort_order") or 0)
    updates["updated_at"] = _utc_now()
    try:
        with db_conn() as conn:
            cursor = conn.cursor()
            assignments = ", ".join(f"{key} = ?" for key in updates)
            cursor.execute(
                f"UPDATE tournament_schedule SET {assignments} WHERE id = ? AND tournament_id = ?",
                [*updates.values(), schedule_id, tournament_id],
            )
            conn.commit()
            if cursor.rowcount == 0:
                return None
        return next((entry for entry in fetch_tournament_schedule(tournament_id) if int(entry["id"]) == int(schedule_id)), None)
    except Exception as e:
        logger.error("update_tournament_schedule_error", error=str(e), tournament_id=tournament_id, schedule_id=schedule_id)
        raise StorageError("update_tournament_schedule_entry") from e

def delete_tournament_schedule_entry(tournament_id: int, schedule_id: int) -> bool:
    """Delete one schedule entry (a deleted group/knockout fixture stays gone until regenerated)."""
    try:
        with db_conn() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT source_type, source_ref_id, phase, player1_name, player2_name FROM tournament_schedule WHERE id = ? AND tournament_id = ?",
                (schedule_id, tournament_id),
            )
            rows = [dict(row) for row in cursor.fetchall()]
            cursor.execute("DELETE FROM tournament_schedule WHERE id = ? AND tournament_id = ?", (schedule_id, tournament_id))
            conn.commit()
            deleted = cursor.rowcount > 0
        if deleted:
            _remember_removed_fixtures(tournament_id, rows)
        return deleted
    except Exception as e:
        logger.error("delete_tournament_schedule_error", error=str(e), tournament_id=tournament_id, schedule_id=schedule_id)
        raise StorageError("delete_tournament_schedule_entry") from e
