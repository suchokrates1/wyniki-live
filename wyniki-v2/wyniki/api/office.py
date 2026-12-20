"""Standalone tournament office API secured by per-tournament office passwords."""
from __future__ import annotations

import json
import re

from flask import Blueprint, g, jsonify, request

from ..database import (
    apply_autoschedule_placements,
    confirm_all_knockout_formats,
    fetch_courts_for_tournament,
    fetch_players,
    generate_autoschedule_proposal,
    get_autoscheduler_config,
    knockout_format_overview,
    move_schedule_entry_with_cascade,
    reflow_placed_schedule,
    save_autoscheduler_config,
    save_knockout_format,
    swap_knockout_players,
    unassign_schedule_entry,
)
from ..services import schedule_forecast_views
from ..services.api_auth import require_office_access
from ..services.office_errors import office_error_code
from ..services.office_event_broker import emit_office_invalidation
from ..services.office_session import office_slot_tournaments, resolve_office_tournament_slot
from ..services.office_workflow import (
    OfficeWorkflowError,
    _build_office_dashboard,
    _create_office_group_match,
    _create_office_knockout_match,
    _normalize_int,
    _update_office_match,
)
from ..utils import json_no_cache as _json_no_cache
from . import office_planning as office_planning_routes
from . import office_schedule as office_schedule_routes
from . import office_session as office_session_routes

blueprint = Blueprint('office', __name__, url_prefix='/api/office')

_OPEN_ENDPOINTS = frozenset({
    "office.office_tournament_list",
    "office.office_slot_meta",
    "office.office_auth",
})

_MUTATING_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
_NON_MUTATING_ENDPOINTS = {
    "office_auth",
    "office_knockout_format_preview",
    "office_planning_start_numbers",
    "office_schedule_notes_preview",
    "office_session_cookie",
    "office_autoschedule_generate",
}


def _office_slot_tournaments() -> list[dict]:
    return office_slot_tournaments()


def _resolve_office_tournament_slot(slot: int):
    tournament = resolve_office_tournament_slot(slot)
    if tournament is None:
        return None, (jsonify({"error": "Office slot not found"}), 404)
    return tournament, None


def _require_office_access(slot: int):
    tournament, error = _resolve_office_tournament_slot(slot)
    if error:
        return None, error
    auth_error = require_office_access(slot, int(tournament["id"]))
    if auth_error:
        return None, auth_error
    return tournament, None


@blueprint.before_request
def _guard_office_slot():
    """Verify slot existence and office session once before any protected office route."""
    if request.endpoint in _OPEN_ENDPOINTS:
        return None
    slot = (request.view_args or {}).get("slot")
    if slot is None:
        return None
    tournament, error = _require_office_access(int(slot))
    if error:
        return error
    g.office_tournament = tournament
    g.office_tournament_id = int(tournament["id"])
    return None


@blueprint.after_request
def _name_office_refusal(response):
    """Put the refusal's code next to its English text, for the page to translate."""
    if response.status_code < 400 or not response.is_json:
        return response
    body = response.get_json(silent=True)
    if not isinstance(body, dict) or "code" in body:
        return response
    code = office_error_code(body.get("error"))
    if code:
        response.set_data(json.dumps({**body, "code": code}))
    return response


@blueprint.after_request
def _emit_office_mutation_invalidation(response):
    """Cover every successful explicit office write with one broad invalidation."""
    if (
        request.method not in _MUTATING_METHODS
        or response.status_code >= 400
        or (request.endpoint or "").rsplit(".", 1)[-1] in _NON_MUTATING_ENDPOINTS
    ):
        return response
    tournament_id = getattr(g, "office_tournament_id", None)
    if tournament_id is not None:
        emit_office_invalidation(int(tournament_id), ["dashboard"])
    return response


blueprint.add_url_rule('/tournaments', view_func=office_session_routes.office_tournament_list, methods=['GET'])
blueprint.add_url_rule('/<int:slot>/session', view_func=office_session_routes.office_session_cookie, methods=['POST'])
blueprint.add_url_rule('/<int:slot>/meta', view_func=office_session_routes.office_slot_meta, methods=['GET'])
blueprint.add_url_rule('/<int:slot>/auth', view_func=office_session_routes.office_auth, methods=['POST'])
blueprint.add_url_rule('/<int:slot>/stream', view_func=office_session_routes.office_stream, methods=['GET'])
blueprint.add_url_rule('/<int:slot>/dashboard', view_func=office_session_routes.office_dashboard, methods=['GET'])


