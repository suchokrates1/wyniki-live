"""Place groups, the form of play used by Jingle Bells B1.

Three or more groups. Everyone who finished first meets in "Grupa 1. miejsc",
the second-place players in "Grupa 2. miejsc", and so on. The matches themselves
use the category's ordinary scoring.
"""
from __future__ import annotations

import re
from typing import Any

from ..database.bracket_standings import order_standings
from ..database.table_order import DEFAULT_TABLE_ORDER, table_order

_PLACE_GROUP = re.compile(r"^grupa\s+(\d+)\.\s*miejsc", re.IGNORECASE)
_PLACEHOLDER = re.compile(r"^\d+\.\s")


def place_group_rank(phase: str | None) -> int | None:
    suffix = str(phase or "").rsplit(" — ", 1)[-1].strip()
    found = _PLACE_GROUP.match(suffix)
    return int(found.group(1)) if found else None


def place_group_phase(prefix: str, rank: int) -> str:
    name = f"Grupa {rank}. miejsc"
    prefix = str(prefix or "").strip()
    return f"{prefix} — {name}" if prefix else name


def build_place_group_slots(prefix: str, groups: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One round robin per finishing rank. A rank with fewer than two players is skipped."""
    rankings = [list(group.get("ranking") or []) for group in groups or []]
    depth = max((len(ranking) for ranking in rankings), default=0)
    slots: list[dict[str, Any]] = []
    for rank in range(1, depth + 1):
        players = [ranking[rank - 1] for ranking in rankings if len(ranking) >= rank and ranking[rank - 1]]
        if len(players) < 2:
            continue
        phase = place_group_phase(prefix, rank)
        position = 1
        for left in range(len(players)):
            for right in range(left + 1, len(players)):
                slots.append({
                    "phase": phase,
                    "position": position,
                    "player1_name": players[left],
                    "player2_name": players[right],
                    "winner_to": None,
                    "loser_to": None,
                })
                position += 1
    return slots


def _name(slot: dict[str, Any], side: str) -> str:
    return str(slot.get(side) or slot.get(f"{side}_name") or "").strip()


def place_group_names(slots: list[dict[str, Any]]) -> list[str]:
    names: list[str] = []
    for slot in slots or []:
        for side in ("player1", "player2"):
            name = _name(slot, side)
            if name and not _PLACEHOLDER.match(name) and name not in names:
                names.append(name)
    return names


def _category_prefix(phase: str) -> str:
    text = str(phase or "")
    return text.rsplit(" — ", 1)[0].strip() if " — " in text else ""


def earlier_place_count(knockout: dict, phase: str) -> int | None:
    """How many players finished in an earlier place group of the same category.

    None when those groups are not stored, so the caller keeps the equal-size step.
    """
    rank = place_group_rank(phase)
    if not rank:
        return 0
    prefix = _category_prefix(phase)
    found = False
    total = 0
    for other, slots in (knockout or {}).items():
        other_rank = place_group_rank(other)
        if not other_rank or other_rank >= rank or _category_prefix(other) != prefix:
            continue
        found = True
        total += len(place_group_names(slots))
    return total if found else None


def _as_entrant(raw: Any) -> int | None:
    if isinstance(raw, bool) or raw is None or (isinstance(raw, str) and not raw.strip()):
        return None
    try:
        number = int(raw)
    except (TypeError, ValueError):
        return None
    return number or None


def _slot_entrant(slot: dict[str, Any], side: str) -> int | None:
    return _as_entrant(slot.get("entrant1_id" if side == "player1" else "entrant2_id"))


def _place_members(slots: list[dict[str, Any]]) -> list[tuple[str, int]]:
    found: list[tuple[str, int]] = []
    seen: set[int] = set()
    for slot in slots or []:
        for side in ("player1", "player2"):
            name = _name(slot, side)
            entrant = _slot_entrant(slot, side)
            if not name or _PLACEHOLDER.match(name) or not entrant or entrant in seen:
                continue
            seen.add(entrant)
            found.append((name, entrant))
    return found


def ordered_place_group(slots: list[dict[str, Any]], rule: str | None = None) -> list[str] | None:
    """Finishing order of one place group, by the tournament's table rule. None until every pair has a winner."""
    members = _place_members(slots)
    if len(members) < 2:
        return None
    names = {entrant: name for name, entrant in members}
    expected = len(members) * (len(members) - 1) // 2
    stats = {entrant: {"wins": 0, "sets_won": 0, "sets_lost": 0, "games_won": 0, "games_lost": 0} for _, entrant in members}
    results: list[dict[str, int | None]] = []
    for slot in slots or []:
        left, right = _slot_entrant(slot, "player1"), _slot_entrant(slot, "player2")
        if left not in stats or right not in stats or left == right:
            continue
        sets = slot.get("sets") or []
        wins_left = wins_right = 0
        for item in sets:
            games_left, games_right = int(item.get("g1") or 0), int(item.get("g2") or 0)
            stats[left]["games_won"] += games_left
            stats[left]["games_lost"] += games_right
            stats[right]["games_won"] += games_right
            stats[right]["games_lost"] += games_left
            if games_left > games_right:
                stats[left]["sets_won"] += 1
                stats[right]["sets_lost"] += 1
                wins_left += 1
            elif games_right > games_left:
                stats[right]["sets_won"] += 1
                stats[left]["sets_lost"] += 1
                wins_right += 1
        winner = _as_entrant(slot.get("winner_entrant_id"))
        if winner not in (left, right):
            if wins_left > wins_right:
                winner = left
            elif wins_right > wins_left:
                winner = right
            else:
                continue
        stats[winner]["wins"] += 1
        results.append({"player_a": left, "player_b": right, "winner": winner})
    if len(results) < expected:
        return None
    rows = [
        {
            "name": names[entrant],
            "entrant_id": entrant,
            **stats[entrant],
            "set_diff": stats[entrant]["sets_won"] - stats[entrant]["sets_lost"],
            "game_diff": stats[entrant]["games_won"] - stats[entrant]["games_lost"],
        }
        for _, entrant in members
    ]
    ordered = order_standings(rows, results, table_order(rule or DEFAULT_TABLE_ORDER), key="entrant_id")
    return [row["name"] for row in ordered]
