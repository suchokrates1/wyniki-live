"""The court forecast as the public schedule, push notices and the office see it.

`schedule_forecast` holds the pure chain (when each fixture will start); this module
reads the day from the database, caches the result briefly, and applies the display
rules: shown from 15 minutes, rounded to 5, with hysteresis so it does not blink.
The office additionally gets the raw forecast and the duration prediction.
"""

from __future__ import annotations

import threading
import time
from datetime import UTC, datetime, timedelta
from typing import Any

import structlog

from ..database import schedule_forecast as forecast_db
from .schedule_forecast import (
    HIDE_THRESHOLD_MINUTES,
    MAX_SHIFT_MINUTES,
    ROUND_TO_MINUTES,
    SHOW_THRESHOLD_MINUTES,
    forecast_day,
)
from ..database import tournament_time

logger = structlog.get_logger()


# --------------------------------------------------------------------------
# What the public sees
# --------------------------------------------------------------------------

_SHOWN: dict[int, bool] = {}
_SHOWN_LOCK = threading.Lock()


def displayed_shift(schedule_id: int, raw_shift: int | None) -> int | None:
    """The shift to print, or None. Thresholds with hysteresis, rounded to 5."""
    with _SHOWN_LOCK:
        was_shown = _SHOWN.get(schedule_id, False)
        if raw_shift is None or abs(raw_shift) > MAX_SHIFT_MINUTES:
            _SHOWN[schedule_id] = False
            return None
        limit = HIDE_THRESHOLD_MINUTES if was_shown else SHOW_THRESHOLD_MINUTES
        show = abs(raw_shift) >= limit
        _SHOWN[schedule_id] = show
    if not show:
        return None
    rounded = int(ROUND_TO_MINUTES * round(raw_shift / ROUND_TO_MINUTES))
    return rounded or (ROUND_TO_MINUTES if raw_shift > 0 else -ROUND_TO_MINUTES)


def reset_display_state() -> None:
    with _SHOWN_LOCK:
        _SHOWN.clear()
    _DAY_CACHE.clear()


_DAY_CACHE: dict[tuple[int, str], tuple[float, dict[int, dict[str, Any]]]] = {}
# The schedule page, push pass and office all ask; one computation serves them for this long.
_CACHE_SECONDS = 20


def forecast_for(tournament_id: int, day_date: str, now: datetime | None = None,
                 use_cache: bool = True) -> dict[int, dict[str, Any]]:
    """Raw forecast for one tournament day (cached briefly)."""
    key = (int(tournament_id), str(day_date))
    if use_cache and now is None:
        hit = _DAY_CACHE.get(key)
        if hit and time.time() - hit[0] < _CACHE_SECONDS:
            return hit[1]
    now = now or datetime.now(UTC)
    try:
        venue = tournament_time.tournament_zone(tournament_id)
        fixtures = forecast_db.fixtures_for_day(tournament_id, day_date)
        live = forecast_db.live_matches_on_courts(sorted({f["court_id"] for f in fixtures if f.get("court_id")}))
    except Exception as exc:  # noqa: BLE001 - a forecast is never worth an error page
        logger.warning("schedule_forecast_query_failed", error=str(exc), tournament_id=tournament_id)
        return {}

    from . import duration_model

    by_id = {f.get("match_id"): f for f in fixtures if f.get("match_id")}

    def prior(match: dict[str, Any]) -> float | None:
        linked = by_id.get(match.get("id")) or match
        try:
            return duration_model.prior_pace(linked.get("category_name") or linked.get("group_name"))
        except Exception:  # noqa: BLE001
            return None

    result = forecast_day(fixtures, live, now, prior_pace=prior, tz=venue)
    if use_cache:
        _DAY_CACHE[key] = (time.time(), result)
    return result


def today_in_venue(tournament_id: int, now: datetime | None = None) -> str:
    """Today on the tournament's own calendar."""
    return tournament_time.today_for(tournament_id, now)


def public_shifts(tournament_id: int, now: datetime | None = None) -> dict[int, dict[str, Any]]:
    """schedule id -> {"estimated_time": "HH:MM", "time_shift_minutes": int} for today,
    only where the shift is worth showing."""
    forecast = forecast_for(tournament_id, today_in_venue(tournament_id, now), now)
    out = {}
    for sid, item in forecast.items():
        shown = displayed_shift(sid, item["shift"])
        if shown is None:
            continue
        estimated = item["planned"] + timedelta(minutes=shown)
        out[sid] = {
            "estimated_time": estimated.astimezone(item["planned"].tzinfo).strftime("%H:%M"),
            "time_shift_minutes": shown,
        }
    return out


# --------------------------------------------------------------------------
# What the office sees
# --------------------------------------------------------------------------

def annotate_for_office(tournament_id: int, entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Adds, for the office only, how long each fixture is likely to take
    (`predicted_minutes`, from the players' history) and, for today, where the court
    forecast puts its start (`forecast_time`, `forecast_shift`, raw - no threshold)."""
    from . import duration_model

    try:
        predicted = duration_model.predict_fixtures(tournament_id, entries)
    except Exception as exc:  # noqa: BLE001
        logger.warning("office_duration_prediction_failed", error=str(exc), tournament_id=tournament_id)
        predicted = {}
    venue = tournament_time.tournament_zone(tournament_id)
    forecast = forecast_for(tournament_id, today_in_venue(tournament_id))
    for entry in entries:
        sid = int(entry.get("id") or 0)
        if sid in predicted:
            entry["predicted_minutes"] = predicted[sid]
        item = forecast.get(sid)
        if item:
            entry["forecast_time"] = item["estimated"].astimezone(venue).strftime("%H:%M")
            entry["forecast_shift"] = item["shift"]
    return entries


def suggested_slot_minutes_safe() -> dict[str, int]:
    """Per-band slot suggestion for the planner; empty rather than an error."""
    from . import duration_model

    try:
        return duration_model.suggested_slot_minutes()
    except Exception:  # noqa: BLE001 - a hint, never a reason to fail the config
        return {}


def attach_public_shifts(tournament_id: int, entries: list[dict[str, Any]]) -> None:
    """Today's fixtures that will start noticeably earlier or later than planned get
    `estimated_time` and `time_shift_minutes`; the page strikes the planned time through."""
    if not entries:
        return
    try:
        shifts = public_shifts(tournament_id)
    except Exception as exc:  # noqa: BLE001 - the plan is still worth showing without the forecast
        logger.warning("public_schedule_forecast_failed", error=str(exc), tournament_id=tournament_id)
        return
    for entry in entries:
        shift = shifts.get(int(entry.get("id") or 0))
        if shift:
            entry.update(shift)
