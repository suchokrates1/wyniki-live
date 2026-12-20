"""Office planning reads and writes: roster, teams, start numbers, groups, and a new player."""
from __future__ import annotations

from ..database import (
    TeamConflictError,
    TeamValidationError,
    assign_start_numbers,
    delete_tournament_team,
    ensure_knockout_schedule_entries,
    fetch_bracket_groups,
    fetch_players,
    fetch_start_numbers,
    fetch_tournament_categories,
    fetch_tournament_schedule,
    fetch_tournament_team,
    fetch_tournament_teams,
    group_schedule_replace_hint,
    insert_player,
    insert_tournament_team,
    replace_unplayed_group_schedule,
    save_bracket_groups,
)
from . import schedule_forecast_views
from .office_dashboard import _build_office_dashboard


def planning_payload(tournament_id: int) -> dict:
    groups = fetch_bracket_groups(tournament_id)
    schedule = fetch_tournament_schedule(tournament_id)
    dashboard = _build_office_dashboard(tournament_id, groups=groups, schedule=schedule)
    return {
        "players": fetch_players(tournament_id),
        "groups": groups,
        "schedule": schedule_forecast_views.annotate_for_office(tournament_id, schedule),
        "courts": dashboard.get("courts", []),
        "tournament_categories": fetch_tournament_categories(tournament_id),
        "teams": fetch_tournament_teams(tournament_id),
        "start_numbers": fetch_start_numbers(tournament_id),
        "dashboard": dashboard,
    }


def assign_player_start_numbers(tournament_id: int, category_id: int, player_ids: list[int]):
    """Return ``("error", message, status)`` or ``("ok", body)``."""
    try:
        numbers = assign_start_numbers(tournament_id, category_id, 'player', player_ids)
    except LookupError:
        return ("error", "category_not_found", 404)
    return ("ok", {"start_numbers": numbers})


def list_teams(tournament_id: int, category_id: int | None) -> dict:
    return {"teams": fetch_tournament_teams(tournament_id, category_id=category_id)}


def create_team(tournament_id: int, category_id: int, player1_id: int, player2_id: int):
    """Return ``("error", message, status)`` or ``("ok", body, status)``."""
    try:
        team = insert_tournament_team(tournament_id, category_id, player1_id, player2_id)
    except TeamValidationError as exc:
        return ("error", str(exc), 400)
    except TeamConflictError as exc:
        return ("error", str(exc), 409)
    return ("ok", {
        "team": team,
        "teams": fetch_tournament_teams(tournament_id),
        "start_numbers": fetch_start_numbers(tournament_id),
    }, 201)


def delete_team(tournament_id: int, team_id: int):
    """Return ``("error", message, status)`` or ``("ok", body)``."""
    existing = fetch_tournament_team(team_id)
    if not existing or int(existing.get("tournament_id") or 0) != tournament_id:
        return ("error", "Team not found", 404)
    try:
        if not delete_tournament_team(team_id):
            return ("error", "Failed to delete team", 500)
    except TeamConflictError as exc:
        return ("error", str(exc), 409)
    return ("ok", {"teams": fetch_tournament_teams(tournament_id)})


def save_planning_groups(tournament_id: int, groups, *, replace_schedule: bool):
    """Return ``("error", message, status)`` or ``("ok", body)``.

    Write order is unchanged: read the timetable, save groups, ensure knockout
    rows, optionally replace unplayed group fixtures, then read groups again.
    """
    before = fetch_tournament_schedule(tournament_id)
    if not save_bracket_groups(tournament_id, groups):
        return ("error", "Failed to save groups", 500)
    after = ensure_knockout_schedule_entries(tournament_id)
    hint = group_schedule_replace_hint(before, after)
    replaced = False
    replace_summary: dict = {}
    if replace_schedule:
        result = replace_unplayed_group_schedule(tournament_id)
        after = result["schedule"]
        replaced = True
        replace_summary = result.get("summary") or {}
    saved_groups = fetch_bracket_groups(tournament_id)
    dashboard = _build_office_dashboard(tournament_id, groups=saved_groups, schedule=after)
    return ("ok", {
        "groups": saved_groups,
        "schedule": after,
        "dashboard": dashboard,
        "ask_replace_schedule": bool(hint.get("ask_replace_schedule")) and not replaced,
        "schedule_replaced": replaced,
        "removed_unplayed": hint.get("removed_unplayed", 0),
        "added_unplaced": hint.get("added_unplaced", 0),
        "replace_summary": replace_summary,
    })


def replace_group_schedule(tournament_id: int) -> dict:
    result = replace_unplayed_group_schedule(tournament_id)
    schedule = result["schedule"]
    return {
        "schedule": schedule,
        "dashboard": _build_office_dashboard(tournament_id, schedule=schedule),
        "schedule_replaced": True,
        "replace_summary": result.get("summary") or {},
    }


def create_player(
    tournament_id: int,
    name: str,
    category: str,
    country: str,
    *,
    first_name: str,
    last_name: str,
    gender: str,
):
    """Return ``("error", message, status)`` or ``("ok", body, status)``."""
    player_id = insert_player(
        tournament_id,
        name,
        category,
        country,
        first_name=first_name,
        last_name=last_name,
        gender=gender,
    )
    if not player_id:
        return ("error", "Failed to add player", 500)
    return ("ok", {
        "id": player_id,
        "players": fetch_players(tournament_id),
        "dashboard": _build_office_dashboard(tournament_id),
    }, 201)
