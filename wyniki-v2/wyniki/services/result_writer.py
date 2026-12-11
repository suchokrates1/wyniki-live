"""The office's one writer for a finished result.

The match row, its phase codes, the schedule link and the bracket step share
one connection and one transaction. ``finished_at`` is set once, on the match.
The office does not write ``match_history``. An archive row with no match is
still edited in place.

The tablet finish path does not call this. It stamps ``finished_at`` from the
court clock, writes history with the match duration, and answers the tablet
with the match itself. Sending that finish through here would change that response.
"""
from __future__ import annotations

import json
import sqlite3
from typing import Any, Literal

from ..database import (
    add_row,
    advance_knockout,
    correct_knockout_result,
    flush_writes,
    link_schedule_to_match,
    maybe_generate_knockout_from_completed_groups,
)
from ..database.phase_columns import code_written_matches
from ..database.unit_of_work import write_conn
from ..db_models import Match, MatchHistory, utc_now_iso

Effect = Literal["none", "pending", "generate", "advance", "correct"]


def _as_int(value: Any) -> int:
    return int(value)


def _stamp_finished_at(match: Match) -> None:
    """The end is the moment the result is first written. A correction leaves it."""
    if not match.finished_at:
        match.finished_at = match.updated_at or utc_now_iso()


def _apply_match(
    match: Match,
    outcome: dict[str, Any],
    sets_history: list[dict[str, Any]],
    player1_sets: int,
    player2_sets: int,
    updated_at: str | None,
) -> None:
    match.status = "finished"
    match.finish_reason = outcome["finish_reason"]
    match.winner_name = outcome["winner_name"]
    match.injured_player_name = outcome["injured_player_name"]
    match.result_note = outcome["result_note"]
    match.player1_sets = player1_sets
    match.player2_sets = player2_sets
    match.sets_history = json.dumps(sets_history)
    if updated_at is not None:
        match.updated_at = updated_at


def _apply_archive(history: MatchHistory, outcome: dict[str, Any], sets_history: list[dict[str, Any]]) -> None:
    history.score_a = json.dumps([set_score.get("player1_games", 0) for set_score in sets_history])
    history.score_b = json.dumps([set_score.get("player2_games", 0) for set_score in sets_history])
    history.sets_history = json.dumps(sets_history)
    history.finish_reason = outcome["finish_reason"]
    history.winner_name = outcome["winner_name"]
    history.injured_player_name = outcome["injured_player_name"]
    history.result_note = outcome["result_note"]


def _effect(
    effect: Effect,
    tournament_id: int,
    match_id: int | None,
    previous_winner: str | None,
    conn: sqlite3.Connection,
) -> dict[str, Any] | None:
    if effect == "pending":
        return {"status": "pending"}
    if effect == "generate":
        return maybe_generate_knockout_from_completed_groups(tournament_id, conn=conn)
    if effect == "advance" and match_id is not None:
        advance_knockout(match_id, tournament_id, conn=conn)
    elif effect == "correct" and match_id is not None:
        correct_knockout_result(match_id, tournament_id, previous_winner, conn=conn)
    return None


def correct_result(
    match: Match | None,
    *,
    outcome: dict[str, Any],
    sets_history: list[dict[str, Any]],
    player1_sets: int,
    player2_sets: int,
    history: MatchHistory | None = None,
    updated_at: str | None = None,
    code_phase: bool = True,
    link: bool = True,
    schedule_id: int | None = None,
    link_group_id: int | None = None,
    effect: Effect = "none",
    previous_winner: str | None = None,
    effect_match_id: int | None = None,
) -> dict[str, Any] | None:
    """Write one finished result and run the side effects this path already ran.

    The match (or the archive row), the phase codes, the schedule link and the
    bracket step commit together. An exception rolls all of them back.

    ``effect`` selects the bracket step the caller used: generate a group draw,
    advance a new knockout result, correct an existing one, report the group as
    still pending, or do nothing. ``code_phase`` is off only for a new knockout
    result, which did not recode the match row.
    """
    if match is None and history is None:
        return None

    with write_conn() as conn:
        match_id: int | None
        if match is not None:
            _apply_match(match, outcome, sets_history, player1_sets, player2_sets, updated_at)
            _stamp_finished_at(match)
            if match.id is None:
                add_row(match)
            flush_writes()
            tournament_id = _as_int(match.tournament_id)
            match_id = _as_int(match.id)
            player1_name, player2_name, phase = match.player1_name, match.player2_name, match.phase
        else:
            assert history is not None
            _apply_archive(history, outcome, sets_history)
            flush_writes()
            tournament_id = _as_int(history.tournament_id)
            match_id = _as_int(effect_match_id) if effect_match_id else None
            player1_name, player2_name, phase = history.player_a, history.player_b, history.phase

        if code_phase:
            code_written_matches(conn)
        if link and match_id is not None:
            link_schedule_to_match(
                tournament_id,
                match_id,
                schedule_id=schedule_id,
                player1_name=player1_name,
                player2_name=player2_name,
                phase=phase,
                bracket_group_id=link_group_id,
                conn=conn,
            )
        return _effect(effect, tournament_id, match_id, previous_winner, conn)
