"""Knockout result detection and the full bracket read."""
import json
import sqlite3
from typing import Any

from ..config import logger
from ..services.teams import DEFAULT_PLAY_FORMAT, normalize_play_format
from .bracket_players import bracket_player_directory
from .bracket_standings import (
    _build_set_detail,
    _compute_standings,
    _format_set_score,
    _is_empty_set,
    _winner_from_set_details,
)
from .entrant_reads import _as_id, group_matches, group_members, missing_ids
from .entry_lists import categories_awaiting_draw
from .tournament_titles import title_fields_with
from .write_conn import join_conn


def _detect_knockout_result(
    cursor,
    p1: str,
    p2: str,
    start_date: str,
    end_date: str,
    tournament_id: int | None = None,
    phase: str | None = None,
    entrant1_id: int | None = None,
    entrant2_id: int | None = None,
) -> dict | None:
    """The finished match of this knockout slot, by its entrant ids.

    A slot with no ids has no result. A later match of two namesakes is not this slot.
    """
    if not p1 or not p2:
        return None
    side1, side2 = _as_id(entrant1_id), _as_id(entrant2_id)
    if not side1 or not side2 or side1 == side2:
        missing_ids("knockout_result", phase=phase or "")
        return None

    end_ts = end_date + "T23:59:59"
    tournament_clause = "AND tournament_id = ?" if tournament_id is not None else ""
    tournament_params = [tournament_id] if tournament_id is not None else []
    picked = (
        "id, entrant1_id, entrant2_id, winner_entrant_id, player1_name, player2_name, "
        "player1_sets, player2_sets, sets_history, winner_name, finish_reason, result_note"
    )

    def _fetch_finished_match(match_phase: str | None) -> sqlite3.Row | None:
        phase_clause = "AND phase = ?" if match_phase else ""
        phase_params = [match_phase] if match_phase else []
        cursor.execute(
            f"""
            SELECT {picked}
            FROM matches
            WHERE status = 'finished'
              AND COALESCE(finish_reason, 'normal') != 'test'
              {tournament_clause}
              {phase_clause}
              AND ((entrant1_id = ? AND entrant2_id = ?) OR (entrant1_id = ? AND entrant2_id = ?))
              AND created_at >= ? AND created_at <= ?
            ORDER BY created_at DESC LIMIT 1
            """,
            (*tournament_params, *phase_params, side1, side2, side2, side1, start_date, end_ts),
        )
        return cursor.fetchone()

    row = _fetch_finished_match(phase)
    if not row and phase and phase != "Pucharowa":
        row = _fetch_finished_match("Pucharowa")
    if not row and not phase:
        row = _fetch_finished_match(None)
    if not row:
        return None

    flipped = row["entrant1_id"] == side2
    sh = json.loads(row["sets_history"]) if row["sets_history"] else []
    sh = [s for s in sh if not _is_empty_set(s)]
    score_parts = [_format_set_score(s, flipped) for s in sh]
    sets_detail = [_build_set_detail(s, flipped) for s in sh]

    winner_id = _as_id(row["winner_entrant_id"])
    if not winner_id:
        if row["winner_name"] == row["player1_name"]:
            winner_id = _as_id(row["entrant1_id"])
        elif row["winner_name"] == row["player2_name"]:
            winner_id = _as_id(row["entrant2_id"])
    if winner_id == side1:
        mapped_winner = p1
    elif winner_id == side2:
        mapped_winner = p2
    else:
        mapped_winner = ""
    if mapped_winner in (p1, p2):
        winner = mapped_winner
    else:
        winner = _winner_from_set_details(sets_detail, p1, p2, mapped_winner)
        winner_id = side1 if winner == p1 else side2 if winner == p2 else winner_id
    return {
        "winner": winner,
        "winner_entrant_id": winner_id,
        "score": "  ".join(score_parts),
        "sets": sets_detail,
        "finish_reason": row["finish_reason"],
        "result_note": row["result_note"],
    }

