"""Final-state reconcile: one tablet batch, each match decided on its own.

Create, finish and statistics stay the paths POST /matches, POST /finish and
POST /match-statistics already use. This module only chooses which of them runs.
"""
from __future__ import annotations

import json
from typing import Any

from ..config import logger
from ..database import commit_writes, first_row_where, get_row, latest_match_with_uuid, rollback_writes
from ..db_models import Match, MatchStatistics
from .api_auth import require_court_access
from .court_manager import normalize_kort_id
from .director_commands import dump_match_config
from .match_result import same_competitor
from .office_event_broker import emit_office_invalidation
from .umpire_client_meta import _clean_client_text, _clean_int
from .umpire_end_time import apply_tablet_finish_clock, device_timestamp
from .umpire_finish_outcome import FINISH_REASON_TEST, FINISH_REASON_WALKOVER, FINISH_REASONS
from .umpire_match_finalize import _finalize_match_record, _publish_match_finished
from .umpire_match_service import create_umpire_match, finish_umpire_match, save_umpire_statistics


class ReconcileUnauthorized(Exception):
    """The court session itself is missing or bad, so the whole batch stops."""

    def __init__(self, response: Any):
        self.response = response


def reconcile_batch(items: list[Any]) -> list[dict[str, Any]]:
    """One result per item. A bad item does not undo the ones already decided."""
    results: list[dict[str, Any]] = []
    for item in items:
        try:
            results.append(reconcile_one(item))
        except ReconcileUnauthorized:
            raise
        except ValueError as exc:
            rollback_writes()
            results.append(_result(item, "rejected", None, str(exc)))
        except Exception:
            rollback_writes()
            logger.exception("reconcile_item_failed")
            results.append(_result(item, "rejected", None, "invalid item"))
    return results


def reconcile_one(item: Any) -> dict[str, Any]:
    if not isinstance(item, dict):
        return _result(None, "rejected", None, "invalid item")
    client_uuid = _clean_client_text(item.get("client_match_uuid"), 80)
    court_id = normalize_kort_id(item.get("court_id"))
    if not client_uuid:
        return _result(item, "rejected", None, "client_match_uuid required")
    if not court_id:
        return _result(item, "rejected", None, "court_id required")
    blocked = _court_block(court_id)
    match = latest_match_with_uuid(client_uuid)
    if blocked:
        return _result(item, "rejected", match.id if match else None, blocked)
    if match is not None and normalize_kort_id(match.court_id) != court_id:
        return _result(item, "rejected", match.id, "court does not match the match")

    reason = str(item.get("finish_reason") or "normal").strip().lower()
    if reason == FINISH_REASON_TEST:
        return _result(item, "confirmed", match.id if match else None, "test")
    if reason not in FINISH_REASONS:
        return _result(item, "rejected", match.id if match else None, "unsupported finish_reason")
    invalid = _invalid_item(item, match)
    if invalid:
        return _result(item, "rejected", match.id if match else None, invalid)
    if match is None:
        return _create_finished(item, court_id, client_uuid)
    if _open_for_final(match):
        _write_final(match, item)
        _save_statistics(match, item, only_missing=False)
        return _result(item, "applied", match.id, None)
    if _same_result(match, item):
        _fill_missing(match, item)
        _save_statistics(match, item, only_missing=True)
        return _result(item, "confirmed", match.id, None)
    _log_conflict(match, item)
    return _result(item, "conflict", match.id, "score or winner differs")


def _create_finished(item: dict, court_id: str, client_uuid: str) -> dict[str, Any]:
    payload, _status = create_umpire_match({
        "court_id": court_id,
        "player1_name": item.get("player1_name"),
        "player2_name": item.get("player2_name"),
        "player1_full_name": item.get("player1_full_name"),
        "player2_full_name": item.get("player2_full_name"),
        "status": "in_progress",
        "client_match_uuid": client_uuid,
        "schedule_id": item.get("schedule_id"),
        "score": item.get("score") or {},
        "match_config": item.get("match_config"),
    })
    match = get_row(Match, payload["id"])
    if match is None:
        return _result(item, "rejected", None, "match was not created")
    _write_final(match, item)
    _save_statistics(match, item, only_missing=False)
    return _result(item, "created", match.id, None)


