"""Check a ranking file before it is stored. This module does not compute places or points."""
from __future__ import annotations

from datetime import date
from typing import Any, TypeGuard

from ..database.classifications import CLASSES, normalize_gender
from ..database.published_rankings import existing_global_player_ids, series_exists

KNOWN_CATEGORY_CODES = {
    f"{sight}{gender}": (sight, gender)
    for sight in CLASSES
    for gender in ("K", "M")
}


class RankingFileError(ValueError):
    """The file cannot be published. The message names every problem found."""


def _is_int(value: Any) -> TypeGuard[int]:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _sane_number(value: Any, *, allow_none: bool = False) -> bool:
    if value is None:
        return allow_none
    return _is_number(value) and value >= 0 and value == value and value != float("inf")


def _parse_date(value: Any) -> str | None:
    text = str(value or "").strip()
    try:
        return date.fromisoformat(text).isoformat()
    except ValueError:
        return None


def validate_ranking_file(series_id: int, data: Any) -> tuple[dict[str, Any], list[str]]:
    """Return the cleaned payload and a list of problems. An empty list means it can be stored."""
    errors: list[str] = []
    if not series_exists(series_id):
        errors.append(f"series {series_id} does not exist")
    if not isinstance(data, dict):
        return {}, errors + ["the file must be a JSON object"]

    as_of = _parse_date(data.get("as_of"))
    if as_of is None:
        errors.append("as_of must be a date YYYY-MM-DD")

    nested = data.get("payload")
    payload: dict[str, Any] = nested if isinstance(nested, dict) else data
    if payload.get("format_version") != 1:
        errors.append("format_version must be 1")

    seasons = payload.get("seasons")
    if not isinstance(seasons, list) or not (1 <= len(seasons) <= 4):
        errors.append("seasons must be a list of 1 to 4 years, newest first")
        seasons = []
    else:
        years: list[int] = []
        for item in seasons:
            if not _is_int(item) or item < 1900 or item > 2200:
                errors.append(f"season {item!r} is not a year")
            else:
                years.append(item)
        if years != sorted(years, reverse=True) or len(set(years)) != len(years):
            errors.append("seasons must be unique years, newest first")
        seasons = years

    categories = payload.get("categories")
    if not isinstance(categories, list) or not categories:
        errors.append("categories must be a non-empty list")
        categories = []

    seen_codes: set[str] = set()
    player_ids: list[int] = []
    cleaned_categories: list[dict[str, Any]] = []

    for index, category in enumerate(categories):
        prefix = f"categories[{index}]"
        if not isinstance(category, dict):
            errors.append(f"{prefix} must be an object")
            continue
        code = str(category.get("code") or "").strip()
        known = KNOWN_CATEGORY_CODES.get(code)
        if known is None:
            errors.append(f"{prefix}: unknown category {code or '(empty)'}")
        elif code in seen_codes:
            errors.append(f"{prefix}: category {code} is listed twice")
        else:
            seen_codes.add(code)
        sight = str(category.get("sight_class") or "").strip().upper()
        gender = normalize_gender(category.get("gender"))
        if known and (sight, gender) != known:
            errors.append(f"{prefix}: {code} must have sight_class {known[0]} and gender {known[1]}")
        rows = category.get("rows")
        if not isinstance(rows, list):
            errors.append(f"{prefix}: rows must be a list")
            continue
        seen_players: set[int] = set()
        last_place = 0
        cleaned_rows: list[dict[str, Any]] = []
        for row_index, row in enumerate(rows):
            row_prefix = f"{prefix}.rows[{row_index}]"
            cleaned, row_errors, player_id, place = _validate_row(row, row_prefix, seasons, last_place)
            errors.extend(row_errors)
            if player_id is not None:
                if player_id in seen_players:
                    errors.append(f"{row_prefix}: player {player_id} is listed twice in {code or prefix}")
                seen_players.add(player_id)
                player_ids.append(player_id)
            if place is not None:
                last_place = place
            if cleaned is not None:
                cleaned_rows.append(cleaned)
        cleaned_categories.append({
            "code": code,
            "sight_class": sight,
            "gender": gender,
            **({"label": str(category["label"])} if category.get("label") else {}),
            "rows": cleaned_rows,
        })

    missing = sorted(set(player_ids) - existing_global_player_ids(player_ids))
    for player_id in missing:
        errors.append(f"player {player_id} does not exist")

    cleaned_payload = {
        "format_version": 1,
        "seasons": seasons,
        "categories": cleaned_categories,
    }
    file_meta = {
        "as_of": as_of or "",
        "is_sample": bool(data.get("is_sample")),
        "payload": cleaned_payload,
    }
    return file_meta, errors


