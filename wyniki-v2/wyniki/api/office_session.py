"""Office access: tournament list, slot meta, login, session cookie, stream, dashboard."""
from __future__ import annotations

import json
import queue

from flask import Response, g, jsonify, request, stream_with_context

from ..services import office_session as office_session_service
from ..services.api_auth import (
    issue_office_token,
    office_session_max_age_seconds,
    office_stream_cookie_name,
)
from ..services.office_event_broker import office_event_broker
from ..utils import json_no_cache as _json_no_cache


def set_office_stream_cookie(response, slot: int, tournament_id: int):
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


def office_tournament_list():
    """Tournaments the office can open, with the slot each one uses today (before login)."""
    return _json_no_cache(office_session_service.list_office_tournaments())


def office_session_cookie(slot: int):
    """Re-issue the event-stream cookie after the tournament moved to another slot."""
    response = _json_no_cache(office_session_service.office_session_payload(g.office_tournament, slot))
    return set_office_stream_cookie(response, slot, g.office_tournament_id)


def office_slot_meta(slot: int):
    """Return public metadata for one office slot before login."""
    tournament = office_session_service.resolve_office_tournament_slot(slot)
    if tournament is None:
        return jsonify({"error": "Office slot not found"}), 404
    return _json_no_cache(office_session_service.office_slot_meta_payload(tournament, slot))


def office_auth(slot: int):
    """Authenticate access to one office slot."""
    tournament = office_session_service.resolve_office_tournament_slot(slot)
    if tournament is None:
        return jsonify({"error": "Office slot not found"}), 404
    outcome = office_session_service.authenticate_office(
        slot, tournament, lambda: request.get_json(silent=True) or {},
    )
    if outcome[0] == "throttle":
        return outcome[1]
    if outcome[0] == "error":
        return jsonify({"error": outcome[1]}), outcome[2]
    tournament_id = int(tournament['id'])
    response = _json_no_cache(outcome[1])
    return set_office_stream_cookie(response, slot, tournament_id)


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


def office_dashboard(slot: int):
    """Return office dashboard for one office slot (pure read)."""
    tournament_id = g.office_tournament_id
    return set_office_stream_cookie(
        _json_no_cache(office_session_service.office_dashboard_payload(tournament_id)),
        slot,
        tournament_id,
    )
