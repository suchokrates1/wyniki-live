"""Database access layer submodule."""
import sqlite3
from typing import Any

from ..config import logger
from .phase_columns import refresh_phase_codes
from .tournament_time import tournament_result_window_closed
from .knockout_rematch import attach_knockout_stale, plan_knockout_refresh
from .knockout_slot_lookup import (
    category_labels,
    find_knockout_slot,
    knockout_partitions,
    slot_category_id,
    slot_partition,
)

from .connection import db_conn
from .write_conn import join_conn















def _compute_provisional_knockout_slots_from_bracket(
    bracket_groups: list[dict[str, Any]],
    *,
    tournament_id: int,
    group_id_by_name: dict[str, int],
    player_count_by_name: dict[str, int],
) -> dict[str, Any]:
    """Build knockout slots with standing placeholders until group play is finished."""
    slots: list[dict[str, Any]] = []
    units = _iter_knockout_units(bracket_groups)
    formats = load_knockout_formats(tournament_id)
    completeness: dict[int, bool] = {}
    if tournament_id:
        with db_conn() as conn:
            cursor = conn.cursor()
            for index, unit in enumerate(units):
                completeness[index] = _unit_group_play_complete(
                    cursor,
                    tournament_id,
                    unit,
                    group_id_by_name,
                    player_count_by_name,
                )
    for index, unit in enumerate(units):
        if unit.get("type") == "cross":
            ordered_groups = unit.get("groups") or []
            if len(ordered_groups) != 2:
                continue
            first_group = ordered_groups[0].get("standings") or []
            second_group = ordered_groups[1].get("standings") or []
            if len(first_group) < 2 or len(second_group) < 2:
                continue
        slots.extend(_remember_category(unit, _slots_for_knockout_unit(
            unit,
            complete=completeness.get(index, False),
            player_count_by_name=player_count_by_name,
            formats=formats,
        )))

    if not slots:
        return {"error": "Need at least one eligible category for knockout generation"}
    return {"status": "ok", "knockout": slots}

def seed_knockout_rematch_for_groups(
    tournament_id: int,
    bracket_group_ids: list[int],
    *,
    schedule_day: str | None = None,
) -> dict[str, Any]:
    """Backward-compatible alias for group-stage rematch generation."""
    return ensure_group_rematch_schedule_entries(
        tournament_id,
        bracket_group_ids,
        schedule_day=schedule_day,
    )

def _compute_knockout_slots_from_bracket(bracket_groups: list[dict[str, Any]]) -> dict[str, Any]:
    """Build the expected knockout slots for every eligible category in one tournament."""
    slots: list[dict[str, Any]] = []
    player_count_by_name = {
        str(group.get("name") or ""): len(group.get("standings") or []) or len(_group_competitor_names(group))
        for group in bracket_groups
    }
    for unit in _iter_knockout_units(bracket_groups):
        if unit.get("type") == "cross":
            ordered_groups = unit.get("groups") or []
            if len(ordered_groups) != 2:
                continue
            first_group = ordered_groups[0].get("standings") or []
            second_group = ordered_groups[1].get("standings") or []
            if len(first_group) < 2 or len(second_group) < 2:
                return {"error": f"Category needs at least 2 players per group: {unit.get('label')}"}
        slots.extend(_remember_category(unit, _slots_for_knockout_unit(
            unit,
            complete=True,
            player_count_by_name=player_count_by_name,
        )))

    if not slots:
        return {"error": "Need at least one eligible category for knockout generation"}
    return {"status": "ok", "knockout": slots}

def seed_provisional_knockout_from_groups(
    tournament_id: int,
    *,
    schedule_day: str | None = None,
) -> dict[str, Any]:
    """Build or refresh knockout slots with standing placeholders until group play ends."""
    db_groups = fetch_bracket_groups(tournament_id)
    if not db_groups:
        return {"status": "skipped", "reason": "no_groups"}

    group_id_by_name = {str(group.get("name") or ""): int(group["id"]) for group in db_groups if group.get("id")}
    player_count_by_name = {
        str(group.get("name") or ""): len(group.get("players") or [])
        for group in db_groups
    }

    bracket = get_full_bracket(tournament_id)
    if bracket.get("error"):
        return {"status": "error", "error": bracket["error"]}

    generated = _compute_provisional_knockout_slots_from_bracket(
        _annotate_groups_with_stored_format(bracket.get("groups", []), db_groups),
        tournament_id=tournament_id,
        group_id_by_name=group_id_by_name,
        player_count_by_name=player_count_by_name,
    )
    if generated.get("error"):
        return {"status": "error", **generated}

    slots = generated.get("knockout", [])
    if not slots:
        return {"status": "skipped", "reason": "no_eligible_categories"}

    return _merge_bracket_knockout_slots(
        tournament_id,
        slots,
        schedule_day=schedule_day,
        replace_unfinished_players=True,
    )

