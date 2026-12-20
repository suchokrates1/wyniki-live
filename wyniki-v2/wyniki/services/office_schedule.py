"""Office timetable writes: generate, notes, publish, unassigned, clear-day, banners, streams."""
from __future__ import annotations

import structlog

from ..database import (
    StreamUrlError,
    apply_schedule_notes,
    clear_removed_fixtures,
    clear_schedule_day,
    delete_tournament_schedule_entry,
    delete_unassigned_schedule_entries,
    ensure_group_schedule_entries,
    fetch_tournament_schedule,
    get_tournament_court_streams,
    get_tournament_quick_info,
    publish_tournament_schedule,
    save_tournament_court_streams,
    save_tournament_quick_info,
    seed_knockout_rematch_for_groups,
    seed_provisional_knockout_from_groups,
    update_tournament_schedule_entry,
    upsert_tournament_schedule_entries,
)
from ..database.errors import StorageError
from . import schedule_notifications
from .office_dashboard import _build_office_dashboard
from .office_values import _normalize_bool

logger = structlog.get_logger()


def _notify_quietly(send, kind: str) -> None:
    """Run a push send without letting it touch the office's own response."""
    try:
        send()
    except Exception as exc:  # noqa: BLE001
        logger.warning("schedule_notification_failed", kind=kind, error=str(exc))


def schedule_payload(tournament_id: int) -> dict:
    return {"schedule": fetch_tournament_schedule(tournament_id)}


def save_schedule_entries(tournament_id: int, raw_entries):
    """Return ``("error", message, status)`` or ``("ok", body)``."""
    try:
        schedule = upsert_tournament_schedule_entries(tournament_id, raw_entries)
    except ValueError as exc:
        return ("error", str(exc), 400)
    return ("ok", {
        "schedule": schedule,
        "dashboard": _build_office_dashboard(tournament_id, schedule=schedule),
    })


def generate_schedule(tournament_id: int, day_date) -> dict:
    clear_removed_fixtures(tournament_id)
    ensure_group_schedule_entries(tournament_id)
    seed_provisional_knockout_from_groups(
        tournament_id,
        schedule_day=day_date,
    )
    dashboard = _build_office_dashboard(tournament_id)
    return {"schedule": dashboard["schedule"], "dashboard": dashboard}


def generate_rematch(tournament_id: int, group_ids: list, day_date):
    """Return ``("error_body", result)`` or ``("ok", body)``. ``int(group_id)`` may raise."""
    result = seed_knockout_rematch_for_groups(
        tournament_id,
        [int(group_id) for group_id in group_ids if group_id],
        schedule_day=day_date,
    )
    if result.get("error"):
        return ("error_body", result)
    dashboard = _build_office_dashboard(tournament_id)
    return ("ok", {
        "result": result,
        "schedule": dashboard["schedule"],
        "dashboard": dashboard,
    })


def apply_notes(tournament_id: int, filters: dict, text: str, mode: str, *, apply: bool):
    """Return ``("error", message, status)`` or ``("ok", result)``."""
    result = apply_schedule_notes(
        tournament_id,
        filters,
        text=text,
        mode=mode,
        apply=apply,
    )
    if result.get('error'):
        return ("error", result['error'], 400)
    return ("ok", result)


def apply_notes_and_dashboard(tournament_id: int, filters: dict, text: str, mode: str):
    outcome = apply_notes(tournament_id, filters, text, mode, apply=True)
    if outcome[0] == "error":
        return outcome
    result = outcome[1]
    dashboard = _build_office_dashboard(tournament_id)
    return ("ok", {
        **result,
        "schedule": dashboard["schedule"],
        "dashboard": dashboard,
    })


def update_schedule_entry(tournament_id: int, schedule_id: int, data: dict):
    """Return ``("error", message, status)`` or ``("ok", body)``.

    The previous row is read before the write, then a fixture-changed push
    runs only when that row existed. A failing push does not change the reply.
    """
    before = next(
        (e for e in fetch_tournament_schedule(tournament_id) if int(e.get('id') or 0) == schedule_id),
        None,
    )
    try:
        entry = update_tournament_schedule_entry(tournament_id, schedule_id, data)
    except StorageError:
        return ("error", "Schedule save failed", 500)
    if not entry:
        return ("error", "Schedule entry not found", 404)
    if before:
        _notify_quietly(lambda: schedule_notifications.notify_fixture_changed(before, entry), "fixture_changed")
    dashboard = _build_office_dashboard(tournament_id)
    return ("ok", {
        "schedule_entry": entry,
        "schedule": dashboard["schedule"],
        "dashboard": dashboard,
    })


def delete_schedule_entry(tournament_id: int, schedule_id: int):
    """Return ``("error", message, status)`` or ``("ok", body)``."""
    try:
        deleted = delete_tournament_schedule_entry(tournament_id, schedule_id)
    except StorageError:
        return ("error", "Schedule save failed", 500)
    if not deleted:
        return ("error", "Schedule entry not found", 404)
    dashboard = _build_office_dashboard(tournament_id)
    return ("ok", {
        "schedule": dashboard["schedule"],
        "dashboard": dashboard,
    })


def publish_schedule(tournament_id: int, day_date) -> dict:
    drafts = [
        entry for entry in fetch_tournament_schedule(tournament_id)
        if str(entry.get('status') or '') == 'draft'
        and (not day_date or str(entry.get('day_date') or '') == day_date)
    ]
    published = publish_tournament_schedule(tournament_id, day_date)
    if published:
        _notify_quietly(lambda: schedule_notifications.notify_plan_published(drafts), "plan_published")
    dashboard = _build_office_dashboard(tournament_id)
    return {
        "published": published,
        "schedule": dashboard["schedule"],
        "dashboard": dashboard,
    }


def quick_info_payload(tournament_id: int) -> dict:
    return {"quick_info": get_tournament_quick_info(tournament_id)}


def save_quick_info(tournament_id: int, message: str, active) -> dict:
    quick_info = save_tournament_quick_info(
        tournament_id,
        message,
        active=_normalize_bool(active),
    )
    return {"quick_info": quick_info}


def court_streams_payload(tournament_id: int) -> dict:
    return {"court_streams": get_tournament_court_streams(tournament_id)}


def save_court_streams(tournament_id: int, data: dict):
    """Return ``("error_body", body, status)`` or ``("ok", body)``."""
    try:
        court_streams = save_tournament_court_streams(tournament_id, data)
    except StreamUrlError as exc:
        return ("error_body", {"error": "invalid_url", "cells": exc.cells}, 400)
    return ("ok", {"court_streams": court_streams})


def delete_unassigned(tournament_id: int, day_date) -> dict:
    deleted = delete_unassigned_schedule_entries(tournament_id, day_date=day_date)
    dashboard = _build_office_dashboard(tournament_id)
    return {
        "deleted": deleted,
        "schedule": dashboard["schedule"],
        "dashboard": dashboard,
    }


def clear_day(tournament_id: int, day_date) -> dict:
    result = clear_schedule_day(tournament_id, day_date)
    dashboard = _build_office_dashboard(tournament_id)
    return {
        **result,
        "schedule": dashboard["schedule"],
        "dashboard": dashboard,
    }
