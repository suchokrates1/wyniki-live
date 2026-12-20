"""Create group-stage and rematch rows on the tournament plan."""
import sqlite3
from typing import Any

from ..config import logger
from ..services.teams import PLAY_FORMAT_KNOCKOUT, normalize_play_format
from .bracket_phase import GROUP_PHASE, GROUP_REMATCH_PHASE
from .connection import _utc_now, db_conn
from .entrant_reads import pair_clause_for
from .errors import StorageError
from .phase_columns import category_label
from .schedule_days import _schedule_day_for_tournament
from .schedule_prune import _prune_duplicate_schedule_entries
from .schedule_read import fetch_tournament_schedule
from .schedule_removed import _group_fixture_key, load_removed_fixtures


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
            pair_clause, pair_params = pair_clause_for(player1.get("entrant_id"), player2.get("entrant_id"))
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


# Imported last: bracket_store saves groups, then asks this module to fill the plan.
from .bracket_store import fetch_bracket_groups  # noqa: E402
