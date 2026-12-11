"""When each fixture of the day will really start, from what is happening on court.

The public schedule shows the planned time struck through and, under it, this
estimate with the shift: "14:30 (+30 min)". The rules come from the organisers:

* A shift comes only from the courts, never from a prediction alone. Before
  anything has happened on a court, its fixtures keep their planned times, so the
  first match of the day is never moved in advance (and nobody reads "-30 min" as
  "you will lose quickly").
* Once a match is under way, its live score and pace say when it will end. A fast
  first set pulls the rest of the court forward, a slow one pushes it back.
* Matches follow one another with a short changeover. Tournaments allow starting
  early, so shifts go both ways.
* A player's next match waits for their match on another court.
* Shifts under 15 minutes are noise and are not shown.

Matches that have not started are assumed to take their planned slot (the gap to
the next planned time on the court). A backtest against Jingle Bells and Rakiety
ATNiS showed that using predicted durations instead was no better, and slots keep
the prediction out of what players see. With this chain the next match on a court
starts within a median of about 4 minutes of the estimate, against 24 minutes for
the printed plan.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any
from collections.abc import Callable, Iterable
from zoneinfo import ZoneInfo

from . import match_pace
from .teams import split_team_display_name

# The default only: each tournament has its own zone (database/tournament_time.py) and
# the callers pass it in.
VENUE_TZ = ZoneInfo("Europe/Warsaw")

# Measured median gap between one match ending and the next starting was 8 min;
# 5 gave the smallest error for the next match on the court.
CHANGEOVER_MINUTES = 5
# Shown from this shift on, rounded to ROUND_TO.
SHOW_THRESHOLD_MINUTES = 15
# Once shown, a shift stays until it falls below this - so it does not blink on
# and off every game as the estimate wobbles around 15.
HIDE_THRESHOLD_MINUTES = 10
ROUND_TO_MINUTES = 5
# Beyond this the plan is not being followed through the app at all (matches
# played without the tablet, a court closed): saying "+4 h" would only confuse.
MAX_SHIFT_MINUTES = 180
# Slot used for the last fixture on a court when nothing follows it.
DEFAULT_SLOT_MINUTES = 60
# Weight of the live pace grows with games played: games / (games + this).
LIVE_PACE_PRIOR_GAMES = 3
MIN_LIVE_PACE, MAX_LIVE_PACE = 1.5, 12.0

FINISHED = ("finished", "completed")


def parse_ts(value: Any) -> datetime | None:
    """ISO timestamp from the database; naive ones are UTC (utc_now_iso)."""
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def planned_start(day_date: str, scheduled_time: str, tz=VENUE_TZ) -> datetime | None:
    try:
        naive = datetime.strptime(f"{day_date} {scheduled_time}", "%Y-%m-%d %H:%M")
    except (TypeError, ValueError):
        return None
    return naive.replace(tzinfo=tz)


def side_players(name: Any) -> list[str]:
    """The people on one side: one name, or both partners of a doubles pair."""
    team = split_team_display_name(name)
    if team:
        return [team[0], team[1]]
    text = str(name or "").strip()
    return [text] if text else []


def _json(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    try:
        value = json.loads(raw or "{}")
    except (TypeError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def live_remaining_minutes(match: dict[str, Any], now: datetime, prior_pace: float | None = None) -> float:
    """Minutes the match on court still needs: games left x a pace that starts from
    the category's typical pace and moves to the pace actually being played."""
    live = _json(match.get("live_state"))
    config = _json(match.get("match_config"))
    if not live:
        live = {"g1": match.get("player1_games") or 0, "g2": match.get("player2_games") or 0}
    from .duration_model import games_in

    played = games_in(match.get("sets_history")) + int(live.get("g1") or 0) + int(live.get("g2") or 0)
    prior = float(prior_pace or match_pace.pace_minutes_per_game())
    pace = prior
    started = parse_ts(match.get("started_at")) or parse_ts(match.get("created_at"))
    if started and played > 0:
        elapsed = (now - started).total_seconds() / 60
        if elapsed > 0:
            observed = min(MAX_LIVE_PACE, max(MIN_LIVE_PACE, elapsed / played))
            weight = played / (played + LIVE_PACE_PRIOR_GAMES)
            pace = weight * observed + (1 - weight) * prior
    games_left = match_pace.remaining_games(
        live, config, int(match.get("player1_sets") or 0), int(match.get("player2_sets") or 0)
    )
    return games_left * pace