blueprint.add_url_rule('/<int:slot>/planning', view_func=office_planning_routes.office_planning, methods=['GET'])
blueprint.add_url_rule(
    '/<int:slot>/planning/start-numbers', view_func=office_planning_routes.office_planning_start_numbers, methods=['POST'],
)
blueprint.add_url_rule('/<int:slot>/categories', view_func=office_planning_routes.office_categories_list, methods=['GET'])
blueprint.add_url_rule(
    '/<int:slot>/categories/confirm', view_func=office_planning_routes.office_categories_confirm, methods=['POST'],
)
blueprint.add_url_rule('/<int:slot>/categories', view_func=office_planning_routes.office_categories_create, methods=['POST'])
blueprint.add_url_rule(
    '/<int:slot>/categories/<int:category_id>',
    view_func=office_planning_routes.office_categories_update,
    methods=['PUT', 'PATCH'],
)
blueprint.add_url_rule(
    '/<int:slot>/categories/<int:category_id>', view_func=office_planning_routes.office_categories_delete, methods=['DELETE'],
)
blueprint.add_url_rule('/<int:slot>/teams', view_func=office_planning_routes.office_teams_list, methods=['GET'])
blueprint.add_url_rule('/<int:slot>/teams', view_func=office_planning_routes.office_teams_create, methods=['POST'])
blueprint.add_url_rule('/<int:slot>/teams/<int:team_id>', view_func=office_planning_routes.office_teams_delete, methods=['DELETE'])
blueprint.add_url_rule('/<int:slot>/planning/groups', view_func=office_planning_routes.office_planning_groups, methods=['PUT'])
blueprint.add_url_rule(
    '/<int:slot>/planning/groups/replace-schedule',
    view_func=office_planning_routes.office_planning_groups_replace_schedule,
    methods=['POST'],
)


blueprint.add_url_rule('/<int:slot>/schedule', view_func=office_schedule_routes.office_schedule, methods=['GET'])
blueprint.add_url_rule('/<int:slot>/schedule', view_func=office_schedule_routes.office_schedule_save, methods=['POST', 'PUT'])
blueprint.add_url_rule(
    '/<int:slot>/schedule/generate', view_func=office_schedule_routes.office_schedule_generate, methods=['POST'],
)
blueprint.add_url_rule(
    '/<int:slot>/schedule/generate-rematch',
    view_func=office_schedule_routes.office_schedule_generate_rematch,
    methods=['POST'],
)

blueprint.add_url_rule('/<int:slot>/players', view_func=office_planning_routes.office_create_player, methods=['POST'])

blueprint.add_url_rule(
    '/<int:slot>/schedule/notes/preview', view_func=office_schedule_routes.office_schedule_notes_preview, methods=['POST'],
)
blueprint.add_url_rule(
    '/<int:slot>/schedule/notes', view_func=office_schedule_routes.office_schedule_notes_apply, methods=['POST'],
)
blueprint.add_url_rule(
    '/<int:slot>/schedule/<int:schedule_id>',
    view_func=office_schedule_routes.office_schedule_update,
    methods=['PUT', 'PATCH'],
)
blueprint.add_url_rule(
    '/<int:slot>/schedule/<int:schedule_id>', view_func=office_schedule_routes.office_schedule_delete, methods=['DELETE'],
)
blueprint.add_url_rule(
    '/<int:slot>/schedule/publish', view_func=office_schedule_routes.office_schedule_publish, methods=['POST'],
)
blueprint.add_url_rule('/<int:slot>/quick-info', view_func=office_schedule_routes.office_quick_info_get, methods=['GET'])
blueprint.add_url_rule('/<int:slot>/quick-info', view_func=office_schedule_routes.office_quick_info_save, methods=['PUT'])
blueprint.add_url_rule(
    '/<int:slot>/court-streams', view_func=office_schedule_routes.office_court_streams_get, methods=['GET'],
)
blueprint.add_url_rule(
    '/<int:slot>/court-streams', view_func=office_schedule_routes.office_court_streams_save, methods=['PUT'],
)


