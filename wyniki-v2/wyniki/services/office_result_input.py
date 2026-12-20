"""Read and check a result the office submitted: sets, winner, score text, and outcome."""
from __future__ import annotations

from typing import Any

from ..services.match_result import winner_by_sets
from .office_values import OfficeWorkflowError, _blank, _normalize_bool


def _shown_score(finish_reason: str | None, result_note: str | None, sets_history: list[dict[str, Any]]) -> str:
    """A walkover has no games to print. The note says who was given the match."""
    if (finish_reason or "") == "walkover" and not sets_history:
        return (result_note or "").strip() or "Walkower"
    return _score_text(sets_history)


def _score_text(sets_history: list[dict[str, Any]]) -> str:
    parts = []
    for set_score in sets_history:
        p1 = set_score.get('player1_games', 0)
        p2 = set_score.get('player2_games', 0)
        if set_score.get('is_super_tiebreak'):
            parts.append(f"STB {p1}:{p2}")
        else:
            tb = set_score.get('tiebreak_loser_points')
            parts.append(f"{p1}:{p2}" + (f"({tb})" if tb is not None else ''))
    return '  '.join(parts)


def office_result_outcome(
    data: dict[str, Any],
    player1_name: str,
    player2_name: str,
) -> dict[str, Any]:
    """finish_reason / winner / retired player / note for an office result.

    Walkover and retirement ("krecz") name the winner explicitly; a normal result
    leaves the winner to the sets.
    """
    if _normalize_bool(data.get('walkover', False)):
        winner = (data.get('winner_name') or '').strip()
        return {"finish_reason": "walkover", "winner_name": winner, "injured_player_name": None, "result_note": "Walkower"}
    if _normalize_bool(data.get('retirement', False)):
        retired = (data.get('retired_player_name') or '').strip()
        if retired not in {player1_name, player2_name}:
            raise ValueError('Retired player must be one of the match players')
        winner = player2_name if retired == player1_name else player1_name
        return {"finish_reason": "retirement", "winner_name": winner, "injured_player_name": retired, "result_note": f"Krecz: {retired}"}
    return {"finish_reason": "normal", "winner_name": None, "injured_player_name": None, "result_note": None}


def _required_winner(player1_name: str, player2_name: str, player1_sets: int, player2_sets: int) -> str:
    """The winner of a result being saved; a level score has none and is refused."""
    winner = winner_by_sets(player1_name, player2_name, player1_sets, player2_sets)
    if not winner:
        raise OfficeWorkflowError('Match winner is required')
    return winner


def _normalize_office_sets(
    data: dict[str, Any],
    player1_name: str,
    player2_name: str,
) -> tuple[list[dict[str, Any]], int, int]:
    retirement = _normalize_bool(data.get('retirement', False))
    if _normalize_bool(data.get('walkover', False)):
        winner_name = (data.get('winner_name') or '').strip()
        if winner_name not in {player1_name, player2_name}:
            raise ValueError('Winner is required for walkover')
        return [], 0, 0

    raw_sets = data.get('sets') or []
    sets_history = []
    player1_sets = 0
    player2_sets = 0
    parsed_sets = []
    # A row the form left empty is not a set. Anything else must be readable: dropping a
    # set that was typed wrong ("4", "x") used to save a different result than the one entered.
    blank_seen = False
    for raw_set in raw_sets:
        if not isinstance(raw_set, dict):
            raise ValueError('Set score is not readable')
        raw_p1, raw_p2 = raw_set.get('player1_games'), raw_set.get('player2_games')
        if _blank(raw_p1) and _blank(raw_p2):
            blank_seen = True
            continue
        if blank_seen:
            raise ValueError('Set scores must not skip a set')
        try:
            parsed_sets.append((raw_set, int(str(raw_p1).strip()), int(str(raw_p2).strip())))
        except (TypeError, ValueError):
            raise ValueError('Set score is not readable') from None
    for index, (raw_set, p1_games, p2_games) in enumerate(parsed_sets, start=1):
        if p1_games < 0 or p2_games < 0:
            raise ValueError('Set scores cannot be negative')
        interrupted = retirement and index == len(parsed_sets)
        if p1_games == p2_games and not interrupted:
            raise ValueError('Set cannot end in a draw')
        # After a retirement the last set is where play stopped: it is kept but not won.
        if interrupted:
            pass
        elif p1_games > p2_games:
            player1_sets += 1
        else:
            player2_sets += 1
        set_payload = {
            "set_number": index,
            "player1_games": p1_games,
            "player2_games": p2_games,
        }
        if raw_set.get('tiebreak_loser_points') not in (None, ''):
            set_payload['tiebreak_loser_points'] = int(raw_set.get('tiebreak_loser_points'))
        if _normalize_bool(raw_set.get('is_super_tiebreak', False)):
            set_payload['is_super_tiebreak'] = True
        sets_history.append(set_payload)

    if retirement:
        return sets_history, player1_sets, player2_sets
    if not sets_history:
        raise ValueError('At least one finished set is required')
    if player1_sets == player2_sets:
        raise ValueError('Match winner is required')
    return sets_history, player1_sets, player2_sets
