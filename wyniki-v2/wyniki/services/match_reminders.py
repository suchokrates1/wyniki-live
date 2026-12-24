"""Reminders before a match, and a warning when the court is still busy.

Runs from a periodic pass rather than a request, because nothing happens in the
system at the moment a match is due to start - the clock simply reaches it.

Three things go out, at most once each per fixture:

  reminder  - "your match is in N minutes", N chosen per subscription, counted
              to the forecast start when the schedule shows one
  delay     - "it should start at about 14:30, 30 min later than planned"
  earlier   - "at about 13:15, 45 min earlier than planned" (tournaments allow it)

Delay and earlier come from the same court forecast the public schedule shows
(`schedule_forecast`), so a notification never disagrees with the page, and they
go to subscribers who opted into hearing about changes of time (`notify_delay`).

Both claim their slot in `push_sent_log` before sending, so a restart in the
middle of a pass cannot repeat them.
"""

from __future__ import annotations

from datetime import datetime, timedelta, tzinfo, UTC
from typing import Any
from collections.abc import Mapping

import structlog

from ..database import push_subscriptions
from ..database import reminders as reminders_db
from ..database import tournament_time
from . import notification_texts, schedule_forecast, schedule_forecast_views, web_push

logger = structlog.get_logger()

# Below this a change of time is not worth a notification: it is inside the noise
# of the estimate itself, and everyone expects a few minutes' slack. Same as the page.
DELAY_THRESHOLD_MINUTES = schedule_forecast.SHOW_THRESHOLD_MINUTES

# A change of time is announced only this close to the (planned or new) start: hours
# ahead the court forecast still has whole matches to play out and would change again.
SHIFT_NOTICE_WINDOW_MINUTES = 90

# How far ahead to look. Nobody sets a reminder longer than this.
MAX_REMINDER_MINUTES = 180

# How far past its time a fixture is still worth watching. Beyond this it was
# almost certainly played, walked over or dropped without the plan being updated,
# and a notification would only confuse.
MAX_OVERDUE_MINUTES = 120


def _parse_fixture_start(day_date: str, scheduled_time: str, tz: tzinfo) -> datetime | None:
    try:
        naive = datetime.strptime(f"{day_date} {scheduled_time}", "%Y-%m-%d %H:%M")
    except (TypeError, ValueError):
        return None
    return naive.replace(tzinfo=tz)


