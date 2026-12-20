"""Read the tournament plan, suggest a court match, and build the public payload."""
import json
import sqlite3
from datetime import datetime, tzinfo
from typing import Any

from ..config import logger
from ..services.match_result import resolve_match_winner
from .connection import db_conn
from .errors import StorageError
from .tournaments import fetch_tournament


def _format_score_text(sets_history_raw: Any) -> str:
    """Build a compact score string (e.g. '4:2 4:1 STB 10:7') from a sets_history JSON."""
    if not sets_history_raw:
        return ""
    try:
        sets_history = json.loads(sets_history_raw) if isinstance(sets_history_raw, str) else sets_history_raw
    except (ValueError, TypeError):
        return ""
    if not isinstance(sets_history, list):
        return ""
    parts: list[str] = []
    for set_score in sets_history:
        if not isinstance(set_score, dict):
            continue
        p1 = set_score.get("player1_games", 0)
        p2 = set_score.get("player2_games", 0)
        if set_score.get("is_super_tiebreak"):
            parts.append(f"STB {p1}:{p2}")
        else:
            tb = set_score.get("tiebreak_loser_points")
            parts.append(f"{p1}:{p2}" + (f"({tb})" if tb is not None else ""))
    return " ".join(parts)

def _schedule_match_result(data: dict[str, Any]) -> dict[str, Any]:
    """Extract a public-friendly result for a schedule row joined with its match."""
    has_match = data.get("match_id") not in (None, "", 0)
    sets_history_raw = data.get("match_sets_history")
    score_text = _format_score_text(sets_history_raw)
    winner_name = data.get("match_winner_name") or ""
    if has_match and data.get("match_status") == "finished":
        winner_name = resolve_match_winner(
            player1=data.get("match_player1_name"),
            player2=data.get("match_player2_name"),
            stored_winner=winner_name,
            finish_reason=data.get("match_finish_reason"),
            sets_history=sets_history_raw,
            player1_sets=data.get("match_player1_sets"),
            player2_sets=data.get("match_player2_sets"),
        ) or ""
    return {
        "match_status": data.get("match_status") or "",
        "winner_name": winner_name,
        "result_note": data.get("match_result_note") or "",
        "finish_reason": data.get("match_finish_reason") or "",
        "player1_sets": int(data.get("match_player1_sets") or 0) if has_match else None,
        "player2_sets": int(data.get("match_player2_sets") or 0) if has_match else None,
        "score_text": score_text,
        "has_result": bool(has_match and (score_text or data.get("match_winner_name") or data.get("match_status") == "finished")),
    }

def _schedule_row_payload(row: sqlite3.Row | dict[str, Any], *, public: bool = False) -> dict[str, Any]:
    data = dict(row)
    payload = {
        "id": data.get("id"),
        "tournament_id": data.get("tournament_id"),
        "day_date": data.get("day_date") or "",
        "scheduled_time": data.get("scheduled_time") or "",
        "court_id": data.get("court_id") or "",
        "court_label": data.get("court_label") or data.get("court_name") or data.get("court_id") or "",
        "category_name": data.get("category_name") or "",
        "bracket_group_id": data.get("bracket_group_id"),
        "group_name": data.get("group_name") or "",
        "phase": data.get("phase") or "",
        "stage": data.get("stage"),
        "draw": data.get("draw"),
        "round": data.get("round"),
        "category_id": data.get("category_id"),
        "player1_name": data.get("player1_name") or "",
        "player2_name": data.get("player2_name") or "",
        "entrant1_id": data.get("entrant1_id"),
        "entrant2_id": data.get("entrant2_id"),
        "status": data.get("status") or "draft",
        "source_type": data.get("source_type") or "manual",
        "source_ref_id": data.get("source_ref_id"),
        "match_id": data.get("match_id"),
        "sort_order": int(data.get("sort_order") or 0),
        "court_display_order": int(data.get("court_display_order") or 9999),
        "notes_public": data.get("notes_public") or "",
        "created_at": data.get("created_at") or "",
        "updated_at": data.get("updated_at") or "",
    }
    payload.update(_schedule_match_result(data))
    if not public:
        payload["notes_internal"] = data.get("notes_internal") or ""
    return payload

def fetch_tournament_schedule(tournament_id: int, *, public_only: bool = False) -> list[dict[str, Any]]:
    """Return flat tournament schedule entries sorted by day, time, court and order."""
    try:
        with db_conn() as conn:
            cursor = conn.cursor()
            status_clause = "AND ts.status != 'draft'" if public_only else ""
            cursor.execute(
                f"""
                SELECT ts.*, c.name AS court_name, COALESCE(c.display_order, 9999) AS court_display_order,
                       m.status AS match_status, m.winner_name AS match_winner_name,
                       m.result_note AS match_result_note, m.finish_reason AS match_finish_reason,
                       m.player1_sets AS match_player1_sets, m.player2_sets AS match_player2_sets,
                       m.sets_history AS match_sets_history,
                       m.player1_name AS match_player1_name, m.player2_name AS match_player2_name
                FROM tournament_schedule ts
                LEFT JOIN courts c ON c.kort_id = ts.court_id
                LEFT JOIN matches m ON m.id = ts.match_id
                WHERE ts.tournament_id = ? {status_clause}
                ORDER BY ts.day_date, COALESCE(NULLIF(ts.scheduled_time, ''), '99:99'),
                         COALESCE(c.display_order, 9999), ts.sort_order, ts.id
                """,
                (tournament_id,),
            )
            return [_schedule_row_payload(row, public=public_only) for row in cursor.fetchall()]
    except Exception as e:
        logger.error("fetch_tournament_schedule_error", error=str(e), tournament_id=tournament_id)
        if public_only:
            # the public page shows nothing rather than an error
            return []
        # The office and the planner write on top of what they read here. To them an
        # empty plan means "no fixtures yet", and they would generate or delete on that.
        raise StorageError("fetch_tournament_schedule") from e

