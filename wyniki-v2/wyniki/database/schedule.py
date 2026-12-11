"""Database access layer submodule."""
import json
import sqlite3
from datetime import datetime, tzinfo, UTC
from typing import Any

from ..config import logger
from ..services.teams import (
    PLAY_FORMAT_KNOCKOUT,
    competitor_identity_key,
    normalize_play_format,
    sql_two_sided_name_match,
)
from ..services.match_result import resolve_match_winner

from .connection import _utc_now, db_conn, fetch_app_settings, upsert_app_settings
from .write_conn import join_conn
from .entrant_reads import IDS_FIRST, _as_id, compare_pick, mismatch, pair_clause_for, schedule_pair
from .errors import StorageError
from .courts import fetch_courts_for_tournament
from .tournaments import fetch_tournament

DEFAULT_GROUP_SCHEDULE_NOTE_PL = "Godzina orientacyjna zostanie podana przez biuro zawodow"

DEFAULT_KNOCKOUT_SCHEDULE_NOTE_PL = "Mecz fazy pucharowej - godzina do potwierdzenia"

DEFAULT_GROUP_SCHEDULE_NOTE_DE = "Orientierungszeit wird vom Turnierbüro bekannt gegeben"

DEFAULT_KNOCKOUT_SCHEDULE_NOTE_DE = "Pokalspiel – Uhrzeit noch zu bestätigen"

# Former automatic notes. New matches get no note: the public page already says a time is
# still to be confirmed, and a note stays on the match after it is placed.
DEFAULT_SCHEDULE_NOTES = (
    DEFAULT_GROUP_SCHEDULE_NOTE_PL,
    DEFAULT_KNOCKOUT_SCHEDULE_NOTE_PL,
    DEFAULT_GROUP_SCHEDULE_NOTE_DE,
    DEFAULT_KNOCKOUT_SCHEDULE_NOTE_DE,
)


def clear_default_schedule_notes(cursor) -> int:
    """Remove the former automatic notes from matches not played yet (typed notes stay)."""
    placeholders = ",".join("?" for _ in DEFAULT_SCHEDULE_NOTES)
    cursor.execute(
        f"UPDATE tournament_schedule SET notes_public = '' WHERE match_id IS NULL AND notes_public IN ({placeholders})",
        DEFAULT_SCHEDULE_NOTES,
    )
    return cursor.rowcount


def ensure_group_rematch_schedule_entries(
    tournament_id: int,
    bracket_group_ids: list[int],
    *,
    schedule_day: str | None = None,
) -> dict[str, Any]:
    """Add a second round-robin (everyone vs everyone) for selected groups."""
    groups = fetch_bracket_groups(tournament_id)
    group_by_id = {int(group["id"]): group for group in groups if group.get("id")}
    requested = [int(group_id) for group_id in bracket_group_ids if group_id]
    if not requested:
        return {"status": "error", "error": "no_groups_selected"}

    inserted = 0
    skipped: list[dict[str, Any]] = []
    try:
        with db_conn() as conn:
            cursor = conn.cursor()
            default_day = (
                str(schedule_day).strip()
                if schedule_day
                else _schedule_day_for_tournament(cursor, tournament_id)
            )
            now = _utc_now()
            cursor.execute(
                "SELECT COALESCE(MAX(sort_order), 0) AS max_order FROM tournament_schedule WHERE tournament_id = ?",
                (tournament_id,),
            )
            next_order = int(cursor.fetchone()["max_order"] or 0) + 1

            for group_id in requested:
                group = group_by_id.get(group_id)
                if not group:
                    skipped.append({"group_id": group_id, "reason": "not_found"})
                    continue
                if normalize_play_format(group.get("play_format")) == PLAY_FORMAT_KNOCKOUT:
                    skipped.append({"group_id": group_id, "reason": "knockout_format"})
                    continue

                cursor.execute(
                    """
                    SELECT id FROM tournament_schedule
                    WHERE tournament_id = ? AND bracket_group_id = ? AND phase = ?
                    LIMIT 1
                    """,
                    (tournament_id, group_id, GROUP_REMATCH_PHASE),
                )
                if cursor.fetchone():
                    skipped.append({"group_id": group_id, "reason": "rematch_exists"})
                    continue

                before_order = next_order
                next_order = _insert_group_round_robin_schedule_entries(
                    cursor,
                    tournament_id,
                    group,
                    phase=GROUP_REMATCH_PHASE,
                    source_type="group_rematch",
                    default_day=default_day,
                    start_order=next_order,
                    now=now,
                )
                inserted += max(next_order - before_order, 0)

            conn.commit()
        return {
            "status": "ok",
            "inserted": inserted,
            "skipped": skipped,
            "schedule": fetch_tournament_schedule(tournament_id),
        }
    except Exception as e:
        logger.error("ensure_group_rematch_schedule_error", error=str(e), tournament_id=tournament_id)
        raise StorageError("ensure_group_rematch_schedule_entries") from e

def _schedule_day_for_tournament(cursor: sqlite3.Cursor, tournament_id: int) -> str:
    cursor.execute("SELECT start_date FROM tournaments WHERE id = ?", (tournament_id,))
    row = cursor.fetchone()
    return str(row["start_date"] if row and row["start_date"] else datetime.now(UTC).date().isoformat())

def _knockout_schedule_day_for_tournament(cursor: sqlite3.Cursor, tournament_id: int) -> str:
    """Prefer tournament end_date for knockout schedule entries when it differs from start_date."""
    cursor.execute("SELECT start_date, end_date FROM tournaments WHERE id = ?", (tournament_id,))
    row = cursor.fetchone()
    start = str(row["start_date"] or "") if row else ""
    end = str(row["end_date"] or "") if row else ""
    if end and end != start:
        return end
    return start or datetime.now(UTC).date().isoformat()

def _autoschedule_phases_include_knockout(phases: list[str] | None) -> bool:
    if not phases:
        return True
    wanted = {str(token).strip().lower() for token in phases}
    return bool({"knockout", "pucharowa", "knockouts", "all", "wszystko"} & wanted)

def _schedule_pair_clause(player1_name: str, player2_name: str) -> tuple[str, tuple[str, ...]]:
    """Match a schedule pair, ignoring side flip and partner order inside each team."""
    return sql_two_sided_name_match(player1_name, player2_name)

def _schedule_entry_is_assigned(court_id: Any, scheduled_time: Any) -> bool:
    return bool(str(court_id or "").strip() and str(scheduled_time or "").strip())

def _schedule_entry_is_unplaced(
    *,
    court_id: Any,
    scheduled_time: Any,
    match_id: Any = None,
    status: Any = None,
) -> bool:
    """True when a schedule row still belongs in the unassigned pool."""
    if match_id not in (None, "", 0):
        return False
    if str(status or "").strip().lower() == "completed":
        return False
    return not _schedule_entry_is_assigned(court_id, scheduled_time)

def _schedule_entry_priority(row: sqlite3.Row | dict[str, Any]) -> tuple[int, int, int, int]:
    """Higher tuple values mean the row should be kept over duplicates."""
    has_match = row["match_id"] not in (None, "", 0) if isinstance(row, dict) else row["match_id"] is not None
    assigned = _schedule_entry_is_assigned(row["court_id"], row["scheduled_time"])
    has_group = row["bracket_group_id"] not in (None, "", 0) if isinstance(row, dict) else row["bracket_group_id"] is not None
    row_id = int(row["id"] or 0)
    return (
        1 if has_match else 0,
        1 if assigned else 0,
        1 if has_group else 0,
        -row_id,
    )

def _entrant_pair(row: dict[str, Any]) -> frozenset[int] | None:
    first, second = row.get("entrant1_id"), row.get("entrant2_id")
    if not first or not second or int(first) == int(second):
        return None
    return frozenset((int(first), int(second)))


