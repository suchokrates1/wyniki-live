"""A later CREATE for a match the tablet already sent.

Offline, the match has no server id, so every point is queued as CREATE. The
first one inserts the row. Each later one is the same match: apply it like an
update when the score has not moved backwards, and leave a finished match as
it is.
"""
from __future__ import annotations

import json
from typing import Any

from ..config import logger
from ..database import latest_match_with_uuid
from ..db_models import Match


def replay_create_for_uuid(client_match_uuid: str, data: dict) -> tuple[dict, int] | None:
    """The stored row for this uuid, with the payload applied when it is not behind."""
    existing = latest_match_with_uuid(client_match_uuid)
    if existing is None:
        return None
    # A finished row is the result. A later (or earlier) CREATE must not reopen it.
    if existing.status != "finished" and _payload_progress(data) >= _stored_progress(existing):
        from .umpire_match_service import update_umpire_match

        body = update_umpire_match(existing, data)
        _log_reused(existing.id, client_match_uuid, applied=True)
        return body, 200
    _log_reused(existing.id, client_match_uuid, applied=False)
    return existing.to_dict(), 200


def _log_reused(match_id: int, client_match_uuid: str, *, applied: bool) -> None:
    logger.info(
        "match_create_reused",
        match_id=match_id,
        client_match_uuid=client_match_uuid,
        score_applied=applied,
    )


def _payload_progress(data: dict) -> tuple[int, int, int, int]:
    score = data.get("score")
    if not isinstance(score, dict):
        score = {}
    return _progress(
        score.get("player1_sets"),
        score.get("player2_sets"),
        score.get("player1_games"),
        score.get("player2_games"),
        score.get("player1_points"),
        score.get("player2_points"),
        score.get("sets_history"),
    )


def _stored_progress(match: Match) -> tuple[int, int, int, int]:
    return _progress(
        match.player1_sets,
        match.player2_sets,
        match.player1_games,
        match.player2_games,
        match.player1_points,
        match.player2_points,
        match.sets_history,
    )


def _progress(
    sets1: Any, sets2: Any, games1: Any, games2: Any, points1: Any, points2: Any, history: Any,
) -> tuple[int, int, int, int]:
    """How far a score has got: sets, then games, then points, then sets played.

    Games reset when a set ends and points reset when a game ends, so an earlier
    component decides. A longer sets_history is further only when those are level.
    """
    return (
        _count(sets1) + _count(sets2),
        _count(games1) + _count(games2),
        _count(points1) + _count(points2),
        _history_len(history),
    )


def _history_len(raw: Any) -> int:
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except (TypeError, ValueError):
            return 0
    return len(raw) if isinstance(raw, list) else 0


def _count(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0
