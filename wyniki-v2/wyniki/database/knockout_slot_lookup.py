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


def category_name(labels: dict[str, int], category_id: int | None) -> str:
    """The folded category label for this id, or empty when the id is unknown."""
    if category_id is None:
        return ""
    wanted = int(category_id)
    for label, found in labels.items():
        if found == wanted:
            return label
    return ""


def partition_key(phase: str, category_label: str) -> str:
    """The group a phase names, or empty when it names only the category.

    The parser keeps the group inside the category prefix: ``B1 Men Grupa A``
    for a dashless final, ``B1 Men — Grupa A`` for the label written now.
    Stripping the category's own name leaves the group.
    """
    code = parse_phase(phase)
    if code is not None and code.category:
        head = code.category
    else:
        head, _round_name = split_bracket_label(phase)
        head = head or phase
    folded = " ".join(head.replace("—", " ").replace("–", " ").lower().split())
    name = " ".join(str(category_label or "").replace("—", " ").lower().split())
    if name and (folded == name or folded.startswith(name + " ")):
        folded = folded[len(name):].strip()
    return folded


def slot_partition(
    phase: str,
    labels: dict[str, int],
    category_id: int | None,
) -> tuple[int, str] | None:
    """Category and group of a generated slot. None when the slot has no category."""
    if category_id is None:
        return None
    return (int(category_id), partition_key(phase, category_name(labels, category_id)))


def knockout_partitions(
    cursor: sqlite3.Cursor,
    tournament_id: int,
    labels: dict[str, int],
) -> set[tuple[int, str]]:
    """Groups (and category-level draws) that already have a knockout row."""
    cursor.execute(
        """
        SELECT phase, category_id FROM bracket_knockout
        WHERE tournament_id = ? AND stage = 'knockout' AND category_id IS NOT NULL
        """,
        (tournament_id,),
    )
    found: set[tuple[int, str]] = set()
    for phase, category_id in cursor.fetchall():
        part = slot_partition(str(phase or ""), labels, int(category_id))
        if part is not None:
            found.add(part)
    return found


def find_knockout_slot(
    cursor: sqlite3.Cursor,
    tournament_id: int,
    slot: dict[str, Any],
    labels: dict[str, int],
    taken: set[int] | None = None,
) -> sqlite3.Row | None:
    """The stored row for this slot: same category, stage, draw, round and position.

    A knockout slot's stage is ``knockout``. A place group is ``group``. A row
    whose phase columns are empty is found by the phase text instead. A row
    already chosen for another slot in this run is left for that slot.
    """
    phase = str(slot.get("phase") or "").strip()
    if not phase:
        return None
    used = taken if taken is not None else set()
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
        name = category_name(labels, category_id)
        chosen = _choose(list(cursor.fetchall()), phase, name, used)
        if chosen is not None:
            return chosen
    cursor.execute(
        f"""
        SELECT {_COLUMNS}
        FROM bracket_knockout
        WHERE tournament_id = ? AND phase = ? AND position = ?
          AND (stage IS NULL OR stage = '')
        ORDER BY id
        """,
        (tournament_id, phase, position),
    )
    for row in cursor.fetchall():
        if int(row["id"]) not in used:
            return row
    return None


def _choose(rows: list[sqlite3.Row], phase: str, category_label: str, used: set[int]) -> sqlite3.Row | None:
    """One coded row for this slot that this run has not already claimed.

    The label the generator writes wins when it is already stored. A dashless
    label matches only the same group: ``B1 Men Grupa A Finał`` is group A,
    and ``B1 Men Finał`` is the category final, not a group's.
    """
    available = [row for row in rows if int(row["id"]) not in used]
    exact = [row for row in available if str(row["phase"] or "").strip() == phase]
    if exact:
        return exact[0]
    same = [row for row in available if _same_partition(row, phase, category_label)]
    return same[0] if same else None


def _same_partition(row: sqlite3.Row, phase: str, category_label: str) -> bool:
    stored = str(row["phase"] or "")
    return partition_key(stored, category_label) == partition_key(phase, category_label)
