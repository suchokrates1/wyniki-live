"""Office planning, categories, teams, and adding a player."""
from __future__ import annotations

from flask import g, jsonify, request

from ..services import office_planning as planning
from ..utils import json_no_cache as _json_no_cache
from . import tournament_setup


def office_planning(slot: int):
    """Return all data needed by the office planning workflow (pure read)."""
    return _json_no_cache(planning.planning_payload(g.office_tournament_id))


def office_planning_start_numbers(slot: int):
    """Give start numbers to the players listed in a category that have none yet."""
    data = request.get_json(silent=True) or {}
    try:
        category_id = int(data.get('category_id') or 0)
        player_ids = [int(value) for value in data.get('player_ids') or []]
    except (TypeError, ValueError):
        return jsonify({"error": "category_id and player_ids required"}), 400
    outcome = planning.assign_player_start_numbers(g.office_tournament_id, category_id, player_ids)
    if outcome[0] == "error":
        return jsonify({"error": outcome[1]}), outcome[2]
    return _json_no_cache(outcome[1])


def office_categories_list(slot: int):
    body, status = tournament_setup.list_categories(g.office_tournament_id)
    return _json_no_cache(body, status)


def office_categories_confirm(slot: int):
    body, status = tournament_setup.confirm_categories(g.office_tournament_id, request.get_json(silent=True) or {})
    return _json_no_cache(body, status)


def office_categories_create(slot: int):
    body, status = tournament_setup.create_category(g.office_tournament_id, request.get_json(silent=True) or {})
    return _json_no_cache(body, status)


def office_categories_update(slot: int, category_id: int):
    body, status = tournament_setup.update_category(g.office_tournament_id, category_id, request.get_json(silent=True) or {})
    return _json_no_cache(body, status)


def office_categories_delete(slot: int, category_id: int):
    body, status = tournament_setup.delete_category(g.office_tournament_id, category_id)
    return _json_no_cache(body, status)


def office_teams_list(slot: int):
    category_id = request.args.get("category_id", type=int)
    return _json_no_cache(planning.list_teams(g.office_tournament_id, category_id))


def office_teams_create(slot: int):
    data = request.get_json(silent=True) or {}
    try:
        category_id = int(data.get("category_id") or 0)
        player1_id = int(data.get("player1_id") or 0)
        player2_id = int(data.get("player2_id") or 0)
    except (TypeError, ValueError):
        return jsonify({"error": "category_id, player1_id and player2_id required"}), 400
    if not category_id or not player1_id or not player2_id:
        return jsonify({"error": "category_id, player1_id and player2_id required"}), 400
    outcome = planning.create_team(g.office_tournament_id, category_id, player1_id, player2_id)
    if outcome[0] == "error":
        return jsonify({"error": outcome[1]}), outcome[2]
    return _json_no_cache(outcome[1]), outcome[2]


def office_teams_delete(slot: int, team_id: int):
    outcome = planning.delete_team(g.office_tournament_id, team_id)
    if outcome[0] == "error":
        return jsonify({"error": outcome[1]}), outcome[2]
    return _json_no_cache(outcome[1])


def office_planning_groups(slot: int):
    """Replace bracket groups from the standalone office planning workflow."""
    data = request.get_json(silent=True) or {}
    groups = data.get("groups", [])
    if not groups and not data.get("allow_empty"):
        return jsonify({"error": "No groups provided"}), 400
    outcome = planning.save_planning_groups(
        g.office_tournament_id, groups, replace_schedule=bool(data.get("replace_schedule")),
    )
    if outcome[0] == "error":
        return jsonify({"error": outcome[1]}), outcome[2]
    return _json_no_cache(outcome[1])


def office_planning_groups_replace_schedule(slot: int):
    """Regenerate unplayed group fixtures and put them back on the timetable."""
    return _json_no_cache(planning.replace_group_schedule(g.office_tournament_id))


def office_create_player(slot: int):
    """Add a player to the tournament from the office workflow."""
    data = request.get_json(silent=True) or {}
    names = tournament_setup.player_names(data)
    if not names:
        return jsonify({"error": "Name is required"}), 400
    name, first_name, last_name = names
    outcome = planning.create_player(
        g.office_tournament_id,
        name,
        str(data.get('category') or '').strip(),
        str(data.get('country') or '').strip().upper()[:2],
        first_name=first_name,
        last_name=last_name,
        gender=str(data.get('gender') or '').strip(),
    )
    if outcome[0] == "error":
        return jsonify({"error": outcome[1]}), outcome[2]
    return _json_no_cache(outcome[1]), outcome[2]