@blueprint.route('/<int:slot>/autoschedule/config', methods=['GET'])
def office_autoschedule_config(slot: int):
    """Return auto-scheduler config plus available courts and detected category bands."""
    tournament_id = g.office_tournament_id
    config = get_autoscheduler_config(tournament_id)
    courts = fetch_courts_for_tournament(tournament_id)
    bands = sorted({
        band
        for player in fetch_players(tournament_id)
        for band in [_player_band(player)]
        if band
    })
    suggested = schedule_forecast_views.suggested_slot_minutes_safe()
    return _json_no_cache({"config": config, "courts": courts, "bands": bands, "suggested_slot_minutes": suggested})


def _player_band(player: dict) -> str:
    match = re.search(r"B\s*([1-4])", str(player.get('category') or '').upper())
    return f"B{match.group(1)}" if match else ""


@blueprint.route('/<int:slot>/autoschedule/config', methods=['PUT'])
def office_autoschedule_config_save(slot: int):
    """Persist auto-scheduler config (court mapping, slot minutes, start time, rest)."""
    tournament_id = g.office_tournament_id
    data = request.get_json(silent=True) or {}
    config = save_autoscheduler_config(tournament_id, data)
    schedule = reflow_placed_schedule(tournament_id)
    return _json_no_cache({"config": config, "schedule": schedule})


