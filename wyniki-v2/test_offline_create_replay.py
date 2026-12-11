"""An offline tablet queues every point as CREATE. A later one must keep its score."""
from datetime import datetime, timedelta, UTC

import pytest


@pytest.fixture()
def umpire_app(tmp_path, monkeypatch):
    db_path = tmp_path / "wyniki-offline-replay.sqlite3"
    monkeypatch.setenv("DATABASE_PATH", str(db_path))
    from wyniki.config import settings

    settings.database_path = str(db_path)
    settings.court_auth_grace_until = datetime(2026, 12, 31, tzinfo=UTC)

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


@pytest.fixture()
def reused_logs(monkeypatch):
    events = []

    def info(event, **kwargs):
        events.append((event, kwargs))

    monkeypatch.setattr("wyniki.services.umpire_create_replay.logger.info", info)
    return events


def _score(**overrides):
    payload = {
        "player1_sets": 0,
        "player2_sets": 0,
        "player1_games": 0,
        "player2_games": 0,
        "player1_points": 0,
        "player2_points": 0,
        "sets_history": [],
    }
    payload.update(overrides)
    return payload


def _applied(events):
    return [kwargs["score_applied"] for event, kwargs in events if event == "match_create_reused"]


def _cup(database, name, *, group=False):
    tournament_id = database.insert_tournament(name, "2026-12-06", "2026-12-06", active=True)
    database.create_tournament_courts(tournament_id, 1)
    if group:
        one = database.insert_player(
            tournament_id, "Ada North", "B1", "PL", first_name="Ada", last_name="North",
        )
        two = database.insert_player(
            tournament_id, "Bea South", "B1", "PL", first_name="Bea", last_name="South",
        )
        database.save_bracket_groups(tournament_id, [{"name": "B1 — Grupa A", "players": [one, two]}])
    return tournament_id


def _post(client, court_id, uuid, score, headers=None, **extra):
    body = {
        "court_id": court_id,
        "player1_name": "Ada North",
        "player2_name": "Bea South",
        "status": "in_progress",
        "client_match_uuid": uuid,
        "score": score,
        "match_config": {"games_per_set": 4, "sets_to_win": 2, "no_advantage": False},
    }
    body.update(extra)
    return client.post("/api/matches", json=body, headers=headers)


FINAL_HISTORY = [
    {"set_number": 1, "player1_games": 4, "player2_games": 2},
    {"set_number": 2, "player1_games": 4, "player2_games": 1},
]
MID_HISTORY = [{"set_number": 1, "player1_games": 4, "player2_games": 2}]


