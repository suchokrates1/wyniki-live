"""Standalone tournament office API secured by per-tournament office passwords."""
from __future__ import annotations

import json

from flask import Blueprint, g, jsonify, request

from ..services.api_auth import require_office_access
from ..services.office_errors import office_error_code
from ..services.office_event_broker import emit_office_invalidation
from ..services.office_session import office_slot_tournaments, resolve_office_tournament_slot
from . import office_autoschedule as office_autoschedule_routes
from . import office_knockout as office_knockout_routes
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


blueprint.add_url_rule(
    '/<int:slot>/autoschedule/config', view_func=office_autoschedule_routes.office_autoschedule_config, methods=['GET'],
)
blueprint.add_url_rule(
    '/<int:slot>/autoschedule/config', view_func=office_autoschedule_routes.office_autoschedule_config_save, methods=['PUT'],
)
blueprint.add_url_rule(
    '/<int:slot>/autoschedule/generate', view_func=office_autoschedule_routes.office_autoschedule_generate, methods=['POST'],
)
blueprint.add_url_rule(
    '/<int:slot>/autoschedule/apply', view_func=office_autoschedule_routes.office_autoschedule_apply, methods=['POST'],
)
blueprint.add_url_rule(
    '/<int:slot>/autoschedule/move', view_func=office_autoschedule_routes.office_autoschedule_move, methods=['POST'],
)
blueprint.add_url_rule(
    '/<int:slot>/autoschedule/unassign', view_func=office_autoschedule_routes.office_autoschedule_unassign, methods=['POST'],
)


blueprint.add_url_rule(
    '/<int:slot>/schedule/unassigned',
    view_func=office_schedule_routes.office_schedule_delete_unassigned,
    methods=['DELETE'],
)
blueprint.add_url_rule(
    '/<int:slot>/schedule/clear-day', view_func=office_schedule_routes.office_schedule_clear_day, methods=['POST'],
)


blueprint.add_url_rule('/<int:slot>/group-matches', view_func=office_knockout_routes.office_group_match, methods=['POST'])
blueprint.add_url_rule(
    '/<int:slot>/knockout-formats', view_func=office_knockout_routes.office_knockout_formats, methods=['GET'],
)
blueprint.add_url_rule(
    '/<int:slot>/knockout-formats/preview', view_func=office_knockout_routes.office_knockout_format_preview, methods=['POST'],
)
blueprint.add_url_rule(
    '/<int:slot>/knockout-formats/<int:category_id>',
    view_func=office_knockout_routes.office_save_knockout_format,
    methods=['PUT'],
)
blueprint.add_url_rule(
    '/<int:slot>/knockout-formats/confirm-all',
    view_func=office_knockout_routes.office_confirm_all_knockout_formats,
    methods=['POST'],
)
blueprint.add_url_rule('/<int:slot>/knockout/swap', view_func=office_knockout_routes.office_knockout_swap, methods=['POST'])
blueprint.add_url_rule(
    '/<int:slot>/knockout-matches', view_func=office_knockout_routes.office_knockout_match, methods=['POST'],
)
blueprint.add_url_rule(
    '/<int:slot>/matches/<int:match_id>', view_func=office_knockout_routes.office_update_match, methods=['PUT'],
)
