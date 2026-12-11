"""Find a knockout slot that is already stored.

The generator writes "B2 Mężczyźni — Finał". An older row says "B2 Mężczyźni Finał"
and already has stage, draw, round and category_id. Those name the same slot.
A row whose phase columns are empty is found by the phase text. The text stays
as it was stored.

The caller refreshes phase codes first, on this cursor.
"""
from __future__ import annotations

import sqlite3
from typing import Any

from ..services.phase_codes import parse_phase
from .phase_columns import category_of, split_bracket_label

_COLUMNS = (
    "id, phase, position, player1_name, player2_name, winner_name, score_summary, "
    "winner_to, loser_to, stage, draw, round, category_id"
)


def category_labels(cursor: sqlite3.Cursor, tournament_id: int) -> dict[str, int]:
    """Category label folded the way ``category_of`` looks it up, for this tournament."""
    cursor.execute(
        "SELECT id, label FROM tournament_categories WHERE tournament_id = ?",
        (tournament_id,),
    )
    found: dict[str, int] = {}
    for category_id, label in cursor.fetchall():
        found[" ".join(str(label or "").lower().split())] = int(category_id)
    return found


def categories_with_knockout(cursor: sqlite3.Cursor, tournament_id: int) -> set[int]:
    """Categories that already have a knockout row, after the phase columns are current."""
    cursor.execute(
        """
        SELECT DISTINCT category_id FROM bracket_knockout
        WHERE tournament_id = ? AND stage = 'knockout' AND category_id IS NOT NULL
        """,
        (tournament_id,),
    )
    return {int(row[0]) for row in cursor.fetchall()}


def slot_category_id(slot: dict[str, Any], labels: dict[str, int]) -> int | None:
    """The category this generated slot belongs to: the id on the slot, or the one its label names."""
    raw = slot.get("category_id")
    if isinstance(raw, int) and not isinstance(raw, bool) and raw:
        return raw
    if isinstance(raw, str) and raw.strip().isdigit() and int(raw):
        return int(raw)
    code = parse_phase(str(slot.get("phase") or ""))
    if code is None or not code.category:
        return None
    return category_of(labels, code.category)


def find_knockout_slot(
    cursor: sqlite3.Cursor,
    tournament_id: int,
    slot: dict[str, Any],
    labels: dict[str, int],
) -> sqlite3.Row | None:
    """The stored row for this slot: same category, stage, draw, round and position.

    A knockout slot's stage is ``knockout``. A place group is ``group``. A row
    whose phase columns are empty is found by the phase text instead.
    """
    phase = str(slot.get("phase") or "").strip()
    if not phase:
        return None
    position = int(slot.get("position") or 1)
    code = parse_phase(phase)
    category_id = slot_category_id(slot, labels)
    if code is not None and code.stage and category_id is not None:
        params: list[Any] = [tournament_id, category_id, code.stage, code.draw or "main"]
        if code.round:
            round_sql = 'AND "round" = ?'
            params.append(code.round)
        else:
            round_sql = """AND ("round" IS NULL OR "round" = '')"""
        params.append(position)
        cursor.execute(
            f"""
            SELECT {_COLUMNS}
            FROM bracket_knockout
            WHERE tournament_id = ?
              AND category_id = ?
              AND stage = ?
              AND draw = ?
              {round_sql}
              AND position = ?
            ORDER BY id
            """,
            params,
        )
        chosen = _choose(list(cursor.fetchall()), phase)
        if chosen is not None:
            return chosen
    cursor.execute(
        f"""
        SELECT {_COLUMNS}
        FROM bracket_knockout
        WHERE tournament_id = ? AND phase = ? AND position = ?
          AND (stage IS NULL OR stage = '')
        ORDER BY id
        LIMIT 1
        """,
        (tournament_id, phase, position),
    )
    return cursor.fetchone()


def _choose(rows: list[sqlite3.Row], phase: str) -> sqlite3.Row | None:
    """One coded row for this slot.

    The label the generator writes wins when it is already stored. Otherwise a
    dashless label with the same codes is that slot. Two group finals that share
    a category stay apart: a different group partition is a different slot.
    """
    exact = [row for row in rows if str(row["phase"] or "").strip() == phase]
    if exact:
        return exact[0]
    same = [row for row in rows if _same_partition(row, phase)]
    return same[0] if same else None


def _same_partition(row: sqlite3.Row, phase: str) -> bool:
    stored = str(row["phase"] or "").strip()
    if " — " not in stored:
        return True
    return split_bracket_label(stored)[0] == split_bracket_label(phase)[0]
