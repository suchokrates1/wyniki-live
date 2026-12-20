"""Merge generated knockout slots into the stored draw."""
import sqlite3
from typing import Any

from ..config import logger
from .knockout_draw import _is_knockout_placeholder_name
from .knockout_slot_lookup import (
    category_labels,
    find_knockout_slot,
    knockout_partitions,
    slot_category_id,
    slot_partition,
)
from .phase_columns import refresh_phase_codes
from .write_conn import join_conn


def _remember_category(unit: dict[str, Any], slots: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Carry the unit's category id on each slot, so lookup uses that id."""
    raw = unit.get("category_id")
    if isinstance(raw, bool) or not isinstance(raw, int | str) or raw in ("", 0):
        return slots
    category_id = int(raw)
    for slot in slots:
        slot["category_id"] = category_id
    return slots

def _merge_bracket_knockout_slots(
    tournament_id: int,
    slots: list[dict[str, Any]],
    *,
    schedule_day: str | None = None,
    replace_unfinished_players: bool = False,
    conn: sqlite3.Connection | None = None,
) -> dict[str, Any]:
    """Insert missing knockout slots and fill empty names without overwriting a result.

    An existing slot is the row with the same category, draw, round, position and group.
    A group that already has a knockout row does not gain further rounds here;
    only a matching slot can receive a name it does not have yet. The stored phase
    text is left as it is.
    """
    inserted = 0
    updated = 0
    shared = conn
    owns = shared is None
    try:
        with join_conn(shared) as conn:
            cursor = conn.cursor()
            refresh_phase_codes(cursor, ("bracket_knockout",))
            labels = category_labels(cursor, tournament_id)
            partitions = knockout_partitions(cursor, tournament_id, labels)
            taken: set[int] = set()
            for slot in slots:
                phase = str(slot.get("phase") or "").strip()
                position = int(slot.get("position") or 1)
                if not phase:
                    continue

                existing = find_knockout_slot(cursor, tournament_id, slot, labels, taken)
                if not existing:
                    category_id = slot_category_id(slot, labels)
                    part = slot_partition(phase, labels, category_id)
                    # A group that already has a knockout row does not gain further rounds.
                    # Another group's final is its own slot.
                    if part is not None and part in partitions:
                        continue
                    cursor.execute(
                        """
                        INSERT INTO bracket_knockout (
                            tournament_id, phase, position, player1_name, player2_name, winner_name, score_summary,
                            winner_to, loser_to
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            tournament_id,
                            phase,
                            position,
                            slot.get("player1_name"),
                            slot.get("player2_name"),
                            slot.get("winner_name"),
                            slot.get("score_summary"),
                            slot.get("winner_to"),
                            slot.get("loser_to"),
                        ),
                    )
                    inserted += 1
                    continue

                taken.add(int(existing["id"]))
                assignments: list[str] = []
                values: list[Any] = []
                for field in ("player1_name", "player2_name"):
                    new_value = slot.get(field)
                    current_value = existing[field]
                    can_replace = (
                        replace_unfinished_players
                        and not existing["winner_name"]
                        and new_value is not None
                    )
                    if new_value and (
                        can_replace
                        or not current_value
                        or _is_knockout_placeholder_name(current_value)
                    ):
                        assignments.append(f"{field} = ?")
                        values.append(new_value)
                for field in ("winner_to", "loser_to"):
                    if slot.get(field) and slot.get(field) != existing[field]:
                        assignments.append(f"{field} = ?")
                        values.append(slot.get(field))
                if slot.get("winner_name") and not existing["winner_name"]:
                    assignments.append("winner_name = ?")
                    values.append(slot.get("winner_name"))
                if slot.get("score_summary") and not existing["score_summary"]:
                    assignments.append("score_summary = ?")
                    values.append(slot.get("score_summary"))
                if assignments:
                    cursor.execute(
                        f"UPDATE bracket_knockout SET {', '.join(assignments)} WHERE id = ?",
                        (*values, existing["id"]),
                    )
                    updated += 1
            if owns:
                conn.commit()
        ensure_knockout_schedule_entries(tournament_id, schedule_day=schedule_day, conn=shared)
        return {"status": "ok", "inserted": inserted, "updated": updated, "knockout": slots}
    except Exception as e:
        if not owns:
            raise
        logger.error("merge_bracket_knockout_error", error=str(e), tournament_id=tournament_id)
        return {"error": str(e)}

def _annotate_groups_with_stored_format(
    bracket_groups: list[dict[str, Any]],
    stored_groups: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    by_name = {str(group.get("name") or ""): group for group in stored_groups}
    annotated: list[dict[str, Any]] = []
    for group in bracket_groups:
        stored = by_name.get(str(group.get("name") or "")) or {}
        merged = dict(group)
        merged["play_format"] = stored.get("play_format") or group.get("play_format")
        if stored.get("tournament_category_id") is not None:
            merged["tournament_category_id"] = stored["tournament_category_id"]
        if stored.get("id") is not None:
            merged["id"] = stored["id"]
        if stored.get("players") and not merged.get("players"):
            merged["players"] = stored["players"]
        annotated.append(merged)
    return annotated

def _merge_saved_slots(
    tournament_id: int,
    slots: list[dict[str, Any]],
    *,
    replace: bool,
    conn: sqlite3.Connection | None = None,
) -> dict[str, Any]:
    """Write generated slots. ``replace`` reseats players on slots that have no result yet."""
    if not slots:
        return {"status": "ok", "inserted": 0, "updated": 0, "knockout": []}
    return _merge_bracket_knockout_slots(
        tournament_id,
        slots,
        replace_unfinished_players=replace,
        conn=conn,
    )


# Imported last: schedule imports seed helpers that still live in brackets.
from .schedule import ensure_knockout_schedule_entries  # noqa: E402