def _rows_are_one_fixture(left: dict[str, Any], right: dict[str, Any]) -> bool:
    """The same pair's two rows are one fixture.

    Same category, draw, round and group ("Finał" and "Final" of Grupa A). Or the same
    label when one of them has no category yet, so a coded draft does not sit beside the
    completed row it repeats. Grupa A and Grupa B stay apart, and so do two categories
    and a main final beside a consolation final.
    """
    same_round = (
        left["category_id"] is not None
        and left["category_id"] == right["category_id"]
        and left["stage"] == right["stage"]
        and left["draw"] == right["draw"]
        and left["round"] == right["round"]
        and label_partition(left).casefold() == label_partition(right).casefold()
    )
    same_label = str(left["phase"] or "").strip().casefold() == str(right["phase"] or "").strip().casefold()
    if not same_label:
        same = False
    else:
        same = left["category_id"] is None or right["category_id"] is None or left["category_id"] == right["category_id"]
    # Two namesakes are two fixtures even when the label says they are one.
    return _one_fixture(left, right, same_round or same)


def _one_fixture(left: dict[str, Any], right: dict[str, Any], by_label: bool) -> bool:
    left_ids, right_ids = _entrant_pair(left), _entrant_pair(right)
    if left_ids and right_ids and left_ids != right_ids:
        if by_label:
            mismatch("schedule_duplicate", left_id=left.get("id"), right_id=right.get("id"),
                     by_ids=sorted(left_ids), by_names=sorted(right_ids))
        return False
    return by_label


def _prune_duplicate_schedule_entries(cursor: sqlite3.Cursor, tournament_id: int) -> int:
    """Drop an unassigned row that repeats a fixture already on the plan."""
    refresh_phase_codes(cursor, ("tournament_schedule",))
    cursor.execute(
        """
        SELECT id, phase, stage, draw, round, category_id, player1_name, player2_name,
               entrant1_id, entrant2_id, court_id, scheduled_time, match_id, bracket_group_id, status
        FROM tournament_schedule
        WHERE tournament_id = ?
        ORDER BY id
        """,
        (tournament_id,),
    )
    by_pair: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for row in (dict(item) for item in cursor.fetchall()):
        players = sorted(
            [
                competitor_identity_key(row["player1_name"]),
                competitor_identity_key(row["player2_name"]),
            ]
        )
        if not players[0] or not players[1]:
            continue
        by_pair.setdefault((players[0], players[1]), []).append(row)

    deleted = 0
    for entries in by_pair.values():
        parent = list(range(len(entries)))

        def find(index: int) -> int:
            while parent[index] != index:
                parent[index] = parent[parent[index]]
                index = parent[index]
            return index

        for index, entry in enumerate(entries):
            for earlier in range(index):
                if _rows_are_one_fixture(entry, entries[earlier]):
                    parent[find(index)] = find(earlier)
        clusters: dict[int, list[dict[str, Any]]] = {}
        for index, entry in enumerate(entries):
            clusters.setdefault(find(index), []).append(entry)
        for cluster in clusters.values():
            if len(cluster) <= 1:
                continue
            keeper = max(cluster, key=_schedule_entry_priority)
            for entry in cluster:
                if int(entry["id"]) == int(keeper["id"]):
                    continue
                if not _schedule_entry_is_unplaced(
                    court_id=entry["court_id"],
                    scheduled_time=entry["scheduled_time"],
                    match_id=entry["match_id"],
                    status=entry["status"],
                ):
                    continue
                cursor.execute(
                    "DELETE FROM tournament_schedule WHERE id = ? AND tournament_id = ?",
                    (entry["id"], tournament_id),
                )
                deleted += int(cursor.rowcount or 0)
    return deleted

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
            from .brackets import _is_knockout_placeholder_name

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

def _coerce_schedule_entry(tournament_id: int, data: dict[str, Any], default_order: int = 0) -> dict[str, Any]:
    return {
        "tournament_id": tournament_id,
        "day_date": str(data.get("day_date") or data.get("date") or "").strip(),
        "scheduled_time": str(data.get("scheduled_time") or data.get("time") or "").strip(),
        "court_id": str(data.get("court_id") or "").strip(),
        "court_label": str(data.get("court_label") or "").strip(),
        "category_name": str(data.get("category_name") or data.get("category") or "").strip(),
        "bracket_group_id": data.get("bracket_group_id"),
        "group_name": str(data.get("group_name") or "").strip(),
        "phase": str(data.get("phase") or GROUP_PHASE).strip(),
        "player1_name": str(data.get("player1_name") or data.get("player_a") or "").strip(),
        "player2_name": str(data.get("player2_name") or data.get("player_b") or "").strip(),
        "status": str(data.get("status") or "draft").strip(),
        "source_type": str(data.get("source_type") or "manual").strip(),
        "source_ref_id": data.get("source_ref_id"),
        "match_id": data.get("match_id"),
        "sort_order": int(data.get("sort_order") or default_order),
        "notes_public": str(data.get("notes_public") or "").strip(),
        "notes_internal": str(data.get("notes_internal") or "").strip(),
    }

