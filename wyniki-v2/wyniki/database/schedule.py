"""Database access layer submodule."""
from typing import Any

from ..config import logger
from .connection import _utc_now, db_conn
from .errors import StorageError
from .schedule_read import (
    _schedule_match_result as _schedule_match_result,
    build_public_schedule_payload as build_public_schedule_payload,
    fetch_tournament_schedule as fetch_tournament_schedule,
    find_suggested_schedule_match as find_suggested_schedule_match,
)
from .schedule_prune import (
    _schedule_entry_is_assigned,
    _schedule_entry_is_unplaced as _schedule_entry_is_unplaced,
)
from .schedule_removed import (
    _remember_removed_fixtures,
    clear_removed_fixtures as clear_removed_fixtures,
)
from .schedule_write import (
    delete_tournament_schedule_entry as delete_tournament_schedule_entry,
    set_schedule_entry_court as set_schedule_entry_court,
    update_tournament_schedule_entry as update_tournament_schedule_entry,
    upsert_tournament_schedule_entries as upsert_tournament_schedule_entries,
)
from .schedule_group import (
    ensure_group_rematch_schedule_entries as ensure_group_rematch_schedule_entries,
    ensure_group_schedule_entries as ensure_group_schedule_entries,
)
from .schedule_knockout import ensure_knockout_schedule_entries as ensure_knockout_schedule_entries
from .schedule_link import (
    link_schedule_to_match as link_schedule_to_match,
    unlink_schedule_from_match as unlink_schedule_from_match,
)
from .schedule_autoscheduler import (
    get_autoscheduler_config as get_autoscheduler_config,
    save_autoscheduler_config as save_autoscheduler_config,
)
from .schedule_place import (
    apply_autoschedule_placements as apply_autoschedule_placements,
    generate_autoschedule_proposal as generate_autoschedule_proposal,
)
from .schedule_move import (
    _is_group_phase_entry,
    _schedule_entry_is_locked,
    move_schedule_entry_with_cascade as move_schedule_entry_with_cascade,
    reflow_placed_schedule as reflow_placed_schedule,
    unassign_schedule_entry as unassign_schedule_entry,
)

DEFAULT_GROUP_SCHEDULE_NOTE_PL = "Godzina orientacyjna zostanie podana przez biuro zawodow"

DEFAULT_KNOCKOUT_SCHEDULE_NOTE_PL = "Mecz fazy pucharowej - godzina do potwierdzenia"

DEFAULT_GROUP_SCHEDULE_NOTE_DE = "Orientierungszeit wird vom Turnierbüro bekannt gegeben"

DEFAULT_KNOCKOUT_SCHEDULE_NOTE_DE = "Pokalspiel – Uhrzeit noch zu bestätigen"

# Former automatic notes. New matches get no note: the public page already says a time is
# still to be confirmed, and a note stays on the match after it is placed.
DEFAULT_SCHEDULE_NOTES = (
    DEFAULT_GROUP_SCHEDULE_NOTE_PL,
    DEFAULT_KNOCKOUT_SCHEDULE_NOTE_PL,
    DEFAULT_GROUP_SCHEDULE_NOTE_DE,
    DEFAULT_KNOCKOUT_SCHEDULE_NOTE_DE,
)


def clear_default_schedule_notes(cursor) -> int:
    """Remove the former automatic notes from matches not played yet (typed notes stay)."""
    placeholders = ",".join("?" for _ in DEFAULT_SCHEDULE_NOTES)
    cursor.execute(
        f"UPDATE tournament_schedule SET notes_public = '' WHERE match_id IS NULL AND notes_public IN ({placeholders})",
        DEFAULT_SCHEDULE_NOTES,
    )
    return cursor.rowcount








def publish_tournament_schedule(tournament_id: int, day_date: str | None = None) -> int:
    """Promote all draft schedule entries to 'planned' (published). Returns updated count."""
    try:
        with db_conn() as conn:
            cursor = conn.cursor()
            params: list[Any] = [_utc_now(), tournament_id]
            query = "UPDATE tournament_schedule SET status = 'planned', updated_at = ? WHERE tournament_id = ? AND status = 'draft'"
            if day_date:
                query += " AND day_date = ?"
                params.append(day_date)
            cursor.execute(query, params)
            conn.commit()
            return int(cursor.rowcount or 0)
    except Exception as e:
        logger.error("publish_tournament_schedule_error", error=str(e), tournament_id=tournament_id)
        raise StorageError("publish_tournament_schedule") from e










def group_schedule_replace_hint(
    before: list[dict[str, Any]], after: list[dict[str, Any]]
) -> dict[str, Any]:
    """True when a laid-out group timetable should be offered a regenerate+replace."""
    before_group = [entry for entry in before if _is_group_phase_entry(entry)]
    after_group = [entry for entry in after if _is_group_phase_entry(entry)]
    before_ids = {int(entry["id"]) for entry in before_group if entry.get("id")}
    after_ids = {int(entry["id"]) for entry in after_group if entry.get("id")}
    removed = before_ids - after_ids
    added = after_ids - before_ids
    had_placed = any(
        _schedule_entry_is_assigned(entry.get("court_id"), entry.get("scheduled_time"))
        for entry in before_group
    )
    unplaced_after = [
        entry
        for entry in after_group
        if not _schedule_entry_is_locked(entry)
        and not _schedule_entry_is_assigned(entry.get("court_id"), entry.get("scheduled_time"))
    ]
    return {
        "ask_replace_schedule": bool(had_placed and (removed or added)),
        "removed_unplayed": len(removed),
        "added_unplaced": len(added),
        "unplaced_group": len(unplaced_after),
    }


