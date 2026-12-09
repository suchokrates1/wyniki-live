"""Standalone tournament office API secured by per-tournament office passwords."""
from __future__ import annotations

import json
import queue
import re

import structlog
from flask import Blueprint, Response, g, jsonify, request, stream_with_context
from werkzeug.security import check_password_hash

from ..database import (
    StreamUrlError,
    TeamConflictError,
    TeamValidationError,
    apply_autoschedule_placements,
    apply_schedule_notes,
    assign_start_numbers,
    clear_removed_fixtures,
    clear_schedule_day,
    confirm_all_knockout_formats,
    delete_tournament_schedule_entry,
    delete_tournament_team,
    delete_unassigned_schedule_entries,
    ensure_group_schedule_entries,
    ensure_knockout_schedule_entries,
    fetch_bracket_groups,
    fetch_courts_for_tournament,
    fetch_players,
    fetch_start_numbers,
    fetch_tournament_categories,
    fetch_tournament_schedule,
    fetch_tournament_team,
    fetch_tournament_teams,
    fetch_tournaments,
    generate_autoschedule_proposal,
    get_autoscheduler_config,
    get_row,
    get_tournament_court_streams,
    get_tournament_quick_info,
    group_schedule_replace_hint,
    insert_player,
    insert_tournament_team,
    knockout_format_overview,
    move_schedule_entry_with_cascade,
    publish_tournament_schedule,
    reflow_placed_schedule,
    replace_unplayed_group_schedule,
    save_autoscheduler_config,
    save_bracket_groups,
    save_knockout_format,
    save_tournament_court_streams,
    save_tournament_quick_info,
    seed_knockout_rematch_for_groups,
    seed_provisional_knockout_from_groups,
    swap_knockout_players,
    unassign_schedule_entry,
    update_tournament_schedule_entry,
    upsert_tournament_schedule_entries,
)
from ..database.errors import StorageError
from ..db_models import Tournament
from ..services import schedule_forecast_views, schedule_notifications
from ..services.api_auth import (
    issue_office_token,
    office_session_max_age_seconds,
    office_stream_cookie_name,
    require_office_access,
)
from ..services.office_errors import office_error_code
from ..services.office_event_broker import emit_office_invalidation, office_event_broker
from ..services.office_workflow import (
    OfficeWorkflowError,
    _build_office_dashboard,
    _create_office_group_match,
    _create_office_knockout_match,
    _normalize_bool,
    _normalize_int,
    _update_office_match,
)
from ..utils import json_no_cache as _json_no_cache
from . import tournament_setup

logger = structlog.get_logger()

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


def _notify_quietly(send, kind: str) -> None:
    """Run a push send without letting it touch the office's own response."""
    try:
        send()
    except Exception as exc:  # noqa: BLE001
        logger.warning("schedule_notification_failed", kind=kind, error=str(exc))


def _office_slot_tournaments() -> list[dict]:
    office_tournaments = [
        tournament
        for tournament in fetch_tournaments()
        if int(tournament.get('active') or 0) == 1 or int(tournament.get('is_simulation') or 0) == 1
    ]
    office_tournaments = sorted(office_tournaments, key=lambda tournament: str(tournament.get('name') or ''))
    office_tournaments = sorted(office_tournaments, key=lambda tournament: str(tournament.get('start_date') or ''), reverse=True)
    office_tournaments = sorted(office_tournaments, key=lambda tournament: 0 if int(tournament.get('active') or 0) == 1 else 1)
    return office_tournaments


def _office_tournament_payload(tournament: dict, slot: int) -> dict:
    return {
        'id': int(tournament['id']),
        'slot': int(slot),
        'name': tournament['name'],
        'logo_path': tournament.get('logo_path'),
        'active': bool(int(tournament.get('active') or 0)),
        'is_simulation': bool(int(tournament.get('is_simulation') or 0)),
        'start_date': tournament.get('start_date') or '',
        'end_date': tournament.get('end_date') or '',
        'has_office_password': bool(int(tournament.get('has_office_password') or 0)),
    }


def _resolve_office_tournament_slot(slot: int):
    office_tournaments = _office_slot_tournaments()
    if slot < 1 or slot > len(office_tournaments):
        return None, (jsonify({"error": "Office slot not found"}), 404)
    return office_tournaments[slot - 1], None