def upsert_tournament_schedule_entries(tournament_id: int, entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Create or update schedule entries and return the refreshed schedule."""
    if not entries:
        return fetch_tournament_schedule(tournament_id)
    with db_conn() as conn:
        cursor = conn.cursor()
        default_day = _schedule_day_for_tournament(cursor, tournament_id)
        now = _utc_now()
        for index, raw_entry in enumerate(entries):
            entry = _coerce_schedule_entry(tournament_id, raw_entry, default_order=index)
            if not entry["day_date"]:
                entry["day_date"] = default_day
            if not entry["player1_name"] or not entry["player2_name"]:
                raise ValueError("Two player names are required for schedule entry")
            schedule_id = raw_entry.get("id")
            values = (
                entry["day_date"], entry["scheduled_time"], entry["court_id"], entry["court_label"],
                entry["category_name"], entry["bracket_group_id"], entry["group_name"], entry["phase"],
                entry["player1_name"], entry["player2_name"], entry["status"], entry["source_type"],
                entry["source_ref_id"], entry["match_id"], entry["sort_order"], entry["notes_public"],
                entry["notes_internal"], now,
            )
            if schedule_id:
                cursor.execute(
                    """
                    UPDATE tournament_schedule
                    SET day_date = ?, scheduled_time = ?, court_id = ?, court_label = ?, category_name = ?,
                        bracket_group_id = ?, group_name = ?, phase = ?, player1_name = ?, player2_name = ?,
                        status = ?, source_type = ?, source_ref_id = ?, match_id = ?, sort_order = ?,
                        notes_public = ?, notes_internal = ?, updated_at = ?
                    WHERE id = ? AND tournament_id = ?
                    """,
                    (*values, schedule_id, tournament_id),
                )
            else:
                name_clause, name_params = _schedule_pair_clause(entry["player1_name"], entry["player2_name"])
                pair_clause, pair_params = pair_clause_for(
                    raw_entry.get("entrant1_id"), raw_entry.get("entrant2_id"), name_clause, name_params,
                )
                ranked = "ORDER BY id" if pair_clause == name_clause else f"ORDER BY {IDS_FIRST}, id"
                cursor.execute(
                    f"""
                    SELECT id FROM tournament_schedule
                    WHERE tournament_id = ? AND phase = ? AND {pair_clause}
                    {ranked}
                    LIMIT 1
                    """,
                    (tournament_id, entry["phase"], *pair_params),
                )
                existing = cursor.fetchone()
                if pair_clause != name_clause:
                    cursor.execute(
                        f"""
                        SELECT id FROM tournament_schedule
                        WHERE tournament_id = ? AND phase = ? AND {name_clause}
                        ORDER BY id LIMIT 1
                        """,
                        (tournament_id, entry["phase"], *name_params),
                    )
                    compare_pick("schedule_upsert", int(entry.get("match_id") or 0), existing, cursor.fetchone())
                if existing:
                    schedule_id = int(existing["id"])
                    side1, side2 = _as_id(raw_entry.get("entrant1_id")), _as_id(raw_entry.get("entrant2_id"))
                    entrant_sql = ", entrant1_id = ?, entrant2_id = ?" if side1 and side2 else ""
                    entrant_params = (side1, side2) if side1 and side2 else ()
                    cursor.execute(
                        f"""
                        UPDATE tournament_schedule
                        SET day_date = ?, scheduled_time = ?, court_id = ?, court_label = ?, category_name = ?,
                            bracket_group_id = COALESCE(?, bracket_group_id), group_name = CASE
                                WHEN COALESCE(?, '') != '' THEN ? ELSE group_name END,
                            phase = ?, player1_name = ?, player2_name = ?{entrant_sql},
                            status = ?, source_type = ?, source_ref_id = ?, match_id = COALESCE(?, match_id),
                            sort_order = ?, notes_public = ?, notes_internal = ?, updated_at = ?
                        WHERE id = ? AND tournament_id = ?
                        """,
                        (
                            entry["day_date"], entry["scheduled_time"], entry["court_id"], entry["court_label"],
                            entry["category_name"], entry["bracket_group_id"], entry["group_name"], entry["group_name"],
                            entry["phase"], entry["player1_name"], entry["player2_name"], *entrant_params,
                            entry["status"], entry["source_type"], entry["source_ref_id"], entry["match_id"],
                            entry["sort_order"], entry["notes_public"], entry["notes_internal"], now,
                            schedule_id, tournament_id,
                        ),
                    )
                else:
                    cursor.execute(
                        """
                        INSERT INTO tournament_schedule (
                            tournament_id, day_date, scheduled_time, court_id, court_label, category_name,
                            bracket_group_id, group_name, phase, player1_name, player2_name, status, source_type,
                            source_ref_id, match_id, sort_order, notes_public, notes_internal, entrant1_id, entrant2_id,
                            created_at, updated_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (tournament_id, *values[:-1], raw_entry.get("entrant1_id"), raw_entry.get("entrant2_id"), now, now),
                    )
        conn.commit()
        cursor = conn.cursor()
        _prune_duplicate_schedule_entries(cursor, tournament_id)
        conn.commit()
    return fetch_tournament_schedule(tournament_id)

def set_schedule_entry_court(schedule_id: int, court_id: str, court_label: str) -> None:
    """Point one schedule entry at another court (director move)."""
    with db_conn() as conn:
        conn.execute(
            """
            UPDATE tournament_schedule
            SET court_id = ?, court_label = ?, updated_at = ?
            WHERE id = ?
            """,
            (court_id, court_label, _utc_now(), int(schedule_id)),
        )
        conn.commit()


def update_tournament_schedule_entry(tournament_id: int, schedule_id: int, data: dict[str, Any]) -> dict[str, Any] | None:
    """Patch one schedule entry."""
    allowed_fields = {
        "day_date", "scheduled_time", "court_id", "court_label", "category_name", "bracket_group_id",
        "group_name", "phase", "player1_name", "player2_name", "status", "source_type", "source_ref_id",
        "match_id", "sort_order", "notes_public", "notes_internal",
    }
    updates = {key: value for key, value in data.items() if key in allowed_fields}
    if not updates:
        return next((entry for entry in fetch_tournament_schedule(tournament_id) if int(entry["id"]) == int(schedule_id)), None)
    if "sort_order" in updates:
        updates["sort_order"] = int(updates.get("sort_order") or 0)
    updates["updated_at"] = _utc_now()
    try:
        with db_conn() as conn:
            cursor = conn.cursor()
            assignments = ", ".join(f"{key} = ?" for key in updates)
            cursor.execute(
                f"UPDATE tournament_schedule SET {assignments} WHERE id = ? AND tournament_id = ?",
                [*updates.values(), schedule_id, tournament_id],
            )
            conn.commit()
            if cursor.rowcount == 0:
                return None
        return next((entry for entry in fetch_tournament_schedule(tournament_id) if int(entry["id"]) == int(schedule_id)), None)
    except Exception as e:
        logger.error("update_tournament_schedule_error", error=str(e), tournament_id=tournament_id, schedule_id=schedule_id)
        raise StorageError("update_tournament_schedule_entry") from e

def delete_tournament_schedule_entry(tournament_id: int, schedule_id: int) -> bool:
    """Delete one schedule entry (a deleted group/knockout fixture stays gone until regenerated)."""
    try:
        with db_conn() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT source_type, source_ref_id, phase, player1_name, player2_name FROM tournament_schedule WHERE id = ? AND tournament_id = ?",
                (schedule_id, tournament_id),
            )
            rows = [dict(row) for row in cursor.fetchall()]
            cursor.execute("DELETE FROM tournament_schedule WHERE id = ? AND tournament_id = ?", (schedule_id, tournament_id))
            conn.commit()
            deleted = cursor.rowcount > 0
        if deleted:
            _remember_removed_fixtures(tournament_id, rows)
        return deleted
    except Exception as e:
        logger.error("delete_tournament_schedule_error", error=str(e), tournament_id=tournament_id, schedule_id=schedule_id)
        raise StorageError("delete_tournament_schedule_entry") from e

def publish_tournament_schedule(tournament_id: int, day_date: str | None = None) -> int:
    """Promote all draft schedule entries to 'planned' (published). Returns updated count."""
    try:
        with db_conn() as conn:
            cursor = conn.cursor()
            params: list[Any] = [_utc_now(), tournament_id]
            query = "UPDATE tournament_schedule SET status = 'planned', updated_at = ? WHERE tournament_id = ? AND status = 'draft'"
            if day_date:
                query += " AND day_date = ?"
                params.append(day_date)
            cursor.execute(query, params)
            conn.commit()
            return int(cursor.rowcount or 0)
    except Exception as e:
        logger.error("publish_tournament_schedule_error", error=str(e), tournament_id=tournament_id)
        raise StorageError("publish_tournament_schedule") from e


def _removed_fixtures_key(tournament_id: int) -> str:
    return f"schedule_removed_fixtures_{int(tournament_id)}"


def _group_fixture_key(phase: Any, player1_name: Any, player2_name: Any) -> str:
    pair = sorted([competitor_identity_key(player1_name), competitor_identity_key(player2_name)])
    return f"{str(phase or '').strip().casefold()}|{pair[0]}|{pair[1]}"


def _knockout_fixture_key(source_ref_id: Any) -> str:
    return f"ko|{source_ref_id}"


def load_removed_fixtures(tournament_id: int) -> set:
    """Group/knockout fixtures the office deleted; ensure_* must not rebuild them."""
    key = _removed_fixtures_key(tournament_id)
    # strict: read as empty, the deleted fixtures would be rebuilt, or the list overwritten
    raw = fetch_app_settings([key], strict=True).get(key)
    try:
        values = json.loads(raw) if raw else []
    except (ValueError, TypeError):
        values = []
    return {str(value) for value in values if value}


def _remember_removed_fixtures(tournament_id: int, rows: list[dict[str, Any]]) -> None:
    keys = set()
    for row in rows:
        source = str(row.get("source_type") or "").lower()
        if source == "group":
            keys.add(_group_fixture_key(row.get("phase"), row.get("player1_name"), row.get("player2_name")))
        elif source == "knockout" and row.get("source_ref_id"):
            keys.add(_knockout_fixture_key(row.get("source_ref_id")))
    if not keys:
        return
    merged = load_removed_fixtures(tournament_id) | keys
    upsert_app_settings({_removed_fixtures_key(tournament_id): json.dumps(sorted(merged))})


def clear_removed_fixtures(tournament_id: int) -> None:
    """Forget deleted fixtures so "Generuj mecze" (or a new draw) rebuilds everything."""
    upsert_app_settings({_removed_fixtures_key(tournament_id): json.dumps([])})

