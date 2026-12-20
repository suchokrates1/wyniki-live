"""Reflow, move, and unassign matches already on the tournament plan."""
from typing import Any

from ..config import logger
from .connection import _utc_now, db_conn
from .courts import fetch_courts_for_tournament
from .errors import StorageError
from .phase_columns import row_is_group_stage
from .schedule_autoscheduler import get_autoscheduler_config
from .schedule_read import fetch_tournament_schedule


def _is_group_phase_entry(entry: dict[str, Any]) -> bool:
    return row_is_group_stage(entry)


def _schedule_entry_is_locked(entry: dict[str, Any]) -> bool:
    status = str(entry.get("status") or "").lower()
    return bool(entry.get("match_id")) or status in {"completed", "in_progress", "live"}


def reflow_placed_schedule(tournament_id: int) -> list[dict[str, Any]]:
    """Repack unlocked matches on each court/day using current category durations."""
    from ..services import auto_scheduler

    config = get_autoscheduler_config(tournament_id)
    entries = fetch_tournament_schedule(tournament_id)
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for entry in entries:
        court_id = str(entry.get("court_id") or "").strip()
        time = str(entry.get("scheduled_time") or "").strip()
        if not court_id or not time:
            continue
        day = str(entry.get("day_date") or "").strip()
        grouped.setdefault((day, court_id), []).append(entry)

    updates: list[tuple[int, str]] = []
    for _key, items in grouped.items():
        items.sort(
            key=lambda entry: (
                str(entry.get("scheduled_time") or "99:99"),
                int(entry.get("sort_order") or 0),
                int(entry.get("id") or 0),
            )
        )
        packed = auto_scheduler.reflow_court_entries(
            items, config, locked_fn=_schedule_entry_is_locked
        )
        for before, after in zip(items, packed):
            new_time = str(after.get("scheduled_time") or "").strip()
            if new_time and new_time != str(before.get("scheduled_time") or "").strip():
                updates.append((int(before["id"]), new_time))

    if updates:
        now = _utc_now()
        try:
            with db_conn() as conn:
                cursor = conn.cursor()
                for schedule_id, scheduled_time in updates:
                    cursor.execute(
                        """
                        UPDATE tournament_schedule
                        SET scheduled_time = ?, updated_at = ?
                        WHERE id = ? AND tournament_id = ?
                        """,
                        (scheduled_time, now, schedule_id, tournament_id),
                    )
                conn.commit()
        except Exception as e:
            logger.error("reflow_placed_schedule_error", error=str(e), tournament_id=tournament_id)
            raise StorageError("reflow_placed_schedule") from e
    return fetch_tournament_schedule(tournament_id)

def move_schedule_entry_with_cascade(
    tournament_id: int,
    schedule_id: int,
    *,
    court_id: str,
    scheduled_time: str | None = None,
    day_date: str | None = None,
) -> list[dict[str, Any]]:
    """Move one entry to a court/time. Neighbours keep their times so the hole stays.

    Packing and spreading happen only when category match duration changes.
    """
    schedule = fetch_tournament_schedule(tournament_id)
    moved = next((e for e in schedule if int(e["id"]) == int(schedule_id)), None)
    if not moved:
        return schedule

    target_court = str(court_id or moved.get("court_id") or "")
    target_day = str(day_date or moved.get("day_date") or "")
    target_time = str(scheduled_time or moved.get("scheduled_time") or "")
    courts = {str(c.get("kort_id")): c for c in fetch_courts_for_tournament(tournament_id)}
    now = _utc_now()
    try:
        with db_conn() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                UPDATE tournament_schedule
                SET court_id = ?, court_label = ?, day_date = ?, scheduled_time = ?,
                    status = CASE WHEN status IN ('in_progress','completed') THEN status
                                  WHEN status = 'draft' THEN 'planned' ELSE status END,
                    updated_at = ?
                WHERE id = ? AND tournament_id = ?
                """,
                (
                    target_court,
                    courts.get(target_court, {}).get("name") or target_court,
                    target_day,
                    target_time,
                    now,
                    int(schedule_id),
                    tournament_id,
                ),
            )
            conn.commit()
    except Exception as e:
        logger.error("move_schedule_error", error=str(e), tournament_id=tournament_id, schedule_id=schedule_id)
        raise StorageError("move_schedule_entry_with_cascade") from e
    return fetch_tournament_schedule(tournament_id)

def unassign_schedule_entry(
    tournament_id: int,
    schedule_id: int,
    *,
    day_date: str | None = None,
) -> list[dict[str, Any]]:
    """Move a schedule entry back to the unassigned pool. The hole on the court stays."""
    schedule = fetch_tournament_schedule(tournament_id)
    moved = next((e for e in schedule if int(e["id"]) == int(schedule_id)), None)
    if not moved:
        return schedule

    now = _utc_now()
    try:
        with db_conn() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                UPDATE tournament_schedule
                SET court_id = '', court_label = '', scheduled_time = '', updated_at = ?
                WHERE id = ? AND tournament_id = ?
                """,
                (now, int(schedule_id), tournament_id),
            )
            conn.commit()
    except Exception as e:
        logger.error("unassign_schedule_error", error=str(e), tournament_id=tournament_id, schedule_id=schedule_id)
        raise StorageError("unassign_schedule_entry") from e
    return fetch_tournament_schedule(tournament_id)
