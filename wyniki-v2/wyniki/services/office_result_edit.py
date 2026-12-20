"""Correct a finished office match result."""
from __future__ import annotations

from typing import Any

from .phase_codes import is_group_play
from ..database import (
    fetch_bracket_groups,
    first_row_where,
    knockout_correction_blocker,
)
from ..db_models import Match, utc_now_iso
from .office_dashboard import (
    _build_office_dashboard,
    _group_players_index,
    _office_match_payload,
)
from .office_result_input import (
    _normalize_office_sets,
    _required_winner,
    office_result_outcome,
)
from .office_values import (
    OfficeWorkflowError,
    _is_knockout_phase,
    _knockout_blocked,
    _knockout_stale_fields,
)
from .result_writer import correct_result


def _update_office_match(tournament_id: int, match_id: int, data: dict[str, Any]) -> dict[str, Any]:
    """Correct a finished result by `matches.id`.

    The office list only has matches. A request that still names a history row
    has nothing to correct.
    """
    source = (data.get('source') or 'match').strip().lower()
    groups = fetch_bracket_groups(tournament_id)
    group_lookup, player_groups = _group_players_index(tournament_id, groups)

    if source == 'history':
        raise OfficeWorkflowError("Match not found", 404)

    match = first_row_where(Match, id=match_id, tournament_id=tournament_id)
    if not match:
        raise OfficeWorkflowError("Match not found", 404)

    sets_history, player1_sets, player2_sets = _normalize_office_sets(data, match.player1_name, match.player2_name)
    outcome = office_result_outcome(data, match.player1_name, match.player2_name)

    previous_winner = match.winner_name
    if _is_knockout_phase(match.phase):
        new_winner = outcome["winner_name"] or _required_winner(match.player1_name, match.player2_name, player1_sets, player2_sets)
        blocker = knockout_correction_blocker(
            tournament_id, match.player1_name, match.player2_name, match.phase, new_winner, match.id)
        if blocker:
            raise _knockout_blocked(blocker)

    group_name = group_lookup.get(int(match.bracket_group_id)) if match.bracket_group_id else None
    generation = correct_result(
        match,
        outcome=outcome,
        sets_history=sets_history,
        player1_sets=player1_sets,
        player2_sets=player2_sets,
        updated_at=utc_now_iso(),
        link_group_id=int(match.bracket_group_id) if match.bracket_group_id else None,
        effect=(
            "generate" if is_group_play(match.phase)
            else "correct" if _is_knockout_phase(match.phase)
            else "none"
        ),
        previous_winner=previous_winner,
    )

    return {
        "message": "Match result updated",
        "match": _office_match_payload(match, {match.bracket_group_id: group_name} if group_name else {}, player_groups),
        "knockout_generation": generation,
        **_knockout_stale_fields(generation),
        "dashboard": _build_office_dashboard(tournament_id, groups=groups),
    }