def _set_office_stream_cookie(response, slot: int, tournament_id: int):
    response.set_cookie(
        office_stream_cookie_name(slot),
        issue_office_token(slot, tournament_id),
        max_age=office_session_max_age_seconds(),
        httponly=True,
        secure=bool(request.is_secure),
        samesite="Strict",
        path=f"/api/office/{int(slot)}/",
    )
    return response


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


@blueprint.route('/tournaments', methods=['GET'])
def office_tournament_list():
    """Tournaments the office can open, with the slot each one uses today (before login)."""
    return _json_no_cache({
        'tournaments': [
            _office_tournament_payload(tournament, index)
            for index, tournament in enumerate(_office_slot_tournaments(), start=1)
        ],
    })


@blueprint.route('/<int:slot>/session', methods=['POST'])
def office_session_cookie(slot: int):
    """Re-issue the event-stream cookie after the tournament moved to another slot."""
    response = _json_no_cache({'slot': int(slot), 'tournament': _office_tournament_payload(g.office_tournament, slot)})
    return _set_office_stream_cookie(response, slot, g.office_tournament_id)


@blueprint.route('/<int:slot>/meta', methods=['GET'])
def office_slot_meta(slot: int):
    """Return public metadata for one office slot before login."""
    tournament, error = _resolve_office_tournament_slot(slot)
    if error:
        return error
    return _json_no_cache({
        'slot': int(slot),
        'tournament': _office_tournament_payload(tournament, slot),
    })


@blueprint.route('/<int:slot>/auth', methods=['POST'])
def office_auth(slot: int):
    """Authenticate access to one office slot."""
    tournament, error = _resolve_office_tournament_slot(slot)
    if error:
        return error
    tournament_id = int(tournament['id'])

    tournament_model = get_row(Tournament, tournament_id)
    office_password_hash = (tournament_model.office_password_hash or '').strip() if tournament_model else ''
    if not office_password_hash:
        return jsonify({"error": "Office password is not configured for this tournament"}), 409

    from ..services import login_throttle

    refused = login_throttle.refusal("office")
    if refused:
        return refused
    payload = request.get_json(silent=True) or {}
    password = (payload.get('password') or '').strip()
    if not password or not check_password_hash(office_password_hash, password):
        login_throttle.note_failure("office")
        return jsonify({"error": "Invalid office password"}), 403
    login_throttle.forget("office")

    response = _json_no_cache({
        "token": issue_office_token(slot, tournament_id),
        "slot": slot,
        "tournament": _office_tournament_payload(tournament, slot),
        "dashboard": _build_office_dashboard(tournament_id),
    })
    return _set_office_stream_cookie(response, slot, tournament_id)


