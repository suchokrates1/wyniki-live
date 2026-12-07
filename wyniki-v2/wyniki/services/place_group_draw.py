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


def ordered_place_group(slots: list[dict[str, Any]], rule: str | None = None) -> list[str] | None:
    """Finishing order of one place group, by the tournament's table rule. None until every pair has a winner."""
    names = place_group_names(slots)
    if len(names) < 2:
        return None
    expected = len(names) * (len(names) - 1) // 2
    stats = {name: {"wins": 0, "sets_won": 0, "sets_lost": 0, "games_won": 0, "games_lost": 0} for name in names}
    results: list[dict[str, str]] = []
    for slot in slots or []:
        left, right = _name(slot, "player1"), _name(slot, "player2")
        winner = str(slot.get("winner") or slot.get("winner_name") or "").strip()
        if left not in stats or right not in stats or winner not in (left, right):
            continue
        for item in slot.get("sets") or []:
            games_left, games_right = int(item.get("g1") or 0), int(item.get("g2") or 0)
            stats[left]["games_won"] += games_left
            stats[left]["games_lost"] += games_right
            stats[right]["games_won"] += games_right
            stats[right]["games_lost"] += games_left
            if games_left > games_right:
                stats[left]["sets_won"] += 1
                stats[right]["sets_lost"] += 1
            elif games_right > games_left:
                stats[right]["sets_won"] += 1
                stats[left]["sets_lost"] += 1
        stats[winner]["wins"] += 1
        results.append({"player_a": left, "player_b": right, "winner": winner})
    if len(results) < expected:
        return None
    rows = [
        {
            "name": name,
            **stats[name],
            "set_diff": stats[name]["sets_won"] - stats[name]["sets_lost"],
            "game_diff": stats[name]["games_won"] - stats[name]["games_lost"],
        }
        for name in sorted(names)
    ]
    ordered = order_standings(rows, results, table_order(rule or DEFAULT_TABLE_ORDER))
    return [row["name"] for row in ordered]
