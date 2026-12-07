"""The live schedule forecast and the office's duration model.

The product rules under test (agreed with the organisers, Dec 2026):
  * nothing moves before anything has happened on a court - the first match of
    the day keeps its planned time, and no prediction alone moves anything;
  * a match under way moves the rest of its court, both ways;
  * a player's next match waits for their match on another court;
  * shifts under 15 minutes are not shown, and once shown they do not blink.
"""
from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import pytest

from wyniki.services import duration_model, schedule_forecast as sf, schedule_forecast_views as sfv

DAY = "2026-12-05"


def at(hhmm: str) -> datetime:
    return sf.planned_start(DAY, hhmm).astimezone(UTC)


def fixture(fid, time, court="c1", p1="A", p2="B", **extra):
    return {"id": fid, "day_date": DAY, "scheduled_time": time, "court_id": court,
            "player1_name": p1, "player2_name": p2, "status": "planned",
            "sort_order": fid, **extra}


def live(started: datetime, sets_history=None, g1=0, g2=0, sets=(0, 0), config=None):
    return {
        "match_status": "in_progress", "match_id": 900, "started_at": started.isoformat(),
        "sets_history": json.dumps(sets_history or []),
        "live_state": json.dumps({"g1": g1, "g2": g2}),
        "match_config": json.dumps(config or {"games_per_set": 4, "sets_to_win": 2}),
        "player1_sets": sets[0], "player2_sets": sets[1],
    }


def run(fixtures, now, live_by_court=None, pace=4.0):
    return sf.forecast_day(fixtures, live_by_court or {}, now, prior_pace=lambda _m: pace)


@pytest.fixture(autouse=True)
def _clean():
    sfv.reset_display_state()
    yield
    sfv.reset_display_state()


# --------------------------------------------------------------------------
# Nothing happened yet: the plan stands
# --------------------------------------------------------------------------

def test_before_anything_happens_every_time_stays_as_planned():
    fixtures = [fixture(1, "09:30"), fixture(2, "10:30"), fixture(3, "11:30")]
    result = run(fixtures, at("08:00"))
    assert [result[i]["shift"] for i in (1, 2, 3)] == [0, 0, 0]


def test_a_court_still_idle_after_its_time_is_late_by_the_clock():
    fixtures = [fixture(1, "09:30"), fixture(2, "10:30")]
    result = run(fixtures, at("10:10"))
    assert result[1]["shift"] == 40
    assert result[2]["shift"] == 40, "the rest of the court moves with it"


# --------------------------------------------------------------------------
# A match under way moves the court
# --------------------------------------------------------------------------

def test_a_fast_first_set_pulls_the_next_match_forward():
    # Planned 60 minutes; one set to 4 went 4:0 in 12 minutes, second set 1:0.
    first = fixture(1, "09:30", **live(at("09:30"), [{"player1_games": 4, "player2_games": 0}], g1=1, sets=(1, 0)))
    result = run([first, fixture(2, "10:30")], at("09:45"))
    assert result[2]["shift"] <= -15, result[2]


def test_a_slow_match_pushes_the_next_one_back():
    # 70 minutes in and still in the first set at 3:3.
    first = fixture(1, "09:30", **live(at("09:30"), [], g1=3, g2=3))
    result = run([first, fixture(2, "10:30")], at("10:40"))
    assert result[2]["shift"] >= 15, result[2]


def test_the_live_pace_outweighs_the_opening_guess_as_games_go_by():
    started = at("09:00")
    slow = {**live(started, [], g1=3, g2=2), "player1_sets": 0, "player2_sets": 0}
    # 5 games in 40 minutes is 8 min/game; the category guess says 3.
    remaining_slow = sf.live_remaining_minutes(slow, started + timedelta(minutes=40), prior_pace=3.0)
    remaining_guess = sf.live_remaining_minutes(slow, started + timedelta(minutes=10), prior_pace=3.0)
    assert remaining_slow > remaining_guess


