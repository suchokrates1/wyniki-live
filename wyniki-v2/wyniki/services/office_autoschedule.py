"""Office auto-scheduler: config, proposal, apply, move, and unassign."""
from __future__ import annotations

import re

from ..database import (
    apply_autoschedule_placements,
    fetch_courts_for_tournament,
    fetch_players,
    generate_autoschedule_proposal,
    get_autoscheduler_config,
    move_schedule_entry_with_cascade,
    reflow_placed_schedule,
    save_autoscheduler_config,
    unassign_schedule_entry,
)
from . import schedule_forecast_views
from .office_dashboard import _build_office_dashboard


def _player_band(player: dict) -> str:
    match = re.search(r"B\s*([1-4])", str(player.get('category') or '').upper())
    return f"B{match.group(1)}" if match else ""


def autoschedule_config_payload(tournament_id: int) -> dict:
    config = get_autoscheduler_config(tournament_id)
    courts = fetch_courts_for_tournament(tournament_id)
    bands = sorted({
        band
        for player in fetch_players(tournament_id)
        for band in [_player_band(player)]
        if band
    })
    suggested = schedule_forecast_views.suggested_slot_minutes_safe()
    return {"config": config, "courts": courts, "bands": bands, "suggested_slot_minutes": suggested}


def save_autoschedule_config(tournament_id: int, data: dict) -> dict:
    config = save_autoscheduler_config(tournament_id, data)
    schedule = reflow_placed_schedule(tournament_id)
    return {"config": config, "schedule": schedule}


def generate_proposal(tournament_id: int, data: dict) -> dict:
    b1_court_ids = data.get('b1_court_ids') if isinstance(data.get('b1_court_ids'), list) else None
    return generate_autoschedule_proposal(
        tournament_id,
        start_time=(data.get('start_time') or None),
        b1_court_id=(data.get('b1_court_id') or None),
        b1_court_ids=b1_court_ids,
        day_date=(data.get('day_date') or None),
        phases=data.get('phases') if isinstance(data.get('phases'), list) else None,
        end_time=(data.get('end_time') or None),
        mode=(data.get('mode') or 'day'),
        categories=data.get('categories') if isinstance(data.get('categories'), list) else None,
        category_court_ids=data.get('category_court_ids') if isinstance(data.get('category_court_ids'), dict) else None,
    )


def apply_placements(tournament_id: int, placements: list) -> dict:
    schedule = apply_autoschedule_placements(tournament_id, placements)
    return {
        "schedule": schedule,
        "dashboard": _build_office_dashboard(tournament_id, schedule=schedule),
    }


def move_match(tournament_id: int, schedule_id: int, court_id: str, scheduled_time, day_date) -> dict:
    schedule = move_schedule_entry_with_cascade(
        tournament_id,
        schedule_id,
        court_id=court_id,
        scheduled_time=scheduled_time,
        day_date=day_date,
    )
    return {
        "schedule": schedule,
        "dashboard": _build_office_dashboard(tournament_id, schedule=schedule),
    }


def unassign_match(tournament_id: int, schedule_id: int, day_date) -> dict:
    schedule = unassign_schedule_entry(
        tournament_id,
        schedule_id,
        day_date=day_date,
    )
    return {
        "schedule": schedule,
        "dashboard": _build_office_dashboard(tournament_id, schedule=schedule),
    }
