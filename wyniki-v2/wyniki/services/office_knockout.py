"""Office knockout formats, slot swaps, and finished match results."""
from __future__ import annotations

from ..database import (
    confirm_all_knockout_formats,
    knockout_format_overview,
    save_knockout_format,
    swap_knockout_players,
)
from .office_dashboard import _build_office_dashboard
from .office_result_create import _create_office_group_match, _create_office_knockout_match
from .office_values import OfficeWorkflowError
from .office_result_edit import _update_office_match


def knockout_formats_payload(tournament_id: int) -> dict:
    return {"categories": knockout_format_overview(tournament_id)}


def preview_knockout_format(tournament_id: int, category_id: str, config):
    """Return ``("error", message, status)`` or ``("ok", body)``."""
    overview = knockout_format_overview(tournament_id, drafts={category_id: config or {}})
    category = next((item for item in overview if str(item['category_id']) == category_id), None)
    if category is None:
        return ("error", "category_not_found", 404)
    return ("ok", {"category": category})


def save_category_knockout_format(tournament_id: int, category_id: int, config):
    """Return ``("error", message, status)`` or ``("ok", body)``."""
    result = save_knockout_format(tournament_id, category_id, config or {})
    if result.get('error') == 'category_not_found':
        return ("error", "category_not_found", 404)
    if result.get('error') == 'locked':
        return ("error", "locked", 409)
    if result.get('error') == 'groups_started':
        return ("error", "groups_started", 409)
    return ("ok", {
        "categories": knockout_format_overview(tournament_id),
        "rebuilt": result.get("rebuilt", False),
        "dashboard": _build_office_dashboard(tournament_id),
    })


def confirm_all_formats(tournament_id: int) -> dict:
    confirm_all_knockout_formats(tournament_id)
    return {
        "categories": knockout_format_overview(tournament_id),
        "dashboard": _build_office_dashboard(tournament_id),
    }


def swap_players(tournament_id: int, first, second):
    """Return ``("error", message, status)`` or ``("ok", body)``."""
    problem = swap_knockout_players(tournament_id, first or {}, second or {})
    if problem:
        status = 404 if problem == 'slot_not_found' else 409
        return ("error", problem, status)
    return ("ok", {"message": "Players swapped", "dashboard": _build_office_dashboard(tournament_id)})


def create_group_match(tournament_id: int, data: dict):
    """Return ``("error", message, status)`` or ``("ok", payload, status)``."""
    try:
        payload, status = _create_office_group_match(tournament_id, data)
    except OfficeWorkflowError as exc:
        return ("error", str(exc), exc.status_code)
    return ("ok", payload, status)


def create_knockout_match(tournament_id: int, data: dict):
    """Return ``("error", message, status)`` or ``("ok", payload, status)``."""
    try:
        payload, status = _create_office_knockout_match(tournament_id, data)
    except OfficeWorkflowError as exc:
        return ("error", str(exc), exc.status_code)
    return ("ok", payload, status)


def update_match(tournament_id: int, match_id: int, data: dict):
    """Return ``("workflow", exc)``, ``("error", message, status)``, or ``("ok", payload)``.

    A workflow error keeps its own response, including any extra JSON keys.
    """
    try:
        payload = _update_office_match(tournament_id, match_id, data)
    except OfficeWorkflowError as exc:
        return ("workflow", exc)
    except ValueError as exc:
        return ("error", str(exc), 400)
    return ("ok", payload)
