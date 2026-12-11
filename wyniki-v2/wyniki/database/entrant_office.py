"""Reads by entrant id for the office (stage 3.1, area 4).

Two questions the office used to answer by comparing names:
- which group a group-stage match belongs to, when the row does not say;
- whether a pair already has a result in a phase, before the office enters one.

Both now go by entrant ids where the rows have them, with the old name answer kept as a check:
a difference is logged as ``entrant_read_mismatch`` and the ids win, as in entrant_reads.py.
This module does not treat match_history as a result. The match row wins. An archive
row (no match) is the only history row that can still block a second entry, and it is
read through fetch_archive_match_history. A caller that passes a match id gets that
match's entrants; a match id that belongs to a different pair falls back to names.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .connection import db_conn
from .entrant_reads import mismatch, same_sides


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
        common = sorted(self.by_name.get(name_key(player1), set()) & self.by_name.get(name_key(player2), set()))
        by_names = common[0] if common else None
        first, second, name1, name2 = self.sides.get(int(match_id), (None,) * 4) if match_id else (None,) * 4
        if not first or not second or first == second:
            return by_names
        if not same_sides(player1, player2, name1, name2):
            return by_names  # an archive row linked to a court's reused match row: its ids are another match's
        shared = sorted(self.by_entrant.get(first, set()) & self.by_entrant.get(second, set()))
        by_ids = shared[0] if shared else None
        if by_ids == by_names:
            return by_ids
        if by_ids is None and (first not in self.by_entrant or second not in self.by_entrant):
            return by_names  # a side in no group by id: its membership cannot be told by ids
        mismatch("office_group", match_id=match_id, by_ids=by_ids, by_names=by_names)
        return by_ids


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
    tournament_id: int, phase: str, group_id: int, player1: str, player2: str, by_names: int | None,
    entrant1_id: int | None = None, entrant2_id: int | None = None,
) -> int | None:
    """The finished match of these two group members in this phase, by their entrant ids.

    `by_names` is the id the old exact-name lookup found; it is kept when a member has no id, or
    when that result itself has a side without an id. Caller ids win over resolving the display
    name, so two members who share a name stay two members."""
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
            entrants = {name: entrant for name, entrant in cursor.fetchall()}
            first, second = entrants.get(player1), entrants.get(player2)
        if not first or not second or first == second:
            return by_names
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
        by_ids = int(row[0]) if row else None
        if by_ids is None and by_names:
            cursor.execute("SELECT entrant1_id, entrant2_id FROM matches WHERE id = ?", (by_names,))
            named = cursor.fetchone()
            if named and (not named[0] or not named[1]):
                return by_names  # the result the names found has no ids: they cannot judge it
    if by_ids != by_names:
        mismatch("office_duplicate", group_id=group_id, by_ids=by_ids, by_names=by_names)
    return by_ids


def archive_group_result(
    tournament_id: int,
    phase: str,
    group_id: int,
    player1: str,
    player2: str,
    groups: OfficeGroups,
) -> int | None:
    """The archive history id of this pair in this group phase, or none.

    A row whose match_id points at a match is not read: that match is the result.
    The condition is the one in fetch_archive_match_history.
    """
    from .brackets import normalize_group_stage_phase
    from .history import fetch_archive_match_history

    wanted = normalize_group_stage_phase(phase)
    pair = tuple(sorted((name_key(player1), name_key(player2))))
    for row in fetch_archive_match_history(tournament_id=tournament_id):
        if normalize_group_stage_phase(row.get("phase")) != wanted:
            continue
        if groups.group_of(row.get("player_a"), row.get("player_b"), row.get("match_id")) != group_id:
            continue
        names = tuple(sorted((name_key(row.get("player_a")), name_key(row.get("player_b")))))
        if names == pair and row.get("id") is not None:
            return int(row["id"])
    return None
