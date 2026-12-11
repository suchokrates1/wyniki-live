"""Each tournament's own clock: its time zone, its "today" and its wall-clock time.

Schedule times, stream days and "is it running" are the venue's wall clock, not the
server's. The server runs in Europe/Warsaw, so a tournament abroad used to start its
day at Polish midnight and read its fixtures in Polish time. Everything that asks
"what day / what time is it for this tournament" asks here, and nothing in tournament
code reads date.today(), datetime.now() without a zone, or SQLite's 'localtime'.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import UTC, date, datetime, timedelta, tzinfo
from functools import lru_cache
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .connection import db_conn

DEFAULT_ZONE = "Europe/Warsaw"

# What the settings offer. Any other valid IANA name is accepted and kept as well.
ZONE_CHOICES: tuple[str, ...] = (
    "Europe/Warsaw", "Europe/Vilnius", "Europe/Riga", "Europe/Tallinn", "Europe/Helsinki",
    "Europe/Kyiv", "Europe/Bucharest", "Europe/Sofia", "Europe/Athens", "Europe/Istanbul",
    "Europe/Berlin", "Europe/Prague", "Europe/Bratislava", "Europe/Vienna", "Europe/Budapest",
    "Europe/Zagreb", "Europe/Belgrade", "Europe/Rome", "Europe/Paris", "Europe/Brussels",
    "Europe/Amsterdam", "Europe/Copenhagen", "Europe/Stockholm", "Europe/Oslo", "Europe/Zurich",
    "Europe/Madrid", "Europe/Lisbon", "Europe/London", "Europe/Dublin", "Atlantic/Canary",
    "America/New_York", "America/Chicago", "America/Los_Angeles", "America/Sao_Paulo",
    "Asia/Tokyo", "Asia/Shanghai", "Asia/Kolkata", "Asia/Dubai",
    "Australia/Perth", "Australia/Sydney", "Pacific/Auckland", "Africa/Johannesburg",
)


@lru_cache(maxsize=64)
def _zone(name: str) -> ZoneInfo | None:
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return None


def zone_name(value: object) -> str:
    """A valid IANA zone name; anything else becomes the default."""
    name = str(value or "").strip()
    return name if name and _zone(name) else DEFAULT_ZONE


def zone(value: object) -> ZoneInfo:
    found = _zone(zone_name(value))
    assert found is not None  # the default always exists
    return found


def _now(now: datetime | None) -> datetime:
    if now is None:
        return datetime.now(UTC)
    return now if now.tzinfo else now.replace(tzinfo=UTC)


def today_in(tz: tzinfo, now: datetime | None = None) -> str:
    return _now(now).astimezone(tz).date().isoformat()


def wall_clock_in(tz: tzinfo, now: datetime | None = None) -> datetime:
    """The venue's time on the wall, without a zone, the way the schedule stores times."""
    return _now(now).astimezone(tz).replace(tzinfo=None)


def zones_by_tournament() -> dict[int, ZoneInfo]:
    with db_conn() as conn:
        rows = conn.execute("SELECT id, timezone FROM tournaments").fetchall()
    return {int(row[0]): zone(row[1]) for row in rows}


def tournament_zone(tournament_id: int | None) -> ZoneInfo:
    if not tournament_id:
        return zone(None)
    with db_conn() as conn:
        row = conn.execute("SELECT timezone FROM tournaments WHERE id = ?", (int(tournament_id),)).fetchone()
    return zone(row[0] if row else None)


def today_for(tournament_id: int | None, now: datetime | None = None) -> str:
    return today_in(tournament_zone(tournament_id), now)


def wall_clock_for(tournament_id: int | None, now: datetime | None = None) -> datetime:
    return wall_clock_in(tournament_zone(tournament_id), now)


# --------------------------------------------------------------------------
# Which tournament is "the active one"
# --------------------------------------------------------------------------

def _day(value: Any) -> date | None:
    try:
        return date.fromisoformat(str(value or "").strip()[:10])
    except ValueError:
        return None


def tournament_result_window_closed(tournament_id: int, now: datetime | None = None) -> bool:
    """The end date is more than the public result week before today.

    Today is this tournament's own calendar, the same one the homepage uses for
    that week (``PUBLIC_RESULT_GRACE_DAYS``). No end date leaves the window open.
    """
    from .tournaments import PUBLIC_RESULT_GRACE_DAYS

    with db_conn() as conn:
        row = conn.execute("SELECT end_date FROM tournaments WHERE id = ?", (int(tournament_id),)).fetchone()
    if row is None:
        return False
    end = _day(row["end_date"])
    if end is None:
        return False
    today = date.fromisoformat(today_for(int(tournament_id), now))
    return today > end + timedelta(days=PUBLIC_RESULT_GRACE_DAYS)


def _running(row: Mapping[str, Any], today: date) -> bool:
    start, end = _day(row.get("start_date")), _day(row.get("end_date"))
    return start is not None and start <= today and (end is None or today <= end)


def pick_active(rows: Iterable[Mapping[str, Any]], *, public_only: bool, grace_days: int,
                now: datetime | None = None) -> Mapping[str, Any] | None:
    """The tournament to show among the active ones.

    One whose dates include today in its own zone comes first, the newest start next.
    The public page also keeps a finished one for `grace_days` after its final, unless
    another is running, and prefers the newest end date.
    """
    ranked = []
    for row in rows:
        today = date.fromisoformat(today_in(zone(row.get("timezone")), now))
        end = _day(row.get("end_date"))
        if _running(row, today):
            rank = 0
        elif public_only and end is not None and end < today <= end + timedelta(days=grace_days):
            rank = 1
        else:
            rank = 2 if public_only else 1
        newest = str((row.get("end_date") or row.get("start_date")) if public_only else row.get("start_date") or "")
        ranked.append((rank, newest, int(row.get("id") or 0), row))
    if not ranked:
        return None
    # rank ascending, then the newest date and the highest id first
    ranked.sort(key=lambda item: (item[1], item[2]), reverse=True)
    ranked.sort(key=lambda item: item[0])
    return ranked[0][3]
