"""Place groups, the form of play used by Jingle Bells B1.

Three or more groups. Everyone who finished first meets in "Grupa 1. miejsc",
the second-place players in "Grupa 2. miejsc", and so on. The matches themselves
use the category's ordinary scoring.
"""
from __future__ import annotations

import re
from typing import Any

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


def _points(slot: dict[str, Any]) -> tuple[int, int]:
    left = right = 0
    for item in slot.get("sets") or []:
        left += int(item.get("g1") or 0)
        right += int(item.get("g2") or 0)
    return left, right


def ordered_place_group(slots: list[dict[str, Any]]) -> list[str] | None:
    """Finishing order of one place group. None until every pair has a winner."""
    names: list[str] = []
    for slot in slots or []:
        for side in ("player1", "player2"):
            name = _name(slot, side)
            if name and not _PLACEHOLDER.match(name) and name not in names:
                names.append(name)
    if len(names) < 2:
        return None
    expected = len(names) * (len(names) - 1) // 2
    played: list[tuple[str, str, str]] = []
    points = {name: [0, 0] for name in names}
    for slot in slots or []:
        left, right = _name(slot, "player1"), _name(slot, "player2")
        winner = str(slot.get("winner") or slot.get("winner_name") or "").strip()
        if left not in points or right not in points or winner not in (left, right):
            continue
        scored = _points(slot)
        points[left][0] += scored[0]
        points[left][1] += scored[1]
        points[right][0] += scored[1]
        points[right][1] += scored[0]
        played.append((left, right, winner))
    if len(played) < expected:
        return None

    def wins(name: str, among: set[str] | None = None) -> int:
        return sum(1 for left, right, winner in played if winner == name and (among is None or {left, right} <= among))

    def order(pool: list[str]) -> list[str]:
        if len(pool) < 2:
            return pool
        among = set(pool)
        blocks: list[list[str]] = []
        for name in sorted(pool, key=lambda item: (-wins(item, among), item)):
            if blocks and wins(blocks[-1][0], among) == wins(name, among):
                blocks[-1].append(name)
            else:
                blocks.append([name])
        if len(blocks) == 1:
            tied = blocks[0]
            diff = sorted(tied, key=lambda item: (-(points[item][0] - points[item][1]), -points[item][0], item))
            if len({points[item][0] - points[item][1] for item in tied}) > 1 or len({points[item][0] for item in tied}) > 1:
                return diff
            return sorted(tied)
        return [name for block in blocks for name in order(block)]

    return order(names)
