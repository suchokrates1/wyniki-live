"""Entrant ids a linked plan row already knows, lent to a match that has none.

The insert trigger fills an id only from an exact name. A tablet can start the
scheduled match under another spelling. The plan row (or the knockout slot it
came from) still has both ids. They are copied in the plan's order. The two
sides are swapped only when the match's names are exactly the plan's names
the other way round. A partial overlap is not a guess: the ids stay empty.
An id that is already set is left as it is.
"""
from __future__ import annotations

import sqlite3
from typing import Any

from .entrant_reads import _as_id, _side_key, missing_ids


def _plan(cursor: sqlite3.Cursor, schedule_id: int | None) -> sqlite3.Row | None:
    if not schedule_id:
        return None
    row = cursor.execute(
        """
        SELECT player1_name, player2_name, entrant1_id, entrant2_id, source_type, source_ref_id
        FROM tournament_schedule WHERE id = ?
        """,
        (int(schedule_id),),
    ).fetchone()
    if row is None:
        return None
    if _as_id(row["entrant1_id"]) and _as_id(row["entrant2_id"]):
        return row
    if row["source_type"] == "knockout" and row["source_ref_id"]:
        slot = cursor.execute(
            """
            SELECT player1_name, player2_name, entrant1_id, entrant2_id
            FROM bracket_knockout WHERE id = ?
            """,
            (int(row["source_ref_id"]),),
        ).fetchone()
        if slot is not None and _as_id(slot["entrant1_id"]) and _as_id(slot["entrant2_id"]):
            return slot
    return None


def oriented_plan_ids(
    plan_p1: str | None, plan_p2: str | None, plan_e1: Any, plan_e2: Any,
    match_p1: str | None, match_p2: str | None,
) -> tuple[int, int] | None:
    """The plan's two ids in the match's side order, or None when that order cannot be told."""
    first, second = _as_id(plan_e1), _as_id(plan_e2)
    if not first or not second or first == second:
        return None
    left, right = _side_key(match_p1), _side_key(match_p2)
    plan_left, plan_right = _side_key(plan_p1), _side_key(plan_p2)
    if not left or not right:
        missing_ids("linked_entrants")
        return None
    if left == plan_right and right == plan_left and left != right:
        return second, first
    if left == plan_left and right == plan_right:
        return first, second
    # One side spells a plan name and the other does not: not the order, and not the reverse.
    known = {name for name in (plan_left, plan_right) if name}
    if left in known or right in known:
        missing_ids("linked_entrants")
        return None
    return first, second


def stored_match_entrants(cursor: sqlite3.Cursor, match_id: int) -> tuple[int | None, int | None]:
    row = cursor.execute(
        "SELECT entrant1_id, entrant2_id FROM matches WHERE id = ?", (int(match_id),),
    ).fetchone()
    if row is None:
        return None, None
    return row[0], row[1]


def copy_match_entrants_from_plan(match_id: int, schedule_id: int | None = None) -> tuple[int | None, int | None] | None:
    """Copy, commit, and return the ids now on the match. For callers outside this layer."""
    from .connection import db_conn

    with db_conn() as conn:
        copied = copy_linked_entrant_ids(conn.cursor(), match_id, schedule_id)
        conn.commit()
        return copied


def copy_linked_entrant_ids(
    cursor: sqlite3.Cursor, match_id: int, schedule_id: int | None = None,
) -> tuple[int | None, int | None] | None:
    """Fill the empty entrant ids of this match from its plan row. Returns the ids now stored."""
    match = cursor.execute(
        "SELECT player1_name, player2_name, entrant1_id, entrant2_id, schedule_id FROM matches WHERE id = ?",
        (int(match_id),),
    ).fetchone()
    if match is None:
        return None
    have1, have2 = _as_id(match["entrant1_id"]), _as_id(match["entrant2_id"])
    if have1 and have2:
        return have1, have2
    plan = _plan(cursor, schedule_id or match["schedule_id"])
    if plan is None:
        return have1, have2
    oriented = oriented_plan_ids(
        plan["player1_name"], plan["player2_name"], plan["entrant1_id"], plan["entrant2_id"],
        match["player1_name"], match["player2_name"],
    )
    if oriented is None:
        return have1, have2
    new1, new2 = have1 or oriented[0], have2 or oriented[1]
    if (have1 and new1 != have1) or (have2 and new2 != have2):
        return have1, have2
    if new1 == have1 and new2 == have2:
        return have1, have2
    cursor.execute(
        "UPDATE matches SET entrant1_id = COALESCE(entrant1_id, ?), entrant2_id = COALESCE(entrant2_id, ?) WHERE id = ?",
        (new1, new2, int(match_id)),
    )
    return new1, new2
