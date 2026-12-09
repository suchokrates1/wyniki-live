"""Auto-placement of chosen categories only, with courts kept for some categories.

The office picks which categories to place ("B1 Mężczyźni", "B3 Kobiety") and may keep
courts for a category ("court 2 only for B1"). Matches of other categories are not moved:
they keep their slots and block them. A court kept for a category is used by that category
only; the other chosen categories share the courts nobody kept.
"""
from __future__ import annotations

from typing import Any


def category_key(name: Any) -> str:
    """Category without the group/phase suffix, case-folded: "B4 Men — Grupa A" -> "b4 men"."""
    return str(name or "").split(" — ")[0].strip().casefold()


def normalize_categories(raw: Any) -> set[str]:
    """The chosen category keys; an empty set means every category."""
    if not isinstance(raw, list):
        return set()
    return {key for key in (category_key(item) for item in raw) if key}


def entry_selected(entry: dict[str, Any], categories: set[str]) -> bool:
    if not categories:
        return True
    return category_key(entry.get("category_name") or entry.get("group_name")) in categories


def normalize_category_courts(raw: Any, known_court_ids: list[str], categories: set[str]) -> dict[str, list[str]]:
    """{category key: [court ids]} for chosen categories, unknown courts dropped, court order kept."""
    if not isinstance(raw, dict):
        return {}
    known = [str(court_id) for court_id in known_court_ids]
    result: dict[str, list[str]] = {}
    for raw_key, raw_courts in raw.items():
        key = category_key(raw_key)
        if not key or (categories and key not in categories) or not isinstance(raw_courts, list):
            continue
        wanted = {str(court_id).strip() for court_id in raw_courts}
        courts = [court_id for court_id in known if court_id in wanted]
        if courts:
            result[key] = courts
    return result


def _band(match: dict[str, Any]) -> str:
    from .auto_scheduler import normalize_band

    return normalize_band(match.get("category_name") or match.get("group_name"))


def allowed_courts_for(match: dict[str, Any], config: dict[str, Any]) -> list[str]:
    """Courts a match may use: its kept courts, else the courts nobody kept (B1 keeps its own)."""
    from .auto_scheduler import _ordered_flex_court_ids, normalize_b1_court_ids

    kept: dict[str, list[str]] = config.get("category_court_ids") or {}
    own = kept.get(category_key(match.get("category_name") or match.get("group_name")))
    if own:
        return list(own)
    claimed = {court_id for courts in kept.values() for court_id in courts}
    b1_courts = normalize_b1_court_ids(config)
    if _band(match) == "B1" and b1_courts:
        free_b1 = [court_id for court_id in b1_courts if court_id not in claimed]
        if free_b1:
            return free_b1
    return [court_id for court_id in _ordered_flex_court_ids(config) if court_id not in claimed]


def place_restricted(
    matches: list[dict[str, Any]],
    config: dict[str, Any],
    day_date: str,
    occupied: list[dict[str, Any]] | None,
    *,
    fill_gaps: bool,
) -> list[dict[str, Any]]:
    """One pool over every court; each match only looks at the courts it may use."""
    from .auto_scheduler import DEFAULT_START_TIME, _place_in_pool, _rest_slots, _unplaced

    allowed = {id(match): allowed_courts_for(match, config) for match in matches}
    pool: list[str] = []
    for courts in allowed.values():
        pool.extend(court_id for court_id in courts if court_id not in pool)
    placeable = [match for match in matches if allowed[id(match)]]
    placements = _place_in_pool(
        placeable,
        pool,
        config,
        day_date,
        str(config.get("start_time") or DEFAULT_START_TIME),
        _rest_slots(config),
        occupied,
        allowed=lambda match: allowed[id(match)],
        fill_gaps=fill_gaps,
    )
    placements.extend(_unplaced(match, day_date) for match in matches if not allowed[id(match)])
    return placements
