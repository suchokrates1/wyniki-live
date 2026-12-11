"""Tablet end time and match clock, accepted only inside a sane window.

`finished_at` becomes `ended_at` when the device clock sits between the match
start and a short skew past now, and is not older than 14 days. Anything else
is ignored and the caller keeps today's arrival time. `duration_seconds` is
kept only when `plausible_duration` would show it in court history.
"""
from __future__ import annotations

from datetime import datetime, timedelta, UTC
from typing import Any

from .match_result import plausible_duration

_FUTURE = timedelta(minutes=2)
_AGE = timedelta(days=14)


def device_timestamp(value: Any) -> datetime | None:
    """ISO 8601 with a numeric offset, as UTC. Naive or broken text is refused."""
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text or not _has_offset(text):
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(UTC)


def accepted_ended_at(ended_at: Any, started_at: Any, now: datetime | None = None) -> str | None:
    """The device end, when `started_at <= ended_at <= now + 2 min` and it is within 14 days.

    The return value is that instant as UTC ISO 8601. None means the arrival time stands.
    """
    ended = device_timestamp(ended_at)
    started = _started(started_at)
    if ended is None or started is None or ended < started:
        return None
    moment = _utc(now)
    if ended < moment - _AGE or ended > moment + _FUTURE:
        return None
    return ended.isoformat()


def accepted_duration_seconds(value: Any) -> int | None:
    """The match clock when it is a positive int `plausible_duration` will keep.

    A bool is an int in Python and is not a clock. A float or a numeric string is
    not the integer the tablet sends. The 4-hour ceiling is `plausible_duration`'s.
    """
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return plausible_duration(value)


def apply_tablet_finish_clock(match: Any, data: dict | None, *, now: datetime | None = None) -> bool:
    """Keep the earlier end. The upload time must not outlive the tablet's clock.

    An accepted `ended_at` fills a null `finished_at`, and replaces a stored end
    only when it is earlier. A later device end is ignored. An accepted duration
    is stored when the match has none, or when the end was just replaced.
    """
    payload = data or {}
    ended = accepted_ended_at(payload.get("ended_at"), getattr(match, "started_at", None), now)
    changed = False
    replaced = False
    if ended:
        current = getattr(match, "finished_at", None)
        stored = _started(current) if current else None
        incoming = device_timestamp(ended)
        if not current or (stored is not None and incoming is not None and incoming < stored):
            match.finished_at = ended
            replaced = True
            changed = True
    duration = accepted_duration_seconds(payload.get("duration_seconds"))
    if duration is not None and (replaced or not getattr(match, "duration_seconds", None)):
        if match.duration_seconds != duration:
            match.duration_seconds = duration
            changed = True
    return changed


def _has_offset(text: str) -> bool:
    if text.endswith("Z"):
        return True
    return len(text) >= 6 and text[-6] in "+-" and text[-3] == ":"


def _utc(now: datetime | None) -> datetime:
    moment = now or datetime.now(UTC)
    if moment.tzinfo is None:
        return moment.replace(tzinfo=UTC)
    return moment.astimezone(UTC)


def _started(value: Any) -> datetime | None:
    """Match.started_at, including rows stored without an offset (taken as UTC)."""
    parsed = device_timestamp(value)
    if parsed is not None:
        return parsed
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        naive = datetime.fromisoformat(value.strip())
    except ValueError:
        return None
    if naive.tzinfo is None:
        naive = naive.replace(tzinfo=UTC)
    return naive.astimezone(UTC)