def _write_final(match: Match, item: dict) -> None:
    """Copy the score, then the same finish POST /finish runs. An empty shell is finished again."""
    score = item.get("score") or {}
    match.player1_sets = _count(score.get("player1_sets"))
    match.player2_sets = _count(score.get("player2_sets"))
    match.player1_games = _count(score.get("player1_games"))
    match.player2_games = _count(score.get("player2_games"))
    match.player1_points = _count(score.get("player1_points"))
    match.player2_points = _count(score.get("player2_points"))
    match.sets_history = json.dumps(list(score.get("sets_history") or []))
    if item.get("match_config") is not None:
        match.match_config = dump_match_config(item.get("match_config"))
    schedule_id = _clean_int(item.get("schedule_id"))
    if schedule_id and not match.schedule_id:
        match.schedule_id = schedule_id
    if not match.started_at:
        started = device_timestamp(item.get("started_at"))
        if started is not None:
            match.started_at = started.isoformat()
    body = {
        "finish_reason": str(item.get("finish_reason") or "normal").strip().lower(),
        "winner_name": item.get("winner_name"),
        "injured_player_name": item.get("injured_player_name"),
        "result_note": item.get("result_note"),
        "ended_at": item.get("ended_at"),
        "duration_seconds": item.get("duration_seconds"),
    }
    if match.status != "finished":
        finish_umpire_match(match, body)
        return
    _finalize_match_record(match, body)
    commit_writes()
    _publish_match_finished(match)


def _fill_missing(match: Match, item: dict) -> None:
    """Fill a null end, and pull a stored end back when the tablet's end is earlier."""
    if not match.started_at:
        started = device_timestamp(item.get("started_at"))
        if started is not None:
            match.started_at = started.isoformat()
    before = (match.finished_at, match.duration_seconds, match.started_at)
    apply_tablet_finish_clock(match, item)
    if (match.finished_at, match.duration_seconds, match.started_at) != before:
        commit_writes()


def _save_statistics(match: Match, item: dict, *, only_missing: bool) -> None:
    raw = item.get("statistics")
    if not isinstance(raw, dict):
        return
    payload = dict(raw)
    for side in ("player1_stats", "player2_stats"):
        if not isinstance(payload.get(side), dict):
            payload[side] = {}
    if only_missing and first_row_where(MatchStatistics, match_id=match.id):
        return
    save_umpire_statistics(match, payload)


def _open_for_final(match: Match) -> bool:
    """Unfinished, or finished with no result. A walkover is a result even at 0:0."""
    if match.status != "finished":
        return True
    if (match.finish_reason or "") == FINISH_REASON_WALKOVER and (match.winner_name or "").strip():
        return False
    return not (match.winner_name or "").strip() or _score_empty(match)


def _same_result(match: Match, item: dict) -> bool:
    score = item.get("score") or {}
    if (_count(score.get("player1_sets")), _count(score.get("player2_sets"))) != (
        int(match.player1_sets or 0), int(match.player2_sets or 0),
    ):
        return False
    if _set_rows(score.get("sets_history")) != _set_rows(_stored_sets(match)):
        return False
    incoming = _clean_client_text(item.get("winner_name"), 200) or _implied(match, score)
    stored = _clean_client_text(match.winner_name, 200) or _implied(match, {
        "player1_sets": match.player1_sets, "player2_sets": match.player2_sets,
    })
    if not incoming and not stored:
        return True
    return same_competitor(incoming, stored)