def upcoming_fixtures(now: datetime, tz: tzinfo | None = None) -> list[dict[str, Any]]:
    """Fixtures worth looking at: due soon, or already overdue and not started.

    Overdue ones matter most. A match that should have begun half an hour ago,
    on a court still finishing the previous one, is exactly the case a player
    wants to hear about, and a window that started at `now` would have skipped
    every one of them.
    """
    horizon = now + timedelta(minutes=MAX_REMINDER_MINUTES)
    earliest = now - timedelta(minutes=MAX_OVERDUE_MINUTES)
    fixtures = []
    # Each fixture is the wall clock of its own tournament's venue; `tz` overrides that in tests.
    zones = {} if tz else tournament_time.zones_by_tournament()
    for row in reminders_db.published_fixtures_with_times():
        venue = tz or zones.get(int(row["tournament_id"] or 0)) or tournament_time.zone(None)
        start = _parse_fixture_start(row["day_date"], row["scheduled_time"], venue)
        if not start or not (earliest <= start <= horizon):
            continue
        fixtures.append({
            **row,
            "starts_at": start,
            "venue_tz": venue,
            "minutes_away": int((start - now).total_seconds() // 60),
        })
    return fixtures


def fixture_shift(fixture: Mapping[str, Any], now: datetime, cache: dict | None = None) -> int | None:
    """Raw minutes the court forecast moves this fixture by, or None when it has none."""
    tournament_id = fixture.get("tournament_id")
    if not tournament_id:
        return None
    key = (tournament_id, fixture.get("day_date"))
    if cache is not None and key in cache:
        forecast = cache[key]
    else:
        try:
            forecast = schedule_forecast_views.forecast_for(int(tournament_id), str(key[1]), now=now, use_cache=False)
        except Exception as exc:  # noqa: BLE001 - one fixture must not stop the pass
            logger.warning("match_reminders_forecast_failed", error=str(exc))
            forecast = {}
        if cache is not None:
            cache[key] = forecast
    item = forecast.get(int(fixture["id"]))
    return int(item["shift"]) if item else None


def followers(fixture: Mapping[str, Any], preference: str) -> list[dict[str, Any]]:
    players = push_subscriptions.players_in_fixture(
        fixture.get("player1_name"), fixture.get("player2_name")
    )
    if not players:
        return []
    return push_subscriptions.for_tournament(
        push_subscriptions.subscriptions_for_players(players, preference),
        fixture.get("tournament_id"),
    )


def _send(fixture: Mapping[str, Any], subscribers: list[dict[str, Any]], kind: str, build_body,
          tag_suffix: str = "") -> int:
    if not subscribers:
        return 0

    court = str(fixture.get("court_label") or fixture.get("court_id") or "")

    def payload(lang: str) -> dict[str, Any]:
        return {
            "type": kind,
            "title": notification_texts.text(lang, f"{kind}_title"),
            "body": build_body(lang, court),
            "tag": f"{kind}-{fixture['id']}{tag_suffix}",
            "url": "/#schedule",
        }

    return web_push.send_to(subscribers, payload)


def run_pass(now: datetime | None = None, tz: tzinfo | None = None) -> dict[str, int]:
    """One sweep. Safe to call as often as you like; each fixture fires once per kind."""
    if not web_push.is_enabled():
        return {"reminders": 0, "delays": 0, "earlier": 0}

    now = now or datetime.now(UTC)
    reminders = delays = earlier = 0
    forecasts: dict = {}

    for fixture in upcoming_fixtures(now, tz):
        shown = schedule_forecast_views.displayed_shift(fixture["id"], fixture_shift(fixture, now, forecasts))
        starts_at = fixture["starts_at"] + timedelta(minutes=shown or 0)
        minutes_away = int((starts_at - now).total_seconds() // 60)
        planned_away = fixture["minutes_away"]

        # Everyone picks their own lead time, so the due ones are grouped by it:
        # 60 minutes out, only those who asked for 60 hear anything. A fixture
        # already past its time gets no reminder - "before the match" has been
        # and gone, and the change-of-time notice below is what fits that case.
        by_lead: dict[int, list[dict[str, Any]]] = {}
        if minutes_away >= 0:
            for subscriber in followers(fixture, "notify_reminder"):
                lead = int(subscriber.get("reminder_minutes") or 30)
                if minutes_away <= lead:
                    by_lead.setdefault(lead, []).append(subscriber)

        for lead, group in by_lead.items():
            if not push_subscriptions.claim_send(fixture["id"], f"reminder:{lead}"):
                continue
            sent = _send(
                fixture, group, "reminder",
                lambda lang, court, m=minutes_away: notification_texts.join_details(
                    notification_texts.text(lang, "reminder_body", minutes=max(m, 0)),
                    notification_texts.text(lang, "court", court=court) if court else "",
                ),
                tag_suffix=f"-{lead}",
            )
            reminders += sent
            if not sent:
                push_subscriptions.release_send(fixture["id"], f"reminder:{lead}")

        if not shown or min(planned_away, minutes_away) > SHIFT_NOTICE_WINDOW_MINUTES:
            continue
        kind = "delay" if shown > 0 else "earlier"
        if not push_subscriptions.claim_send(fixture["id"], kind):
            continue
        new_time = starts_at.astimezone(fixture["venue_tz"]).strftime("%H:%M")
        size = abs(shown)
        sent = _send(
            fixture, followers(fixture, "notify_delay"), kind,
            lambda lang, court, k=kind, t=new_time, m=size: notification_texts.join_details(
                notification_texts.text(lang, f"{k}_body", time=t, minutes=m),
                notification_texts.text(lang, "court", court=court) if court else "",
            ),
        )
        if kind == "delay":
            delays += sent
        else:
            earlier += sent
        if not sent:
            push_subscriptions.release_send(fixture["id"], kind)

    if reminders or delays or earlier:
        logger.info("match_reminders_pass", reminders=reminders, delays=delays, earlier=earlier)
    return {"reminders": reminders, "delays": delays, "earlier": earlier}
