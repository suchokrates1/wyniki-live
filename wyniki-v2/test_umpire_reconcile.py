"""Tablet final-state sync: a real end time, and reconcile of what the tablet finished with."""
import json
import logging
import queue
from datetime import datetime, timedelta, UTC

import pytest

from court_auth import court_headers

SETS = [
    {"set_number": 1, "player1_games": 4, "player2_games": 1, "tiebreak_loser_points": None, "is_super_tiebreak": False},
    {"set_number": 2, "player1_games": 4, "player2_games": 2, "tiebreak_loser_points": None, "is_super_tiebreak": False},
]
OFFICE_SETS = [
    {"set_number": 1, "player1_games": 4, "player2_games": 6, "tiebreak_loser_points": None, "is_super_tiebreak": False},
    {"set_number": 2, "player1_games": 6, "player2_games": 4, "tiebreak_loser_points": None, "is_super_tiebreak": False},
]


@pytest.fixture()
def umpire_app(tmp_path, monkeypatch):
    db_path = tmp_path / "reconcile.sqlite3"
    monkeypatch.setenv("DATABASE_PATH", str(db_path))
    from wyniki.config import settings

    settings.database_path = str(db_path)
    from flask import Flask
    from wyniki import database
    from wyniki.db_models import db
    from wyniki.api.umpire_api import blueprint as umpire_blueprint

    database.init_db()
    app = Flask(__name__)
    app.config["TESTING"] = True
    app.config["SQLALCHEMY_DATABASE_URI"] = f"sqlite:///{db_path}"
    app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
    db.init_app(app)
    app.register_blueprint(umpire_blueprint)
    return app


def _iso(moment: datetime) -> str:
    return moment.replace(microsecond=0).isoformat()


def _now() -> datetime:
    return datetime.now(UTC).replace(microsecond=0)