def _insert_group_round_robin_schedule_entries(
    cursor: sqlite3.Cursor,
    tournament_id: int,
    group: dict[str, Any],
    *,
    phase: str,
    source_type: str,
    default_day: str,
    start_order: int,
    now: str,
    removed: set | None = None,
) -> int:
    """Insert missing round-robin schedule rows for one group and return next sort order."""
    group_id = int(group["id"])
    group_name = group.get("name") or ""
    category_name = category_label(cursor, group.get("tournament_category_id")) or group_name
    players = group.get("players") or []
    next_order = start_order
    for left_index, player1 in enumerate(players):
        for player2 in players[left_index + 1:]:
            player1_name = player1.get("name") or ""
            player2_name = player2.get("name") or ""
            if not player1_name or not player2_name:
                continue
            if removed and _group_fixture_key(phase, player1_name, player2_name) in removed:
                continue
            name_clause, name_params = _schedule_pair_clause(player1_name, player2_name)
            pair_clause, pair_params = pair_clause_for(
                player1.get("entrant_id"), player2.get("entrant_id"), name_clause, name_params,
            )
            cursor.execute(
                f"""
                SELECT id FROM tournament_schedule
                WHERE tournament_id = ? AND phase = ? AND {pair_clause}
                """,
                (tournament_id, phase, *pair_params),
            )
            if cursor.fetchone():
                continue
            cursor.execute(
                """
                INSERT INTO tournament_schedule (
                    tournament_id, day_date, category_name, bracket_group_id, group_name, phase,
                    player1_name, player2_name, entrant1_id, entrant2_id, status, source_type,
                    source_ref_id, sort_order, notes_public, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'draft', ?, ?, ?, ?, ?, ?)
                """,
                (
                    tournament_id, default_day, category_name or group_name, group_id, group_name, phase,
                    player1_name, player2_name, player1.get("entrant_id"), player2.get("entrant_id"),
                    source_type, group_id, next_order, '', now, now,
                ),
            )
            next_order += 1
    return next_order

def ensure_group_schedule_entries(tournament_id: int) -> list[dict[str, Any]]:
    """Ensure every configured group round-robin pair has a schedule slot."""
    groups = fetch_bracket_groups(tournament_id)
    if not groups:
        return fetch_tournament_schedule(tournament_id)
    removed = load_removed_fixtures(tournament_id)
    try:
        with db_conn() as conn:
            cursor = conn.cursor()
            default_day = _schedule_day_for_tournament(cursor, tournament_id)
            now = _utc_now()
            cursor.execute("SELECT COALESCE(MAX(sort_order), 0) AS max_order FROM tournament_schedule WHERE tournament_id = ?", (tournament_id,))
            next_order = int(cursor.fetchone()["max_order"] or 0) + 1
            for group in groups:
                if normalize_play_format(group.get("play_format")) == PLAY_FORMAT_KNOCKOUT:
                    continue
                next_order = _insert_group_round_robin_schedule_entries(
                    cursor,
                    tournament_id,
                    group,
                    phase=GROUP_PHASE,
                    source_type="group",
                    default_day=default_day,
                    start_order=next_order,
                    now=now,
                    removed=removed,
                )
            _prune_duplicate_schedule_entries(cursor, tournament_id)
            conn.commit()
        return fetch_tournament_schedule(tournament_id)
    except Exception as e:
        logger.error("ensure_group_schedule_error", error=str(e), tournament_id=tournament_id)
        raise StorageError("ensure_group_schedule_entries") from e

def ensure_knockout_schedule_entries(
    tournament_id: int,
    *,
    schedule_day: str | None = None,
    conn: sqlite3.Connection | None = None,
) -> list[dict[str, Any]]:
    """Ensure every relevant knockout slot has a schedule entry for office assignment."""
    removed = load_removed_fixtures(tournament_id)
    shared = conn
    owns = shared is None
    try:
        with join_conn(shared) as conn:
            cursor = conn.cursor()
            default_day = (
                str(schedule_day).strip()
                if schedule_day
                else _knockout_schedule_day_for_tournament(cursor, tournament_id)
            )
            now = _utc_now()
            cursor.execute("SELECT COALESCE(MAX(sort_order), 0) AS max_order FROM tournament_schedule WHERE tournament_id = ?", (tournament_id,))
            next_order = int(cursor.fetchone()["max_order"] or 0) + 1
            refresh_phase_codes(cursor, ("bracket_knockout",))
            cursor.execute(
                """
                SELECT id, phase, position, player1_name, player2_name, winner_name,
                       stage, draw, round, category_id
                FROM bracket_knockout
                WHERE tournament_id = ?
                ORDER BY phase, position
                """,
                (tournament_id,),
            )
            for slot in cursor.fetchall():
                player1_name, player2_name = _knockout_schedule_player_names(slot)
                if not player1_name or not player2_name:
                    continue
                category_name = category_label(cursor, slot["category_id"])
                phase_label = slot["phase"] or "Pucharowa"
                cursor.execute(
                    """
                    SELECT id, status, match_id, scheduled_time, court_id, court_label
                    FROM tournament_schedule
                    WHERE tournament_id = ? AND source_type = 'knockout' AND source_ref_id = ?
                    """,
                    (tournament_id, slot["id"]),
                )
                existing = cursor.fetchone()
                status = "completed" if slot["winner_name"] else "draft"
                if existing:
                    corrected_status: str | None = None
                    if slot["winner_name"]:
                        corrected_status = "completed"
                    elif existing["status"] == "completed" and not existing["match_id"]:
                        corrected_status = "planned" if (
                            (existing["scheduled_time"] or "").strip()
                            or (existing["court_id"] or "").strip()
                            or (existing["court_label"] or "").strip()
                        ) else "draft"
                    cursor.execute(
                        """
                        UPDATE tournament_schedule
                        SET category_name = ?, phase = ?, player1_name = ?, player2_name = ?,
                            status = CASE
                                WHEN ? IS NOT NULL THEN ?
                                WHEN ? = 'completed' THEN 'completed'
                                ELSE status
                            END,
                            updated_at = ?
                        WHERE id = ?
                        """,
                        (
                            category_name or phase_label,
                            phase_label,
                            player1_name,
                            player2_name,
                            corrected_status,
                            corrected_status,
                            status,
                            now,
                            existing["id"],
                        ),
                    )
                    continue
                if _knockout_fixture_key(slot["id"]) in removed:
                    continue
                cursor.execute(
                    """
                    INSERT INTO tournament_schedule (
                        tournament_id, day_date, category_name, phase, player1_name, player2_name,
                        status, source_type, source_ref_id, sort_order, notes_public, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, 'knockout', ?, ?, ?, ?, ?)
                    """,
                    (
                        tournament_id, default_day, category_name or phase_label, phase_label,
                        player1_name, player2_name, status, slot["id"], next_order,
                        '', now, now,
                    ),
                )
                next_order += 1
            refresh_phase_codes(cursor, ("tournament_schedule",))
            if owns:
                conn.commit()
        if not owns:
            return []
        return fetch_tournament_schedule(tournament_id)
    except Exception as e:
        logger.error("ensure_knockout_schedule_error", error=str(e), tournament_id=tournament_id)
        raise StorageError("ensure_knockout_schedule_entries") from e

def _same_match_pair(left_a: str, left_b: str, right_a: str, right_b: str) -> bool:
    left = {competitor_identity_key(left_a), competitor_identity_key(left_b)}
    right = {competitor_identity_key(right_a), competitor_identity_key(right_b)}
    return "" not in left and left == right


def _sets_history_is_empty(raw: Any) -> bool:
    if raw in (None, "", "[]", "null"):
        return True
    try:
        parsed = json.loads(raw) if isinstance(raw, str) else raw
    except (TypeError, ValueError, json.JSONDecodeError):
        return False
    return not parsed


def _empty_shell_match_id(
    cursor,
    *,
    slot_match_id: Any,
    incoming_match_id: int,
    player1_name: str,
    player2_name: str,
) -> int | None:
    """In-progress 0:0 row for this pair. A later start of the same match may replace it."""
    if not slot_match_id or int(slot_match_id) == int(incoming_match_id):
        return None
    cursor.execute(
        """
        SELECT id, status, finish_reason, player1_name, player2_name,
               player1_sets, player2_sets, player1_games, player2_games,
               player1_points, player2_points, sets_history
        FROM matches
        WHERE id = ?
        """,
        (int(slot_match_id),),
    )
    holder = cursor.fetchone()
    if not holder or holder["status"] != "in_progress":
        return None
    if (holder["finish_reason"] or "normal") == "test":
        return None
    if not _same_match_pair(holder["player1_name"], holder["player2_name"], player1_name, player2_name):
        return None
    if any(int(holder[field] or 0) for field in (
        "player1_sets",
        "player2_sets",
        "player1_games",
        "player2_games",
        "player1_points",
        "player2_points",
    )):
        return None
    if not _sets_history_is_empty(holder["sets_history"]):
        return None
    return int(holder["id"])


