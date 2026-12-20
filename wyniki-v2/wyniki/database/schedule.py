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
    _schedule_entry_is_unplaced as _schedule_entry_is_unplaced,
)
from .schedule_removed import (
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
    move_schedule_entry_with_cascade as move_schedule_entry_with_cascade,
    reflow_placed_schedule as reflow_placed_schedule,
    unassign_schedule_entry as unassign_schedule_entry,
)
from .schedule_replace import (
    clear_schedule_day as clear_schedule_day,
    delete_unassigned_schedule_entries as delete_unassigned_schedule_entries,
    group_schedule_replace_hint as group_schedule_replace_hint,
    replace_unplayed_group_schedule as replace_unplayed_group_schedule,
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












from .schedule_notes import apply_schedule_notes as apply_schedule_notes
