"""Reads by entrant id for the office (stage 3.1, area 4).

Two questions:
- which group a group-stage match belongs to, when the row does not say;
- whether a pair already has a result in a phase, before the office enters one.

Both go by entrant ids. A typed pair with no ids is resolved to the group members
of those exact names, and the match is then read by those ids. A row that still
has none is not a match.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .connection import db_conn
from .entrant_reads import missing_ids


def name_key(value: str | None) -> str:
    return " ".join((value or "").strip().lower().split())


@dataclass
class OfficeGroups:
    """Who is in which group, by name and by entrant, and the entrants of each match."""

    by_name: dict[str, set[int]] = field(default_factory=dict)
    by_entrant: dict[int, set[int]] = field(default_factory=dict)
    # match id -> (entrant 1, entrant 2, name 1, name 2)
    sides: dict[int, tuple[Any, Any, Any, Any]] = field(default_factory=dict)

    def group_of(self, player1: str | None, player2: str | None, match_id: int | None = None) -> int | None:
        """The group of this match. Without a match id, the names are what the office typed."""
        if not match_id:
            common = sorted(self.by_name.get(name_key(player1), set()) & self.by_name.get(name_key(player2), set()))
            return common[0] if common else None
        first, second, _name1, _name2 = self.sides.get(int(match_id), (None,) * 4)
        if not first or not second or first == second:
            missing_ids("office_group", match_id=match_id)
            return None
        shared = sorted(self.by_entrant.get(first, set()) & self.by_entrant.get(second, set()))
        return shared[0] if shared else None


def office_groups(tournament_id: int, groups: list[dict[str, Any]]) -> OfficeGroups:
    index = OfficeGroups()
    for group in groups:
        for player in group.get("players", []):
            index.by_name.setdefault(name_key(player.get("name")), set()).add(int(group["id"]))
    with db_conn() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT gp.group_id, gp.entrant_id FROM bracket_group_players gp
            JOIN bracket_groups g ON g.id = gp.group_id WHERE g.tournament_id = ?
            """,
            (tournament_id,),
        )
        for group_id, entrant_id in cursor.fetchall():
            if entrant_id:
                index.by_entrant.setdefault(int(entrant_id), set()).add(int(group_id))
        cursor.execute(
            "SELECT id, entrant1_id, entrant2_id, player1_name, player2_name FROM matches WHERE tournament_id = ?",
            (tournament_id,),
        )
        index.sides = {int(row[0]): (row[1], row[2], row[3], row[4]) for row in cursor.fetchall()}
    return index


def finished_group_pair(
    tournament_id: int, phase: str, group_id: int, player1: str, player2: str,
    entrant1_id: int | None = None, entrant2_id: int | None = None,
) -> int | None:
    """The finished match of these two group members in this phase, by their entrant ids.

    Caller ids win over resolving the display name, so two members who share a name stay
    two members. A typed pair is the exact name of a group member, and only then the id.
    """
    from .entrant_reads import _as_id

    with db_conn() as conn:
        cursor = conn.cursor()
        passed1, passed2 = _as_id(entrant1_id), _as_id(entrant2_id)
        first: int | None
        second: int | None
        if passed1 and passed2 and passed1 != passed2:
            first, second = passed1, passed2
        else:
            cursor.execute(
                "SELECT player_name, entrant_id FROM bracket_group_players WHERE group_id = ? AND player_name IN (?, ?)",
                (group_id, player1, player2),
            )
            entrants = {name: entrant for name, entrant in cursor.fetchall() if entrant}
            first, second = entrants.get(player1), entrants.get(player2)
        if not first or not second or first == second:
            missing_ids("office_duplicate", group_id=group_id)
            return None
        cursor.execute(
            """
            SELECT id FROM matches
            WHERE tournament_id = ? AND phase = ? AND status = 'finished' AND bracket_group_id = ?
              AND ((entrant1_id = ? AND entrant2_id = ?) OR (entrant1_id = ? AND entrant2_id = ?))
            ORDER BY id LIMIT 1
            """,
            (tournament_id, phase, group_id, first, second, second, first),
        )
        row = cursor.fetchone()
    return int(row[0]) if row else None
