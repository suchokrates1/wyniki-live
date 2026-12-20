"""Office auto-scheduler routes."""
from __future__ import annotations

from flask import g, jsonify, request

from ..services import office_autoschedule as autoschedule
from ..services.office_workflow import _normalize_int
from ..utils import json_no_cache as _json_no_cache


def office_autoschedule_config(slot: int):
    """Return auto-scheduler config plus available courts and detected category bands."""
    return _json_no_cache(autoschedule.autoschedule_config_payload(g.office_tournament_id))


def office_autoschedule_config_save(slot: int):
    """Persist auto-scheduler config (court mapping, slot minutes, start time, rest)."""
    data = request.get_json(silent=True) or {}
    return _json_no_cache(autoschedule.save_autoschedule_config(g.office_tournament_id, data))


def office_autoschedule_generate(slot: int):
    """Build a non-persisted auto-placement proposal to review on the board."""
    data = request.get_json(silent=True) or {}
    return _json_no_cache(autoschedule.generate_proposal(g.office_tournament_id, data))


def office_autoschedule_apply(slot: int):
    """Persist a reviewed set of placements to the schedule."""
    data = request.get_json(silent=True) or {}
    placements = data.get('placements')
    if not isinstance(placements, list) or not placements:
        return jsonify({"error": "No placements provided"}), 400
    return _json_no_cache(autoschedule.apply_placements(g.office_tournament_id, placements))


def office_autoschedule_move(slot: int):
    """Move one match to a court/time. Other matches keep their times."""
    data = request.get_json(silent=True) or {}
    schedule_id = _normalize_int(data.get('schedule_id'), 0)
    if not schedule_id:
        return jsonify({"error": "schedule_id is required"}), 400
    return _json_no_cache(autoschedule.move_match(
        g.office_tournament_id,
        schedule_id,
        court_id=str(data.get('court_id') or ''),
        scheduled_time=(data.get('scheduled_time') or None),
        day_date=(data.get('day_date') or None),
    ))


def office_autoschedule_unassign(slot: int):
    """Return a match to the unassigned pool (clear court and time)."""
    data = request.get_json(silent=True) or {}
    schedule_id = _normalize_int(data.get('schedule_id'), 0)
    if not schedule_id:
        return jsonify({"error": "schedule_id is required"}), 400
    return _json_no_cache(autoschedule.unassign_match(
        g.office_tournament_id,
        schedule_id,
        data.get('day_date') or None,
    ))