def _void_empty_shell(cursor, shell_id: int, replacement_match_id: int) -> None:
    cursor.execute(
        """
        UPDATE matches
        SET status = 'finished',
            finish_reason = 'test',
            schedule_id = NULL,
            result_note = ?,
            updated_at = ?
        WHERE id = ?
        """,
        (
            f"pusty start zastąpiony meczem {int(replacement_match_id)}",
            _utc_now(),
            int(shell_id),
        ),
    )


def _claim_schedule_slot(cursor, slot_id: int, match_id: int, status: str) -> None:
    cursor.execute(
        "UPDATE tournament_schedule SET match_id = ?, status = ?, updated_at = ? WHERE id = ?",
        (match_id, status, _utc_now(), int(slot_id)),
    )


def link_schedule_to_match(
    tournament_id: int,
    match_id: int,
    *,
    schedule_id: int | None = None,
    player1_name: str,
    player2_name: str,
    phase: str | None = None,
    bracket_group_id: int | None = None,
    status: str = "completed",
    conn: sqlite3.Connection | None = None,
) -> dict[str, Any] | None:
    """Link a planned schedule slot to the real match row.

    A second start of the same pair replaces the slot when the row already there
    is still 0:0. A started or finished match stays where it is.
    """
    shared = conn
    owns = shared is None
    try:
        with join_conn(shared) as conn:
            cursor = conn.cursor()
            if schedule_id:
                cursor.execute(
                    """
                    SELECT id, match_id FROM tournament_schedule
                    WHERE id = ? AND tournament_id = ? AND (match_id IS NULL OR match_id = ?)
                    LIMIT 1
                    """,
                    (schedule_id, tournament_id, match_id),
                )
                row = cursor.fetchone()
                if not row:
                    cursor.execute(
                        "SELECT id, match_id FROM tournament_schedule WHERE id = ? AND tournament_id = ?",
                        (schedule_id, tournament_id),
                    )
                    occupied = cursor.fetchone()
                    shell_id = _empty_shell_match_id(
                        cursor,
                        slot_match_id=occupied["match_id"] if occupied else None,
                        incoming_match_id=match_id,
                        player1_name=player1_name,
                        player2_name=player2_name,
                    ) if occupied else None
                    if shell_id is None:
                        return None
                    _void_empty_shell(cursor, shell_id, match_id)
                    row = occupied
                _claim_schedule_slot(cursor, row["id"], match_id, status)
                if not owns:
                    return None
                conn.commit()
                return next((entry for entry in fetch_tournament_schedule(tournament_id) if int(entry["id"]) == int(row["id"])), None)

            name_clause, name_params = _schedule_pair_clause(player1_name, player2_name)
            pair_clause, pair_params = schedule_pair(cursor, match_id, name_clause, name_params)
            params: list[Any] = [tournament_id, *pair_params]
            filters = ["tournament_id = ?", pair_clause]
            if bracket_group_id:
                filters.append("bracket_group_id = ?")
                params.append(bracket_group_id)
            elif phase:
                filters.append("phase = ?")
                params.append(phase)
            filters.append("(match_id IS NULL OR match_id = ?)")
            params.append(match_id)
            order_by = """
                ORDER BY
                    CASE
                        WHEN COALESCE(court_id, '') != '' AND COALESCE(scheduled_time, '') != '' THEN 0
                        ELSE 1
                    END,
                    CASE WHEN match_id IS NULL THEN 0 ELSE 1 END,
                    id
                LIMIT 1
            """
            # a row both of whose ids match goes before a row matched only by its names
            ranked = order_by if pair_clause == name_clause else order_by.replace("ORDER BY", f"ORDER BY {IDS_FIRST},", 1)
            cursor.execute(
                f"SELECT id, match_id FROM tournament_schedule WHERE {' AND '.join(filters)} {ranked}",
                params,
            )
            row = cursor.fetchone()
            if pair_clause != name_clause:  # stage 3.1: the names alone, as a check
                cursor.execute(
                    f"SELECT id FROM tournament_schedule WHERE {' AND '.join([filters[0], name_clause, *filters[2:]])} {order_by}",
                    [tournament_id, *name_params, *params[1 + len(pair_params):]],
                )
                compare_pick("schedule_link", match_id, row, cursor.fetchone())
            if not row:
                occupied_filters = [item for item in filters if "match_id" not in item]
                occupied_params = params[:-1]
                occupied_filters.append("match_id IS NOT NULL AND match_id != ?")
                occupied_params.append(match_id)
                cursor.execute(
                    f"SELECT id, match_id FROM tournament_schedule WHERE {' AND '.join(occupied_filters)} {ranked}",
                    occupied_params,
                )
                occupied = cursor.fetchone()
                shell_id = _empty_shell_match_id(
                    cursor,
                    slot_match_id=occupied["match_id"] if occupied else None,
                    incoming_match_id=match_id,
                    player1_name=player1_name,
                    player2_name=player2_name,
                ) if occupied else None
                if shell_id is None:
                    return None
                _void_empty_shell(cursor, shell_id, match_id)
                row = occupied
            _claim_schedule_slot(cursor, row["id"], match_id, status)
            _prune_duplicate_schedule_entries(cursor, tournament_id)
            schedule_id = int(row["id"])
            if not owns:
                return None
            conn.commit()
        return next((entry for entry in fetch_tournament_schedule(tournament_id) if int(entry["id"]) == int(schedule_id)), None)
    except Exception as e:
        logger.error("link_schedule_to_match_error", error=str(e), tournament_id=tournament_id, match_id=match_id)
        raise StorageError("link_schedule_to_match") from e