@blueprint.route('/<int:slot>/autoschedule/generate', methods=['POST'])
def office_autoschedule_generate(slot: int):
    """Build a non-persisted auto-placement proposal to review on the board."""
    data = request.get_json(silent=True) or {}
    b1_court_ids = data.get('b1_court_ids') if isinstance(data.get('b1_court_ids'), list) else None
    proposal = generate_autoschedule_proposal(
        g.office_tournament_id,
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
    return _json_no_cache(proposal)


@blueprint.route('/<int:slot>/autoschedule/apply', methods=['POST'])
def office_autoschedule_apply(slot: int):
    """Persist a reviewed set of placements to the schedule."""
    tournament_id = g.office_tournament_id
    data = request.get_json(silent=True) or {}
    placements = data.get('placements')
    if not isinstance(placements, list) or not placements:
        return jsonify({"error": "No placements provided"}), 400
    schedule = apply_autoschedule_placements(tournament_id, placements)
    return _json_no_cache({
        "schedule": schedule,
        "dashboard": _build_office_dashboard(tournament_id, schedule=schedule),
    })


@blueprint.route('/<int:slot>/autoschedule/move', methods=['POST'])
def office_autoschedule_move(slot: int):
    """Move one match to a court/time. Other matches keep their times."""
    tournament_id = g.office_tournament_id
    data = request.get_json(silent=True) or {}
    schedule_id = _normalize_int(data.get('schedule_id'), 0)
    if not schedule_id:
        return jsonify({"error": "schedule_id is required"}), 400
    schedule = move_schedule_entry_with_cascade(
        tournament_id,
        schedule_id,
        court_id=str(data.get('court_id') or ''),
        scheduled_time=(data.get('scheduled_time') or None),
        day_date=(data.get('day_date') or None),
    )
    return _json_no_cache({
        "schedule": schedule,
        "dashboard": _build_office_dashboard(tournament_id, schedule=schedule),
    })


@blueprint.route('/<int:slot>/autoschedule/unassign', methods=['POST'])
def office_autoschedule_unassign(slot: int):
    """Return a match to the unassigned pool (clear court and time)."""
    tournament_id = g.office_tournament_id
    data = request.get_json(silent=True) or {}
    schedule_id = _normalize_int(data.get('schedule_id'), 0)
    if not schedule_id:
        return jsonify({"error": "schedule_id is required"}), 400
    schedule = unassign_schedule_entry(
        tournament_id,
        schedule_id,
        day_date=(data.get('day_date') or None),
    )
    return _json_no_cache({
        "schedule": schedule,
        "dashboard": _build_office_dashboard(tournament_id, schedule=schedule),
    })


blueprint.add_url_rule(
    '/<int:slot>/schedule/unassigned',
    view_func=office_schedule_routes.office_schedule_delete_unassigned,
    methods=['DELETE'],
)
blueprint.add_url_rule(
    '/<int:slot>/schedule/clear-day', view_func=office_schedule_routes.office_schedule_clear_day, methods=['POST'],
)


@blueprint.route('/<int:slot>/group-matches', methods=['POST'])
def office_group_match(slot: int):
    """Create a finished group-stage result from the standalone office module."""
    try:
        payload, status = _create_office_group_match(g.office_tournament_id, request.get_json(silent=True) or {})
    except OfficeWorkflowError as exc:
        return jsonify({"error": str(exc)}), exc.status_code
    return _json_no_cache(payload, status)


@blueprint.route('/<int:slot>/knockout-formats', methods=['GET'])
def office_knockout_formats(slot: int):
    """Knockout format, allowed formats and a draw preview for every category."""
    return _json_no_cache({"categories": knockout_format_overview(g.office_tournament_id)})


@blueprint.route('/<int:slot>/knockout-formats/preview', methods=['POST'])
def office_knockout_format_preview(slot: int):
    """Preview an unsaved format for one category."""
    data = request.get_json(silent=True) or {}
    category_id = str(data.get('category_id') or '')
    overview = knockout_format_overview(g.office_tournament_id, drafts={category_id: data.get('config') or {}})
    category = next((item for item in overview if str(item['category_id']) == category_id), None)
    if category is None:
        return jsonify({"error": "category_not_found"}), 404
    return _json_no_cache({"category": category})


@blueprint.route('/<int:slot>/knockout-formats/<int:category_id>', methods=['PUT'])
def office_save_knockout_format(slot: int, category_id: int):
    """Save (and confirm) a category's knockout format; rebuilds its draw when it changed."""
    tournament_id = g.office_tournament_id
    result = save_knockout_format(tournament_id, category_id, (request.get_json(silent=True) or {}).get('config') or {})
    if result.get('error') == 'category_not_found':
        return jsonify({"error": "category_not_found"}), 404
    if result.get('error') == 'locked':
        return jsonify({"error": "locked"}), 409
    if result.get('error') == 'groups_started':
        return jsonify({"error": "groups_started"}), 409
    return _json_no_cache({
        "categories": knockout_format_overview(tournament_id),
        "rebuilt": result.get("rebuilt", False),
        "dashboard": _build_office_dashboard(tournament_id),
    })


@blueprint.route('/<int:slot>/knockout-formats/confirm-all', methods=['POST'])
def office_confirm_all_knockout_formats(slot: int):
    """Confirm the current format of every category."""
    tournament_id = g.office_tournament_id
    confirm_all_knockout_formats(tournament_id)
    return _json_no_cache({
        "categories": knockout_format_overview(tournament_id),
        "dashboard": _build_office_dashboard(tournament_id),
    })


@blueprint.route('/<int:slot>/knockout/swap', methods=['POST'])
def office_knockout_swap(slot: int):
    """Swap two players between knockout slots of one category before they have played."""
    tournament_id = g.office_tournament_id
    data = request.get_json(silent=True) or {}
    problem = swap_knockout_players(tournament_id, data.get('first') or {}, data.get('second') or {})
    if problem:
        status = 404 if problem == 'slot_not_found' else 409
        return jsonify({"error": problem}), status
    return _json_no_cache({"message": "Players swapped", "dashboard": _build_office_dashboard(tournament_id)})


@blueprint.route('/<int:slot>/knockout-matches', methods=['POST'])
def office_knockout_match(slot: int):
    """Create a finished knockout result from the standalone office module."""
    try:
        payload, status = _create_office_knockout_match(g.office_tournament_id, request.get_json(silent=True) or {})
    except OfficeWorkflowError as exc:
        return jsonify({"error": str(exc)}), exc.status_code
    return _json_no_cache(payload, status)


@blueprint.route('/<int:slot>/matches/<int:match_id>', methods=['PUT'])
def office_update_match(slot: int, match_id: int):
    """Edit an existing office match result from the standalone office module."""
    try:
        payload = _update_office_match(g.office_tournament_id, match_id, request.get_json(silent=True) or {})
    except OfficeWorkflowError as exc:
        return exc.response()
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return _json_no_cache(payload)
