"""Advance knockout winners into later slots."""
import json
import sqlite3

from ..config import logger
from ..services.match_result import winner_by_sets
from .bracket_phase import is_knockout_stage_phase
from .entrant_reads import knockout_slot_for, winning_side
from .knockout_draw import _decode_feed, _is_knockout_placeholder_name
from .phase_columns import label_partition, refresh_phase_codes, round_kind, row_is_round
from .write_conn import join_conn


def _assign_knockout_slot_player(cursor, slot: sqlite3.Row, side: int, player_name: str) -> None:
    """Write a player into the requested side if the slot is empty or placeholder-only."""
    column = "player1_name" if side == 1 else "player2_name"
    current_value = slot[column]
    if current_value and not _is_knockout_placeholder_name(current_value):
        return
    cursor.execute(f"UPDATE bracket_knockout SET {column} = ? WHERE id = ?", (player_name, slot["id"]))

def _finished_match_row(cursor: sqlite3.Cursor, match_id: int) -> sqlite3.Row | None:
    """The finished match a knockout slot is about, read on the same connection the
    writes below use. Reading it through the ORM session instead would be the one
    place in this package where two connections look at the same rows, and the
    session can hold a version the raw connection has already changed."""
    cursor.execute(
        """
        SELECT id, status, phase, player1_name, player2_name, winner_name,
               player1_sets, player2_sets, sets_history, result_note, finish_reason,
               entrant1_id, entrant2_id, winner_entrant_id
        FROM matches WHERE id = ?
        """,
        (int(match_id),),
    )
    row = cursor.fetchone()
    return row if row and row["status"] == "finished" else None

def advance_knockout(
    match_id: int,
    tournament_id: int,
    conn: sqlite3.Connection | None = None,
) -> bool:
    """After a knockout match finishes, find the matching slot, persist the result,
    and auto-advance winners to the next round (SF→Final/3rd place)."""
    shared = conn
    owns = shared is None
    try:
        with join_conn(shared) as conn:
            cursor = conn.cursor()
            match = _finished_match_row(cursor, match_id)
            if not match:
                return False

            p1 = match["player1_name"]
            p2 = match["player2_name"]
            winner = match["winner_name"] or winner_by_sets(p1, p2, match["player1_sets"], match["player2_sets"])
            if not winner:
                logger.warning("knockout_match_without_winner", match_id=match_id, tournament_id=tournament_id)
                return False

            sets_history = json.loads(match["sets_history"]) if match["sets_history"] else []
            score_parts = []
            for s in sets_history:
                g1, g2 = s.get("player1_games", 0), s.get("player2_games", 0)
                if g1 == 0 and g2 == 0 and s.get("tiebreak_loser_points") is None:
                    continue
                score_parts.append(f"{g1}:{g2}")
            score_summary = " ".join(score_parts)
            slot = knockout_slot_for(cursor, tournament_id, match)
            if not slot:
                if is_knockout_stage_phase(match["phase"]):
                    # a knockout result with no slot to carry it: the bracket will not move
                    logger.warning(
                        "knockout_slot_not_found",
                        match_id=match_id, tournament_id=tournament_id, phase=match["phase"],
                    )
                return False

            # From here on the bracket's own spelling of each side is used, so the next
            # round shows the pair exactly as the draw has it ("Nowak / Kowal", whichever
            # order the tablet sent).
            side = winning_side(slot, match, winner)
            if not side:
                logger.warning("knockout_winner_not_in_slot", match_id=match_id, slot_id=slot["id"])
                return False
            p1, p2 = slot["player1_name"], slot["player2_name"]
            winner = p1 if side == 1 else p2

            # Update the slot with winner and score
            cursor.execute("""
                UPDATE bracket_knockout
                SET winner_name = ?, score_summary = ?, finish_reason = ?, result_note = ?
                WHERE id = ?
            """, (winner, score_summary, match["finish_reason"] or 'normal', match["result_note"], slot["id"]))

            loser = p2 if winner == p1 else p1
            source = _coded_knockout_slot(cursor, tournament_id, int(slot["id"]))
            kind = round_kind(source) if source is not None else None
            if slot["winner_to"] or slot["loser_to"]:
                _advance_by_feeds(cursor, tournament_id, slot["winner_to"], winner)
                _advance_by_feeds(cursor, tournament_id, slot["loser_to"], loser)
            elif kind == "semifinal" and source is not None:
                _advance_to_next_round(cursor, tournament_id, source, slot["position"], winner, loser)
            elif kind == "quarterfinal" and source is not None:
                _advance_quarterfinal(cursor, tournament_id, source, slot["position"], winner)

            if owns:
                conn.commit()
        ensure_knockout_schedule_entries(tournament_id, conn=shared)
        logger.info("knockout_advanced", match_id=match_id, winner=winner, phase=slot["phase"])
        return True

    except Exception as e:
        if not owns:
            raise
        logger.error("advance_knockout_error", error=str(e), match_id=match_id)
        return False

