"""3rd and 4th from the group table when the semifinals had no match for bronze.

The two players who lost a semifinal are the pair that match would have been.
Their results in the groups decide the order. A match that itself awards 3rd
stays the result, and a full tie on the table leaves the place unset.
"""
from __future__ import annotations

from ..database.bracket_standings import order_standings
from ..database.table_order import table_order
from .profile_place import (
    _category_of, _entrant_ids, _is_semifinal, _is_side_draw, _phase_in_category, _place_of, _subject_in_slot,
)


def _slot_loser_id(slot: dict) -> int | None:
    winner = slot.get("winner_entrant_id")
    left, right = slot.get("entrant1_id"), slot.get("entrant2_id")
    if winner and winner == left:
        return int(right) if right else None
    if winner and winner == right:
        return int(left) if left else None
    return None


def _standing_row(row: dict) -> dict:
    sets_won = int(row.get("sets_won") or 0)
    sets_lost = int(row.get("sets_lost") or 0)
    games_won = int(row.get("games_won") or 0)
    games_lost = int(row.get("games_lost") or 0)
    set_diff = row.get("set_diff")
    game_diff = row.get("game_diff")
    return {
        "name": row.get("name") or "",
        "wins": int(row.get("wins") or 0),
        "sets_won": sets_won,
        "sets_lost": sets_lost,
        "games_won": games_won,
        "games_lost": games_lost,
        "set_diff": sets_won - sets_lost if set_diff is None else int(set_diff),
        "game_diff": games_won - games_lost if game_diff is None else int(game_diff),
    }


def _places(bracket: dict, category: str) -> dict[int, int]:
    phases = [
        (phase, slots)
        for phase, slots in (bracket.get("knockout") or {}).items()
        if _phase_in_category(phase, category) and not _is_side_draw(phase)
    ]
    if any(_place_of(phase, True) == 3 or _place_of(phase, False) == 3 for phase, _slots in phases):
        return {}
    losers: list[int] = []
    for phase, slots in phases:
        if not _is_semifinal(phase):
            continue
        for slot in slots:
            loser = _slot_loser_id(slot)
            if not loser:
                return {}
            if loser not in losers:
                losers.append(loser)
    if len(losers) < 2:
        return {}
    rows_by_id: dict[int, dict] = {}
    results = []
    for group in bracket.get("groups") or []:
        if _category_of(group.get("name") or "") != category:
            continue
        for row in group.get("standings") or []:
            if row.get("entrant_id") and row.get("name"):
                rows_by_id[int(row["entrant_id"])] = _standing_row(row)
        for match in group.get("matches") or []:
            results.append({
                "winner": match.get("winner") or "",
                "player_a": match.get("player_a") or "",
                "player_b": match.get("player_b") or "",
            })
    rows = [rows_by_id.get(entrant) for entrant in losers]
    if any(row is None for row in rows):
        return {}
    rule = table_order((bracket.get("tournament") or {}).get("table_order"))
    ranked = order_standings(rows, results, rule)
    flipped = order_standings(list(reversed(rows)), results, rule)
    if ranked[0]["name"] != flipped[0]["name"]:
        return {}
    entrant_of = {row["name"]: entrant for entrant, row in rows_by_id.items()}
    places = {entrant_of[ranked[0]["name"]]: 3}
    if len(ranked) > 1 and ranked[1]["name"] == flipped[1]["name"]:
        places[entrant_of[ranked[1]["name"]]] = 4
    return places


def place_from_semifinal_table(bracket: dict, subject) -> int | None:
    """The subject's 3rd or 4th, taken from the group table of the semifinal losers."""
    seen: set[str] = set()
    for phase, slots in (bracket.get("knockout") or {}).items():
        if _is_side_draw(phase) or not _is_semifinal(phase):
            continue
        if not any(_subject_in_slot(subject, slot) for slot in slots):
            continue
        category = _category_of(phase)
        if category in seen:
            continue
        seen.add(category)
        for entrant, place in _places(bracket, category).items():
            if entrant in _entrant_ids(subject):
                return place
    return None
