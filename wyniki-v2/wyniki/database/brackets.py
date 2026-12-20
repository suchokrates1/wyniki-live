"""Database access layer submodule."""
import sqlite3
from typing import Any

from ..config import logger
from .tournament_time import tournament_result_window_closed
from .knockout_rematch import attach_knockout_stale, plan_knockout_refresh
from .write_conn import join_conn

















def maybe_generate_knockout_from_completed_groups(
    tournament_id: int,
    conn: sqlite3.Connection | None = None,
) -> dict[str, Any]:
    """Generate knockout for every ready group/pair; do not wait for the whole tournament.

    When a rematch leg is added after that draw already exists, the same generator fills
    the slots again once every leg is complete — unless a knockout match of the category
    has already started, in which case the draw is left alone and the result says so.
    A tournament whose end date is more than a week ago is left alone: the default
    format must not invent a final for a round robin that never had a knockout.
    """
    if tournament_result_window_closed(tournament_id):
        return {"status": "skipped", "reason": "tournament_over"}

    groups = fetch_bracket_groups(tournament_id)
    if not groups:
        return {"status": "skipped", "reason": "no_groups"}

    # The standings read recodes rows so the SELECT can see them. On a caller's
    # connection those recodes would commit with the match. Roll them back, as
    # this read's own connection used to close without a commit. The draw written
    # below is the part that stays.
    if conn is not None:
        conn.execute("SAVEPOINT office_bracket_read")
    try:
        bracket = get_full_bracket(tournament_id, conn=conn)
        if bracket.get("error"):
            return {"status": "error", "error": bracket["error"]}
        groups_data = _annotate_groups_with_stored_format(bracket.get("groups") or [], groups)
        group_id_by_name = {str(group.get("name") or ""): int(group["id"]) for group in groups if group.get("id")}
        player_count_by_name = {
            str(group.get("name") or ""): len(group.get("players") or [])
            for group in groups
        }

        ready_units: list[tuple[dict[str, Any], list[dict[str, Any]]]] = []
        formats = load_knockout_formats(tournament_id)
        pending_units = 0
        eligible_units = 0
        keep: list[dict[str, Any]] = []
        rebuild: list[dict[str, Any]] = []
        stale: list[dict[str, Any]] = []
        with join_conn(conn) as held:
            cursor = held.cursor()
            for unit in _iter_knockout_units(groups_data):
                eligible_units += 1
                if not _unit_group_play_complete(
                    cursor,
                    tournament_id,
                    unit,
                    group_id_by_name,
                    player_count_by_name,
                ):
                    pending_units += 1
                    continue
                slots = _remember_category(unit, _slots_for_knockout_unit(
                    unit,
                    complete=True,
                    player_count_by_name=player_count_by_name,
                    formats=formats,
                ))
                if slots:
                    ready_units.append((unit, slots))
            if ready_units:
                keep, rebuild, stale = plan_knockout_refresh(cursor, tournament_id, ready_units)
    finally:
        if conn is not None:
            conn.execute("ROLLBACK TO office_bracket_read")
            conn.execute("RELEASE office_bracket_read")

    if not eligible_units:
        return {"status": "skipped", "reason": "no_eligible_categories"}
    if not ready_units:
        return {
            "status": "pending",
            "reason": "group_stage_incomplete",
            "pending_units": pending_units,
        }

    merged = _merge_saved_slots(tournament_id, keep, replace=False, conn=conn)
    if merged.get("error"):
        return attach_knockout_stale(merged, stale)
    rebuilt = _merge_saved_slots(tournament_id, rebuild, replace=True, conn=conn)
    if rebuilt.get("error"):
        return attach_knockout_stale(rebuilt, stale)

    inserted = int(merged.get("inserted") or 0) + int(rebuilt.get("inserted") or 0)
    updated = int(merged.get("updated") or 0) + int(rebuilt.get("updated") or 0)
    if not inserted and not updated:
        if pending_units and not stale:
            return {
                "status": "pending",
                "reason": "group_stage_incomplete",
                "pending_units": pending_units,
            }
        reason = "knockout_started" if stale else "knockout_already_configured"
        return attach_knockout_stale({"status": "skipped", "reason": reason}, stale)
    return attach_knockout_stale(
        {
            "status": "ok",
            "inserted": inserted,
            "updated": updated,
            "knockout": [*(merged.get("knockout") or []), *(rebuilt.get("knockout") or [])],
        },
        stale,
    )












def generate_knockout_from_standings(tournament_id: int) -> dict:
    """Auto-generate knockout bracket from completed group standings."""
    try:
        bracket = get_full_bracket(tournament_id)
        generated = _compute_knockout_slots_from_bracket(bracket.get("groups", []))
        if generated.get("error"):
            return generated
        slots = generated.get("knockout", [])

        save_bracket_knockout(tournament_id, slots)
        ensure_knockout_schedule_entries(tournament_id)
        return {"status": "ok", "knockout": slots}
    except Exception as e:
        logger.error("generate_knockout_error", error=str(e))
        return {"error": str(e)}


from .knockout_units import (  # noqa: E402
    _iter_knockout_units,
    _slots_for_knockout_unit,
    load_knockout_formats,
)

from .bracket_progress import _unit_group_play_complete  # noqa: E402

from .bracket_store import fetch_bracket_groups, save_bracket_knockout  # noqa: E402

from .bracket_read import get_full_bracket  # noqa: E402

from .knockout_merge import (  # noqa: E402
    _remember_category,
    _annotate_groups_with_stored_format,
    _merge_saved_slots,
)

from .knockout_seed import _compute_knockout_slots_from_bracket  # noqa: E402

# Imported last: schedule imports this module too.
from .schedule import ensure_knockout_schedule_entries  # noqa: E402
