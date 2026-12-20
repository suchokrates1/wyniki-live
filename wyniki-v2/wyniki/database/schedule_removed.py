"""Remember group and knockout fixtures the office deleted."""
import json
from typing import Any

from ..services.teams import competitor_identity_key
from .connection import fetch_app_settings, upsert_app_settings


def _removed_fixtures_key(tournament_id: int) -> str:
    return f"schedule_removed_fixtures_{int(tournament_id)}"


def _group_fixture_key(phase: Any, player1_name: Any, player2_name: Any) -> str:
    pair = sorted([competitor_identity_key(player1_name), competitor_identity_key(player2_name)])
    return f"{str(phase or '').strip().casefold()}|{pair[0]}|{pair[1]}"


def _knockout_fixture_key(source_ref_id: Any) -> str:
    return f"ko|{source_ref_id}"


def load_removed_fixtures(tournament_id: int) -> set:
    """Group/knockout fixtures the office deleted; ensure_* must not rebuild them."""
    key = _removed_fixtures_key(tournament_id)
    # strict: read as empty, the deleted fixtures would be rebuilt, or the list overwritten
    raw = fetch_app_settings([key], strict=True).get(key)
    try:
        values = json.loads(raw) if raw else []
    except (ValueError, TypeError):
        values = []
    return {str(value) for value in values if value}


def _remember_removed_fixtures(tournament_id: int, rows: list[dict[str, Any]]) -> None:
    keys = set()
    for row in rows:
        source = str(row.get("source_type") or "").lower()
        if source == "group":
            keys.add(_group_fixture_key(row.get("phase"), row.get("player1_name"), row.get("player2_name")))
        elif source == "knockout" and row.get("source_ref_id"):
            keys.add(_knockout_fixture_key(row.get("source_ref_id")))
    if not keys:
        return
    merged = load_removed_fixtures(tournament_id) | keys
    upsert_app_settings({_removed_fixtures_key(tournament_id): json.dumps(sorted(merged))})


def clear_removed_fixtures(tournament_id: int) -> None:
    """Forget deleted fixtures so "Generuj mecze" (or a new draw) rebuilds everything."""
    upsert_app_settings({_removed_fixtures_key(tournament_id): json.dumps([])})
