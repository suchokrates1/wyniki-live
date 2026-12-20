"""Office knockout formats and finished match results."""
from __future__ import annotations

from flask import g, jsonify, request

from ..services import office_knockout as knockout
from ..utils import json_no_cache as _json_no_cache


def office_group_match(slot: int):
    """Create a finished group-stage result from the standalone office module."""
    outcome = knockout.create_group_match(g.office_tournament_id, request.get_json(silent=True) or {})
    if outcome[0] == "error":
        return jsonify({"error": outcome[1]}), outcome[2]
    return _json_no_cache(outcome[1], outcome[2])


def office_knockout_formats(slot: int):
    """Knockout format, allowed formats and a draw preview for every category."""
    return _json_no_cache(knockout.knockout_formats_payload(g.office_tournament_id))


def office_knockout_format_preview(slot: int):
    """Preview an unsaved format for one category."""
    data = request.get_json(silent=True) or {}
    category_id = str(data.get('category_id') or '')
    outcome = knockout.preview_knockout_format(g.office_tournament_id, category_id, data.get('config') or {})
    if outcome[0] == "error":
        return jsonify({"error": outcome[1]}), outcome[2]
    return _json_no_cache(outcome[1])


def office_save_knockout_format(slot: int, category_id: int):
    """Save (and confirm) a category's knockout format; rebuilds its draw when it changed."""
    outcome = knockout.save_category_knockout_format(
        g.office_tournament_id, category_id, (request.get_json(silent=True) or {}).get('config') or {},
    )
    if outcome[0] == "error":
        return jsonify({"error": outcome[1]}), outcome[2]
    return _json_no_cache(outcome[1])


def office_confirm_all_knockout_formats(slot: int):
    """Confirm the current format of every category."""
    return _json_no_cache(knockout.confirm_all_formats(g.office_tournament_id))


def office_knockout_swap(slot: int):
    """Swap two players between knockout slots of one category before they have played."""
    data = request.get_json(silent=True) or {}
    outcome = knockout.swap_players(g.office_tournament_id, data.get('first') or {}, data.get('second') or {})
    if outcome[0] == "error":
        return jsonify({"error": outcome[1]}), outcome[2]
    return _json_no_cache(outcome[1])


def office_knockout_match(slot: int):
    """Create a finished knockout result from the standalone office module."""
    outcome = knockout.create_knockout_match(g.office_tournament_id, request.get_json(silent=True) or {})
    if outcome[0] == "error":
        return jsonify({"error": outcome[1]}), outcome[2]
    return _json_no_cache(outcome[1], outcome[2])


def office_update_match(slot: int, match_id: int):
    """Edit an existing office match result from the standalone office module."""
    outcome = knockout.update_match(g.office_tournament_id, match_id, request.get_json(silent=True) or {})
    if outcome[0] == "workflow":
        return outcome[1].response()
    if outcome[0] == "error":
        return jsonify({"error": outcome[1]}), outcome[2]
    return _json_no_cache(outcome[1])
