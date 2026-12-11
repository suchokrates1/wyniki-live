"""A group rematch added after the knockout already exists.

The draw is generated again from the same slots the first draw used, once every leg
(the rematch included) is complete. If any knockout match of that category has a result,
is live, or has a matches row linked to its slots, the draw is left as it is and the
office is told the table and the bracket no longer agree.
"""
from __future__ import annotations

import sqlite3
from typing import Any

from .phase_columns import category_label, refresh_phase_codes


def attach_knockout_stale(result: dict[str, Any], stale: list[dict[str, Any]]) -> dict[str, Any]:
    """Add the office warning onto a generation result. Nothing is added when the draw was safe to rebuild."""
    if not stale:
        return result
    merged = dict(result)
    merged["knockout_stale"] = True
    merged["category"] = stale[0]["category"]
    merged["category_id"] = stale[0].get("category_id")
    merged["stale_categories"] = stale
    return merged


def plan_knockout_refresh(
    cursor: sqlite3.Cursor,
    tournament_id: int,
    ready: list[tuple[dict[str, Any], list[dict[str, Any]]]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """Split ready slots into ones to merge as usual, ones to rebuild, and categories to leave alone.

    A category is rebuilt only when a rematch leg exists, the new table would seat different
    players, and no knockout match of that category has started. The slots themselves come
    from the caller: this does not generate a draw of its own.
    """
    refresh_phase_codes(cursor, ("bracket_knockout", "matches", "tournament_schedule"))
    keep: list[dict[str, Any]] = []
    rebuild: list[dict[str, Any]] = []
    stale: list[dict[str, Any]] = []
    for unit, slots in ready:
        if not slots:
            continue
        if not _group_has_rematch(cursor, tournament_id, _group_ids(unit)):
            keep.extend(slots)
            continue
        existing = _rows_for_slots(cursor, tournament_id, slots)
        if not existing or not _assignment_changed(existing, slots):
            keep.extend(slots)
            continue
        category_id = _category_id(unit, existing)
        watched = _category_rows(cursor, tournament_id, existing, category_id)
        if _knockout_started(cursor, tournament_id, watched, category_id):
            stale.append(_stale_category(cursor, unit, category_id))
            continue
        rebuild.extend(slots)
    return keep, rebuild, stale


def _group_ids(unit: dict[str, Any]) -> list[int]:
    ids: list[int] = []
    for group in unit.get("groups") or []:
        raw = group.get("id")
        if raw not in (None, "", 0):
            ids.append(int(raw))
    return ids


def _group_has_rematch(cursor: sqlite3.Cursor, tournament_id: int, group_ids: list[int]) -> bool:
    """True when one of these groups has a rematch leg on the schedule (round code RM)."""
    if not group_ids:
        return False
    marks = ",".join("?" * len(group_ids))
    cursor.execute(
        f"""
        SELECT 1 FROM tournament_schedule
        WHERE tournament_id = ?
          AND bracket_group_id IN ({marks})
          AND round = 'RM'
        LIMIT 1
        """,
        (tournament_id, *group_ids),
    )
    return cursor.fetchone() is not None


def _rows_for_slots(
    cursor: sqlite3.Cursor,
    tournament_id: int,
    slots: list[dict[str, Any]],
) -> list[sqlite3.Row]:
    found: list[sqlite3.Row] = []
    for slot in slots:
        phase = str(slot.get("phase") or "").strip()
        if not phase:
            continue
        cursor.execute(
            """
            SELECT id, phase, position, player1_name, player2_name, winner_name, score_summary, category_id
            FROM bracket_knockout
            WHERE tournament_id = ? AND phase = ? AND position = ?
            LIMIT 1
            """,
            (tournament_id, phase, int(slot.get("position") or 1)),
        )
        row = cursor.fetchone()
        if row is not None:
            found.append(row)
    return found


def _assignment_changed(existing: list[sqlite3.Row], slots: list[dict[str, Any]]) -> bool:
    """The new table would seat someone else. Later rounds with no name yet are not a change."""
    by_key = {(row["phase"], int(row["position"] or 1)): row for row in existing}
    for slot in slots:
        phase = str(slot.get("phase") or "").strip()
        row = by_key.get((phase, int(slot.get("position") or 1)))
        if row is None:
            continue
        for field in ("player1_name", "player2_name"):
            new_name = str(slot.get(field) or "").strip()
            if new_name and new_name != str(row[field] or "").strip():
                return True
    return False


def _as_int(raw: Any) -> int | None:
    if isinstance(raw, bool) or not isinstance(raw, int | str):
        return None
    if raw in ("", 0):
        return None
    return int(raw)


def _category_id(unit: dict[str, Any], existing: list[sqlite3.Row]) -> int | None:
    found = _as_int(unit.get("category_id"))
    if found is not None:
        return found
    for row in existing:
        found = _as_int(row["category_id"])
        if found is not None:
            return found
    return None


def _category_rows(
    cursor: sqlite3.Cursor,
    tournament_id: int,
    existing: list[sqlite3.Row],
    category_id: int | None,
) -> list[sqlite3.Row]:
    """Every knockout slot of the category, so one started match blocks the whole draw."""
    if category_id is None:
        return existing
    cursor.execute(
        """
        SELECT id, phase, position, player1_name, player2_name, winner_name, score_summary, category_id
        FROM bracket_knockout
        WHERE tournament_id = ? AND category_id = ? AND stage = 'knockout'
        """,
        (tournament_id, category_id),
    )
    rows = list(cursor.fetchall())
    seen = {int(row["id"]) for row in rows}
    for row in existing:
        if int(row["id"]) not in seen:
            rows.append(row)
    return rows or existing


def _knockout_started(
    cursor: sqlite3.Cursor,
    tournament_id: int,
    slots: list[sqlite3.Row],
    category_id: int | None,
) -> bool:
    """A result, a live match, or any matches row linked to these slots."""
    if any((row["winner_name"] or "").strip() or (row["score_summary"] or "").strip() for row in slots):
        return True
    ids = [int(row["id"]) for row in slots]
    if ids and _linked_match(cursor, tournament_id, ids):
        return True
    phases = [str(row["phase"]) for row in slots if row["phase"]]
    if phases and _match_with_phase(cursor, tournament_id, phases):
        return True
    if category_id is None:
        return False
    return _match_in_category(cursor, tournament_id, category_id)


def _linked_match(cursor: sqlite3.Cursor, tournament_id: int, slot_ids: list[int]) -> bool:
    marks = ",".join("?" * len(slot_ids))
    params: tuple[Any, ...] = (tournament_id, *slot_ids)
    cursor.execute(
        f"""
        SELECT 1
        FROM tournament_schedule AS schedule
        LEFT JOIN matches ON matches.id = schedule.match_id
        WHERE schedule.tournament_id = ?
          AND schedule.source_type = 'knockout'
          AND schedule.source_ref_id IN ({marks})
          AND schedule.match_id IS NOT NULL
          AND COALESCE(matches.finish_reason, 'normal') != 'test'
        LIMIT 1
        """,
        params,
    )
    if cursor.fetchone():
        return True
    cursor.execute(
        f"""
        SELECT 1
        FROM matches
        JOIN tournament_schedule AS schedule ON schedule.id = matches.schedule_id
        WHERE matches.tournament_id = ?
          AND schedule.source_type = 'knockout'
          AND schedule.source_ref_id IN ({marks})
          AND COALESCE(matches.finish_reason, 'normal') != 'test'
        LIMIT 1
        """,
        params,
    )
    return cursor.fetchone() is not None


def _match_with_phase(cursor: sqlite3.Cursor, tournament_id: int, phases: list[str]) -> bool:
    marks = ",".join("?" * len(phases))
    cursor.execute(
        f"""
        SELECT 1 FROM matches
        WHERE tournament_id = ?
          AND phase IN ({marks})
          AND COALESCE(finish_reason, 'normal') != 'test'
        LIMIT 1
        """,
        (tournament_id, *phases),
    )
    return cursor.fetchone() is not None


def _match_in_category(cursor: sqlite3.Cursor, tournament_id: int, category_id: int) -> bool:
    cursor.execute(
        """
        SELECT 1 FROM matches
        WHERE tournament_id = ?
          AND category_id = ?
          AND stage = 'knockout'
          AND COALESCE(finish_reason, 'normal') != 'test'
        LIMIT 1
        """,
        (tournament_id, category_id),
    )
    return cursor.fetchone() is not None


def _stale_category(cursor: sqlite3.Cursor, unit: dict[str, Any], category_id: int | None) -> dict[str, Any]:
    label = category_label(cursor, category_id) if category_id else ""
    return {
        "category": label or str(unit.get("label") or "").strip(),
        "category_id": int(category_id) if category_id else None,
    }