def _remember_category(unit: dict[str, Any], slots: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Carry the unit's category id on each slot, so lookup uses that id."""
    raw = unit.get("category_id")
    if isinstance(raw, bool) or not isinstance(raw, int | str) or raw in ("", 0):
        return slots
    category_id = int(raw)
    for slot in slots:
        slot["category_id"] = category_id
    return slots


def _merge_bracket_knockout_slots(
    tournament_id: int,
    slots: list[dict[str, Any]],
    *,
    schedule_day: str | None = None,
    replace_unfinished_players: bool = False,
    conn: sqlite3.Connection | None = None,
) -> dict[str, Any]:
    """Insert missing knockout slots and fill empty names without overwriting a result.

    An existing slot is the row with the same category, draw, round, position and group.
    A group that already has a knockout row does not gain further rounds here;
    only a matching slot can receive a name it does not have yet. The stored phase
    text is left as it is.
    """
    inserted = 0
    updated = 0
    shared = conn
    owns = shared is None
    try:
        with join_conn(shared) as conn:
            cursor = conn.cursor()
            refresh_phase_codes(cursor, ("bracket_knockout",))
            labels = category_labels(cursor, tournament_id)
            partitions = knockout_partitions(cursor, tournament_id, labels)
            taken: set[int] = set()
            for slot in slots:
                phase = str(slot.get("phase") or "").strip()
                position = int(slot.get("position") or 1)
                if not phase:
                    continue

                existing = find_knockout_slot(cursor, tournament_id, slot, labels, taken)
                if not existing:
                    category_id = slot_category_id(slot, labels)
                    part = slot_partition(phase, labels, category_id)
                    # A group that already has a knockout row does not gain further rounds.
                    # Another group's final is its own slot.
                    if part is not None and part in partitions:
                        continue
                    cursor.execute(
                        """
                        INSERT INTO bracket_knockout (
                            tournament_id, phase, position, player1_name, player2_name, winner_name, score_summary,
                            winner_to, loser_to
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            tournament_id,
                            phase,
                            position,
                            slot.get("player1_name"),
                            slot.get("player2_name"),
                            slot.get("winner_name"),
                            slot.get("score_summary"),
                            slot.get("winner_to"),
                            slot.get("loser_to"),
                        ),
                    )
                    inserted += 1
                    continue

                taken.add(int(existing["id"]))
                assignments: list[str] = []
                values: list[Any] = []
                for field in ("player1_name", "player2_name"):
                    new_value = slot.get(field)
                    current_value = existing[field]
                    can_replace = (
                        replace_unfinished_players
                        and not existing["winner_name"]
                        and new_value is not None
                    )
                    if new_value and (
                        can_replace
                        or not current_value
                        or _is_knockout_placeholder_name(current_value)
                    ):
                        assignments.append(f"{field} = ?")
                        values.append(new_value)
                for field in ("winner_to", "loser_to"):
                    if slot.get(field) and slot.get(field) != existing[field]:
                        assignments.append(f"{field} = ?")
                        values.append(slot.get(field))
                if slot.get("winner_name") and not existing["winner_name"]:
                    assignments.append("winner_name = ?")
                    values.append(slot.get("winner_name"))
                if slot.get("score_summary") and not existing["score_summary"]:
                    assignments.append("score_summary = ?")
                    values.append(slot.get("score_summary"))
                if assignments:
                    cursor.execute(
                        f"UPDATE bracket_knockout SET {', '.join(assignments)} WHERE id = ?",
                        (*values, existing["id"]),
                    )
                    updated += 1
            if owns:
                conn.commit()
        ensure_knockout_schedule_entries(tournament_id, schedule_day=schedule_day, conn=shared)
        return {"status": "ok", "inserted": inserted, "updated": updated, "knockout": slots}
    except Exception as e:
        if not owns:
            raise
        logger.error("merge_bracket_knockout_error", error=str(e), tournament_id=tournament_id)
        return {"error": str(e)}

def _annotate_groups_with_stored_format(
    bracket_groups: list[dict[str, Any]],
    stored_groups: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    by_name = {str(group.get("name") or ""): group for group in stored_groups}
    annotated: list[dict[str, Any]] = []
    for group in bracket_groups:
        stored = by_name.get(str(group.get("name") or "")) or {}
        merged = dict(group)
        merged["play_format"] = stored.get("play_format") or group.get("play_format")
        if stored.get("tournament_category_id") is not None:
            merged["tournament_category_id"] = stored["tournament_category_id"]
        if stored.get("id") is not None:
            merged["id"] = stored["id"]
        if stored.get("players") and not merged.get("players"):
            merged["players"] = stored["players"]
        annotated.append(merged)
    return annotated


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


def _merge_saved_slots(
    tournament_id: int,
    slots: list[dict[str, Any]],
    *,
    replace: bool,
    conn: sqlite3.Connection | None = None,
) -> dict[str, Any]:
    """Write generated slots. ``replace`` reseats players on slots that have no result yet."""
    if not slots:
        return {"status": "ok", "inserted": 0, "updated": 0, "knockout": []}
    return _merge_bracket_knockout_slots(
        tournament_id,
        slots,
        replace_unfinished_players=replace,
        conn=conn,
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


from .knockout_draw import _is_knockout_placeholder_name  # noqa: E402

from .knockout_units import (  # noqa: E402
    _group_competitor_names,
    _iter_knockout_units,
    _slots_for_knockout_unit,
    load_knockout_formats,
)

from .bracket_progress import _unit_group_play_complete  # noqa: E402

from .bracket_store import fetch_bracket_groups, save_bracket_knockout  # noqa: E402

from .bracket_read import get_full_bracket  # noqa: E402

# Imported last: schedule imports this module too.
from .schedule import (  # noqa: E402
    ensure_group_rematch_schedule_entries,
    ensure_knockout_schedule_entries,
)
