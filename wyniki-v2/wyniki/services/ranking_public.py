"""The public ranking answer: stored rows plus the current name, country and restrictions."""
from __future__ import annotations

from typing import Any

from ..database.published_rankings import (
    newest_published_ranking,
    public_tournament_ids_of_series,
    ranking_player_rows,
)


def public_ranking(
    series_id: int | None,
    *,
    category: str | None = None,
    limit: int | None = None,
) -> dict[str, Any] | None:
    if series_id is None:
        return None
    stored = newest_published_ranking(series_id)
    if stored is None:
        return None
    payload = stored["payload"] if isinstance(stored["payload"], dict) else {}
    categories = list(payload.get("categories") or [])
    if category:
        categories = [item for item in categories if str(item.get("code") or "") == category]
    if limit is not None:
        categories = [_limit_category(item, limit) for item in categories]
    player_ids = [
        int(row["global_player_id"])
        for item in categories
        for row in item.get("rows") or []
        if row.get("global_player_id")
    ]
    people = ranking_player_rows(player_ids)
    public_ids = public_tournament_ids_of_series(series_id)
    return {
        "as_of": stored["as_of"],
        "published_at": stored["published_at"],
        "is_sample": stored["is_sample"],
        "format_version": payload.get("format_version", 1),
        "seasons": list(payload.get("seasons") or []),
        "categories": [_public_category(item, people, public_ids) for item in categories],
    }


def _limit_category(category: dict[str, Any], limit: int) -> dict[str, Any]:
    rows = [row for row in category.get("rows") or [] if int(row.get("place") or 0) <= limit]
    return {**category, "rows": rows}


def _public_category(
    category: dict[str, Any],
    people: dict[int, dict[str, Any]],
    public_ids: set[int],
) -> dict[str, Any]:
    rows = []
    for row in category.get("rows") or []:
        player_id = int(row.get("global_player_id") or 0)
        person = people.get(player_id) or {"name": "", "country": "", "profile_hidden": False}
        results = []
        for result in row.get("results") or []:
            tournament_id = result.get("tournament_id")
            public = bool(tournament_id) and int(tournament_id) in public_ids
            results.append({**result, "public": public})
        rows.append({
            **row,
            "name": person["name"],
            "country": person["country"],
            "profile_hidden": person["profile_hidden"],
            "results": results,
        })
    answer = {
        "code": category.get("code"),
        "sight_class": category.get("sight_class"),
        "gender": category.get("gender"),
        "rows": rows,
    }
    if category.get("label"):
        answer["label"] = category["label"]
    return answer