def unlink_schedule_from_match(match_id: int, *, fallback_status: str = "planned") -> int:
    """Detach schedule slots from a match that must not count for tournament lifecycle."""
    try:
        with db_conn() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                UPDATE tournament_schedule
                SET match_id = NULL,
                    status = CASE
                        WHEN status IN ('in_progress', 'completed') THEN ?
                        ELSE status
                    END,
                    updated_at = ?
                WHERE match_id = ?
                """,
                (fallback_status, _utc_now(), match_id),
            )
            affected = cursor.rowcount
            conn.commit()
            return affected
    except Exception as e:
        logger.error("unlink_schedule_from_match_error", error=str(e), match_id=match_id)
        raise StorageError("unlink_schedule_from_match") from e

def _autoscheduler_settings_key(tournament_id: int) -> str:
    return f"autoscheduler:{int(tournament_id)}"

def get_autoscheduler_config(tournament_id: int) -> dict[str, Any]:
    """Return the auto-scheduler config for a tournament, merged over court-based defaults."""
    from ..services import auto_scheduler

    courts = fetch_courts_for_tournament(tournament_id)
    config = auto_scheduler.build_default_config(courts)
    # strict: saving merges over this, so defaults read from a failed query would replace the config
    stored = fetch_app_settings([_autoscheduler_settings_key(tournament_id)], strict=True).get(
        _autoscheduler_settings_key(tournament_id)
    )
    if stored:
        try:
            saved = json.loads(stored)
            if isinstance(saved, dict):
                config.update({k: v for k, v in saved.items() if v not in (None, "")})
                if isinstance(saved.get("slot_minutes"), dict):
                    merged_slots = dict(config.get("slot_minutes") or {})
                    merged_slots.update(saved["slot_minutes"])
                    config["slot_minutes"] = merged_slots
                if isinstance(saved.get("category_slot_minutes"), dict):
                    config["category_slot_minutes"] = saved["category_slot_minutes"]
                if isinstance(saved.get("category_courts"), dict):
                    config["category_courts"] = saved["category_courts"]
                if isinstance(saved.get("b1_court_ids"), list):
                    ids = [str(court_id).strip() for court_id in saved["b1_court_ids"] if str(court_id or "").strip()]
                    if ids:
                        config["b1_court_ids"] = ids
                        config["b1_court_id"] = ids[0]
        except (ValueError, TypeError):
            pass
    if not config.get("b1_court_ids") and config.get("b1_court_id"):
        config["b1_court_ids"] = [str(config["b1_court_id"])]
    # Always the tournament's current courts, never a list saved with an older config.
    defaults = auto_scheduler.build_default_config(courts)
    config["court_ids"] = defaults["court_ids"]
    known = set(defaults["court_ids"])
    b1_ids = [court_id for court_id in config.get("b1_court_ids") or [] if str(court_id) in known]
    config["b1_court_ids"] = b1_ids or defaults.get("b1_court_ids") or []
    config["b1_court_id"] = config["b1_court_ids"][0] if config["b1_court_ids"] else defaults.get("b1_court_id")
    category_courts = config.get("category_courts") or {}
    if any(str(court_id) not in known for court_id in category_courts.values() if court_id):
        config["category_courts"] = defaults.get("category_courts") or {}
    return config

def save_autoscheduler_config(tournament_id: int, config: dict[str, Any]) -> dict[str, Any]:
    """Persist the auto-scheduler config for a tournament."""
    from ..services import auto_scheduler

    current = get_autoscheduler_config(tournament_id)
    allowed = {
        "start_time", "end_time", "b1_court_id", "b1_court_ids", "category_courts",
        "slot_minutes", "rest_slots", "selective_plan",
    }
    for key in allowed:
        if key in config and config[key] not in (None, ""):
            current[key] = config[key]
    if isinstance(config.get("category_slot_minutes"), dict):
        merged = dict(current.get("category_slot_minutes") or {})
        for raw_key, raw_value in config["category_slot_minutes"].items():
            key = str(raw_key or "").strip()
            if not key:
                continue
            try:
                minutes = int(raw_value)
            except (TypeError, ValueError):
                continue
            if minutes <= 0:
                merged.pop(key, None)
            else:
                merged[key] = max(15, min(180, minutes))
        current["category_slot_minutes"] = merged
    if isinstance(config.get("slot_minutes"), dict):
        merged_slots = dict(current.get("slot_minutes") or {})
        merged_slots.update(config["slot_minutes"])
        current["slot_minutes"] = merged_slots
    if isinstance(current.get("b1_court_ids"), list):
        ids = [str(court_id).strip() for court_id in current["b1_court_ids"] if str(court_id or "").strip()]
        if ids:
            current = auto_scheduler.apply_b1_courts(current, ids)
        else:
            current["b1_court_ids"] = []
            current["b1_court_id"] = ""
    upsert_app_settings({_autoscheduler_settings_key(tournament_id): json.dumps(current)})
    return current

def _schedule_entry_match_dict(entry: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": entry.get("id"),
        "category_name": entry.get("category_name") or entry.get("group_name") or "",
        "group_name": entry.get("group_name") or "",
        "phase": entry.get("phase") or "",
        "stage": entry.get("stage"),
        "draw": entry.get("draw"),
        "round": entry.get("round"),
        "category_id": entry.get("category_id"),
        "player1_name": entry.get("player1_name") or "",
        "player2_name": entry.get("player2_name") or "",
        "court_id": entry.get("court_id") or "",
        "sort_order": entry.get("sort_order") or 0,
        "source_type": entry.get("source_type") or "",
        "status": entry.get("status") or "draft",
    }

def generate_autoschedule_proposal(
    tournament_id: int,
    *,
    start_time: str | None = None,
    b1_court_id: str | None = None,
    b1_court_ids: list[str] | None = None,
    day_date: str | None = None,
    phases: list[str] | None = None,
    end_time: str | None = None,
    mode: str = "day",
    categories: list[str] | None = None,
    category_court_ids: dict[str, list[str]] | None = None,
) -> dict[str, Any]:
    """Build a (non-persisted) auto-placement proposal for the tournament schedule.

    ``categories`` limits it to those categories: the rest keep their slots and block them,
    and the chosen ones fill the gaps. ``category_court_ids`` keeps courts for a category.

    mode "day": the selected day's open matches plus everything unassigned, placed between
    start and end time; what does not fit stays unassigned.
    mode "all": every open match of the chosen phases, filled from start to end time day
    after day across the tournament dates; what does not fit on the last day stays unassigned.
    Played and live matches (and, in "day", other phases) keep their slots and block them.

    Returns {config, placements, courts, summary}; each placement carries the schedule entry
    plus the proposed court_id/day_date/scheduled_time (court_id None when it did not fit).
    """
    from ..services import auto_scheduler, selective_schedule

    ensure_group_schedule_entries(tournament_id)

    config = get_autoscheduler_config(tournament_id)
    chosen = selective_schedule.normalize_categories(categories)
    kept_courts = selective_schedule.normalize_category_courts(category_court_ids, config.get("court_ids") or [], chosen)
    selective = bool(chosen or kept_courts)
    if selective:
        config["category_court_ids"] = kept_courts
        save_autoscheduler_config(tournament_id, {"selective_plan": {
            "categories": list(categories or []), "category_court_ids": dict(category_court_ids or {}),
        }})
    window: dict[str, Any] = {}
    if start_time:
        config["start_time"] = str(start_time)
        window["start_time"] = str(start_time)
    if end_time:
        config["end_time"] = str(end_time)
        window["end_time"] = str(end_time)
    if window:
        save_autoscheduler_config(tournament_id, window)
    selected_b1_courts = [
        str(court_id).strip()
        for court_id in (b1_court_ids or [])
        if str(court_id or "").strip()
    ]
    if not selected_b1_courts and b1_court_id:
        selected_b1_courts = [str(b1_court_id).strip()]
    if selected_b1_courts:
        config = auto_scheduler.apply_b1_courts(config, selected_b1_courts)
        save_autoscheduler_config(tournament_id, {
            "b1_court_ids": selected_b1_courts,
            "b1_court_id": selected_b1_courts[0],
        })

    with db_conn() as conn:
        cursor = conn.cursor()
        default_day = _schedule_day_for_tournament(cursor, tournament_id)
        knockout_day = _knockout_schedule_day_for_tournament(cursor, tournament_id)
    target_day = day_date or config.get("day_date") or default_day

    if _autoschedule_phases_include_knockout(phases):
        seed_day = target_day if day_date else knockout_day
        seed_provisional_knockout_from_groups(tournament_id, schedule_day=seed_day)
        ensure_knockout_schedule_entries(tournament_id, schedule_day=seed_day)
    else:
        ensure_knockout_schedule_entries(tournament_id)

    with db_conn() as conn:
        refresh_phase_codes(conn.cursor(), ("tournament_schedule",))
        conn.commit()
    all_entries = fetch_tournament_schedule(tournament_id)
    wanted = {str(p).strip().lower() for p in (phases or [])}

    def _is_group_entry(entry) -> bool:
        return row_is_group_stage(entry)

    def _phase_match(entry) -> bool:
        if not selective_schedule.entry_selected(entry, chosen):
            return False
        if not wanted:
            return True
        is_group = _is_group_entry(entry)
        if {"group", "grupowa", "groups"} & wanted and is_group:
            return True
        if {"knockout", "pucharowa", "knockouts"} & wanted and not is_group:
            return True
        return False

    def _is_locked(entry) -> bool:
        status = str(entry.get("status") or "").lower()
        return bool(entry.get("match_id")) or status in {"completed", "in_progress", "live"}

    def _is_placed(entry) -> bool:
        return bool(str(entry.get("court_id") or "").strip() and str(entry.get("scheduled_time") or "").strip())

    def _fixed(entry) -> dict[str, Any]:
        return {
            "match": _schedule_entry_match_dict(entry),
            "court_id": str(entry.get("court_id") or ""),
            "scheduled_time": str(entry.get("scheduled_time") or ""),
        }

    plan_all = str(mode or "day").strip().lower() in {"all", "tournament", "phase"}
    if plan_all:
        with db_conn() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT start_date, end_date FROM tournaments WHERE id = ?", (tournament_id,))
            row = cursor.fetchone()
        start_day = str((row["start_date"] if row else "") or target_day)
        end_day = str((row["end_date"] if row else "") or start_day)
        days: list[str] = []
        cursor_day = datetime.fromisoformat(start_day).date()
        last_day = datetime.fromisoformat(max(end_day, start_day)).date()
        while cursor_day <= last_day and len(days) < 31:
            days.append(cursor_day.isoformat())
            cursor_day = cursor_day.fromordinal(cursor_day.toordinal() + 1)
        entries = [entry for entry in all_entries if _phase_match(entry) and not _is_locked(entry)]
        candidate_ids = {int(entry["id"]) for entry in entries}
        occupied_by_day: dict[str, list[dict[str, Any]]] = {}
        for entry in all_entries:
            if int(entry["id"]) in candidate_ids or not _is_placed(entry):
                continue
            occupied_by_day.setdefault(str(entry.get("day_date") or ""), []).append(_fixed(entry))
        matches = [_schedule_entry_match_dict(entry) for entry in entries]
        placements = auto_scheduler.place_matches_across_days(matches, config, days, occupied_by_day, fill_gaps=selective)
    else:
        target_day_str = str(target_day).strip()
        entries = [
            entry for entry in all_entries
            if _phase_match(entry) and not _is_locked(entry) and (
                (str(entry.get("day_date") or "").strip() == target_day_str and _is_placed(entry))
                or not _is_placed(entry)
            )
        ]
        candidate_ids = {int(entry["id"]) for entry in entries}
        occupied = [
            _fixed(entry) for entry in all_entries
            if int(entry["id"]) not in candidate_ids
            and _is_placed(entry)
            and str(entry.get("day_date") or "").strip() == target_day_str
        ]
        matches = [_schedule_entry_match_dict(entry) for entry in entries]
        placements = auto_scheduler.place_matches(matches, config, target_day_str, occupied, fill_gaps=selective)

    entry_by_id = {int(entry["id"]): entry for entry in entries if entry.get("id")}
    result_placements = []
    for placement in placements:
        match = placement["match"]
        matched_entry = entry_by_id.get(int(match["id"])) if match.get("id") else None
        placed = bool(placement.get("court_id") and placement.get("scheduled_time"))
        result_placements.append(
            {
                "schedule_id": match.get("id"),
                "court_id": placement["court_id"],
                "day_date": placement["day_date"] if placed else (matched_entry.get("day_date") if matched_entry else placement["day_date"]),
                "scheduled_time": placement["scheduled_time"],
                "band": placement["band"],
                "category_name": matched_entry.get("category_name") if matched_entry else match.get("category_name"),
                "phase": matched_entry.get("phase") if matched_entry else match.get("phase"),
                "player1_name": matched_entry.get("player1_name") if matched_entry else match.get("player1_name"),
                "player2_name": matched_entry.get("player2_name") if matched_entry else match.get("player2_name"),
            }
        )
    placed_rows = [row for row in result_placements if row["court_id"] and row["scheduled_time"]]
    return {
        "config": config,
        "courts": fetch_courts_for_tournament(tournament_id),
        "placements": result_placements,
        "summary": {
            "mode": "all" if plan_all else "day",
            "placed": len(placed_rows),
            "unplaced": len(result_placements) - len(placed_rows),
            "days": sorted({row["day_date"] for row in placed_rows if row.get("day_date")}),
        },
    }

def apply_autoschedule_placements(
    tournament_id: int, placements: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Persist court/time/day placements onto schedule entries (publishes them as 'planned')."""
    if not placements:
        return fetch_tournament_schedule(tournament_id)
    courts = {str(c.get("kort_id")): c for c in fetch_courts_for_tournament(tournament_id)}
    now = _utc_now()
    try:
        with db_conn() as conn:
            cursor = conn.cursor()
            for placement in placements:
                schedule_id = placement.get("schedule_id") or placement.get("id")
                if not schedule_id:
                    continue
                court_id = str(placement.get("court_id") or "")
                court_label = courts.get(court_id, {}).get("name") or court_id
                scheduled_time = str(placement.get("scheduled_time") or "")
                day_date = str(placement.get("day_date") or "")
                # Only auto-publish entries that actually got a slot.
                new_status = "planned" if (court_id and scheduled_time) else None
                assignments = [
                    "court_id = ?",
                    "court_label = ?",
                    "scheduled_time = ?",
                    "updated_at = ?",
                ]
                values: list[Any] = [court_id, court_label, scheduled_time, now]
                if day_date:
                    assignments.insert(0, "day_date = ?")
                    values.insert(0, day_date)
                if new_status:
                    assignments.append(
                        "status = CASE WHEN status IN ('in_progress','completed') THEN status ELSE ? END"
                    )
                    values.append(new_status)
                values.extend([schedule_id, tournament_id])
                cursor.execute(
                    f"UPDATE tournament_schedule SET {', '.join(assignments)} "
                    f"WHERE id = ? AND tournament_id = ?",
                    values,
                )
            conn.commit()
    except Exception as e:
        logger.error("apply_autoschedule_error", error=str(e), tournament_id=tournament_id)
        raise StorageError("apply_autoschedule_placements") from e
    return fetch_tournament_schedule(tournament_id)