def test_a_finished_match_frees_the_court_for_the_next_one():
    done = fixture(1, "09:30", match_status="finished", match_id=5,
                   started_at=at("09:30").isoformat(), match_duration_ms=25 * 60000)
    result = run([done, fixture(2, "10:30"), fixture(3, "11:30")], at("09:56"))
    # Over at 09:55, five minutes' changeover: next one starts at 10:00, half an hour early,
    # and the one after keeps its slot length behind it.
    assert result[2]["shift"] == -30
    assert result[3]["shift"] == -30


def test_an_unlinked_match_on_court_still_occupies_it():
    unlinked = {"id": 77, "court_id": "c1", "player1_name": "X", "player2_name": "Y",
                **live(at("09:50"), [], g1=0, g2=0)}
    unlinked["match_status"] = "in_progress"
    result = run([fixture(2, "10:00")], at("09:55"), live_by_court={"c1": unlinked})
    assert result[2]["shift"] > 15


# --------------------------------------------------------------------------
# Players on two courts
# --------------------------------------------------------------------------

def test_a_players_next_match_waits_for_their_match_on_another_court():
    singles = fixture(1, "09:30", court="c1", p1="Anna", p2="Ewa",
                      **live(at("09:30"), [], g1=3, g2=3))
    doubles = fixture(2, "10:00", court="c2", p1="Anna / Ola", p2="Iza / Ula")
    result = run([singles, doubles], at("10:25"))
    assert result[2]["shift"] >= 30, "Anna is still on court 1"


# --------------------------------------------------------------------------
# What is shown
# --------------------------------------------------------------------------

def test_small_shifts_are_not_shown_and_shown_ones_are_rounded_to_five():
    assert sfv.displayed_shift(1, 12) is None
    assert sfv.displayed_shift(2, 17) == 15
    assert sfv.displayed_shift(3, -33) == -35


def test_a_shown_shift_does_not_blink_as_the_estimate_wobbles():
    assert sfv.displayed_shift(9, 16) == 15
    assert sfv.displayed_shift(9, 13) == 15, "stays until it falls below 10"
    assert sfv.displayed_shift(9, 8) is None
    assert sfv.displayed_shift(9, 13) is None, "needs 15 again to come back"


def test_absurd_shifts_are_dropped_rather_than_printed():
    assert sfv.displayed_shift(4, 400) is None


# --------------------------------------------------------------------------
# The duration model (office only)
# --------------------------------------------------------------------------

def _sample(minutes, games, category="B3", gid1=None, gid2=None):
    return {"match_duration_ms": int(minutes * 60000), "category": category, "gid1": gid1, "gid2": gid2,
            "sets_history": json.dumps([{"player1_games": games, "player2_games": 0}])}


def test_running_timers_never_reach_the_model():
    rows = [_sample(40, 10)] * 6 + [_sample(8 * 60, 10), _sample(0.2, 10)]
    assert len(duration_model.clean_samples(rows)) == 6


def test_a_player_who_plays_long_matches_gets_a_longer_prediction():
    rows = [_sample(40, 10)] * 10 + [_sample(70, 10, gid1=1)] * 5 + [_sample(25, 10, gid1=2)] * 5
    model = duration_model.build_model(duration_model.clean_samples(rows))
    slow = duration_model.predict_minutes("B3 Men", 1, None, model)
    fast = duration_model.predict_minutes("B3 Men", 2, None, model)
    unknown = duration_model.predict_minutes("B3 Men", 999, None, model)
    assert slow > unknown > fast


def test_a_newcomer_is_predicted_at_the_category_median():
    rows = [_sample(30, 8, "B4")] * 6 + [_sample(60, 12, "B1")] * 6
    model = duration_model.build_model(duration_model.clean_samples(rows))
    assert duration_model.predict_minutes("B1 Kobiety", None, None, model) == pytest.approx(60)
    assert duration_model.predict_minutes("B4 Men", None, None, model) == pytest.approx(30)


def test_category_keys_tell_singles_from_doubles():
    assert duration_model.category_key("B2 Kobiety") == "B2"
    assert duration_model.category_key("B1 Men Doubles") == "B1 dbl"
    assert duration_model.category_key("Open") == ""