@blueprint.route('/<int:slot>/stream', methods=['GET'])
def office_stream(slot: int):
    """Authenticated, tournament-scoped invalidation stream for the office UI."""
    tournament_id = g.office_tournament_id

    def generate():
        listener = office_event_broker.listen(tournament_id)
        try:
            connected = json.dumps({"tournament_id": tournament_id})
            yield f"event: connected\ndata: {connected}\n\n"
            while True:
                try:
                    event = listener.get(timeout=30)
                    yield f"event: office_invalidate\ndata: {json.dumps(event)}\n\n"
                except queue.Empty:
                    yield ": heartbeat\n\n"
        finally:
            office_event_broker.discard(tournament_id, listener)

    return Response(
        stream_with_context(generate()),
        mimetype="text/event-stream",
        headers={
            "Cache-Control": "no-store, no-cache, must-revalidate",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


@blueprint.route('/<int:slot>/dashboard', methods=['GET'])
def office_dashboard(slot: int):
    """Return office dashboard for one office slot (pure read)."""
    tournament_id = g.office_tournament_id
    return _set_office_stream_cookie(
        _json_no_cache(_build_office_dashboard(tournament_id)),
        slot,
        tournament_id,
    )


@blueprint.route('/<int:slot>/planning', methods=['GET'])
def office_planning(slot: int):
    """Return all data needed by the office planning workflow (pure read)."""
    tournament_id = g.office_tournament_id
    groups = fetch_bracket_groups(tournament_id)
    schedule = fetch_tournament_schedule(tournament_id)
    dashboard = _build_office_dashboard(tournament_id, groups=groups, schedule=schedule)
    return _json_no_cache({
        "players": fetch_players(tournament_id),
        "groups": groups,
        "schedule": schedule_forecast_views.annotate_for_office(tournament_id, schedule),
        "courts": dashboard.get("courts", []),
        "tournament_categories": fetch_tournament_categories(tournament_id),
        "teams": fetch_tournament_teams(tournament_id),
        "start_numbers": fetch_start_numbers(tournament_id),
        "dashboard": dashboard,
    })


@blueprint.route('/<int:slot>/planning/start-numbers', methods=['POST'])
def office_planning_start_numbers(slot: int):
    """Give start numbers to the players listed in a category that have none yet."""
    data = request.get_json(silent=True) or {}
    try:
        category_id = int(data.get('category_id') or 0)
        player_ids = [int(value) for value in data.get('player_ids') or []]
    except (TypeError, ValueError):
        return jsonify({"error": "category_id and player_ids required"}), 400
    try:
        numbers = assign_start_numbers(g.office_tournament_id, category_id, 'player', player_ids)
    except LookupError:
        return jsonify({"error": "category_not_found"}), 404
    return _json_no_cache({"start_numbers": numbers})


@blueprint.route('/<int:slot>/categories', methods=['GET'])
def office_categories_list(slot: int):
    body, status = tournament_setup.list_categories(g.office_tournament_id)
    return _json_no_cache(body, status)


@blueprint.route('/<int:slot>/categories/confirm', methods=['POST'])
def office_categories_confirm(slot: int):
    body, status = tournament_setup.confirm_categories(g.office_tournament_id, request.get_json(silent=True) or {})
    return _json_no_cache(body, status)


@blueprint.route('/<int:slot>/categories', methods=['POST'])
def office_categories_create(slot: int):
    body, status = tournament_setup.create_category(g.office_tournament_id, request.get_json(silent=True) or {})
    return _json_no_cache(body, status)


@blueprint.route('/<int:slot>/categories/<int:category_id>', methods=['PUT', 'PATCH'])
def office_categories_update(slot: int, category_id: int):
    body, status = tournament_setup.update_category(g.office_tournament_id, category_id, request.get_json(silent=True) or {})
    return _json_no_cache(body, status)


@blueprint.route('/<int:slot>/categories/<int:category_id>', methods=['DELETE'])
def office_categories_delete(slot: int, category_id: int):
    body, status = tournament_setup.delete_category(g.office_tournament_id, category_id)
    return _json_no_cache(body, status)


@blueprint.route('/<int:slot>/teams', methods=['GET'])
def office_teams_list(slot: int):
    category_id = request.args.get("category_id", type=int)
    teams = fetch_tournament_teams(g.office_tournament_id, category_id=category_id)
    return _json_no_cache({"teams": teams})


@blueprint.route('/<int:slot>/teams', methods=['POST'])
def office_teams_create(slot: int):
    tournament_id = g.office_tournament_id
    data = request.get_json(silent=True) or {}
    try:
        category_id = int(data.get("category_id") or 0)
        player1_id = int(data.get("player1_id") or 0)
        player2_id = int(data.get("player2_id") or 0)
    except (TypeError, ValueError):
        return jsonify({"error": "category_id, player1_id and player2_id required"}), 400
    if not category_id or not player1_id or not player2_id:
        return jsonify({"error": "category_id, player1_id and player2_id required"}), 400
    try:
        team = insert_tournament_team(tournament_id, category_id, player1_id, player2_id)
    except TeamValidationError as exc:
        return jsonify({"error": str(exc)}), 400
    except TeamConflictError as exc:
        return jsonify({"error": str(exc)}), 409
    return _json_no_cache({
        "team": team,
        "teams": fetch_tournament_teams(tournament_id),
        "start_numbers": fetch_start_numbers(tournament_id),
    }), 201


@blueprint.route('/<int:slot>/teams/<int:team_id>', methods=['DELETE'])
def office_teams_delete(slot: int, team_id: int):
    tournament_id = g.office_tournament_id
    existing = fetch_tournament_team(team_id)
    if not existing or int(existing.get("tournament_id") or 0) != tournament_id:
        return jsonify({"error": "Team not found"}), 404
    try:
        if not delete_tournament_team(team_id):
            return jsonify({"error": "Failed to delete team"}), 500
    except TeamConflictError as exc:
        return jsonify({"error": str(exc)}), 409
    return _json_no_cache({"teams": fetch_tournament_teams(tournament_id)})


@blueprint.route('/<int:slot>/planning/groups', methods=['PUT'])
def office_planning_groups(slot: int):
    """Replace bracket groups from the standalone office planning workflow."""
    tournament_id = g.office_tournament_id
    data = request.get_json(silent=True) or {}
    groups = data.get("groups", [])
    if not groups and not data.get("allow_empty"):
        return jsonify({"error": "No groups provided"}), 400
    before = fetch_tournament_schedule(tournament_id)
    if not save_bracket_groups(tournament_id, groups):
        return jsonify({"error": "Failed to save groups"}), 500
    after = ensure_knockout_schedule_entries(tournament_id)
    hint = group_schedule_replace_hint(before, after)
    replaced = False
    replace_summary: dict = {}
    if data.get("replace_schedule"):
        result = replace_unplayed_group_schedule(tournament_id)
        after = result["schedule"]
        replaced = True
        replace_summary = result.get("summary") or {}
    saved_groups = fetch_bracket_groups(tournament_id)
    dashboard = _build_office_dashboard(tournament_id, groups=saved_groups, schedule=after)
    return _json_no_cache({
        "groups": saved_groups,
        "schedule": after,
        "dashboard": dashboard,
        "ask_replace_schedule": bool(hint.get("ask_replace_schedule")) and not replaced,
        "schedule_replaced": replaced,
        "removed_unplayed": hint.get("removed_unplayed", 0),
        "added_unplaced": hint.get("added_unplaced", 0),
        "replace_summary": replace_summary,
    })


@blueprint.route('/<int:slot>/planning/groups/replace-schedule', methods=['POST'])
def office_planning_groups_replace_schedule(slot: int):
    """Regenerate unplayed group fixtures and put them back on the timetable."""
    tournament_id = g.office_tournament_id
    result = replace_unplayed_group_schedule(tournament_id)
    schedule = result["schedule"]
    return _json_no_cache({
        "schedule": schedule,
        "dashboard": _build_office_dashboard(tournament_id, schedule=schedule),
        "schedule_replaced": True,
        "replace_summary": result.get("summary") or {},
    })


@blueprint.route('/<int:slot>/schedule', methods=['GET'])
def office_schedule(slot: int):
    """Return schedule entries for one authenticated office slot (pure read)."""
    return _json_no_cache({"schedule": fetch_tournament_schedule(g.office_tournament_id)})


@blueprint.route('/<int:slot>/schedule', methods=['POST', 'PUT'])
def office_schedule_save(slot: int):
    """Create or update manual schedule entries from the office workflow."""
    tournament_id = g.office_tournament_id
    data = request.get_json(silent=True) or {}
    raw = data.get('entries')
    raw_entries = raw if isinstance(raw, list) else [data]
    try:
        schedule = upsert_tournament_schedule_entries(tournament_id, raw_entries)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return _json_no_cache({
        "schedule": schedule,
        "dashboard": _build_office_dashboard(tournament_id, schedule=schedule),
    })


@blueprint.route('/<int:slot>/schedule/generate', methods=['POST'])
def office_schedule_generate(slot: int):
    """Create missing schedule entries from groups and knockout slots."""
    tournament_id = g.office_tournament_id
    data = request.get_json(silent=True) or {}
    clear_removed_fixtures(tournament_id)
    ensure_group_schedule_entries(tournament_id)
    seed_provisional_knockout_from_groups(
        tournament_id,
        schedule_day=(data.get('day_date') or None),
    )
    dashboard = _build_office_dashboard(tournament_id)
    return _json_no_cache({"schedule": dashboard["schedule"], "dashboard": dashboard})


@blueprint.route('/<int:slot>/schedule/generate-rematch', methods=['POST'])
def office_schedule_generate_rematch(slot: int):
    """Add a second group-stage round robin for selected bracket groups."""
    tournament_id = g.office_tournament_id
    data = request.get_json(silent=True) or {}
    group_ids = data.get('group_ids') or []
    if not isinstance(group_ids, list) or not group_ids:
        return jsonify({"error": "group_ids required"}), 400
    result = seed_knockout_rematch_for_groups(
        tournament_id,
        [int(group_id) for group_id in group_ids if group_id],
        schedule_day=(data.get('day_date') or None),
    )
    if result.get("error"):
        return jsonify(result), 400
    dashboard = _build_office_dashboard(tournament_id)
    return _json_no_cache({
        "result": result,
        "schedule": dashboard["schedule"],
        "dashboard": dashboard,
    })


@blueprint.route('/<int:slot>/players', methods=['POST'])
def office_create_player(slot: int):
    """Add a player to the tournament from the office workflow."""
    tournament_id = g.office_tournament_id
    data = request.get_json(silent=True) or {}

    names = tournament_setup.player_names(data)
    if not names:
        return jsonify({"error": "Name is required"}), 400
    name, first_name, last_name = names

    player_id = insert_player(
        tournament_id,
        name,
        str(data.get('category') or '').strip(),
        str(data.get('country') or '').strip().upper()[:2],
        first_name=first_name,
        last_name=last_name,
        gender=str(data.get('gender') or '').strip(),
    )
    if not player_id:
        return jsonify({"error": "Failed to add player"}), 500
    return _json_no_cache({
        "id": player_id,
        "players": fetch_players(tournament_id),
        "dashboard": _build_office_dashboard(tournament_id),
    }), 201


def _schedule_notes_request(tournament_id: int, *, apply: bool):
    data = request.get_json(silent=True) or {}
    raw_filters = data.get('filters')
    filters = raw_filters if isinstance(raw_filters, dict) else {}
    result = apply_schedule_notes(
        tournament_id,
        filters,
        text=str(data.get('text') or ''),
        mode=str(data.get('mode') or 'replace'),
        apply=apply,
    )
    if result.get('error'):
        return jsonify({"error": result['error']}), 400
    return result


@blueprint.route('/<int:slot>/schedule/notes/preview', methods=['POST'])
def office_schedule_notes_preview(slot: int):
    """Which matches a bulk note would touch, and how."""
    result = _schedule_notes_request(g.office_tournament_id, apply=False)
    return result if isinstance(result, tuple) else _json_no_cache(result)


@blueprint.route('/<int:slot>/schedule/notes', methods=['POST'])
def office_schedule_notes_apply(slot: int):
    """Write (replace, append or clear) the public note of every matching match."""
    tournament_id = g.office_tournament_id
    result = _schedule_notes_request(tournament_id, apply=True)
    if isinstance(result, tuple):
        return result
    dashboard = _build_office_dashboard(tournament_id)
    return _json_no_cache({
        **result,
        "schedule": dashboard["schedule"],
        "dashboard": dashboard,
    })


@blueprint.route('/<int:slot>/schedule/<int:schedule_id>', methods=['PUT', 'PATCH'])
def office_schedule_update(slot: int, schedule_id: int):
    """Update date, time, court, status or notes for one schedule entry."""
    tournament_id = g.office_tournament_id
    before = next(
        (e for e in fetch_tournament_schedule(tournament_id) if int(e.get('id') or 0) == schedule_id),
        None,
    )
    try:
        entry = update_tournament_schedule_entry(tournament_id, schedule_id, request.get_json(silent=True) or {})
    except StorageError:
        return jsonify({"error": "Schedule save failed"}), 500
    if not entry:
        return jsonify({"error": "Schedule entry not found"}), 404
    if before:
        _notify_quietly(lambda: schedule_notifications.notify_fixture_changed(before, entry), "fixture_changed")
    dashboard = _build_office_dashboard(tournament_id)
    return _json_no_cache({
        "schedule_entry": entry,
        "schedule": dashboard["schedule"],
        "dashboard": dashboard,
    })


@blueprint.route('/<int:slot>/schedule/<int:schedule_id>', methods=['DELETE'])
def office_schedule_delete(slot: int, schedule_id: int):
    """Delete one schedule entry from the office workflow."""
    tournament_id = g.office_tournament_id
    try:
        deleted = delete_tournament_schedule_entry(tournament_id, schedule_id)
    except StorageError:
        return jsonify({"error": "Schedule save failed"}), 500
    if not deleted:
        return jsonify({"error": "Schedule entry not found"}), 404
    dashboard = _build_office_dashboard(tournament_id)
    return _json_no_cache({
        "schedule": dashboard["schedule"],
        "dashboard": dashboard,
    })


@blueprint.route('/<int:slot>/schedule/publish', methods=['POST'])
def office_schedule_publish(slot: int):
    """Promote all draft schedule entries to published (planned)."""
    tournament_id = g.office_tournament_id
    data = request.get_json(silent=True) or {}
    day_date = (data.get('day_date') or '').strip() or None

    drafts = [
        entry for entry in fetch_tournament_schedule(tournament_id)
        if str(entry.get('status') or '') == 'draft'
        and (not day_date or str(entry.get('day_date') or '') == day_date)
    ]
    published = publish_tournament_schedule(tournament_id, day_date)
    if published:
        _notify_quietly(lambda: schedule_notifications.notify_plan_published(drafts), "plan_published")

    dashboard = _build_office_dashboard(tournament_id)
    return _json_no_cache({
        "published": published,
        "schedule": dashboard["schedule"],
        "dashboard": dashboard,
    })


@blueprint.route('/<int:slot>/quick-info', methods=['GET'])
def office_quick_info_get(slot: int):
    """Return the quick info banner draft for the authenticated office."""
    return _json_no_cache({"quick_info": get_tournament_quick_info(g.office_tournament_id)})


@blueprint.route('/<int:slot>/quick-info', methods=['PUT'])
def office_quick_info_save(slot: int):
    """Publish or hide the quick info banner on the public live site."""
    data = request.get_json(silent=True) or {}
    quick_info = save_tournament_quick_info(
        g.office_tournament_id,
        str(data.get('message') or ''),
        active=_normalize_bool(data.get('active', True)),
    )
    return _json_no_cache({"quick_info": quick_info})


@blueprint.route('/<int:slot>/court-streams', methods=['GET'])
def office_court_streams_get(slot: int):
    """Return the day × court stream URL grid for the authenticated office."""
    return _json_no_cache({"court_streams": get_tournament_court_streams(g.office_tournament_id)})


@blueprint.route('/<int:slot>/court-streams', methods=['PUT'])
def office_court_streams_save(slot: int):
    """Save YouTube / stream URLs per tournament day and court."""
    data = request.get_json(silent=True) or {}
    try:
        court_streams = save_tournament_court_streams(g.office_tournament_id, data)
    except StreamUrlError as exc:
        return _json_no_cache({"error": "invalid_url", "cells": exc.cells}, 400)
    return _json_no_cache({"court_streams": court_streams})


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


@blueprint.route('/<int:slot>/schedule/unassigned', methods=['DELETE'])
def office_schedule_delete_unassigned(slot: int):
    """Delete all unassigned schedule entries (no court or time), optionally for one day."""
    tournament_id = g.office_tournament_id
    day_date = (request.args.get('day_date') or '').strip() or None
    deleted = delete_unassigned_schedule_entries(tournament_id, day_date=day_date)
    dashboard = _build_office_dashboard(tournament_id)
    return _json_no_cache({
        "deleted": deleted,
        "schedule": dashboard["schedule"],
        "dashboard": dashboard,
    })


@blueprint.route('/<int:slot>/schedule/clear-day', methods=['POST'])
def office_schedule_clear_day(slot: int):
    """Move one day's matches back to the unassigned pool; played and live ones stay."""
    tournament_id = g.office_tournament_id
    data = request.get_json(silent=True) or {}
    day_date = str(data.get('day_date') or '').strip()
    if not day_date:
        return jsonify({"error": "day_date is required"}), 400
    result = clear_schedule_day(tournament_id, day_date)
    dashboard = _build_office_dashboard(tournament_id)
    return _json_no_cache({
        **result,
        "schedule": dashboard["schedule"],
        "dashboard": dashboard,
    })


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
