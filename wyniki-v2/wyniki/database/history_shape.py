"""Duration and display names for a finished match on the history page."""
from datetime import UTC, datetime
from typing import Any

from ..services.match_result import plausible_duration


def _seconds_between(start: Any, end: Any) -> int | None:
    try:
        started = datetime.fromisoformat(str(start).replace("Z", "+00:00"))
        ended = datetime.fromisoformat(str(end).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if started.tzinfo is None:
        started = started.replace(tzinfo=UTC)
    if ended.tzinfo is None:
        ended = ended.replace(tzinfo=UTC)
    return int((ended - started).total_seconds())


def _history_timing(stored_seconds: Any, tablet_seconds: Any, started_at: Any,
                    created_at: Any, ended_ts: Any) -> tuple[int, str | None]:
    """Duration and start of a finished match, from the most trustworthy source.

    The umpire's own clock (match statistics) wins. The stored value came from the
    overlay clock, which before September 2026 kept running between matches, so it is
    only used when plausible. The start is the tablet's start time; without it, the end
    minus the umpire's duration beats the row's creation time, which lags the first ball.
    """
    tablet = plausible_duration(tablet_seconds)
    duration = tablet or plausible_duration(stored_seconds)
    if duration is None and started_at:
        duration = plausible_duration(_seconds_between(started_at, ended_ts))
    start = started_at
    if not start and tablet and ended_ts:
        try:
            ended = datetime.fromisoformat(str(ended_ts).replace("Z", "+00:00"))
            if ended.tzinfo is None:
                ended = ended.replace(tzinfo=UTC)
            derived = datetime.fromtimestamp(ended.timestamp() - tablet, tz=UTC).isoformat()
            # A backfilled end time moves the derived start past the row's creation: distrust it.
            lead = _seconds_between(derived, created_at) if created_at else None
            if lead is not None and 0 <= lead <= 1800:
                start = derived
        except (TypeError, ValueError):
            start = None
    return duration or 0, start or created_at


def _resolve_name(raw: str | None, lookup: dict[str, str]) -> str:
    """Try to resolve a surname or 'X / Y' doubles pair to full names."""
    if not raw or raw == "-":
        return raw or "-"
    # Doubles format: "Surname1 / Surname2"
    if " / " in raw:
        parts = [lookup.get(p.strip(), p.strip()) for p in raw.split(" / ")]
        return " / ".join(parts)
    return lookup.get(raw.strip(), raw)

