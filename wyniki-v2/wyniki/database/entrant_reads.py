"""Reads by entrant id (stage 3.1).

A side is the entrant id the database stored beside the name. Two people can share a
surname, so a read that has no ids does not guess: it logs once and matches nothing.
Names stay the text a person typed, or the snapshot a trigger filled an id from.
"""
from __future__ import annotations

import sqlite3
from typing import Any

from ..config import logger

_logged: set[str] = set()


def missing_ids(area: str, **fields: object) -> None:
    """One warning per area: this read had no entrant ids, so it matched nothing."""
    if area in _logged:
        return
    _logged.add(area)
    logger.warning("entrant_ids_missing", area=area, **fields)


def _side_key(name: str | None) -> str:
    """Case and spacing aside; a pair's partners in either order."""
    parts = [" ".join(part.lower().split()) for part in (name or "").split("/")]
    return " / ".join(sorted(parts)) if len(parts) > 1 else parts[0]


def same_side(saved: str | None, played: str | None, *, surname: bool = True) -> bool:
    """Whether two labels are the same snapshot: case and spacing aside, partners either way.

    A single surname matches a full name only when `surname` is set. Reads do not use that
    to choose a person; a history row still uses it to see that it names the match it points at.
    """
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
               entrant1_id, entrant2_id, winner_entrant_id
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


def knockout_slot_for(cursor: sqlite3.Cursor, tournament_id: int, match: sqlite3.Row) -> sqlite3.Row | None:
    """The open slot this finished match was played in, or None."""
    found = _by_ids(knockout_slots(cursor, tournament_id, match["phase"] or ""), match["entrant1_id"], match["entrant2_id"])
    if found is None and not (match["entrant1_id"] and match["entrant2_id"]):
        missing_ids("knockout_slot", match_id=match["id"])
    return found


def match_sides(cursor: sqlite3.Cursor, match_id: int | None, player1: str, player2: str) -> dict[str, Any]:
    """The two sides of a match as given, with their entrant ids when the match row has them."""
    ids = cursor.execute(
        "SELECT entrant1_id, entrant2_id, winner_entrant_id FROM matches WHERE id = ?",
        (match_id,),
    ).fetchone() if match_id else None
    return {
        "id": match_id,
        "player1_name": player1,
        "player2_name": player2,
        "entrant1_id": ids[0] if ids else None,
        "entrant2_id": ids[1] if ids else None,
        "winner_entrant_id": ids[2] if ids else None,
    }


def decided_knockout_slot(
    cursor: sqlite3.Cursor, tournament_id: int, match: Any, phase: str | None,
) -> sqlite3.Row | None:
    """The slot a corrected match was played in, decided or not."""
    found = _by_ids(
        knockout_slots(cursor, tournament_id, phase or "", decided=True),
        match["entrant1_id"], match["entrant2_id"],
    )
    if found is None and not (match["entrant1_id"] and match["entrant2_id"]):
        missing_ids("knockout_correction", match_id=match["id"])
    return found


def _entrant_of_name(match: Any, name: str | None) -> int | None:
    """The entrant of the match side whose stored name is exactly `name`."""
    if not name:
        return None
    for index in (1, 2):
        if name == match[f"player{index}_name"]:
            return _as_id(match[f"entrant{index}_id"])
    return None


def slot_side(slot: sqlite3.Row, name: str | None, match: Any = None) -> int | None:
    """1 or 2: the side of the slot this name stands for.

    The slot's own spelling, then the entrant of the match side with this name.
    A different spelling is not guessed from a surname.
    """
    for side, column in ((1, "player1_name"), (2, "player2_name")):
        if name and name == slot[column]:
            return side
    entrant = _entrant_of_name(match, name) if match is not None else None
    if entrant and entrant == slot["entrant1_id"]:
        return 1
    if entrant and entrant == slot["entrant2_id"]:
        return 2
    return None


def winning_side(slot: sqlite3.Row, match: sqlite3.Row, winner: str) -> int | None:
    """1 or 2: the side of the slot that won, by entrant id.

    A result decided by sets has no winner id of its own. The winner name is one of the
    match's own side names, and that side's entrant picks the slot.
    """
    winner_id = _as_id(match["winner_entrant_id"]) or _entrant_of_name(match, winner)
    if winner_id == slot["entrant1_id"]:
        return 1
    if winner_id == slot["entrant2_id"]:
        return 2
    if not winner_id:
        missing_ids("knockout_winner", match_id=match["id"], slot_id=slot["id"])
    return None


def group_members(cursor: sqlite3.Cursor, group_id: int) -> list[tuple[str, int | None]]:
    cursor.execute("SELECT player_name, entrant_id FROM bracket_group_players WHERE group_id = ?", (group_id,))
    return [(row[0], row[1]) for row in cursor.fetchall()]


def group_matches(
    cursor: sqlite3.Cursor, tournament_id: int, group_id: int, members: list[tuple[str, int | None]],
) -> list[dict[str, Any]]:
    """The group's finished matches by its members' entrant ids, named as the group names them.

    A member with no entrant id is not in the table. Their matches are not guessed from a surname.
    """
    names = {entrant: name for name, entrant in members if entrant}
    if len(members) < 2 or len(names) != len(members):
        missing_ids("group_matches", group_id=group_id)
    if len(names) < 2:
        return []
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
        winner = match["winner_entrant_id"] or sent.get(match["winner_name"])
        match["player1_name"], match["player2_name"] = names[match["entrant1_id"]], names[match["entrant2_id"]]
        if winner in names:
            match["winner_name"] = names[winner]
            match["winner_entrant_id"] = winner
        found.append(match)
    found.sort(key=lambda row: (row.get("created_at") or "", int(row["id"])))
    return found


def _as_id(value: Any) -> int | None:
    if isinstance(value, bool) or value is None or (isinstance(value, str) and not value.strip()):
        return None
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number or None


def pair_clause_for(first: Any, second: Any) -> tuple[str, tuple[Any, ...]]:
    """SQL for one pair: the two entrant ids, either side round. No ids, no row."""
    left, right = _as_id(first), _as_id(second)
    if not left or not right or left == right:
        missing_ids("schedule_pair")
        return "0", ()
    clause = "((entrant1_id = ? AND entrant2_id = ?) OR (entrant1_id = ? AND entrant2_id = ?))"
    return clause, (left, right, right, left)


def schedule_pair(cursor: sqlite3.Cursor, match_id: int) -> tuple[str, tuple[Any, ...]]:
    """The plan rows of this match's pair. A match without ids links to none."""
    ids = cursor.execute("SELECT entrant1_id, entrant2_id FROM matches WHERE id = ?", (match_id,)).fetchone()
    first, second = (ids[0], ids[1]) if ids else (None, None)
    return pair_clause_for(first, second)
