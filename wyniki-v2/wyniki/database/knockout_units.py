"""Knockout units, saved formats, and the slots a unit produces."""
import json
from typing import Any

from ..services.draw_builder import (
    build_cross_draw,
    build_direct_draw,
    build_group_draws,
    build_table_final,
)
from ..services.place_group_draw import build_place_group_slots
from ..services.teams import (
    PLAY_FORMAT_GROUPS_KNOCKOUT,
    PLAY_FORMAT_KNOCKOUT,
    normalize_play_format,
)
from .bracket_phase import _group_sort_key, _knockout_bucket_key
from .connection import fetch_app_settings
from .knockout_draw import (
    _build_four_player_group_knockout_slots,
    _build_knockout_slots_for_category,
    _build_provisional_four_player_group_knockout_slots,
    _build_provisional_knockout_slots_for_category,
    _build_provisional_single_group_final_slots,
    _build_single_group_final_slots,
    _encode_feeds,
    _standing_placeholder,
)


def _group_play_format(group: dict[str, Any] | None) -> str:
    return normalize_play_format((group or {}).get("play_format"))

def _group_competitor_names(group: dict[str, Any]) -> list[str]:
    names: list[str] = []
    for item in group.get("players") or []:
        if isinstance(item, dict):
            label = str(item.get("name") or item.get("player_name") or "").strip()
        else:
            label = str(item or "").strip()
        if label and label not in names:
            names.append(label)
    if names:
        return names
    for standing in group.get("standings") or []:
        label = str((standing or {}).get("name") or "").strip()
        if label and label not in names:
            names.append(label)
    return names

