"""What each player's matches in one category say: did they play, did they win.

Groups and the main and placement draws count; a consolation draw does not. A bye is no match.
"""
from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from .phase_codes import parse_phase
from .profile_place import _category_of, _phase_in_category
from .ranking_engine import MatchRecord


def match_records(bracket: dict[str, Any], category: str) -> dict[int, MatchRecord]:
    """Entrant -> their record, for everyone with a decided match."""
    played: set[int] = set()
    won: set[int] = set()
    walkover_won: set[int] = set()
    seen: set[int] = set()
    for winner, loser, walkover in _decided(bracket, category):
        seen |= {winner, loser}
        if walkover:
            walkover_won.add(winner)
        else:
            played |= {winner, loser}
            won.add(winner)
    return {who: MatchRecord(who in played, who in won, who in walkover_won) for who in seen}


def _decided(bracket: dict[str, Any], category: str) -> Iterator[tuple[int, int, bool]]:
    for group in bracket.get("groups") or []:
        name = str(group.get("name") or "")
        if _category_of(name) == category and "consolation" not in name.lower():
            yield from _pairs(group.get("decided") or [])
    for phase, slots in (bracket.get("knockout") or {}).items():
        code = parse_phase(phase)
        if _phase_in_category(phase, category) and not (code and code.draw.startswith("consolation")):
            yield from _pairs(slots)


def _by_sets(row: dict[str, Any]) -> int | None:
    """An older group match may have its sets and no winner written."""
    first, second = int(row.get("player1_sets") or 0), int(row.get("player2_sets") or 0)
    if first == second:
        return None
    return row.get("entrant1_id" if first > second else "entrant2_id")


def _pairs(rows: list[dict[str, Any]]) -> Iterator[tuple[int, int, bool]]:
    for row in rows:
        sides = [int(row[key]) for key in ("entrant1_id", "entrant2_id") if row.get(key)]
        winner = int(row.get("winner_entrant_id") or _by_sets(row) or 0)
        if len(sides) == 2 and winner in sides:
            loser = sides[1] if winner == sides[0] else sides[0]
            yield winner, loser, str(row.get("finish_reason") or "").lower() == "walkover"
