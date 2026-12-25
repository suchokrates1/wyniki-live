"""Build the ranking payload the validator and the page already know how to read."""
from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from decimal import Decimal
from typing import Any

from .numbers import add_points, emit_points
from .selection import ScoredResult
from .types import CATEGORY_CODES, SIGHT_CLASSES


def empty_payload(seasons: list[int]) -> dict[str, Any]:
    return {
        "format_version": 1,
        "seasons": list(seasons),
        "categories": [
            {
                "code": f"{sight}{gender}",
                "sight_class": sight,
                "gender": gender,
                "rows": [],
            }
            for sight in SIGHT_CLASSES
            for gender in ("K", "M")
        ],
    }


def previous_in_category(previous: Mapping[str, Any] | None, code: str) -> dict[int, dict[str, Any]]:
    """Places from the previous publication, keyed by player, for one category."""
    if not isinstance(previous, Mapping):
        return {}
    found: dict[int, dict[str, Any]] = {}
    for category in previous.get("categories") or []:
        if not isinstance(category, Mapping) or str(category.get("code") or "") != code:
            continue
        for row in category.get("rows") or []:
            if not isinstance(row, Mapping):
                continue
            player_id = row.get("global_player_id")
            if isinstance(player_id, int) and not isinstance(player_id, bool):
                found[player_id] = dict(row)
    return found


def season_points_for(results: list[ScoredResult], counted: set[tuple[str, str]], seasons: list[int]) -> dict[str, Any]:
    """Sum of counted points per year; null when the player has no window result that year."""
    years_played = {item.date.year for item in results}
    totals: dict[int, Decimal] = {year: Decimal(0) for year in seasons}
    for item in results:
        if (item.tournament_key, item.draw) not in counted or item.points is None:
            continue
        if item.date.year in totals:
            totals[item.date.year] = add_points(totals[item.date.year], item.points)
    answer: dict[str, Any] = {}
    for year in seasons:
        if year not in years_played:
            answer[str(year)] = None
        else:
            answer[str(year)] = emit_points(totals[year])
    return answer


def result_rows(results: list[ScoredResult], counted: set[tuple[str, str]]) -> list[dict[str, Any]]:
    ordered = sorted(results, key=lambda item: (-item.date.toordinal(), item.tournament_key, item.draw))
    rows = []
    for item in ordered:
        key = (item.tournament_key, item.draw)
        rows.append({
            "tournament_id": item.tournament_id,
            "name": item.name,
            "date": item.date.isoformat(),
            "place": item.place,
            "points": None if item.points is None else emit_points(item.points),
            "counted": key in counted,
        })
    return rows


def assign_places(rows: list[dict[str, Any]], tie_keys: list[tuple]) -> None:
    """Competition ranking: equal keys share a place and the next place is skipped."""
    place = 1
    index = 0
    while index < len(rows):
        end = index + 1
        while end < len(rows) and tie_keys[end] == tie_keys[index]:
            end += 1
        for cursor in range(index, end):
            rows[cursor]["place"] = place
        place += end - index
        index = end


def category_order() -> tuple[str, ...]:
    return CATEGORY_CODES


def as_date_text(value: date) -> str:
    return value.isoformat()
