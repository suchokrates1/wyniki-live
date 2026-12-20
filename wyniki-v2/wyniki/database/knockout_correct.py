"""Knockout result correction and player swap."""
import json
import sqlite3
from typing import Any

from ..config import logger
from ..services.match_result import winner_by_sets
from .connection import db_conn
from .entrant_reads import decided_knockout_slot, match_sides, missing_ids, slot_side, winning_side
from .knockout_advance import _assign_knockout_slot_player, _finished_match_row, _knockout_slot_targets
from .knockout_draw import _is_knockout_placeholder_name
from .phase_columns import refresh_phase_codes
from .schedule_knockout import ensure_knockout_schedule_entries
from .write_conn import join_conn


def knockout_correction_blocker(
    tournament_id: int,
    player1: str,
    player2: str,
    phase: str | None,
    new_winner: str,
    match_id: int | None = None,
) -> str | None:
    """Phase of an already played later match that a changed winner would invalidate, if any."""
    with db_conn() as conn:
        cursor = conn.cursor()
        match = match_sides(cursor, match_id, player1, player2)
        slot = decided_knockout_slot(cursor, tournament_id, match, phase)
        if not slot or not slot["winner_name"]:
            return None
        old_side = slot_side(slot, slot["winner_name"])
        new_side = slot_side(slot, new_winner, match)
        if slot["winner_name"] == new_winner or (new_side is not None and new_side == old_side):
            return None
        # in the bracket's own spelling: that is what the later slots hold
        old_winner = slot["winner_name"]
        old_loser = slot["player2_name"] if old_side == 1 else slot["player1_name"]
        for row, side, role in _knockout_slot_targets(cursor, tournament_id, slot):
            seated = row["player1_name"] if side == 1 else row["player2_name"]
            moved = old_winner if role == "winner" else old_loser
            if seated == moved and row["winner_name"]:
                return str(row["phase"])
        return None

def correct_knockout_result(
    match_id: int,
    tournament_id: int,
    previous_winner: str | None,
    conn: sqlite3.Connection | None = None,
) -> bool:
    """Apply a corrected knockout result: update the slot and, when the winner changed,
    swap the players already moved on (the later matches must not be played yet)."""
    shared = conn
    owns = shared is None
    try:
        with join_conn(shared) as conn:
            cursor = conn.cursor()
            match = _finished_match_row(cursor, match_id)
            if not match:
                return False
            p1, p2 = match["player1_name"], match["player2_name"]
            winner = match["winner_name"] or winner_by_sets(p1, p2, match["player1_sets"], match["player2_sets"])
            if not winner:
                logger.warning("knockout_match_without_winner", match_id=match_id, tournament_id=tournament_id)
                return False
            sets_history = json.loads(match["sets_history"]) if match["sets_history"] else []
            score_summary = " ".join(
                f"{s.get('player1_games', 0)}:{s.get('player2_games', 0)}"
                for s in sets_history
                if s.get("player1_games", 0) or s.get("player2_games", 0) or s.get("tiebreak_loser_points") is not None
            )
            slot = decided_knockout_slot(cursor, tournament_id, match, match["phase"])
            if not slot:
                return False
            won = winning_side(slot, match, winner)
            if not won:
                logger.warning("knockout_winner_not_in_slot", match_id=match_id, slot_id=slot["id"])
                return False
            # from here on the bracket's own spelling, as advance_knockout wrote it into later slots
            p1, p2 = slot["player1_name"], slot["player2_name"]
            winner, loser = (p1, p2) if won == 1 else (p2, p1)
            old_winner = slot["winner_name"] or previous_winner
            old_side = slot_side(slot, old_winner, match)
            if old_side:
                old_winner = p1 if old_side == 1 else p2
            cursor.execute(
                "UPDATE bracket_knockout SET winner_name = ?, score_summary = ?, finish_reason = ?, result_note = ? WHERE id = ?",
                (winner, score_summary, match["finish_reason"] or "normal", match["result_note"], slot["id"]),
            )
            if old_winner and old_winner != winner and old_winner in (p1, p2):
                old_loser = p2 if old_winner == p1 else p1
                for row, side, role in _knockout_slot_targets(cursor, tournament_id, slot):
                    column = "player1_name" if side == 1 else "player2_name"
                    seated = row[column]
                    moved, replacement = (old_winner, winner) if role == "winner" else (old_loser, loser)
                    if row["winner_name"]:
                        continue
                    if seated == moved or _is_knockout_placeholder_name(seated):
                        cursor.execute(f"UPDATE bracket_knockout SET {column} = ? WHERE id = ?", (replacement, row["id"]))
            elif not old_winner:
                for row, side, role in _knockout_slot_targets(cursor, tournament_id, slot):
                    _assign_knockout_slot_player(cursor, row, side, winner if role == "winner" else loser)
            if owns:
                conn.commit()
        ensure_knockout_schedule_entries(tournament_id, conn=shared)
        logger.info("knockout_result_corrected", match_id=match_id, winner=winner, previous=old_winner)
        return True
    except Exception as e:
        if not owns:
            raise
        logger.error("correct_knockout_result_error", error=str(e), match_id=match_id)
        return False