def get_full_bracket(tournament_id: int, conn: sqlite3.Connection | None = None) -> dict:
    """Get complete bracket data for a tournament."""
    owns = conn is None
    try:
        with join_conn(conn) as held:
            cursor = held.cursor()

            # Tournament info
            cursor.execute("SELECT name, start_date, end_date, country, table_order FROM tournaments WHERE id = ?", (tournament_id,))
            t = cursor.fetchone()
            if not t:
                return {"error": "Tournament not found"}

            start_date = t["start_date"]
            end_date = t["end_date"]

            # Groups + standings
            cursor.execute(
                "SELECT id, name, play_format FROM bracket_groups WHERE tournament_id = ? ORDER BY order_num",
                (tournament_id,)
            )
            group_rows = cursor.fetchall()

            groups_data = []
            for g in group_rows:
                members = group_members(cursor, g["id"])
                matches = group_matches(cursor, tournament_id, g["id"], members)
                standings, match_results = _compute_standings(members, matches, t["table_order"])
                play_format = g["play_format"] if "play_format" in g.keys() else DEFAULT_PLAY_FORMAT
                groups_data.append({
                    "id": g["id"],
                    "name": g["name"],
                    "play_format": normalize_play_format(play_format),
                    "players": [{"name": name, "entrant_id": entrant} for name, entrant in members],
                    "standings": standings,
                    "matches": match_results,
                })

            # Knockout
            cursor.execute(
                "SELECT phase, stage, draw, round, category_id, position, player1_name, player2_name, "
                "entrant1_id, entrant2_id, winner_name, winner_entrant_id, score_summary, finish_reason, result_note "
                "FROM bracket_knockout WHERE tournament_id = ? ORDER BY phase, position",
                (tournament_id,)
            )
            knockout_rows = cursor.fetchall()

            knockout: dict[str, list[dict[str, Any]]] = {}
            for r in knockout_rows:
                phase = r["phase"]
                slot = {
                    "position": r["position"],
                    "stage": r["stage"],
                    "draw": r["draw"],
                    "round": r["round"],
                    "category_id": r["category_id"],
                    "player1": r["player1_name"],
                    "player2": r["player2_name"],
                    "entrant1_id": r["entrant1_id"],
                    "entrant2_id": r["entrant2_id"],
                    "winner": r["winner_name"],
                    "winner_entrant_id": r["winner_entrant_id"],
                    "score": r["score_summary"],
                    "finish_reason": r["finish_reason"],
                    "result_note": r["result_note"],
                    "sets": None,
                }
                # Auto-detect result from match data (always, to populate sets)
                if slot["player1"] and slot["player2"]:
                    result = _detect_knockout_result(
                        cursor, slot["player1"], slot["player2"], start_date, end_date, tournament_id, phase,
                        entrant1_id=r["entrant1_id"], entrant2_id=r["entrant2_id"],
                    )
                    if result:
                        slot["winner"] = result["winner"]
                        slot["winner_entrant_id"] = result.get("winner_entrant_id") or slot["winner_entrant_id"]
                        slot["score"] = result["score"]
                        slot["finish_reason"] = result.get("finish_reason")
                        slot["result_note"] = result.get("result_note")
                        slot["sets"] = result.get("sets")

                knockout.setdefault(phase, []).append(slot)

            return {
                "tournament": {
                    "id": tournament_id,
                    "name": t["name"],
                    "country": (t["country"] or "").strip().upper(),
                    "table_order": t["table_order"],
                    **title_fields_with(cursor, tournament_id, t["name"]),
                },
                "groups": groups_data,
                "knockout": knockout,
                "players": bracket_player_directory(cursor, tournament_id),
                "awaiting_draw": categories_awaiting_draw(cursor, tournament_id),
            }
    except Exception as e:
        if not owns:
            raise
        logger.error("get_full_bracket_error", error=str(e))
        return {"error": str(e)}