def test_suggested_slots_are_quarter_hours_with_room_for_most_matches():
    rows = [_sample(m, 10, "B2") for m in (30, 32, 35, 40, 44, 50, 52, 60)]
    slots = duration_model.suggested_slot_minutes(duration_model.build_model(duration_model.clean_samples(rows)))
    assert slots["B2"] % 15 == 0 and slots["B2"] >= 50


# --------------------------------------------------------------------------
# Game end times kept on the live state, for calibrating the in-match pace later
# --------------------------------------------------------------------------

def test_each_finished_game_leaves_its_time_on_the_live_state():
    from types import SimpleNamespace

    from wyniki.services.live_state import store_live_state

    match = SimpleNamespace(live_state=None, match_config=None)
    store_live_state(match, {"player1_games": 0, "player2_games": 0, "player1_points": 1, "sets_history": []})
    store_live_state(match, {"player1_games": 1, "player2_games": 0, "sets_history": []})
    store_live_state(match, {"player1_games": 1, "player2_games": 0, "player1_points": 2, "sets_history": []})
    store_live_state(match, {"player1_games": 0, "player2_games": 0,
                             "sets_history": [{"player1_games": 4, "player2_games": 1}]})
    state = json.loads(match.live_state)
    assert state["n"] == 5
    assert len(state["ge"]) == 5

    # An umpire correction that takes a game back trims the list.
    store_live_state(match, {"player1_games": 3, "player2_games": 1, "sets_history": []})
    assert len(json.loads(match.live_state)["ge"]) == 4


# --------------------------------------------------------------------------
# Through the API: the public sees the shift, never the prediction
# --------------------------------------------------------------------------

def test_the_public_schedule_shows_the_shift_and_the_office_also_sees_the_prediction(full_app_with_temp_db):
    from werkzeug.security import generate_password_hash

    from wyniki import database

    client = full_app_with_temp_db.test_client()
    now_local = datetime.now(UTC).astimezone(sf.VENUE_TZ)
    if now_local.hour < 2:
        pytest.skip("the idle-court case needs a planned time earlier today")
    today = now_local.date()
    tournament_id = database.insert_tournament(
        "Forecast Cup", (today - timedelta(days=1)).isoformat(), (today + timedelta(days=1)).isoformat(),
        active=True, office_password_hash=generate_password_hash("forecast"),
    )
    planned = (now_local - timedelta(minutes=40)).strftime("%H:%M")
    database.upsert_tournament_schedule_entries(tournament_id, [{
        "day_date": today.isoformat(), "scheduled_time": planned, "court_id": "fc-1", "court_label": "1",
        "category_name": "B2 Kobiety", "player1_name": "Anna Nowak", "player2_name": "Ewa Kowalska",
        "phase": "Grupowa", "status": "planned",
    }])

    public = client.get(f"/api/tournament/{tournament_id}/schedule").get_json()
    match = public["days"][0]["categories"][0]["matches"][0]
    # Nothing on the court and the time has passed: it is late by the clock.
    assert match["time_shift_minutes"] >= 35
    assert match["estimated_time"] != match["scheduled_time"]
    assert "predicted_minutes" not in match, "the prediction must never reach players"

    token = client.post("/api/office/1/auth", json={"password": "forecast"}).get_json()["token"]
    office = client.get("/api/office/1/planning", headers={"Authorization": f"Bearer {token}"}).get_json()
    entry = office["schedule"][0]
    assert entry["predicted_minutes"] > 0
    assert entry["forecast_shift"] >= 35


def test_the_forecast_queries_run_on_a_freshly_created_database(full_app_with_temp_db):
    # The model swallows query errors and falls back to a default, so a column that
    # only old databases have would go unnoticed: call the queries themselves.
    from wyniki.database import schedule_forecast as queries

    assert queries.measured_matches_for_model() == []
    assert queries.fixtures_for_day(1, "2026-01-01") == []
    assert queries.live_matches_on_courts(["fc-1"]) == {}
    assert queries.global_player_ids(1, ["Anna Nowak"]) == {}
