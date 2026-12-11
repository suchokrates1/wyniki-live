"""Public court history from finished matches.

match_history is not a result. Rows there are merged in only when they have
no match (see fetch_archive_match_history). Email reports and the tournament
history page still use fetch_match_history; this module does not.
"""
import json
from typing import Any

from ..config import logger
from ..services.history_manager import _score_arrays_from_sets_history
from ..services.phase_codes import GROUP_PHASE, label_category, phase_fields

from .connection import db_conn, website_visible_sql
from .history_shape import _history_timing, _resolve_name


def fetch_court_history(
    limit: int = 100,
    tournament_id: int | None = None,
    public_only: bool = False,
    offset: int = 0,
) -> list[dict]:
    """Finished matches, then archive rows with no match, newest end first."""
    try:
        with db_conn() as conn:
            cursor = conn.cursor()
            conditions = [
                "m.status = 'finished'",
                "LOWER(COALESCE(m.finish_reason, 'normal')) != 'test'",
            ]
            params: list[Any] = []
            if tournament_id is not None:
                conditions.append("m.tournament_id = ?")
                params.append(tournament_id)
            if public_only:
                conditions.append(f"(m.tournament_id IS NULL OR ({website_visible_sql('t')}))")
            cursor.execute(f"""
                SELECT m.id, m.court_id, m.player1_name, m.player2_name, m.phase,
                       m.finish_reason, m.winner_name, m.injured_player_name, m.result_note,
                       m.sets_history, m.created_at, m.updated_at, m.started_at,
                       m.finished_at, m.duration_seconds AS stored_duration,
                       m.stage, m.draw, m.round, m.category_id,
                       s.id AS statistics_id, s.match_duration_ms, s.stats_mode,
                       c.kort_id AS court_row_id, c.name AS court_name,
                       t.name AS tournament_name, tc.label AS category_label,
                       (SELECT mh.stats_mode FROM match_history mh
                        WHERE mh.match_id = m.id
                        ORDER BY mh.id DESC LIMIT 1) AS history_stats_mode
                FROM matches m
                LEFT JOIN match_statistics s ON s.match_id = m.id
                LEFT JOIN courts c ON c.kort_id = m.court_id
                LEFT JOIN tournaments t ON t.id = m.tournament_id
                LEFT JOIN tournament_categories tc ON tc.id = m.category_id
                WHERE {' AND '.join(conditions)}
            """, params)
            rows = cursor.fetchall()
            names = _player_names(cursor)
            matches = [_match_entry(row, names) for row in rows]
        from .history import fetch_archive_match_history

        archive = fetch_archive_match_history(tournament_id=tournament_id, public_only=public_only)
        merged = matches + archive
        merged.sort(key=lambda row: (row.get("ended_ts") or "", int(row.get("id") or 0)), reverse=True)
        start = max(0, int(offset or 0))
        return merged[start:start + max(0, int(limit))]
    except Exception as e:
        logger.error("fetch_court_history_error", error=str(e))
        return []


def _player_names(cursor) -> dict[str, str]:
    cursor.execute("SELECT first_name, last_name, name FROM players")
    found: dict[str, str] = {}
    for row in cursor.fetchall():
        first = (row["first_name"] or "").strip()
        last = (row["last_name"] or "").strip()
        full = f"{first} {last}".strip() if first else (row["name"] or last)
        if last:
            found[last] = full
    return found


def _sets(raw: Any) -> list | None:
    if not raw:
        return None
    parsed = json.loads(raw) if isinstance(raw, str) else raw
    return parsed if isinstance(parsed, list) else None


def _games_sets(sets: list | None) -> list | None:
    """A super tie-break is not a games set. The history writer scores the games sets."""
    if not sets:
        return sets
    return [item for item in sets if not (isinstance(item, dict) and item.get("is_super_tiebreak"))]


def _match_entry(row, names: dict[str, str]) -> dict:
    """One finished match in the same shape the history page already returns."""
    sets = _sets(row["sets_history"])
    score_a, score_b = _score_arrays_from_sets_history(_games_sets(sets))
    phase = row["phase"] or GROUP_PHASE
    ended = row["finished_at"] or row["updated_at"]
    tablet = int(row["match_duration_ms"]) // 1000 if row["match_duration_ms"] else None
    duration, started = _history_timing(row["stored_duration"], tablet, row["started_at"], row["created_at"], ended)
    category = (row["category_label"] or "").strip() or label_category(phase) or None
    stats_mode = row["stats_mode"] if row["statistics_id"] is not None else row["history_stats_mode"]
    court_name = None
    if row["court_row_id"] is not None:
        court_name = row["court_name"] or row["court_id"]
    entry = {
        "id": row["id"],
        "kort_id": row["court_id"],
        "ended_ts": ended,
        "duration_seconds": duration,
        "player_a": _resolve_name(row["player1_name"], names),
        "player_b": _resolve_name(row["player2_name"], names),
        "category": category,
        "phase": phase,
        "finish_reason": row["finish_reason"] or "normal",
        "winner_name": row["winner_name"],
        "injured_player_name": row["injured_player_name"],
        "result_note": row["result_note"],
        "score_a": score_a,
        "score_b": score_b,
        "match_id": row["id"],
        "stats_mode": stats_mode,
        "sets_history": sets,
        "started_at": started,
        "court_name": court_name,
        "tournament_name": row["tournament_name"],
    }
    entry.update(phase_fields(phase, {
        "stage": row["stage"],
        "draw": row["draw"],
        "round": row["round"],
        "category_id": row["category_id"],
    }))
    return entry