def _validate_row(
    row: Any, prefix: str, seasons: list[int], last_place: int
) -> tuple[dict[str, Any] | None, list[str], int | None, int | None]:
    errors: list[str] = []
    if not isinstance(row, dict):
        return None, [f"{prefix} must be an object"], None, None
    raw_player = row.get("global_player_id")
    player_id: int | None
    if not _is_int(raw_player) or int(raw_player) <= 0:
        errors.append(f"{prefix}: global_player_id must be a positive integer")
        player_id = None
    else:
        player_id = int(raw_player)
    raw_place = row.get("place")
    place: int | None
    if not _is_int(raw_place) or int(raw_place) < 1:
        errors.append(f"{prefix}: place must be an integer of at least 1")
        place = None
    else:
        place = int(raw_place)
        if last_place and place < last_place:
            errors.append(f"{prefix}: places must not decrease")
    previous = row.get("previous_place")
    if previous is not None and (not _is_int(previous) or int(previous) < 1):
        errors.append(f"{prefix}: previous_place must be null or an integer of at least 1")
    if not _sane_number(row.get("points")):
        errors.append(f"{prefix}: points must be a number of at least 0")
    season_points = row.get("season_points")
    if not isinstance(season_points, dict):
        errors.append(f"{prefix}: season_points must be an object")
        season_points = {}
    else:
        cleaned_seasons: dict[str, Any] = {}
        for year in seasons:
            key = str(year)
            if key not in season_points and year not in season_points:
                errors.append(f"{prefix}: season_points is missing {year}")
                continue
            value = season_points.get(key, season_points.get(year))
            if not _sane_number(value, allow_none=True):
                errors.append(f"{prefix}: season_points[{year}] must be a number or null")
            cleaned_seasons[key] = value
        season_points = cleaned_seasons
    counted = row.get("tournaments_counted")
    played = row.get("tournaments_played")
    if not _is_int(counted) or int(counted) < 0:
        errors.append(f"{prefix}: tournaments_counted must be an integer of at least 0")
    if not _is_int(played) or int(played) < 0:
        errors.append(f"{prefix}: tournaments_played must be an integer of at least 0")
    if _is_int(counted) and _is_int(played) and int(counted) > int(played):
        errors.append(f"{prefix}: tournaments_counted cannot be above tournaments_played")
    best = row.get("best_place")
    if best is not None and (not _is_int(best) or int(best) < 1):
        errors.append(f"{prefix}: best_place must be an integer of at least 1")
    results = row.get("results")
    cleaned_results: list[dict[str, Any]] = []
    if not isinstance(results, list):
        errors.append(f"{prefix}: results must be a list")
    else:
        for result_index, result in enumerate(results):
            cleaned_results.extend(_validate_result(result, f"{prefix}.results[{result_index}]", errors))
    cleaned = {
        "global_player_id": player_id,
        "place": place,
        "previous_place": previous,
        "points": row.get("points"),
        "season_points": season_points,
        "tournaments_counted": counted,
        "tournaments_played": played,
        "best_place": best,
        "results": cleaned_results,
    }
    return cleaned, errors, player_id if isinstance(player_id, int) else None, place if isinstance(place, int) else None


def _validate_result(result: Any, prefix: str, errors: list[str]) -> list[dict[str, Any]]:
    if not isinstance(result, dict):
        errors.append(f"{prefix} must be an object")
        return []
    tournament_id = result.get("tournament_id")
    if tournament_id is not None and (not _is_int(tournament_id) or int(tournament_id) <= 0):
        errors.append(f"{prefix}: tournament_id must be null or a positive integer")
        tournament_id = None
    name = str(result.get("name") or "").strip()
    if not name:
        errors.append(f"{prefix}: name is required")
    when = _parse_date(result.get("date"))
    if when is None:
        errors.append(f"{prefix}: date must be YYYY-MM-DD")
    place = result.get("place")
    if place is not None and (not _is_int(place) or int(place) < 1):
        errors.append(f"{prefix}: place must be null or an integer of at least 1")
    if not _sane_number(result.get("points"), allow_none=True):
        errors.append(f"{prefix}: points must be a number or null")
    counted = result.get("counted")
    if not isinstance(counted, bool):
        errors.append(f"{prefix}: counted must be true or false")
        counted = bool(counted)
    return [{
        "tournament_id": tournament_id,
        "name": name,
        "date": when or "",
        "place": place,
        "points": result.get("points"),
        "counted": counted,
    }]