def _near_now(stored: str | None) -> bool:
    if not stored:
        return False
    parsed = datetime.fromisoformat(stored.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return abs((datetime.now(UTC) - parsed.astimezone(UTC)).total_seconds()) < 30


def _match(match_id: int) -> dict:
    from wyniki import database

    with database.db_conn() as conn:
        row = conn.execute("SELECT * FROM matches WHERE id = ?", (match_id,)).fetchone()
    return dict(row)


def _stats(match_id: int) -> list[dict]:
    from wyniki import database

    with database.db_conn() as conn:
        rows = conn.execute("SELECT * FROM match_statistics WHERE match_id = ?", (match_id,)).fetchall()
    return [dict(row) for row in rows]


def _cup():
    from wyniki import database

    tournament_id = database.insert_tournament("Reconcile Cup", "2026-12-06", "2026-12-07", active=True)
    database.create_tournament_courts(tournament_id, 2)
    court = f"t{tournament_id}-1"
    other = f"t{tournament_id}-2"
    ada = database.insert_player(tournament_id, "Ada Kol", "B1", "PL", first_name="Ada", last_name="Kol")
    bea = database.insert_player(tournament_id, "Bea Lis", "B1", "PL", first_name="Bea", last_name="Lis")
    database.save_bracket_groups(tournament_id, [{"name": "Grupa A", "players": [ada, bea]}])
    group_id = database.fetch_bracket_groups(tournament_id)[0]["id"]
    with database.db_conn() as conn:
        cursor = conn.execute(
            "INSERT INTO tournament_schedule "
            "(tournament_id, day_date, phase, player1_name, player2_name, bracket_group_id, court_id) "
            "VALUES (?, '2026-12-06', 'Grupowa', 'Ada Kol', 'Bea Lis', ?, ?)",
            (tournament_id, group_id, court),
        )
        schedule_id = cursor.lastrowid
        conn.commit()
    return tournament_id, court, other, schedule_id


def _create(client, court, uuid, *, start_ms=None, score=None):
    created = client.post("/api/matches", json={
        "court_id": court,
        "player1_name": "Ada Kol",
        "player2_name": "Bea Lis",
        "status": "in_progress",
        "client_match_uuid": uuid,
        "match_start_time_ms": start_ms,
        "score": score or {"player1_sets": 0, "player2_sets": 0, "sets_history": []},
        "match_config": {"games_per_set": 4, "sets_to_win": 2},
    }, headers=court_headers(court))
    assert created.status_code == 201, created.get_data(as_text=True)
    return created.get_json()


def _item(court, uuid, schedule_id, **overrides):
    now = _now()
    body = {
        "client_match_uuid": uuid,
        "court_id": court,
        "schedule_id": schedule_id,
        "player1_name": "Ada Kol",
        "player2_name": "Bea Lis",
        "player1_full_name": "Ada Kol",
        "player2_full_name": "Bea Lis",
        "match_config": {"games_per_set": 4, "sets_to_win": 2},
        "started_at": _iso(now - timedelta(minutes=40)),
        "ended_at": _iso(now - timedelta(minutes=10)),
        "duration_seconds": 2228,
        "finish_reason": "normal",
        "winner_name": "Ada Kol",
        "injured_player_name": None,
        "result_note": None,
        "score": {"player1_sets": 2, "player2_sets": 0, "sets_history": SETS},
        "statistics": None,
    }
    body.update(overrides)
    return body


def _reconcile(client, items, headers=None):
    if headers is None and items:
        headers = court_headers(items[0]["court_id"])
    response = client.post("/api/umpire/matches/reconcile", json={"matches": items}, headers=headers)
    return response


def test_finish_keeps_ended_at_only_inside_the_window(umpire_app):
    """A plausible device end becomes finished_at. A future, early, or stale one does not."""
    _tournament, court, _other, _schedule = _cup()
    client = umpire_app.test_client()
    now = _now()
    start = now - timedelta(minutes=30)
    start_ms = int(start.timestamp() * 1000)
    ended = _iso(now - timedelta(minutes=5))

    kept = _create(client, court, "end-kept", start_ms=start_ms)
    response = client.post(f"/api/matches/{kept['id']}/finish", json={
        "finish_reason": "normal", "ended_at": ended, "duration_seconds": 2228,
    }, headers=court_headers(court))
    assert response.status_code == 200
    body = response.get_json()
    assert body["finished_at"] == ended
    assert body["duration_seconds"] == 2228
    fetched = client.get(f"/api/matches/{kept['id']}", headers=court_headers(court)).get_json()
    assert fetched["finished_at"] == ended
    assert fetched["duration_seconds"] == 2228
    stored = _match(kept["id"])
    assert stored["finished_at"] == ended
    assert stored["duration_seconds"] == 2228

    future = _create(client, court, "end-future", start_ms=start_ms)
    client.post(f"/api/matches/{future['id']}/finish", json={
        "finish_reason": "normal", "ended_at": _iso(now + timedelta(minutes=3)),
    }, headers=court_headers(court))
    assert _near_now(_match(future["id"])["finished_at"])
    assert _match(future["id"])["finished_at"] != _iso(now + timedelta(minutes=3))

    early = _create(client, court, "end-early", start_ms=start_ms)
    before_start = _iso(start - timedelta(minutes=1))
    client.post(f"/api/matches/{early['id']}/finish", json={"finish_reason": "normal", "ended_at": before_start},
                headers=court_headers(court))
    assert _near_now(_match(early["id"])["finished_at"])
    assert _match(early["id"])["finished_at"] != before_start

    stale_start = int((now - timedelta(days=20)).timestamp() * 1000)
    stale = _create(client, court, "end-stale", start_ms=stale_start)
    old_end = _iso(now - timedelta(days=15))
    client.post(f"/api/matches/{stale['id']}/finish", json={"finish_reason": "normal", "ended_at": old_end},
                headers=court_headers(court))
    assert _near_now(_match(stale["id"])["finished_at"])
    assert _match(stale["id"])["finished_at"] != old_end

    plain = _create(client, court, "end-plain", start_ms=start_ms)
    plain_response = client.post(f"/api/matches/{plain['id']}/finish", json={"finish_reason": "normal"},
                                 headers=court_headers(court))
    plain_row = _match(plain["id"])
    plain_body = plain_response.get_json()
    assert plain_body["finished_at"]
    assert plain_body["finished_at"] == plain_row["finished_at"]
    assert plain_body["duration_seconds"] == plain_row["duration_seconds"]
    assert _near_now(plain_row["finished_at"])


def test_put_that_finishes_the_match_stores_ended_at(umpire_app):
    _tournament, court, _other, _schedule = _cup()
    client = umpire_app.test_client()
    now = _now()
    ended = _iso(now - timedelta(minutes=5))
    match = _create(client, court, "end-put", start_ms=int((now - timedelta(minutes=30)).timestamp() * 1000))
    done = client.put(f"/api/matches/{match['id']}", json={
        "status": "in_progress",
        "ended_at": ended,
        "duration_seconds": 1800,
        "score": {"player1_sets": 2, "player2_sets": 0, "sets_history": SETS},
        "match_config": {"games_per_set": 4, "sets_to_win": 2},
    }, headers=court_headers(court))
    assert done.status_code == 200
    assert done.get_json()["status"] == "finished"
    assert done.get_json()["winner_name"] == "Ada Kol"
    stored = _match(match["id"])
    assert stored["finished_at"] == ended
    assert stored["duration_seconds"] == 1800


def test_reconcile_created_match_is_finished_linked_and_counted(umpire_app):
    tournament_id, court, _other, schedule_id = _cup()
    client = umpire_app.test_client()
    item = _item(court, "created-1", schedule_id)
    response = _reconcile(client, [item])
    assert response.status_code == 200, response.get_data(as_text=True)
    result = response.get_json()["results"][0]
    assert result["status"] == "created"
    assert result["client_match_uuid"] == "created-1"
    stored = _match(result["match_id"])
    assert stored["status"] == "finished"
    assert stored["player1_sets"] == 2 and stored["player2_sets"] == 0
    assert stored["winner_name"] == "Ada Kol"
    assert stored["finished_at"] == item["ended_at"]
    assert stored["duration_seconds"] == 2228
    assert json.loads(stored["sets_history"])[0]["player1_games"] == 4
    from wyniki import database

    with database.db_conn() as conn:
        slot = conn.execute(
            "SELECT match_id, status FROM tournament_schedule WHERE id = ?", (schedule_id,),
        ).fetchone()
    assert slot["match_id"] == result["match_id"]
    assert slot["status"] == "completed"
    group = database.get_full_bracket(tournament_id)["groups"][0]
    ada = next(row for row in group["standings"] if row["name"] == "Ada Kol")
    assert ada["wins"] == 1 and ada["played"] == 1


def test_confirmed_fills_only_what_is_missing_and_the_second_call_changes_nothing(umpire_app):
    _tournament, court, _other, schedule_id = _cup()
    client = umpire_app.test_client()
    now = _now()
    ended = _iso(now - timedelta(minutes=8))
    match = _create(client, court, "same-1", start_ms=int((now - timedelta(minutes=40)).timestamp() * 1000))
    finished = client.put(f"/api/matches/{match['id']}", json={
        "status": "in_progress",
        "score": {"player1_sets": 2, "player2_sets": 0, "sets_history": SETS},
        "match_config": {"games_per_set": 4, "sets_to_win": 2},
    }, headers=court_headers(court))
    assert finished.get_json()["status"] == "finished"
    arrival = _match(match["id"])["finished_at"]
    assert arrival

    stats = {
        "player1_stats": {"aces": 3, "double_faults": 1, "winners": 4},
        "player2_stats": {"aces": 0, "double_faults": 2, "winners": 1},
        "match_duration_ms": 2228000,
        "winner": "Ada Kol",
        "stats_mode": "BASIC",
    }
    first = _reconcile(client, [_item(court, "same-1", schedule_id, ended_at=ended, statistics=stats)])
    assert first.status_code == 200
    assert first.get_json()["results"][0]["status"] == "confirmed"
    assert _match(match["id"])["finished_at"] == ended
    assert _stats(match["id"])[0]["player1_aces"] == 3

    from wyniki import database

    with database.db_conn() as conn:
        conn.execute("UPDATE matches SET finished_at = NULL WHERE id = ?", (match["id"],))
        conn.commit()
    second = _reconcile(client, [_item(
        court, "same-1", schedule_id, ended_at=ended,
        statistics={**stats, "player1_stats": {"aces": 9}},
    )])
    assert second.get_json()["results"][0]["status"] == "confirmed"
    assert _match(match["id"])["finished_at"] == ended
    assert _match(match["id"])["winner_name"] == "Ada Kol"
    assert _stats(match["id"])[0]["player1_aces"] == 3
    assert len(_stats(match["id"])) == 1


def test_conflict_leaves_the_office_result_and_tells_the_dashboard(umpire_app, caplog):
    tournament_id, court, _other, schedule_id = _cup()
    client = umpire_app.test_client()
    now = _now()
    match = _create(client, court, "office-1", start_ms=int((now - timedelta(minutes=40)).timestamp() * 1000))
    client.put(f"/api/matches/{match['id']}", json={
        "status": "in_progress",
        "score": {"player1_sets": 2, "player2_sets": 0, "sets_history": SETS},
        "match_config": {"games_per_set": 4, "sets_to_win": 2},
    }, headers=court_headers(court))
    office_end = "2026-12-06T15:00:00+00:00"
    from wyniki import database

    with database.db_conn() as conn:
        conn.execute(
            "UPDATE matches SET player1_sets = 2, player2_sets = 1, winner_name = ?, sets_history = ?, finished_at = ? WHERE id = ?",
            ("Bea Lis", json.dumps(OFFICE_SETS), office_end, match["id"]),
        )
        conn.commit()

    from wyniki.services.office_event_broker import office_event_broker

    listener = office_event_broker.listen(tournament_id)
    caplog.set_level(logging.INFO)
    try:
        response = _reconcile(client, [_item(court, "office-1", schedule_id)])
        events = []
        while True:
            try:
                events.append(listener.get_nowait())
            except queue.Empty:
                break
    finally:
        office_event_broker.discard(tournament_id, listener)

    assert response.status_code == 200
    result = response.get_json()["results"][0]
    assert result["status"] == "conflict"
    assert result["match_id"] == match["id"]
    stored = _match(match["id"])
    assert stored["player1_sets"] == 2 and stored["player2_sets"] == 1
    assert stored["winner_name"] == "Bea Lis"
    assert stored["finished_at"] == office_end
    assert json.loads(stored["sets_history"])[0]["player2_games"] == 6
    assert "reconcile_conflict" in caplog.text
    assert any("dashboard" in event["scopes"] for event in events)


def test_replay_of_an_empty_finish_applies_the_tablet_end(umpire_app):
    """CREATE 0:0, FINISH with no end, then reconcile: the sets, the winner and the tablet's end."""
    _tournament, court, _other, schedule_id = _cup()
    client = umpire_app.test_client()
    now = _now()
    ended = _iso(now - timedelta(minutes=12))
    match = _create(client, court, "replay-1", start_ms=int((now - timedelta(minutes=50)).timestamp() * 1000))
    finished = client.post(f"/api/matches/{match['id']}/finish", json={}, headers=court_headers(court))
    assert finished.status_code == 200
    shell = _match(match["id"])
    assert shell["status"] == "finished"
    assert shell["player1_sets"] == 0 and shell["player2_sets"] == 0
    assert not shell["winner_name"]
    assert _near_now(shell["finished_at"])
    assert shell["finished_at"] != ended

    response = _reconcile(client, [_item(court, "replay-1", schedule_id, ended_at=ended, duration_seconds=2228)])
    assert response.status_code == 200, response.get_data(as_text=True)
    assert response.get_json()["results"][0]["status"] == "applied"
    stored = _match(match["id"])
    assert stored["player1_sets"] == 2 and stored["player2_sets"] == 0
    assert stored["winner_name"] == "Ada Kol"
    assert json.loads(stored["sets_history"])[1]["player1_games"] == 4
    assert stored["finished_at"] == ended
    assert stored["duration_seconds"] == 2228

    again = _reconcile(client, [_item(court, "replay-1", schedule_id, ended_at=ended, duration_seconds=2228)])
    assert again.get_json()["results"][0]["status"] == "confirmed"
    assert _match(match["id"])["finished_at"] == ended


def test_rejected_and_test_items_do_not_fail_the_rest_of_the_batch(umpire_app):
    _tournament, court, other, schedule_id = _cup()
    client = umpire_app.test_client()
    headers = court_headers(court)
    response = _reconcile(client, [
        _item(court, "good-1", schedule_id),
        _item(other, "other-court", schedule_id),
        {"client_match_uuid": "bad-shape", "court_id": court, "score": "nope"},
        _item(court, "test-1", schedule_id, finish_reason="test"),
    ], headers=headers)
    assert response.status_code == 200, response.get_data(as_text=True)
    results = response.get_json()["results"]
    assert [row["status"] for row in results] == ["created", "rejected", "rejected", "confirmed"]
    assert results[1]["reason"] == "court not in session"
    assert results[2]["reason"]
    assert results[3]["reason"] == "test"
    assert results[3]["match_id"] is None
    from wyniki import database

    with database.db_conn() as conn:
        uuids = {row["client_match_uuid"] for row in conn.execute("SELECT client_match_uuid FROM matches")}
    assert uuids == {"good-1"}


def test_bad_statistics_are_rejected_and_a_save_failure_keeps_the_finished_match(umpire_app, monkeypatch, caplog):
    _tournament, court, _other, schedule_id = _cup()
    client = umpire_app.test_client()
    response = _reconcile(client, [
        _item(court, "stats-ok", schedule_id),
        _item(court, "stats-bad", schedule_id, statistics={"player1_stats": ["aces"]}),
    ])
    assert response.status_code == 200, response.get_data(as_text=True)
    results = response.get_json()["results"]
    assert results[0]["status"] == "created"
    assert results[1]["status"] == "rejected"
    assert results[1]["reason"] == "invalid item"
    assert results[1]["match_id"] is None

    def fail_statistics(_match, _data):
        raise RuntimeError("stats down")

    monkeypatch.setattr("wyniki.services.umpire_reconcile.save_umpire_statistics", fail_statistics)
    caplog.set_level(logging.ERROR)
    failed = _reconcile(client, [
        _item(court, "stats-down", schedule_id, statistics={"winner": "Ada Kol", "player1_stats": {"aces": 1}}),
        _item(court, "stats-after", schedule_id),
    ])
    failed_rows = failed.get_json()["results"]
    assert [row["status"] for row in failed_rows] == ["created", "created"]
    assert failed_rows[0]["match_id"]
    assert "reconcile_statistics_failed" in caplog.text
    from wyniki import database

    with database.db_conn() as conn:
        uuids = {row["client_match_uuid"] for row in conn.execute("SELECT client_match_uuid FROM matches")}
    assert uuids == {"stats-ok", "stats-down", "stats-after"}


def test_a_non_dict_set_is_rejected_before_the_match_is_written(umpire_app):
    _tournament, court, _other, schedule_id = _cup()
    client = umpire_app.test_client()
    response = _reconcile(client, [
        _item(court, "good-set", schedule_id),
        _item(court, "null-set", schedule_id, score={
            "player1_sets": 2, "player2_sets": 0, "sets_history": [None],
        }),
    ])
    assert response.status_code == 200, response.get_data(as_text=True)
    results = response.get_json()["results"]
    assert results[0]["status"] == "created"
    assert results[0]["client_match_uuid"] == "good-set"
    assert results[1]["status"] == "rejected"
    assert results[1]["reason"] == "invalid item"
    assert results[1]["match_id"] is None
    from wyniki import database

    with database.db_conn() as conn:
        uuids = {row["client_match_uuid"] for row in conn.execute("SELECT client_match_uuid FROM matches")}
    assert uuids == {"good-set"}


def test_negative_or_non_integer_counters_are_rejected_and_the_rest_of_the_batch_proceeds(umpire_app):
    _tournament, court, _other, schedule_id = _cup()
    client = umpire_app.test_client()
    negative_sets = {
        "player1_sets": -1, "player2_sets": 0, "sets_history": SETS,
    }
    negative_points = {
        "player1_sets": 2, "player2_sets": 0, "player2_points": -3, "sets_history": SETS,
    }
    fractional_games = [{
        "set_number": 1, "player1_games": 1.5, "player2_games": 1, "tiebreak_loser_points": None,
    }]
    negative_tiebreak = [{
        "set_number": 1, "player1_games": 4, "player2_games": 6, "tiebreak_loser_points": -1,
    }]
    text_games = [{
        "set_number": 1, "player1_games": "4", "player2_games": 1, "tiebreak_loser_points": None,
    }]
    response = _reconcile(client, [
        _item(court, "good-score", schedule_id),
        _item(court, "neg-sets", schedule_id, score=negative_sets),
        _item(court, "neg-points", schedule_id, score=negative_points),
        _item(court, "float-games", schedule_id, score={"player1_sets": 2, "player2_sets": 0, "sets_history": fractional_games}),
        _item(court, "neg-tb", schedule_id, score={"player1_sets": 1, "player2_sets": 0, "sets_history": negative_tiebreak}),
        _item(court, "text-games", schedule_id, score={"player1_sets": 2, "player2_sets": 0, "sets_history": text_games}),
    ])
    assert response.status_code == 200, response.get_data(as_text=True)
    results = response.get_json()["results"]
    assert results[0]["status"] == "created"
    assert [row["status"] for row in results[1:]] == ["rejected"] * 5
    assert all(row["reason"] for row in results[1:])
    from wyniki import database

    with database.db_conn() as conn:
        uuids = {row["client_match_uuid"] for row in conn.execute("SELECT client_match_uuid FROM matches")}
    assert uuids == {"good-score"}


def test_a_duration_past_four_hours_is_not_stored_and_a_shorter_one_shows_in_history(umpire_app):
    tournament_id, court, _other, _schedule = _cup()
    client = umpire_app.test_client()
    now = _now()
    start_ms = int((now - timedelta(hours=4)).timestamp() * 1000)
    ended = _iso(now - timedelta(minutes=5))
    too_long = 4 * 60 * 60 + 30 * 60
    kept = 3 * 60 * 60 + 59 * 60

    long_match = _create(client, court, "dur-long", start_ms=start_ms)
    assert client.post(f"/api/matches/{long_match['id']}/finish", json={
        "finish_reason": "normal", "ended_at": ended, "duration_seconds": too_long,
    }, headers=court_headers(court)).status_code == 200
    short_match = _create(client, court, "dur-short", start_ms=start_ms)
    assert client.post(f"/api/matches/{short_match['id']}/finish", json={
        "finish_reason": "normal", "ended_at": ended, "duration_seconds": kept,
    }, headers=court_headers(court)).status_code == 200

    assert _match(long_match["id"])["duration_seconds"] != too_long
    assert _match(short_match["id"])["duration_seconds"] == kept
    from wyniki import database

    history = {row["match_id"]: row for row in database.fetch_court_history(tournament_id=tournament_id)}
    assert history[short_match["id"]]["duration_seconds"] == kept
    assert history[long_match["id"]]["duration_seconds"] != too_long


def _winning_replay(client, court, uuid, start_ms):
    """The offline replay: a later CREATE carries the final score and no end time."""
    created = _create(client, court, uuid, start_ms=start_ms)
    replay = client.post("/api/matches", json={
        "court_id": court,
        "player1_name": "Ada Kol",
        "player2_name": "Bea Lis",
        "status": "in_progress",
        "client_match_uuid": uuid,
        "score": {"player1_sets": 2, "player2_sets": 0, "sets_history": SETS},
        "match_config": {"games_per_set": 4, "sets_to_win": 2},
    }, headers=court_headers(court))
    assert replay.status_code == 200, replay.get_data(as_text=True)
    assert replay.get_json()["status"] == "finished"
    assert replay.get_json()["id"] == created["id"]
    return created


def test_finish_after_a_replay_replaces_the_upload_time_with_an_earlier_tablet_end(umpire_app):
    _tournament, court, _other, _schedule = _cup()
    client = umpire_app.test_client()
    now = _now()
    tablet_end = _iso(now - timedelta(minutes=40))
    match = _winning_replay(client, court, "replay-finish", int((now - timedelta(minutes=50)).timestamp() * 1000))
    upload = _match(match["id"])["finished_at"]
    assert _near_now(upload)
    assert upload != tablet_end

    finished = client.post(f"/api/matches/{match['id']}/finish", json={
        "finish_reason": "normal", "ended_at": tablet_end, "duration_seconds": 2400,
    }, headers=court_headers(court))
    assert finished.status_code == 200
    stored = _match(match["id"])
    assert stored["finished_at"] == tablet_end
    assert stored["duration_seconds"] == 2400
    assert stored["winner_name"] == "Ada Kol"


def test_reconcile_confirmed_replaces_the_upload_time_with_an_earlier_tablet_end(umpire_app):
    _tournament, court, _other, schedule_id = _cup()
    client = umpire_app.test_client()
    now = _now()
    tablet_end = _iso(now - timedelta(minutes=40))
    match = _winning_replay(client, court, "replay-confirm", int((now - timedelta(minutes=50)).timestamp() * 1000))
    assert _near_now(_match(match["id"])["finished_at"])

    response = _reconcile(client, [_item(
        court, "replay-confirm", schedule_id, ended_at=tablet_end, duration_seconds=2400,
    )])
    assert response.status_code == 200, response.get_data(as_text=True)
    assert response.get_json()["results"][0]["status"] == "confirmed"
    stored = _match(match["id"])
    assert stored["finished_at"] == tablet_end
    assert stored["duration_seconds"] == 2400


def test_a_later_ended_at_does_not_move_the_stored_end(umpire_app):
    _tournament, court, _other, schedule_id = _cup()
    client = umpire_app.test_client()
    now = _now()
    tablet_end = _iso(now - timedelta(minutes=40))
    later = _iso(now - timedelta(minutes=10))
    match = _winning_replay(client, court, "replay-later", int((now - timedelta(minutes=50)).timestamp() * 1000))
    client.post(f"/api/matches/{match['id']}/finish", json={
        "finish_reason": "normal", "ended_at": tablet_end, "duration_seconds": 2400,
    }, headers=court_headers(court))

    again = client.post(f"/api/matches/{match['id']}/finish", json={
        "finish_reason": "normal", "ended_at": later, "duration_seconds": 1000,
    }, headers=court_headers(court))
    assert again.status_code == 200
    assert _match(match["id"])["finished_at"] == tablet_end
    assert _match(match["id"])["duration_seconds"] == 2400

    response = _reconcile(client, [_item(
        court, "replay-later", schedule_id, ended_at=later, duration_seconds=1000,
    )])
    assert response.get_json()["results"][0]["status"] == "confirmed"
    assert _match(match["id"])["finished_at"] == tablet_end
    assert _match(match["id"])["duration_seconds"] == 2400


def test_more_than_fifty_matches_is_rejected(umpire_app):
    _tournament, court, _other, schedule_id = _cup()
    client = umpire_app.test_client()
    response = _reconcile(client, [_item(court, f"bulk-{index}", schedule_id) for index in range(51)])
    assert response.status_code == 400
    from wyniki import database

    with database.db_conn() as conn:
        count = conn.execute("SELECT COUNT(*) FROM matches").fetchone()[0]
    assert count == 0