def _is_group_phase_entry(entry: dict[str, Any]) -> bool:
    return row_is_group_stage(entry)


def _schedule_entry_is_locked(entry: dict[str, Any]) -> bool:
    status = str(entry.get("status") or "").lower()
    return bool(entry.get("match_id")) or status in {"completed", "in_progress", "live"}


def reflow_placed_schedule(tournament_id: int) -> list[dict[str, Any]]:
    """Repack unlocked matches on each court/day using current category durations."""
    from ..services import auto_scheduler

    config = get_autoscheduler_config(tournament_id)
    entries = fetch_tournament_schedule(tournament_id)
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for entry in entries:
        court_id = str(entry.get("court_id") or "").strip()
        time = str(entry.get("scheduled_time") or "").strip()
        if not court_id or not time:
            continue
        day = str(entry.get("day_date") or "").strip()
        grouped.setdefault((day, court_id), []).append(entry)

    updates: list[tuple[int, str]] = []
    for _key, items in grouped.items():
        items.sort(
            key=lambda entry: (
                str(entry.get("scheduled_time") or "99:99"),
                int(entry.get("sort_order") or 0),
                int(entry.get("id") or 0),
            )
        )
        packed = auto_scheduler.reflow_court_entries(
            items, config, locked_fn=_schedule_entry_is_locked
        )
        for before, after in zip(items, packed):
            new_time = str(after.get("scheduled_time") or "").strip()
            if new_time and new_time != str(before.get("scheduled_time") or "").strip():
                updates.append((int(before["id"]), new_time))

    if updates:
        now = _utc_now()
        try:
            with db_conn() as conn:
                cursor = conn.cursor()
                for schedule_id, scheduled_time in updates:
                    cursor.execute(
                        """
                        UPDATE tournament_schedule
                        SET scheduled_time = ?, updated_at = ?
                        WHERE id = ? AND tournament_id = ?
                        """,
                        (scheduled_time, now, schedule_id, tournament_id),
                    )
                conn.commit()
        except Exception as e:
            logger.error("reflow_placed_schedule_error", error=str(e), tournament_id=tournament_id)
            raise StorageError("reflow_placed_schedule") from e
    return fetch_tournament_schedule(tournament_id)


def group_schedule_replace_hint(
    before: list[dict[str, Any]], after: list[dict[str, Any]]
) -> dict[str, Any]:
    """True when a laid-out group timetable should be offered a regenerate+replace."""
    before_group = [entry for entry in before if _is_group_phase_entry(entry)]
    after_group = [entry for entry in after if _is_group_phase_entry(entry)]
    before_ids = {int(entry["id"]) for entry in before_group if entry.get("id")}
    after_ids = {int(entry["id"]) for entry in after_group if entry.get("id")}
    removed = before_ids - after_ids
    added = after_ids - before_ids
    had_placed = any(
        _schedule_entry_is_assigned(entry.get("court_id"), entry.get("scheduled_time"))
        for entry in before_group
    )
    unplaced_after = [
        entry
        for entry in after_group
        if not _schedule_entry_is_locked(entry)
        and not _schedule_entry_is_assigned(entry.get("court_id"), entry.get("scheduled_time"))
    ]
    return {
        "ask_replace_schedule": bool(had_placed and (removed or added)),
        "removed_unplayed": len(removed),
        "added_unplaced": len(added),
        "unplaced_group": len(unplaced_after),
    }


