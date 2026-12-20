"""Propose and apply auto-scheduler placements on the tournament plan."""
from datetime import datetime
from typing import Any

from ..config import logger
from .connection import _utc_now, db_conn
from .courts import fetch_courts_for_tournament
from .errors import StorageError
from .phase_columns import refresh_phase_codes, row_is_group_stage
from .schedule_autoscheduler import get_autoscheduler_config, save_autoscheduler_config
from .schedule_days import _knockout_schedule_day_for_tournament, _schedule_day_for_tournament
from .schedule_group import ensure_group_schedule_entries
from .schedule_knockout import ensure_knockout_schedule_entries
from .schedule_read import fetch_tournament_schedule
from .knockout_seed import seed_provisional_knockout_from_groups


def _autoschedule_phases_include_knockout(phases: list[str] | None) -> bool:
    if not phases:
        return True
    wanted = {str(token).strip().lower() for token in phases}
    return bool({"knockout", "pucharowa", "knockouts", "all", "wszystko"} & wanted)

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
