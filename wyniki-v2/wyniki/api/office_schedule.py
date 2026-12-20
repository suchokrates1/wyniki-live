"""Office schedule, notes, publish, unassigned, clear-day, quick info, and court streams."""
from __future__ import annotations

from flask import g, jsonify, request

from ..services import office_schedule as schedule
from ..utils import json_no_cache as _json_no_cache


def office_schedule(slot: int):
    """Return schedule entries for one authenticated office slot (pure read)."""
    return _json_no_cache(schedule.schedule_payload(g.office_tournament_id))


def office_schedule_save(slot: int):
    """Create or update manual schedule entries from the office workflow."""
    data = request.get_json(silent=True) or {}
    raw = data.get('entries')
    raw_entries = raw if isinstance(raw, list) else [data]
    outcome = schedule.save_schedule_entries(g.office_tournament_id, raw_entries)
    if outcome[0] == "error":
        return jsonify({"error": outcome[1]}), outcome[2]
    return _json_no_cache(outcome[1])


def office_schedule_generate(slot: int):
    """Create missing schedule entries from groups and knockout slots."""
    data = request.get_json(silent=True) or {}
    return _json_no_cache(schedule.generate_schedule(g.office_tournament_id, data.get('day_date') or None))


def office_schedule_generate_rematch(slot: int):
    """Add a second group-stage round robin for selected bracket groups."""
    data = request.get_json(silent=True) or {}
    group_ids = data.get('group_ids') or []
    if not isinstance(group_ids, list) or not group_ids:
        return jsonify({"error": "group_ids required"}), 400
    outcome = schedule.generate_rematch(
        g.office_tournament_id, group_ids, data.get('day_date') or None,
    )
    if outcome[0] == "error_body":
        return jsonify(outcome[1]), 400
    return _json_no_cache(outcome[1])


def _schedule_notes_fields():
    data = request.get_json(silent=True) or {}
    raw_filters = data.get('filters')
    filters = raw_filters if isinstance(raw_filters, dict) else {}
    return filters, str(data.get('text') or ''), str(data.get('mode') or 'replace')


def office_schedule_notes_preview(slot: int):
    """Which matches a bulk note would touch, and how."""
    filters, text, mode = _schedule_notes_fields()
    outcome = schedule.apply_notes(g.office_tournament_id, filters, text, mode, apply=False)
    if outcome[0] == "error":
        return jsonify({"error": outcome[1]}), outcome[2]
    return _json_no_cache(outcome[1])


def office_schedule_notes_apply(slot: int):
    """Write (replace, append or clear) the public note of every matching match."""
    filters, text, mode = _schedule_notes_fields()
    outcome = schedule.apply_notes_and_dashboard(g.office_tournament_id, filters, text, mode)
    if outcome[0] == "error":
        return jsonify({"error": outcome[1]}), outcome[2]
    return _json_no_cache(outcome[1])


def office_schedule_update(slot: int, schedule_id: int):
    """Update date, time, court, status or notes for one schedule entry."""
    outcome = schedule.update_schedule_entry(
        g.office_tournament_id, schedule_id, request.get_json(silent=True) or {},
    )
    if outcome[0] == "error":
        return jsonify({"error": outcome[1]}), outcome[2]
    return _json_no_cache(outcome[1])


def office_schedule_delete(slot: int, schedule_id: int):
    """Delete one schedule entry from the office workflow."""
    outcome = schedule.delete_schedule_entry(g.office_tournament_id, schedule_id)
    if outcome[0] == "error":
        return jsonify({"error": outcome[1]}), outcome[2]
    return _json_no_cache(outcome[1])


def office_schedule_publish(slot: int):
    """Promote all draft schedule entries to published (planned)."""
    data = request.get_json(silent=True) or {}
    day_date = (data.get('day_date') or '').strip() or None
    return _json_no_cache(schedule.publish_schedule(g.office_tournament_id, day_date))


def office_quick_info_get(slot: int):
    """Return the quick info banner draft for the authenticated office."""
    return _json_no_cache(schedule.quick_info_payload(g.office_tournament_id))


def office_quick_info_save(slot: int):
    """Publish or hide the quick info banner on the public live site."""
    data = request.get_json(silent=True) or {}
    return _json_no_cache(schedule.save_quick_info(
        g.office_tournament_id, str(data.get('message') or ''), data.get('active', True),
    ))


def office_court_streams_get(slot: int):
    """Return the day × court stream URL grid for the authenticated office."""
    return _json_no_cache(schedule.court_streams_payload(g.office_tournament_id))


def office_court_streams_save(slot: int):
    """Save YouTube / stream URLs per tournament day and court."""
    data = request.get_json(silent=True) or {}
    outcome = schedule.save_court_streams(g.office_tournament_id, data)
    if outcome[0] == "error_body":
        return _json_no_cache(outcome[1], outcome[2])
    return _json_no_cache(outcome[1])


def office_schedule_delete_unassigned(slot: int):
    """Delete all unassigned schedule entries (no court or time), optionally for one day."""
    day_date = (request.args.get('day_date') or '').strip() or None
    return _json_no_cache(schedule.delete_unassigned(g.office_tournament_id, day_date))


def office_schedule_clear_day(slot: int):
    """Move one day's matches back to the unassigned pool; played and live ones stay."""
    data = request.get_json(silent=True) or {}
    day_date = str(data.get('day_date') or '').strip()
    if not day_date:
        return jsonify({"error": "day_date is required"}), 400
    return _json_no_cache(schedule.clear_day(g.office_tournament_id, day_date))