def _advance_by_feeds(cursor, tournament_id: int, feed: str | None, player_name: str) -> None:
    """Write a player into the slot side named by a winner_to / loser_to feed."""
    target = _decode_feed(feed)
    if not target or not player_name:
        return
    phase, position, side = target
    cursor.execute(
        "SELECT id, player1_name, player2_name FROM bracket_knockout WHERE tournament_id = ? AND phase = ? AND position = ?",
        (tournament_id, phase, position),
    )
    row = cursor.fetchone()
    if row:
        _assign_knockout_slot_player(cursor, row, side, player_name)

def _coded_knockout_slot(cursor, tournament_id: int, slot_id: int):
    """One knockout slot after its phase columns have been brought in line with the label."""
    refresh_phase_codes(cursor, ("bracket_knockout",))
    cursor.execute(
        """
        SELECT id, tournament_id, phase, position, player1_name, player2_name, winner_name,
               stage, draw, round, category_id
        FROM bracket_knockout WHERE tournament_id = ? AND id = ?
        """,
        (tournament_id, slot_id),
    )
    return cursor.fetchone()

def _knockout_rows(cursor, tournament_id: int):
    """Every knockout slot, with phase columns current, for finding the next round."""
    refresh_phase_codes(cursor, ("bracket_knockout",))
    cursor.execute(
        """
        SELECT id, phase, position, player1_name, player2_name, winner_name,
               stage, draw, round, category_id
        FROM bracket_knockout WHERE tournament_id = ?
        """,
        (tournament_id,),
    )
    return cursor.fetchall()

def _advance_to_next_round(cursor, tournament_id: int, source, sf_position: int, winner: str, loser: str) -> None:
    """Fill the final and the match for 3rd in this slot's category and draw."""
    rows = _knockout_rows(cursor, tournament_id)
    category_id, draw, partition = source["category_id"], source["draw"], label_partition(source)
    final_slot = next((slot for slot in rows if row_is_round(slot, "final", category_id, draw, partition)), None)
    third_slot = next((slot for slot in rows if row_is_round(slot, "third_place", category_id, draw, partition)), None)
    target_side = 1 if int(sf_position) == 1 else 2
    if final_slot:
        _assign_knockout_slot_player(cursor, final_slot, target_side, winner)
    if third_slot:
        _assign_knockout_slot_player(cursor, third_slot, target_side, loser)

def _advance_quarterfinal(cursor, tournament_id: int, source, qf_position: int, winner: str) -> None:
    """Feed a quarterfinal winner into the matching semifinal of the same category and draw."""
    rows = _knockout_rows(cursor, tournament_id)
    semis = [
        slot for slot in rows
        if row_is_round(slot, "semifinal", source["category_id"], source["draw"], label_partition(source))
    ]
    semis.sort(key=lambda slot: int(slot["position"] or 0))
    if not semis:
        return
    position = int(qf_position or 1)
    sf_index = 0 if position <= 2 else 1
    side = 1 if position % 2 == 1 else 2
    if sf_index >= len(semis):
        return
    _assign_knockout_slot_player(cursor, semis[sf_index], side, winner)

def _knockout_slot_targets(cursor, tournament_id: int, slot) -> list[tuple]:
    """Where a slot's winner and loser go: ``[(target_row, side, "winner"|"loser")]``."""
    rows = _knockout_rows(cursor, tournament_id)
    targets: list[tuple] = []
    if slot["winner_to"] or slot["loser_to"]:
        for feed, role in ((slot["winner_to"], "winner"), (slot["loser_to"], "loser")):
            target = _decode_feed(feed)
            if not target:
                continue
            phase, position, side = target
            row = next((item for item in rows if item["phase"] == phase and int(item["position"] or 0) == position), None)
            if row:
                targets.append((row, side, role))
        return targets
    source = next((row for row in rows if row["id"] == slot["id"]), None)
    if source is None:
        return targets
    kind = round_kind(source)
    category_id, draw, partition = source["category_id"], source["draw"], label_partition(source)
    if kind == "semifinal":
        side = 1 if int(slot["position"] or 1) == 1 else 2
        final = next((row for row in rows if row_is_round(row, "final", category_id, draw, partition)), None)
        third = next((row for row in rows if row_is_round(row, "third_place", category_id, draw, partition)), None)
        if final:
            targets.append((final, side, "winner"))
        if third:
            targets.append((third, side, "loser"))
    elif kind == "quarterfinal":
        semis = sorted(
            (row for row in rows if row_is_round(row, "semifinal", category_id, draw, partition)),
            key=lambda row: int(row["position"] or 0),
        )
        position = int(slot["position"] or 1)
        index = 0 if position <= 2 else 1
        if index < len(semis):
            targets.append((semis[index], 1 if position % 2 == 1 else 2, "winner"))
    return targets


# Imported last: schedule imports seed helpers that still live in brackets.
from .schedule import ensure_knockout_schedule_entries  # noqa: E402