def replace_unplayed_group_schedule(tournament_id: int) -> dict[str, Any]:
    """Unplace unplayed group fixtures, then auto-place the group phase and apply it.

    Played and live matches stay put and block their slots. Unplayed group matches
    come off the board so the group-phase autoscheduler can pack the new pairings.
    """
    ensure_group_schedule_entries(tournament_id)
    now = _utc_now()
    try:
        with db_conn() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT id, match_id, status, source_type, phase
                FROM tournament_schedule
                WHERE tournament_id = ?
                """,
                (tournament_id,),
            )
            to_unplace = [
                int(row["id"])
                for row in cursor.fetchall()
                if _is_group_phase_entry(dict(row)) and not _schedule_entry_is_locked(dict(row))
            ]
            for schedule_id in to_unplace:
                cursor.execute(
                    """
                    UPDATE tournament_schedule
                    SET court_id = '', court_label = '', scheduled_time = '',
                        status = CASE
                            WHEN LOWER(COALESCE(status, '')) IN ('in_progress', 'completed', 'live')
                            THEN status ELSE 'draft' END,
                        updated_at = ?
                    WHERE id = ? AND tournament_id = ?
                    """,
                    (now, schedule_id, tournament_id),
                )
            conn.commit()
    except Exception as e:
        logger.error("replace_group_schedule_unplace_error", error=str(e), tournament_id=tournament_id)
        raise StorageError("replace_unplayed_group_schedule") from e

    proposal = generate_autoschedule_proposal(tournament_id, mode="all", phases=["group"])
    placements = [
        row
        for row in (proposal.get("placements") or [])
        if row.get("court_id") and row.get("scheduled_time")
    ]
    schedule = apply_autoschedule_placements(tournament_id, placements)
    return {"schedule": schedule, "summary": proposal.get("summary") or {}}


def move_schedule_entry_with_cascade(
    tournament_id: int,
    schedule_id: int,
    *,
    court_id: str,
    scheduled_time: str | None = None,
    day_date: str | None = None,
) -> list[dict[str, Any]]:
    """Move one entry to a court/time. Neighbours keep their times so the hole stays.

    Packing and spreading happen only when category match duration changes.
    """
    schedule = fetch_tournament_schedule(tournament_id)
    moved = next((e for e in schedule if int(e["id"]) == int(schedule_id)), None)
    if not moved:
        return schedule

    target_court = str(court_id or moved.get("court_id") or "")
    target_day = str(day_date or moved.get("day_date") or "")
    target_time = str(scheduled_time or moved.get("scheduled_time") or "")
    courts = {str(c.get("kort_id")): c for c in fetch_courts_for_tournament(tournament_id)}
    now = _utc_now()
    try:
        with db_conn() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                UPDATE tournament_schedule
                SET court_id = ?, court_label = ?, day_date = ?, scheduled_time = ?,
                    status = CASE WHEN status IN ('in_progress','completed') THEN status
                                  WHEN status = 'draft' THEN 'planned' ELSE status END,
                    updated_at = ?
                WHERE id = ? AND tournament_id = ?
                """,
                (
                    target_court,
                    courts.get(target_court, {}).get("name") or target_court,
                    target_day,
                    target_time,
                    now,
                    int(schedule_id),
                    tournament_id,
                ),
            )
            conn.commit()
    except Exception as e:
        logger.error("move_schedule_error", error=str(e), tournament_id=tournament_id, schedule_id=schedule_id)
        raise StorageError("move_schedule_entry_with_cascade") from e
    return fetch_tournament_schedule(tournament_id)

def unassign_schedule_entry(
    tournament_id: int,
    schedule_id: int,
    *,
    day_date: str | None = None,
) -> list[dict[str, Any]]:
    """Move a schedule entry back to the unassigned pool. The hole on the court stays."""
    schedule = fetch_tournament_schedule(tournament_id)
    moved = next((e for e in schedule if int(e["id"]) == int(schedule_id)), None)
    if not moved:
        return schedule

    now = _utc_now()
    try:
        with db_conn() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                UPDATE tournament_schedule
                SET court_id = '', court_label = '', scheduled_time = '', updated_at = ?
                WHERE id = ? AND tournament_id = ?
                """,
                (now, int(schedule_id), tournament_id),
            )
            conn.commit()
    except Exception as e:
        logger.error("unassign_schedule_error", error=str(e), tournament_id=tournament_id, schedule_id=schedule_id)
        raise StorageError("unassign_schedule_entry") from e
    return fetch_tournament_schedule(tournament_id)

def clear_schedule_day(tournament_id: int, day_date: str) -> dict[str, int]:
    """Take every match of one day off the board (court and time cleared).

    Matches that already have a result or are being played keep their place, so
    the board still shows what happened. Cleared entries land in the unassigned
    pool; nothing is deleted.
    """
    day = str(day_date or "").strip()
    if not day:
        return {"cleared": 0, "kept": 0}
    placed = """
        tournament_id = ?
        AND day_date = ?
        AND (COALESCE(court_id, '') != '' OR COALESCE(scheduled_time, '') != '')
    """
    locked = """
        (match_id IS NOT NULL
         OR LOWER(COALESCE(status, '')) IN ('completed', 'in_progress', 'live'))
    """
    try:
        with db_conn() as conn:
            cursor = conn.cursor()
            cursor.execute(
                f"SELECT COUNT(*) AS kept FROM tournament_schedule WHERE {placed} AND {locked}",
                (tournament_id, day),
            )
            kept = int(cursor.fetchone()["kept"] or 0)
            cursor.execute(
                f"""
                UPDATE tournament_schedule
                SET court_id = '', court_label = '', scheduled_time = '', updated_at = ?
                WHERE {placed} AND NOT {locked}
                """,
                (_utc_now(), tournament_id, day),
            )
            cleared = int(cursor.rowcount or 0)
            conn.commit()
            return {"cleared": cleared, "kept": kept}
    except Exception as e:
        logger.error("clear_schedule_day_error", error=str(e), tournament_id=tournament_id, day_date=day)
        raise StorageError("clear_schedule_day") from e


def delete_unassigned_schedule_entries(
    tournament_id: int,
    *,
    day_date: str | None = None,
) -> int:
    """Delete schedule entries with no court or time assigned (optionally for one day).

    Manual entries, rematches and generated group/knockout fixtures all go. Generated
    fixtures are remembered so reads do not rebuild them; "Generuj mecze" brings them back.
    """
    try:
        with db_conn() as conn:
            cursor = conn.cursor()
            params: list[Any] = [tournament_id]
            where = """
                WHERE tournament_id = ?
                  AND match_id IS NULL
                  AND LOWER(COALESCE(status, '')) != 'completed'
                  AND (COALESCE(court_id, '') = '' OR COALESCE(scheduled_time, '') = '')
            """
            if day_date:
                where += " AND day_date = ?"
                params.append(str(day_date).strip())
            cursor.execute(
                f"SELECT source_type, source_ref_id, phase, player1_name, player2_name FROM tournament_schedule {where}",
                params,
            )
            rows = [dict(row) for row in cursor.fetchall()]
            cursor.execute(f"DELETE FROM tournament_schedule {where}", params)
            conn.commit()
            deleted = int(cursor.rowcount or 0)
        _remember_removed_fixtures(tournament_id, rows)
        return deleted
    except Exception as e:
        logger.error("delete_unassigned_schedule_error", error=str(e), tournament_id=tournament_id)
        raise StorageError("delete_unassigned_schedule_entries") from e


from .schedule_notes import SCHEDULE_NOTE_MODES as SCHEDULE_NOTE_MODES, apply_schedule_notes as apply_schedule_notes

# Imported last: brackets imports this module too.
from .phase_columns import category_label, label_partition, refresh_phase_codes, row_is_group_stage  # noqa: E402
from .brackets import (  # noqa: E402
    GROUP_PHASE,
    GROUP_REMATCH_PHASE,
    _knockout_schedule_player_names,
    fetch_bracket_groups,
    seed_provisional_knockout_from_groups,
)
