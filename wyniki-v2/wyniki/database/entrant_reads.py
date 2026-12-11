"""Reads by entrant id (stage 3.1), one area at a time, with the name match kept as a check.

During the transition every switched read also does the old name match. When the two disagree
the id wins (it was written by the database itself, see entrant_triggers.py) and the
disagreement is logged as ``entrant_read_mismatch`` with the area, so the log counts them.
A read whose ids are missing falls back to the names, as before.

Area 1, the knockout: which open slot a finished match belongs to, which side of it won, and
the entrant id that travels with the name into the next round.
"""
from __future__ import annotations

import sqlite3
from collections.abc import Callable
from typing import Any

from ..config import logger

SameSide = Callable[[str | None, str | None], bool]


def mismatch(area: str, **fields: object) -> None:
    logger.warning("entrant_read_mismatch", area=area, **fields)


def _side_key(name: str | None) -> str:
    """Case and spacing aside; a pair's partners in either order."""
    parts = [" ".join(part.lower().split()) for part in (name or "").split("/")]
    return " / ".join(sorted(parts)) if len(parts) > 1 else parts[0]


def same_side(saved: str | None, played: str | None, *, surname: bool = True) -> bool:
    """A saved name for a side: the match's own (case and spacing aside), or, for a single
    player, their surname alone as older tablets saved it. A pair's label never matches a surname,
    and a pair is the same with its partners in either order."""
    saved_key, played_key = _side_key(saved), _side_key(played)
    if not saved_key:
        return False
    if saved_key == played_key:
        return True
    return surname and " " not in saved_key and "/" not in played_key and played_key.split()[-1:] == [saved_key]


def same_sides(a: str | None, b: str | None, first: str | None, second: str | None) -> bool:
    """Whether a row naming sides a and b is about the match whose sides are first and second."""
    return (same_side(a, first) and same_side(b, second)) or (same_side(a, second) and same_side(b, first))


def knockout_slots(cursor: sqlite3.Cursor, tournament_id: int, phase: str, *, decided: bool = False) -> list[sqlite3.Row]:
    """Slots with both sides named, the match's own phase first: the undecided ones, or with
    `decided` all of them, decided first (a correction looks for the slot it once decided)."""
    where, order = ("", "CASE WHEN winner_name IS NULL THEN 1 ELSE 0 END,") if decided else ("AND winner_name IS NULL", "")
    cursor.execute(
        f"""
        SELECT id, phase, position, winner_name, winner_to, loser_to, player1_name, player2_name,
               entrant1_id, entrant2_id
        FROM bracket_knockout
        WHERE tournament_id = ? {where}
          AND player1_name IS NOT NULL AND player2_name IS NOT NULL
        ORDER BY CASE WHEN phase = ? THEN 0 ELSE 1 END, {order} id
        """,
        (tournament_id, phase),
    )
    return list(cursor.fetchall())


def _by_ids(slots: list[sqlite3.Row], first: int | None, second: int | None) -> sqlite3.Row | None:
    if not first or not second or first == second:
        return None
    wanted = {first, second}
    return next((row for row in slots if {row["entrant1_id"], row["entrant2_id"]} == wanted), None)


def _by_names(slots: list[sqlite3.Row], p1: str, p2: str, same: SameSide) -> sqlite3.Row | None:
    for row in slots:
        a, b = row["player1_name"], row["player2_name"]
        if (same(a, p1) and same(b, p2)) or (same(a, p2) and same(b, p1)):
            return row
    return None


def _pick(slots: list[sqlite3.Row], match: Any, same: SameSide, area: str) -> sqlite3.Row | None:
    by_ids = _by_ids(slots, match["entrant1_id"], match["entrant2_id"])
    by_names = _by_names(slots, match["player1_name"], match["player2_name"], same)
    if by_ids is not None and by_names is not None and by_ids["id"] == by_names["id"]:
        return by_ids
    known = bool(match["entrant1_id"] and match["entrant2_id"])
    if by_ids is None and by_names is not None and known and by_names["entrant1_id"] and by_names["entrant2_id"]:
        # the slot the names point at holds two other entrants: the ids say it is not this match's
        mismatch(area, match_id=match["id"], by_ids=None, by_names=by_names["id"])
        return None
    if by_ids is not None or (known and by_names is not None):
        mismatch(area, match_id=match["id"],
                 by_ids=by_ids["id"] if by_ids is not None else None,
                 by_names=by_names["id"] if by_names is not None else None)
    # names only where the ids cannot tell: the match or the slot has none
    return by_ids if by_ids is not None else by_names