def _finished_end(fixture: dict[str, Any]) -> datetime | None:
    """When this finished match let the court go.

    A match the referee timed still ends at its start plus that clock. That is
    the end the forecast already used, and it does not come from `match_history`.
    Without that clock the end is `matches.finished_at` (else `updated_at`), the
    same end court history uses. `finished_at` stays put when a correction
    rewrites `match_history.ended_ts` and `matches.updated_at`. A history row
    with no match is not a fixture on today's court, so it is not read.
    """
    started = parse_ts(fixture.get("started_at"))
    duration_ms = int(fixture.get("match_duration_ms") or 0)
    if started and duration_ms > 0:
        return started + timedelta(milliseconds=duration_ms)
    return parse_ts(fixture.get("finished_at")) or parse_ts(fixture.get("match_updated_at"))


def forecast_day(
    fixtures: list[dict[str, Any]],
    live_by_court: dict[str, dict[str, Any]],
    now: datetime,
    *,
    prior_pace: Callable[[dict[str, Any]], float | None] = lambda _f: None,
    tz=VENUE_TZ,
) -> dict[int, dict[str, Any]]:
    """schedule id -> {"planned", "estimated", "shift"} for fixtures not yet started.

    `shift` is raw whole minutes (estimated - planned); display rules are applied
    by `displayed_shift`.
    """
    entries = []
    for f in fixtures:
        start = planned_start(str(f.get("day_date") or ""), str(f.get("scheduled_time") or ""), tz)
        if start and f.get("court_id"):
            entries.append((start, f))
    entries.sort(key=lambda item: (item[0], int(item[1].get("court_display_order") or 9999),
                                   int(item[1].get("sort_order") or 0), int(item[1].get("id") or 0)))

    by_court: dict[str, list[datetime]] = {}
    for start, f in entries:
        by_court.setdefault(f["court_id"], []).append(start)

    def slot_after(court: str, start: datetime) -> float:
        later = [s for s in by_court.get(court, []) if s > start]
        if later:
            return (min(later) - start).total_seconds() / 60
        gaps = [(b - a).total_seconds() / 60 for a, b in zip(by_court[court], by_court[court][1:]) if b > a]
        return min(gaps) if gaps else DEFAULT_SLOT_MINUTES

    court_free: dict[str, datetime] = {}
    court_known: set[str] = set()
    player_free: dict[str, datetime] = {}

    # A match on court counts even if nobody linked it to its fixture.
    linked_live = {f.get("match_id") for _s, f in entries if f.get("match_status") == "in_progress"}
    for court, match in live_by_court.items():
        if match.get("id") in linked_live:
            continue
        end = now + timedelta(minutes=live_remaining_minutes(match, now, prior_pace(match)))
        court_free[court] = end
        court_known.add(court)
        for name in side_players(match.get("player1_name")) + side_players(match.get("player2_name")):
            player_free[name] = max(player_free.get(name, end), end)

    def occupy(court: str, players: Iterable[str], end: datetime) -> None:
        court_free[court] = max(court_free.get(court, end), end)
        court_known.add(court)
        for name in players:
            player_free[name] = max(player_free.get(name, end), end)

    out: dict[int, dict[str, Any]] = {}
    changeover = timedelta(minutes=CHANGEOVER_MINUTES)
    for planned, f in entries:
        court = f["court_id"]
        players = side_players(f.get("player1_name")) + side_players(f.get("player2_name"))
        status = f.get("match_status")

        if status in FINISHED or f.get("status") == "completed":
            finished_at = _finished_end(f)
            if finished_at:
                occupy(court, players, finished_at)
            continue
        if status == "in_progress":
            end = now + timedelta(minutes=live_remaining_minutes(f, now, prior_pace(f)))
            occupy(court, players, end)
            continue
        if f.get("match_id") and status not in (None, "", "in_progress"):
            # abandoned or otherwise closed without a result: nothing to forecast
            continue

        if court in court_known:
            estimated = court_free[court] + changeover
        else:
            # Nothing has happened on this court yet: the plan stands.
            estimated = planned
        for name in players:
            if name in player_free:
                estimated = max(estimated, player_free[name] + changeover)
        # Nothing starts in the past: an idle court past its time is late by the clock.
        estimated = max(estimated, now.replace(second=0, microsecond=0))

        shift = int(round((estimated - planned).total_seconds() / 60))
        slot = slot_after(court, planned)
        occupy(court, players, estimated + timedelta(minutes=max(1.0, slot - CHANGEOVER_MINUTES)))
        out[int(f["id"])] = {"planned": planned, "estimated": estimated, "shift": shift}
    return out