def _iter_knockout_units(bracket_groups: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Split groups into independent knockout generation units based on play_format."""
    buckets: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for group in bracket_groups:
        name = str(group.get("name") or "").strip()
        if not name:
            continue
        buckets.setdefault(_knockout_bucket_key(name), []).append(group)

    units: list[dict[str, Any]] = []
    for (bucket_kind, bucket_name), bucket_groups in buckets.items():
        ordered = sorted(bucket_groups, key=lambda group: _group_sort_key(str(group.get("name") or "")))
        groups_knockout = [group for group in ordered if _group_play_format(group) == PLAY_FORMAT_GROUPS_KNOCKOUT]
        knockout_only = [group for group in ordered if _group_play_format(group) == PLAY_FORMAT_KNOCKOUT]
        if (
            bucket_kind == "multi"
            and len(ordered) == 2
            and len(groups_knockout) == 2
        ):
            units.append({"type": "cross", "label": bucket_name, "groups": groups_knockout})
        elif (
            bucket_kind == "multi"
            and len(ordered) >= 3
            and len(groups_knockout) == len(ordered)
        ):
            units.append({"type": "group_draw", "label": bucket_name, "groups": groups_knockout})
        else:
            for group in groups_knockout:
                units.append({"type": "single_table", "label": str(group.get("name") or bucket_name), "groups": [group]})
        for group in knockout_only:
            units.append({"type": "direct_pool", "label": str(group.get("name") or bucket_name), "groups": [group]})
    for unit in units:
        unit["category_id"] = next(
            (group.get("tournament_category_id") for group in unit["groups"] if group.get("tournament_category_id")),
            None,
        )
    return units

KNOCKOUT_UNIT_FORMAT = {"single_table": "table", "cross": "cross", "group_draw": "main", "direct_pool": "direct"}

def knockout_formats_settings_key(tournament_id: int) -> str:
    return f"knockout_formats:{int(tournament_id)}"

def load_knockout_formats(tournament_id: int | None) -> dict[str, dict[str, Any]]:
    """Knockout format chosen per category ({category_id: config}); empty when never set."""
    if not tournament_id:
        return {}
    key = knockout_formats_settings_key(tournament_id)
    # strict: the draw is generated from these, and "never set" would build the default format
    raw = fetch_app_settings([key], strict=True).get(key)
    try:
        data = json.loads(raw) if raw else {}
    except (TypeError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}

def _unit_draw_groups(unit: dict[str, Any], *, complete: bool, counts: dict[str, int], label: str) -> list[dict[str, Any]]:
    """Each group with its finishing order: real names once play is over, else "1. B2 Men — Grupa A"."""
    draw_groups = []
    for group in unit.get("groups") or []:
        group_name = str(group.get("name") or "")
        standings = group.get("standings") or []
        size = counts.get(group_name) or len(standings) or len(_group_competitor_names(group))
        if complete and len(standings) >= size:
            ranking = [str(row.get("name") or "") for row in standings]
        else:
            ranking = [_standing_placeholder(rank, group_name, label) for rank in range(1, size + 1)]
        draw_groups.append({"name": group_name, "ranking": ranking})
    return draw_groups

def _formatted_unit_slots(
    unit: dict[str, Any],
    config: dict[str, Any],
    *,
    complete: bool,
    counts: dict[str, int],
) -> list[dict[str, Any]] | None:
    """Slots for a unit whose category has a chosen format; None when it does not fit the unit."""
    fmt = str(config.get("format") or "")
    label = str(unit.get("label") or "")
    if fmt == "none":
        return []
    if fmt == "place_groups":
        if str(unit.get("type") or "") != "group_draw":
            return None
        draw_groups = _unit_draw_groups(unit, complete=complete, counts=counts, label=label)
        return [_encode_feeds(slot) for slot in build_place_group_slots(label, draw_groups)]
    if fmt != KNOCKOUT_UNIT_FORMAT.get(str(unit.get("type") or "")):
        return None
    places = str(config.get("places") or ("third" if fmt in ("table", "direct") else "all"))
    swaps = config.get("swaps") or {}
    if fmt == "direct":
        names = _group_competitor_names((unit.get("groups") or [{}])[0])
        slots = build_direct_draw(label, names, places=places, swaps=swaps.get("main"))
    else:
        draw_groups = _unit_draw_groups(unit, complete=complete, counts=counts, label=label)
        if fmt == "table":
            slots = build_table_final(label, draw_groups[0]["ranking"] if draw_groups else [], places=places)
        elif fmt == "cross":
            slots = build_cross_draw(label, draw_groups, places=places, swaps=swaps.get("main"))
        else:
            slots = build_group_draws(
                label,
                draw_groups,
                qualifiers=max(1, int(config.get("qualifiers") or 2)),
                places=places,
                consolation=bool(config.get("consolation", True)),
                swaps=swaps,
            )
    return [_encode_feeds(slot) for slot in slots]

def _slots_for_knockout_unit(
    unit: dict[str, Any],
    *,
    complete: bool,
    player_count_by_name: dict[str, int] | None = None,
    formats: dict[str, dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    counts = player_count_by_name or {}
    config = (formats or {}).get(str(unit.get("category_id"))) if unit.get("category_id") else None
    if config:
        formatted = _formatted_unit_slots(unit, config, complete=complete, counts=counts)
        if formatted is not None:
            return formatted
    unit_type = unit.get("type")
    label = str(unit.get("label") or "")
    groups = unit.get("groups") or []
    if unit_type == "cross":
        if len(groups) < 2:
            return []
        first = groups[0].get("standings") or []
        second = groups[1].get("standings") or []
        if complete:
            if len(first) < 2 or len(second) < 2:
                return []
            return _build_knockout_slots_for_category(label, groups)
        if len(first) < 2 or len(second) < 2:
            return []
        return _build_provisional_knockout_slots_for_category(label, groups)

    if unit_type == "direct_pool":
        # Seeding order = member order; matches waiting for a result carry "Zwycięzca: …"
        # names, so every round is on the schedule from the start.
        names = _group_competitor_names(groups[0] if groups else {})
        return [_encode_feeds(slot) for slot in build_direct_draw(label, names)]

    if unit_type == "group_draw":
        # Vilnius 2026 format: top two of each group in the main draw, the rest in consolation.
        draw_groups = []
        for group in groups:
            group_name = str(group.get("name") or "")
            standings = group.get("standings") or []
            size = counts.get(group_name) or len(standings) or len(_group_competitor_names(group))
            if complete and len(standings) >= size:
                ranking = [str(row.get("name") or "") for row in standings]
            else:
                ranking = [_standing_placeholder(rank, group_name, label) for rank in range(1, size + 1)]
            draw_groups.append({"name": group_name, "ranking": ranking})
        return [_encode_feeds(slot) for slot in build_group_draws(label, draw_groups)]

    if unit_type != "single_table" or not groups:
        return []
    group = groups[0]
    standings = group.get("standings") or []
    group_name = str(group.get("name") or label)
    player_count = counts.get(group_name) or len(standings) or len(_group_competitor_names(group))
    if player_count >= 4 or len(standings) >= 4:
        top_four = standings[:4] if len(standings) >= 4 else standings
        if complete and len(top_four) >= 4:
            return _build_four_player_group_knockout_slots(label, top_four)
        return _build_provisional_four_player_group_knockout_slots(group_name, label)
    if player_count == 3 or len(standings) == 3:
        if complete:
            return _build_single_group_final_slots(label, standings)
        return _build_provisional_single_group_final_slots(group_name, label)
    return []