def knockout_slot_for(
    cursor: sqlite3.Cursor, tournament_id: int, match: sqlite3.Row, same: SameSide,
) -> sqlite3.Row | None:
    """The open slot this finished match was played in, or None."""
    return _pick(knockout_slots(cursor, tournament_id, match["phase"] or ""), match, same, "knockout_slot")


def match_sides(cursor: sqlite3.Cursor, match_id: int | None, player1: str, player2: str) -> dict[str, Any]:
    """The two sides of a match as given, with their entrant ids when the match row has them."""
    ids = cursor.execute("SELECT entrant1_id, entrant2_id FROM matches WHERE id = ?", (match_id,)).fetchone() if match_id else None
    return {"id": match_id, "player1_name": player1, "player2_name": player2,
            "entrant1_id": ids[0] if ids else None, "entrant2_id": ids[1] if ids else None}


def decided_knockout_slot(
    cursor: sqlite3.Cursor, tournament_id: int, match: Any, phase: str | None, same: SameSide,
) -> sqlite3.Row | None:
    """The slot a corrected match was played in, decided or not (a correction, or its check)."""
    return _pick(knockout_slots(cursor, tournament_id, phase or "", decided=True), match, same, "knockout_correction")


def slot_side(slot: sqlite3.Row, name: str | None, same: SameSide, match: Any = None) -> int | None:
    """1 or 2: the side of the slot this name stands for: the slot's own spelling, then the
    entrant of the match side with this name, then the name match."""
    for side, column in ((1, "player1_name"), (2, "player2_name")):
        if name and name == slot[column]:
            return side
    for index in (1, 2):
        entrant = match[f"entrant{index}_id"] if match is not None and name == match[f"player{index}_name"] else None
        if entrant and entrant in (slot["entrant1_id"], slot["entrant2_id"]):
            return 1 if entrant == slot["entrant1_id"] else 2
    return 1 if same(name, slot["player1_name"]) else 2 if same(name, slot["player2_name"]) else None


def winning_side(slot: sqlite3.Row, match: sqlite3.Row, winner: str, same: SameSide) -> int | None:
    """1 or 2: the side of the slot that won: by the winner's entrant id; without one (a result
    decided by sets has no winner name to resolve) by the entrant of the match side that won."""
    by_names = 1 if same(winner, slot["player1_name"]) else 2 if same(winner, slot["player2_name"]) else None
    winner_id = match["winner_entrant_id"]
    if not winner_id:
        by_sides = slot_side(slot, winner, same, match)
        if by_names is not None and by_sides != by_names:
            mismatch("knockout_winner", match_id=match["id"], slot_id=slot["id"], by_id=by_sides, by_names=by_names)
        return by_sides
    by_id = 1 if winner_id == slot["entrant1_id"] else 2 if winner_id == slot["entrant2_id"] else None
    if by_id is None:
        return by_names
    if by_id != by_names:
        mismatch("knockout_winner", match_id=match["id"], slot_id=slot["id"], by_id=by_id, by_names=by_names)
    return by_id



# Area 2, the group table: which finished matches a group's table counts.

def group_members(cursor: sqlite3.Cursor, group_id: int) -> list[tuple[str, int | None]]:
    cursor.execute("SELECT player_name, entrant_id FROM bracket_group_players WHERE group_id = ?", (group_id,))
    return [(row[0], row[1]) for row in cursor.fetchall()]


