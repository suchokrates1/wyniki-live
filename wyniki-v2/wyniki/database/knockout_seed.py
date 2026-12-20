"""Provisional knockout slots and the seed from group standings."""
from typing import Any

from .bracket_progress import _unit_group_play_complete
from .bracket_read import get_full_bracket
from .bracket_store import fetch_bracket_groups
from .connection import db_conn
from .knockout_merge import (
    _annotate_groups_with_stored_format,
    _merge_bracket_knockout_slots,
    _remember_category,
)
from .knockout_units import (
    _group_competitor_names,
    _iter_knockout_units,
    _slots_for_knockout_unit,
    load_knockout_formats,
)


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


# Imported last: schedule imports seed_provisional_knockout_from_groups from this module.
from .schedule import ensure_group_rematch_schedule_entries  # noqa: E402