def swap_knockout_players(
    tournament_id: int,
    first: dict[str, Any],
    second: dict[str, Any],
) -> str | None:
    """Swap two players between knockout slots of one category before either has played.

    ``first`` / ``second`` are ``{"slot_id": int, "side": 1|2}``. Returns an error code or None.
    """
    with db_conn() as conn:
        cursor = conn.cursor()
        refresh_phase_codes(cursor, ("bracket_knockout",))
        rows = []
        for ref in (first, second):
            cursor.execute(
                """
                SELECT id, phase, player1_name, player2_name, winner_name, category_id,
                       entrant1_id, entrant2_id
                FROM bracket_knockout WHERE tournament_id = ? AND id = ?
                """,
                (tournament_id, int(ref.get("slot_id") or 0)),
            )
            row = cursor.fetchone()
            side = int(ref.get("side") or 0)
            if not row or side not in (1, 2):
                return "slot_not_found"
            rows.append((row, side))
        (row_a, side_a), (row_b, side_b) = rows
        if row_a["id"] == row_b["id"] and side_a == side_b:
            return "same_place"
        same_category = row_a["category_id"] is not None and row_a["category_id"] == row_b["category_id"]
        if not same_category:
            # No category on either row: the columns cannot decide, so the label prefix still does.
            leftover = row_a["category_id"] is None and row_b["category_id"] is None
            same_prefix = row_a["phase"].split(" — ")[0] == row_b["phase"].split(" — ")[0]
            if not (leftover and same_prefix):
                return "different_category"
        name_a = row_a["player1_name" if side_a == 1 else "player2_name"]
        name_b = row_b["player1_name" if side_b == 1 else "player2_name"]
        id_a = row_a["entrant1_id" if side_a == 1 else "entrant2_id"]
        id_b = row_b["entrant1_id" if side_b == 1 else "entrant2_id"]
        if _is_knockout_placeholder_name(name_a) or _is_knockout_placeholder_name(name_b):
            return "player_not_known"
        if row_a["winner_name"] or row_b["winner_name"]:
            return "already_played"
        # A namesake who already played is not these entrants. Only a decided slot that
        # holds one of these ids blocks the swap. A slot with no ids is not a guess.
        moving = [value for value in (id_a, id_b) if value]
        if not moving:
            missing_ids("knockout_played", tournament_id=tournament_id)
        else:
            marks = ",".join("?" * len(moving))
            cursor.execute(
                f"""
                SELECT id FROM bracket_knockout
                WHERE tournament_id = ? AND winner_name IS NOT NULL
                  AND id NOT IN (?, ?)
                  AND (entrant1_id IN ({marks}) OR entrant2_id IN ({marks}))
                LIMIT 1
                """,
                (tournament_id, row_a["id"], row_b["id"], *moving, *moving),
            )
            if cursor.fetchone():
                return "already_played"
        cursor.execute(
            """
            SELECT COUNT(*) AS started FROM tournament_schedule
            WHERE tournament_id = ? AND source_type = 'knockout' AND source_ref_id IN (?, ?)
              AND (match_id IS NOT NULL OR status IN ('in_progress', 'live', 'completed'))
            """,
            (tournament_id, row_a["id"], row_b["id"]),
        )
        if int(cursor.fetchone()["started"] or 0):
            return "already_played"
        column_a = "player1_name" if side_a == 1 else "player2_name"
        column_b = "player1_name" if side_b == 1 else "player2_name"
        id_column_a = "entrant1_id" if side_a == 1 else "entrant2_id"
        id_column_b = "entrant1_id" if side_b == 1 else "entrant2_id"
        # The id moves with the player. Setting it in the same UPDATE keeps the trigger from
        # clearing it when two entrants share the display name.
        if id_b:
            cursor.execute(
                f"UPDATE bracket_knockout SET {column_a} = ?, {id_column_a} = ? WHERE id = ?",
                (name_b, id_b, row_a["id"]),
            )
        else:
            cursor.execute(f"UPDATE bracket_knockout SET {column_a} = ? WHERE id = ?", (name_b, row_a["id"]))
        if id_a:
            cursor.execute(
                f"UPDATE bracket_knockout SET {column_b} = ?, {id_column_b} = ? WHERE id = ?",
                (name_a, id_a, row_b["id"]),
            )
        else:
            cursor.execute(f"UPDATE bracket_knockout SET {column_b} = ? WHERE id = ?", (name_a, row_b["id"]))
        conn.commit()
    ensure_knockout_schedule_entries(tournament_id)
    logger.info("knockout_players_swapped", tournament_id=tournament_id, first=name_a, second=name_b)
    return None
