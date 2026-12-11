"""Entrant ids a linked plan row already knows, lent to a match that has none.

The insert trigger fills an id only from an exact name. A tablet can start the
scheduled match under another spelling. The plan row (or the knockout slot it
came from) still has both ids. One side that spells a plan name, or one id the
trigger already filled, fixes the order, and the empty side is filled. The ids
stay empty only when that evidence contradicts itself. An id already set is
left as it is.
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


def _id_order(have1: int | None, have2: int | None, first: int, second: int) -> str | None:
    """How an id the trigger already filled sits on the plan: plan, reversed, foreign, or contradict."""
    if not have1 and not have2:
        return None
    plan = {first, second}
    if (have1 and have1 not in plan) or (have2 and have2 not in plan):
        return "foreign"
    as_plan = have1 == first or have2 == second
    as_reversed = have1 == second or have2 == first
    if as_plan and as_reversed:
        return "contradict"
    if as_plan:
        return "plan"
    if as_reversed:
        return "reversed"
    return None


def _name_order(left: str, right: str, plan_left: str, plan_right: str) -> str | None:
    """How the spellings sit on the plan. One exact side is enough; both on one name is not."""
    if left == right and left in {plan_left, plan_right} and plan_left != plan_right:
        return "contradict"
    as_plan = (left == plan_left and right != plan_left) or (right == plan_right and left != plan_right)
    as_reversed = (left == plan_right and right != plan_right) or (right == plan_left and left != plan_left)
    if as_plan and as_reversed:
        return "contradict"
    if as_plan:
        return "plan"
    if as_reversed:
        return "reversed"
    return None


def oriented_plan_ids(
    plan_p1: str | None, plan_p2: str | None, plan_e1: Any, plan_e2: Any,
    match_p1: str | None, match_p2: str | None,
    have1: Any = None, have2: Any = None,
) -> tuple[int, int] | None:
    """The plan's two ids in the match's side order, or None when the evidence contradicts itself.

    One id the trigger already filled, or one side that spells a plan name, tells the
    order. The other side may be spelled differently. Both sides spelling one plan
    name, or an id that is not on the plan, does not.
    """
    first, second = _as_id(plan_e1), _as_id(plan_e2)
    if not first or not second or first == second:
        return None
    left, right = _side_key(match_p1), _side_key(match_p2)
    if not left or not right:
        missing_ids("linked_entrants")
        return None
    by_id = _id_order(_as_id(have1), _as_id(have2), first, second)
    by_name = _name_order(left, right, _side_key(plan_p1), _side_key(plan_p2))
    if by_id in {"foreign", "contradict"} or by_name == "contradict" or (by_id and by_name and by_id != by_name):
        missing_ids("linked_entrants")
        return None
    order = by_id or by_name or "plan"
    return (first, second) if order == "plan" else (second, first)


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
        match["player1_name"], match["player2_name"], have1, have2,
    )
    if oriented is None:
        return have1, have2
    if (have1 and oriented[0] != have1) or (have2 and oriented[1] != have2):
        missing_ids("linked_entrants")
        return have1, have2
    new1, new2 = have1 or oriented[0], have2 or oriented[1]
    if new1 == have1 and new2 == have2:
        return have1, have2
    cursor.execute(
        "UPDATE matches SET entrant1_id = COALESCE(entrant1_id, ?), entrant2_id = COALESCE(entrant2_id, ?) WHERE id = ?",
        (new1, new2, int(match_id)),
    )
    return new1, new2
