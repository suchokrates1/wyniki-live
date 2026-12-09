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

from ..config import logger

SameSide = Callable[[str | None, str | None], bool]


def mismatch(area: str, **fields: object) -> None:
    logger.warning("entrant_read_mismatch", area=area, **fields)


def open_knockout_slots(cursor: sqlite3.Cursor, tournament_id: int, phase: str) -> list[sqlite3.Row]:
    """Undecided slots with both sides named, the match's own phase first."""
    cursor.execute(
        """
        SELECT id, phase, position, winner_to, loser_to, player1_name, player2_name,
               entrant1_id, entrant2_id
        FROM bracket_knockout
        WHERE tournament_id = ? AND winner_name IS NULL
          AND player1_name IS NOT NULL AND player2_name IS NOT NULL
        ORDER BY CASE WHEN phase = ? THEN 0 ELSE 1 END, id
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


def knockout_slot_for(
    cursor: sqlite3.Cursor, tournament_id: int, match: sqlite3.Row, same: SameSide,
) -> sqlite3.Row | None:
    """The open slot this finished match was played in, or None."""
    slots = open_knockout_slots(cursor, tournament_id, match["phase"] or "")
    by_ids = _by_ids(slots, match["entrant1_id"], match["entrant2_id"])
    by_names = _by_names(slots, match["player1_name"], match["player2_name"], same)
    if by_ids is not None and by_names is not None and by_ids["id"] == by_names["id"]:
        return by_ids
    known = bool(match["entrant1_id"] and match["entrant2_id"])
    if by_ids is None and by_names is not None and known and by_names["entrant1_id"] and by_names["entrant2_id"]:
        # the slot the names point at holds two other entrants: the ids say it is not this match's
        mismatch("knockout_slot", match_id=match["id"], tournament_id=tournament_id, by_ids=None, by_names=by_names["id"])
        return None
    if by_ids is not None or (known and by_names is not None):
        mismatch("knockout_slot", match_id=match["id"], tournament_id=tournament_id,
                 by_ids=by_ids["id"] if by_ids is not None else None,
                 by_names=by_names["id"] if by_names is not None else None)
    # names only where the ids cannot tell: the match or the slot has none
    return by_ids if by_ids is not None else by_names


def winning_side(slot: sqlite3.Row, match: sqlite3.Row, winner: str, same: SameSide) -> int | None:
    """1 or 2: the side of the slot that won, by the winner's entrant id, else by name."""
    by_names = 1 if same(winner, slot["player1_name"]) else 2 if same(winner, slot["player2_name"]) else None
    winner_id = match["winner_entrant_id"]
    if not winner_id:
        return by_names
    by_id = 1 if winner_id == slot["entrant1_id"] else 2 if winner_id == slot["entrant2_id"] else None
    if by_id is None:
        return by_names
    if by_id != by_names:
        mismatch("knockout_winner", match_id=match["id"], slot_id=slot["id"], by_id=by_id, by_names=by_names)
    return by_id