def test_offline_create_replay_keeps_the_final_score_and_the_group_win(umpire_app, reused_logs):
    from wyniki import database
    from wyniki.services.match_timer import iso_from_epoch_ms

    tournament_id = _cup(database, "Offline Replay Cup", group=True)
    client = umpire_app.test_client()
    court_id = f"t{tournament_id}-1"
    uuid = "offline-group-1"
    started = datetime.now(UTC) - timedelta(hours=1)
    start_ms = int(started.timestamp() * 1000)

    opened = _post(client, court_id, uuid, _score())
    assert opened.status_code == 201, opened.get_json()
    match_id = opened.get_json()["id"]
    assert opened.get_json()["phase"] == "Grupowa"
    assert opened.get_json()["bracket_group_id"]

    mid = _post(client, court_id, uuid, _score(
        player1_sets=1, player2_sets=0, player1_games=2, player2_games=1,
        player1_points=1, player2_points=0, sets_history=MID_HISTORY,
    ))
    assert mid.status_code == 200, mid.get_json()
    assert mid.get_json()["id"] == match_id
    assert mid.get_json()["score"]["player1_games"] == 2
    assert mid.get_json()["status"] == "in_progress"

    database.ensure_group_schedule_entries(tournament_id)
    schedule_id = database.fetch_tournament_schedule(tournament_id)[0]["id"]

    final = _post(
        client, court_id, uuid,
        _score(player1_sets=2, player2_sets=0, sets_history=FINAL_HISTORY),
        match_config={"games_per_set": 4, "sets_to_win": 2, "no_advantage": True},
        match_start_time_ms=start_ms,
        schedule_id=schedule_id,
        finish_reason="normal",
        winner_name="Ada North",
    )
    assert final.status_code == 200, final.get_json()
    assert final.get_json()["score"]["sets_history"] == FINAL_HISTORY
    assert (final.get_json()["score"]["player1_sets"], final.get_json()["score"]["player2_sets"]) == (2, 0)

    # The loser, on purpose: the score is what names the winner.
    finished = client.post(
        f"/api/matches/{match_id}/finish",
        json={"finish_reason": "normal", "winner_name": "Bea South"},
    )
    assert finished.status_code == 200, finished.get_json()
    body = finished.get_json()
    assert body["status"] == "finished"
    assert body["winner_name"] == "Ada North"
    assert body["finish_reason"] == "normal"
    assert body["score"]["sets_history"] == FINAL_HISTORY
    assert (body["score"]["player1_sets"], body["score"]["player2_sets"]) == (2, 0)
    assert body["score"]["player1_games"] == 0
    assert body["started_at"] == iso_from_epoch_ms(start_ms)
    assert body["match_config"]["no_advantage"] is True
    assert body["schedule_id"] == schedule_id

    stats = client.post("/api/match-statistics", json={
        "match_id": match_id,
        "player1_stats": {"aces": 4, "winners": 3},
        "player2_stats": {"aces": 1, "winners": 1},
        "match_duration_ms": 3_600_000,
        "winner": "Ada North",
        "stats_mode": "BASIC",
    })
    assert stats.status_code == 200, stats.get_json()

    with database.db_conn() as conn:
        assert conn.execute("SELECT COUNT(*) FROM matches").fetchone()[0] == 1
        saved = conn.execute(
            "SELECT winner, match_duration_ms, stats_mode, player1_aces FROM match_statistics WHERE match_id = ?",
            (match_id,),
        ).fetchone()
    assert saved["winner"] == "Ada North"
    assert saved["match_duration_ms"] == 3_600_000
    assert saved["stats_mode"] == "BASIC"
    assert saved["player1_aces"] == 4

    slot = database.fetch_tournament_schedule(tournament_id)[0]
    assert slot["match_id"] == match_id
    assert slot["status"] == "completed"

    standings = {
        row["name"]: row
        for row in database.get_full_bracket(tournament_id)["groups"][0]["standings"]
    }
    assert standings["Ada North"]["wins"] == 1
    assert standings["Ada North"]["games_won"] == 8
    assert standings["Bea South"]["wins"] == 0
    assert standings["Bea South"]["losses"] == 1
    assert _applied(reused_logs) == [True, True]


def test_a_create_replay_does_not_move_the_score_backwards(umpire_app, reused_logs):
    from wyniki import database

    tournament_id = _cup(database, "Backwards Cup")
    client = umpire_app.test_client()
    court_id = f"t{tournament_id}-1"
    uuid = "offline-backwards"

    opened = _post(client, court_id, uuid, _score())
    assert opened.status_code == 201
    higher = _post(client, court_id, uuid, _score(
        player1_sets=1, player2_sets=0, player1_games=3, player2_games=1,
        player1_points=2, player2_points=0, sets_history=MID_HISTORY,
    ))
    assert higher.status_code == 200
    assert higher.get_json()["score"]["player1_games"] == 3

    stale = _post(client, court_id, uuid, _score(
        player1_sets=1, player2_sets=0, player1_games=0, player2_games=1,
        sets_history=MID_HISTORY,
    ))
    assert stale.status_code == 200
    score = stale.get_json()["score"]
    assert (score["player1_sets"], score["player2_sets"]) == (1, 0)
    assert (score["player1_games"], score["player2_games"]) == (3, 1)
    assert (score["player1_points"], score["player2_points"]) == (2, 0)
    assert score["sets_history"] == MID_HISTORY
    assert stale.get_json()["status"] == "in_progress"
    assert _applied(reused_logs) == [True, False]


def test_a_create_replay_with_the_same_progress_still_applies_the_rest(umpire_app, reused_logs):
    from wyniki import database
    from wyniki.services.match_timer import iso_from_epoch_ms

    tournament_id = _cup(database, "Same Progress Cup")
    client = umpire_app.test_client()
    court_id = f"t{tournament_id}-1"
    held = _score(player1_games=2, player2_games=1, player1_points=3, player2_points=2)
    start_ms = int((datetime.now(UTC) - timedelta(minutes=30)).timestamp() * 1000)

    opened = _post(client, court_id, "offline-same", held)
    assert opened.status_code == 201
    again = _post(
        client, court_id, "offline-same", held,
        match_config={"games_per_set": 4, "sets_to_win": 2, "no_advantage": True},
        match_start_time_ms=start_ms,
    )
    assert again.status_code == 200, again.get_json()
    body = again.get_json()
    assert body["score"] == held
    assert body["status"] == "in_progress"
    assert body["match_config"]["no_advantage"] is True
    assert body["started_at"] == iso_from_epoch_ms(start_ms)
    assert _applied(reused_logs) == [True]


