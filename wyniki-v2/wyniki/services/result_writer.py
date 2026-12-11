"""The office's one writer for a finished result.

A match row is written in one order: result columns (winner and sets included),
the history copy, which sets ``finished_at`` once, then commit, phase codes when
this path already wrote them, the schedule link, and the group or knockout effect.

The tablet finish path does not call this. It stamps ``finished_at`` from the
court clock, writes history with the match duration, and answers the tablet with
the match itself. Sending that finish through here would change that response.
"""
from __future__ import annotations

import json
from typing import Any, Literal

from ..database import (
    GROUP_PHASE,
    add_row,
    advance_knockout,
    commit_writes,
    correct_knockout_result,
    first_row_where,
    flush_writes,
    link_schedule_to_match,
    maybe_generate_knockout_from_completed_groups,
)
from ..database.phase_columns import code_written_matches
from ..db_models import Match, MatchHistory, utc_now_iso

Effect = Literal["none", "pending", "generate", "advance", "correct"]


def _json_loads(value: str | None, fallback: Any) -> Any:
    if not value:
        return fallback
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return fallback


def _as_int(value: Any) -> int:
    return int(value)


def _category_of(group_name: str | None) -> str:
    label = (group_name or "").strip()
    if " — " in label:
        return label.split(" — ", 1)[0].strip()
    return label


def sync_office_match_history(match: Match, group_name: str | None = None) -> None:
    """Copy the match onto its history row. ``finished_at`` sticks on the first copy."""
    sets_history = _json_loads(match.sets_history, [])
    score_a = [set_score.get("player1_games", 0) for set_score in sets_history]
    score_b = [set_score.get("player2_games", 0) for set_score in sets_history]
    history = first_row_where(MatchHistory, match_id=match.id)
    new_history = history is None
    if not history:
        history = MatchHistory(match_id=match.id, duration_seconds=0)
        add_row(history)
    # The end is the moment the result is first written. A correction changes updated_at
    # and the history row's ended_ts, and leaves finished_at where it is.
    if not match.finished_at:
        match.finished_at = match.updated_at or utc_now_iso()
    if new_history:
        match.duration_seconds = 0

    history.kort_id = match.court_id or f"office-{match.tournament_id}"
    history.ended_ts = match.updated_at or utc_now_iso()
    history.player_a = match.player1_name
    history.player_b = match.player2_name
    history.score_a = json.dumps(score_a)
    history.score_b = json.dumps(score_b)
    history.category = _category_of(group_name)
    history.phase = match.phase or GROUP_PHASE
    history.sets_history = match.sets_history
    history.tournament_id = match.tournament_id
    history.finish_reason = match.finish_reason or "normal"
    history.winner_name = match.winner_name
    history.injured_player_name = match.injured_player_name
    history.result_note = match.result_note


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


def _effect(effect: Effect, tournament_id: int, match_id: int | None, previous_winner: str | None) -> dict[str, Any] | None:
    if effect == "pending":
        return {"status": "pending"}
    if effect == "generate":
        return maybe_generate_knockout_from_completed_groups(tournament_id)
    if effect == "advance" and match_id is not None:
        advance_knockout(match_id, tournament_id)
    elif effect == "correct" and match_id is not None:
        correct_knockout_result(match_id, tournament_id, previous_winner)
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
    history_label: str | None = None,
    code_phase: bool = True,
    link: bool = True,
    schedule_id: int | None = None,
    link_group_id: int | None = None,
    effect: Effect = "none",
    previous_winner: str | None = None,
    effect_match_id: int | None = None,
) -> dict[str, Any] | None:
    """Write one finished result and run the side effects this path already ran.

    ``effect`` selects the bracket step the caller used: generate a group draw,
    advance a new knockout result, correct an existing one, report the group as
    still pending, or do nothing. ``code_phase`` is off only for a new knockout
    result, which did not recode the match row.
    """
    match_id: int | None
    if match is not None:
        _apply_match(match, outcome, sets_history, player1_sets, player2_sets, updated_at)
        if match.id is None:
            add_row(match)
            flush_writes()
        sync_office_match_history(match, history_label)
        tournament_id = _as_int(match.tournament_id)
        match_id = _as_int(match.id)
        player1_name, player2_name, phase = match.player1_name, match.player2_name, match.phase
    elif history is not None:
        _apply_archive(history, outcome, sets_history)
        tournament_id = _as_int(history.tournament_id)
        match_id = _as_int(effect_match_id) if effect_match_id else None
        player1_name, player2_name, phase = history.player_a, history.player_b, history.phase
    else:
        return None

    commit_writes()
    if code_phase:
        code_written_matches()
    if link and match_id is not None:
        link_schedule_to_match(
            tournament_id,
            match_id,
            schedule_id=schedule_id,
            player1_name=player1_name,
            player2_name=player2_name,
            phase=phase,
            bracket_group_id=link_group_id,
        )
    return _effect(effect, tournament_id, match_id, previous_winner)