def _log_conflict(match: Match, item: dict) -> None:
    score = item.get("score") or {}
    logger.info(
        "reconcile_conflict",
        match_id=match.id,
        stored_score=_summary(match.player1_sets, match.player2_sets, _stored_sets(match), match.winner_name),
        tablet_score=_summary(score.get("player1_sets"), score.get("player2_sets"), score.get("sets_history"), item.get("winner_name")),
    )
    if match.tournament_id:
        emit_office_invalidation(match.tournament_id, ["dashboard", "results"])


def _court_block(court_id: str) -> str | None:
    error = require_court_access(court_id)
    if error is None:
        return None
    _response, status = error
    if status == 401:
        raise ReconcileUnauthorized(error)
    return "court not in session"


def _invalid_item(item: dict, match: Match | None) -> str | None:
    if not _clean_client_text(item.get("player1_name"), 200) or not _clean_client_text(item.get("player2_name"), 200):
        return "invalid item"
    score = item.get("score")
    history = score.get("sets_history", []) if isinstance(score, dict) else None
    if not isinstance(score, dict) or not isinstance(history, list) or any(not isinstance(entry, dict) for entry in history):
        return "invalid item"
    try:
        _set_rows(score.get("sets_history"))
        for key in ("player1_sets", "player2_sets", "player1_games", "player2_games", "player1_points", "player2_points"):
            _count(score.get(key))
    except ValueError:
        return "score counters must be nonnegative integers"
    player1 = match.player1_name if match is not None else item.get("player1_name")
    player2 = match.player2_name if match is not None else item.get("player2_name")
    players = {player1, player2}
    reason = str(item.get("finish_reason") or "normal").strip().lower()
    if reason == "retirement" and _clean_client_text(item.get("injured_player_name"), 200) not in players:
        return "injured_player_name must be one of match players"
    if reason == "walkover" and _clean_client_text(item.get("winner_name"), 200) not in players:
        return "winner_name must be one of match players for walkover"
    return None


def _score_empty(match: Match) -> bool:
    if int(match.player1_sets or 0) or int(match.player2_sets or 0):
        return False
    return not any(games1 or games2 or tiebreak is not None for games1, games2, tiebreak, _super in _set_rows(_stored_sets(match)))


def _stored_sets(match: Match) -> list:
    try:
        loaded = json.loads(match.sets_history) if match.sets_history else []
    except (TypeError, ValueError):
        return []
    return loaded if isinstance(loaded, list) else []


def _set_rows(history: Any) -> tuple:
    rows = []
    for entry in history or []:
        if not isinstance(entry, dict):
            continue
        tiebreak = entry.get("tiebreak_loser_points")
        rows.append((
            _count(entry.get("player1_games")),
            _count(entry.get("player2_games")),
            None if tiebreak is None else _count(tiebreak),
            bool(entry.get("is_super_tiebreak")),
        ))
    return tuple(rows)


def _implied(match: Match, score: dict) -> str | None:
    if _count(score.get("player1_sets")) > _count(score.get("player2_sets")):
        return match.player1_name
    if _count(score.get("player2_sets")) > _count(score.get("player1_sets")):
        return match.player2_name
    return None


def _summary(p1_sets: Any, p2_sets: Any, history: Any, winner: Any) -> str:
    games = " ".join(f"{row[0]}:{row[1]}" for row in _set_rows(history))
    text = f"{_count(p1_sets)}:{_count(p2_sets)}" + (f" {games}" if games else "")
    return f"{text} {winner}" if winner else text


def _count(value: Any) -> int:
    """A missing counter is zero. A present one is a nonnegative int, nothing else."""
    if value is None:
        return 0
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError("invalid score")
    return value


def _result(item: Any, status: str, match_id: int | None, reason: str | None) -> dict[str, Any]:
    client_uuid = item.get("client_match_uuid") if isinstance(item, dict) else None
    if not isinstance(client_uuid, str) or not client_uuid.strip():
        client_uuid = None
    return {"client_match_uuid": client_uuid, "status": status, "match_id": match_id, "reason": reason}