def test_a_create_replay_for_a_finished_match_changes_nothing(umpire_app, reused_logs):
    from wyniki import database

    tournament_id = _cup(database, "Finished Replay Cup")
    client = umpire_app.test_client()
    court_id = f"t{tournament_id}-1"
    opened = _post(
        client, court_id, "offline-finished",
        _score(player1_sets=2, player2_sets=0, sets_history=FINAL_HISTORY),
    )
    assert opened.status_code == 201
    match_id = opened.get_json()["id"]
    finished = client.post(
        f"/api/matches/{match_id}/finish",
        json={"finish_reason": "normal"},
    )
    assert finished.status_code == 200
    assert finished.get_json()["winner_name"] == "Ada North"
    before = client.get(f"/api/matches/{match_id}").get_json()

    replay = _post(
        client, court_id, "offline-finished",
        _score(
            player1_sets=2, player2_sets=1,
            sets_history=[*FINAL_HISTORY, {"set_number": 3, "player1_games": 4, "player2_games": 0}],
        ),
        winner_name="Bea South",
        match_config={"games_per_set": 4, "sets_to_win": 2, "no_advantage": True},
    )
    assert replay.status_code == 200
    assert replay.get_json() == before
    assert client.get(f"/api/matches/{match_id}").get_json() == before
    assert _applied(reused_logs) == [False]


def test_a_replay_from_another_courts_session_leaves_the_score(umpire_app, reused_logs, monkeypatch):
    """The director moved the match to court B while the tablet was still court A."""
    from wyniki import database
    from wyniki.config import settings
    from wyniki.services.api_auth import issue_court_token

    monkeypatch.setattr(settings, "court_auth_grace_until", datetime(2020, 1, 1, tzinfo=UTC))
    tournament_id = database.insert_tournament("Moved Court Cup", "2026-12-06", "2026-12-06", active=True)
    database.create_tournament_courts(tournament_id, 2)
    court_b = f"t{tournament_id}-1"
    court_a = f"t{tournament_id}-2"
    client = umpire_app.test_client()
    token_b = {"Authorization": f"Bearer {issue_court_token(court_b)}"}
    token_a = {"Authorization": f"Bearer {issue_court_token(court_a)}"}

    opened = _post(client, court_b, "moved-while-offline", _score(), headers=token_b)
    assert opened.status_code == 201, opened.get_json()
    match_id = opened.get_json()["id"]
    assert opened.get_json()["court_id"] == court_b

    replay = _post(
        client, court_a, "moved-while-offline",
        _score(player1_sets=2, player2_sets=0, sets_history=FINAL_HISTORY),
        headers=token_a,
    )
    assert replay.status_code == 200, replay.get_json()
    body = replay.get_json()
    assert body["id"] == match_id
    assert body["court_id"] == court_b
    assert body["status"] == "in_progress"
    assert (body["score"]["player1_sets"], body["score"]["player2_sets"]) == (0, 0)
    assert body["score"]["sets_history"] == []

    with database.db_conn() as conn:
        stored = conn.execute(
            "SELECT court_id, player1_sets, player2_sets, sets_history, status FROM matches WHERE id = ?",
            (match_id,),
        ).fetchone()
    assert stored["court_id"] == court_b
    assert (stored["player1_sets"], stored["player2_sets"]) == (0, 0)
    assert stored["sets_history"] == "[]"
    assert stored["status"] == "in_progress"
    assert reused_logs[-1] == (
        "match_create_reused",
        {"match_id": match_id, "client_match_uuid": "moved-while-offline", "score_applied": False, "reason": "court_mismatch"},
    )

    # The court that holds the match can still send the later score.
    caught_up = _post(
        client, court_b, "moved-while-offline",
        _score(player1_sets=2, player2_sets=0, sets_history=FINAL_HISTORY),
        headers=token_b,
    )
    assert caught_up.status_code == 200, caught_up.get_json()
    assert caught_up.get_json()["score"]["sets_history"] == FINAL_HISTORY
    assert caught_up.get_json()["score"]["player1_sets"] == 2
    assert reused_logs[-1][1]["score_applied"] is True