def group_matches(
    cursor: sqlite3.Cursor, tournament_id: int, group_id: int, members: list[tuple[str, int | None]],
    by_names: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """The group's finished matches by its members' entrant ids, named as the group names them.

    `by_names` is what the old surname match found: it is returned unchanged when a member has no
    entrant id, and compared otherwise (a difference is logged, the ids win)."""
    names = {entrant: name for name, entrant in members if entrant}
    if len(members) < 2 or len(names) != len(members):
        return by_names
    from .phase_columns import group_stage

    marks = ",".join("?" * len(names))
    cursor.execute(
        f"""
        SELECT id, player1_name, player2_name, player1_sets, player2_sets, sets_history, created_at,
               winner_name, finish_reason, result_note, entrant1_id, entrant2_id, winner_entrant_id
        FROM matches
        WHERE status = 'finished' AND COALESCE(finish_reason, 'normal') != 'test'
          AND tournament_id = ? AND {group_stage(cursor, "matches")}
          AND entrant1_id IN ({marks}) AND entrant2_id IN ({marks}) AND entrant1_id <> entrant2_id
        ORDER BY created_at, id
        """,
        (tournament_id, *names, *names),
    )
    found = []
    for row in cursor.fetchall():
        match = dict(row)
        sent = {match["player1_name"]: match["entrant1_id"], match["player2_name"]: match["entrant2_id"]}
        winner = match.pop("winner_entrant_id") or sent.get(match["winner_name"])
        match["player1_name"], match["player2_name"] = names[match.pop("entrant1_id")], names[match.pop("entrant2_id")]
        if winner in names:
            match["winner_name"] = names[winner]
        found.append(match)
    new = {int(row["id"]) for row in found}
    # a match the names found but the ids cannot judge (a side has none) still counts
    for row in by_names:
        if int(row["id"]) not in new and not all(cursor.execute(
                "SELECT entrant1_id, entrant2_id FROM matches WHERE id = ?", (row["id"],)).fetchone() or (None,)):
            found.append(row)
            new.add(int(row["id"]))
    old = {int(row["id"]) for row in by_names}
    if old != new:
        mismatch("group_matches", group_id=group_id, by_ids_only=sorted(new - old), by_names_only=sorted(old - new))
    found.sort(key=lambda row: (row.get("created_at") or "", int(row["id"])))
    return found


# Area 3, linking a match to its row in the plan.

IDS_FIRST = "CASE WHEN entrant1_id IS NOT NULL AND entrant2_id IS NOT NULL THEN 0 ELSE 1 END"


def _as_id(value: Any) -> int | None:
    if isinstance(value, bool) or value is None or (isinstance(value, str) and not value.strip()):
        return None
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number or None


def pair_clause_for(
    first: Any, second: Any, name_clause: str, name_params: tuple[Any, ...],
) -> tuple[str, tuple[Any, ...]]:
    """SQL for one pair: the two entrant ids, either side round.

    A row missing an id still matches by name. Without two distinct ids the clause is the
    name comparison alone."""
    left, right = _as_id(first), _as_id(second)
    if not left or not right or left == right:
        return name_clause, tuple(name_params)
    clause = (f"((entrant1_id = ? AND entrant2_id = ?) OR (entrant1_id = ? AND entrant2_id = ?)"
              f" OR ((entrant1_id IS NULL OR entrant2_id IS NULL) AND {name_clause}))")
    return clause, (left, right, right, left, *name_params)


def schedule_pair(
    cursor: sqlite3.Cursor, match_id: int, name_clause: str, name_params: tuple[Any, ...],
) -> tuple[str, tuple[Any, ...]]:
    """The plan rows of this match's pair. A match without ids uses only names."""
    ids = cursor.execute("SELECT entrant1_id, entrant2_id FROM matches WHERE id = ?", (match_id,)).fetchone()
    first, second = (ids[0], ids[1]) if ids else (None, None)
    return pair_clause_for(first, second, name_clause, name_params)


def _value(row: Any, key: str) -> Any:
    if row is None:
        return None
    try:
        return row[key]
    except (KeyError, IndexError, TypeError):
        return getattr(row, key, None)


def choose_id_row(area: str, by_ids: Any, by_names: Any, *, known: bool, **fields: object) -> Any:
    """The row the ids pick. The name row stands only when the ids cannot judge it.

    Same rule as the knockout slot pick: a difference is logged and the ids win; a name row
    that itself carries two other entrants is not this pair."""
    if by_ids is not None and by_names is not None and _value(by_ids, "id") == _value(by_names, "id"):
        return by_ids
    named_ids = bool(_value(by_names, "entrant1_id") and _value(by_names, "entrant2_id"))
    if by_ids is None and by_names is not None and known and named_ids:
        mismatch(area, by_ids=None, by_names=_value(by_names, "id"), **fields)
        return None
    if by_ids is not None or (known and by_names is not None):
        mismatch(area, by_ids=_value(by_ids, "id"), by_names=_value(by_names, "id"), **fields)
    return by_ids if by_ids is not None else by_names


def compare_pick(area: str, match_id: int, by_ids: Any, by_names: Any) -> None:
    """Log when the row picked by ids is not the one the names alone would pick."""
    first = by_ids["id"] if by_ids is not None else None
    second = by_names["id"] if by_names is not None else None
    if first != second:
        mismatch(area, match_id=match_id, by_ids=first, by_names=second)