def _parse_schedule_reference_datetime(value: str | None = None, tz: tzinfo | None = None) -> datetime:
    """The venue's wall-clock time to compare with the plan. A time with an offset (the
    tablet sends UTC) is moved into the tournament's zone; a naive one is taken as is."""
    from .tournament_time import wall_clock_in, zone

    venue = tz or zone(None)
    if value:
        normalized = str(value).strip().replace("Z", "+00:00")
        try:
            parsed = datetime.fromisoformat(normalized)
        except ValueError:
            parsed = None
        if parsed is not None:
            return wall_clock_in(venue, parsed) if parsed.tzinfo else parsed
    return wall_clock_in(venue)

def find_suggested_schedule_match(
    tournament_id: int,
    court_id: str,
    *,
    reference_time: str | None = None,
) -> dict[str, Any] | None:
    """Return the nearest unlinked schedule entry for a court and reference time."""
    if not tournament_id or not court_id:
        return None
    from .tournament_time import tournament_zone

    reference = _parse_schedule_reference_datetime(reference_time, tournament_zone(tournament_id))
    try:
        with db_conn() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT ts.*, c.name AS court_name, COALESCE(c.display_order, 9999) AS court_display_order
                FROM tournament_schedule ts
                LEFT JOIN courts c ON c.kort_id = ts.court_id
                WHERE ts.tournament_id = ?
                  AND ts.court_id = ?
                  AND (ts.match_id IS NULL OR ts.match_id = '')
                  AND COALESCE(ts.status, 'planned') != 'completed'
                  AND COALESCE(ts.day_date, '') != ''
                  AND COALESCE(ts.scheduled_time, '') != ''
                  AND COALESCE(ts.player1_name, '') != ''
                  AND COALESCE(ts.player2_name, '') != ''
                """,
                (tournament_id, court_id),
            )
            from .knockout_draw import _is_knockout_placeholder_name

            candidates = []
            for row in cursor.fetchall():
                entry = _schedule_row_payload(row, public=False)
                # "Przegrany: Półfinał 2" is no one the umpire can call to the court yet
                if any(_is_knockout_placeholder_name(entry.get(side)) for side in ("player1_name", "player2_name")):
                    continue
                try:
                    scheduled_at = datetime.fromisoformat(f"{entry['day_date']}T{entry['scheduled_time']}:00")
                except ValueError:
                    continue
                diff_seconds = abs((scheduled_at - reference).total_seconds())
                future_first = 0 if scheduled_at >= reference else 1
                candidates.append((diff_seconds, future_first, entry.get("sort_order") or 0, entry.get("id") or 0, entry))
            if not candidates:
                return None
            candidates.sort(key=lambda item: (item[0], item[1], item[2], item[3]))
            return candidates[0][4]
    except Exception as e:
        logger.error("find_suggested_schedule_match_error", error=str(e), tournament_id=tournament_id, court_id=court_id)
        return None

def build_public_schedule_payload(tournament_id: int) -> dict[str, Any]:
    """Return schedule grouped by day and category for the public UI."""
    tournament = fetch_tournament(tournament_id) or {}
    entries = fetch_tournament_schedule(tournament_id, public_only=True)
    from ..services.schedule_forecast_views import attach_public_shifts
    attach_public_shifts(tournament_id, entries)
    days: dict[str, dict[str, Any]] = {}
    for entry in entries:
        day_date = entry.get("day_date") or ""
        day = days.setdefault(day_date, {"date": day_date, "categories": {}})
        category_name = entry.get("category_name") or entry.get("group_name") or "Kategoria do ustalenia"
        category = day["categories"].setdefault(
            category_name,
            {
                "name": category_name,
                "matches": [],
            },
        )
        category["matches"].append(entry)

    grouped_days = []
    for day in days.values():
        categories = list(day["categories"].values())
        for category in categories:
            category["matches"].sort(
                key=lambda item: (
                    item.get("scheduled_time") or "99:99",
                    item.get("sort_order") or 0,
                    item.get("id") or 0,
                )
            )
        categories.sort(
            key=lambda item: (
                str(item.get("name") or "").casefold(),
            )
        )
        grouped_days.append(
            {
                "date": day["date"],
                "categories": [
                    {"name": category["name"], "matches": category["matches"]}
                    for category in categories
                ],
            }
        )
    grouped_days.sort(key=lambda item: item["date"])

    return {
        "tournament": {
            "id": tournament.get("id") or tournament_id,
            "name": tournament.get("name") or "",
            "start_date": tournament.get("start_date") or "",
            "end_date": tournament.get("end_date") or "",
        },
        "days": grouped_days,
    }