def replace_unplayed_group_schedule(tournament_id: int) -> dict[str, Any]:
    """Unplace unplayed group fixtures, then auto-place the group phase and apply it.

    Played and live matches stay put and block their slots. Unplayed group matches
    come off the board so the group-phase autoscheduler can pack the new pairings.
    """
    ensure_group_schedule_entries(tournament_id)
    now = _utc_now()
    try:
        with db_conn() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT id, match_id, status, source_type, phase
                FROM tournament_schedule
                WHERE tournament_id = ?
                """,
                (tournament_id,),
            )
            to_unplace = [
                int(row["id"])
                for row in cursor.fetchall()
                if _is_group_phase_entry(dict(row)) and not _schedule_entry_is_locked(dict(row))
            ]
            for schedule_id in to_unplace:
                cursor.execute(
                    """
                    UPDATE tournament_schedule
                    SET court_id = '', court_label = '', scheduled_time = '',
                        status = CASE
                            WHEN LOWER(COALESCE(status, '')) IN ('in_progress', 'completed', 'live')
                            THEN status ELSE 'draft' END,
                        updated_at = ?
                    WHERE id = ? AND tournament_id = ?
                    """,
                    (now, schedule_id, tournament_id),
                )
            conn.commit()
    except Exception as e:
        logger.error("replace_group_schedule_unplace_error", error=str(e), tournament_id=tournament_id)
        raise StorageError("replace_unplayed_group_schedule") from e

    proposal = generate_autoschedule_proposal(tournament_id, mode="all", phases=["group"])
    placements = [
        row
        for row in (proposal.get("placements") or [])
        if row.get("court_id") and row.get("scheduled_time")
    ]
    schedule = apply_autoschedule_placements(tournament_id, placements)
    return {"schedule": schedule, "summary": proposal.get("summary") or {}}



def clear_schedule_day(tournament_id: int, day_date: str) -> dict[str, int]:
    """Take every match of one day off the board (court and time cleared).

    Matches that already have a result or are being played keep their place, so
    the board still shows what happened. Cleared entries land in the unassigned
    pool; nothing is deleted.
    """
    day = str(day_date or "").strip()
    if not day:
        return {"cleared": 0, "kept": 0}
    placed = """
        tournament_id = ?
        AND day_date = ?
        AND (COALESCE(court_id, '') != '' OR COALESCE(scheduled_time, '') != '')
    """
    locked = """
        (match_id IS NOT NULL
         OR LOWER(COALESCE(status, '')) IN ('completed', 'in_progress', 'live'))
    """
    try:
        with db_conn() as conn:
            cursor = conn.cursor()
            cursor.execute(
                f"SELECT COUNT(*) AS kept FROM tournament_schedule WHERE {placed} AND {locked}",
                (tournament_id, day),
            )
            kept = int(cursor.fetchone()["kept"] or 0)
            cursor.execute(
                f"""
                UPDATE tournament_schedule
                SET court_id = '', court_label = '', scheduled_time = '', updated_at = ?
                WHERE {placed} AND NOT {locked}
                """,
                (_utc_now(), tournament_id, day),
            )
            cleared = int(cursor.rowcount or 0)
            conn.commit()
            return {"cleared": cleared, "kept": kept}
    except Exception as e:
        logger.error("clear_schedule_day_error", error=str(e), tournament_id=tournament_id, day_date=day)
        raise StorageError("clear_schedule_day") from e


def delete_unassigned_schedule_entries(
    tournament_id: int,
    *,
    day_date: str | None = None,
) -> int:
    """Delete schedule entries with no court or time assigned (optionally for one day).

    Manual entries, rematches and generated group/knockout fixtures all go. Generated
    fixtures are remembered so reads do not rebuild them; "Generuj mecze" brings them back.
    """
    try:
        with db_conn() as conn:
            cursor = conn.cursor()
            params: list[Any] = [tournament_id]
            where = """
                WHERE tournament_id = ?
                  AND match_id IS NULL
                  AND LOWER(COALESCE(status, '')) != 'completed'
                  AND (COALESCE(court_id, '') = '' OR COALESCE(scheduled_time, '') = '')
            """
            if day_date:
                where += " AND day_date = ?"
                params.append(str(day_date).strip())
            cursor.execute(
                f"SELECT source_type, source_ref_id, phase, player1_name, player2_name FROM tournament_schedule {where}",
                params,
            )
            rows = [dict(row) for row in cursor.fetchall()]
            cursor.execute(f"DELETE FROM tournament_schedule {where}", params)
            conn.commit()
            deleted = int(cursor.rowcount or 0)
        _remember_removed_fixtures(tournament_id, rows)
        return deleted
    except Exception as e:
        logger.error("delete_unassigned_schedule_error", error=str(e), tournament_id=tournament_id)
        raise StorageError("delete_unassigned_schedule_entries") from e


from .schedule_notes import apply_schedule_notes as apply_schedule_notes
