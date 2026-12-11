import pytest
import json
from datetime import datetime, timedelta, UTC
from werkzeug.security import check_password_hash, generate_password_hash


@pytest.fixture()
def app_with_temp_db(tmp_path, monkeypatch):
    db_path = tmp_path / "wyniki.sqlite3"
    monkeypatch.setenv("DATABASE_PATH", str(db_path))

    from wyniki.config import settings

    settings.database_path = str(db_path)

    from flask import Flask
    from wyniki import database
    from wyniki.api import admin
    from wyniki.api.admin_tournaments import blueprint as tournaments_blueprint

    database.init_db()

    app = Flask(__name__)
    app.config["TESTING"] = True
    app.register_blueprint(admin.blueprint)
    app.register_blueprint(tournaments_blueprint)
    return app


@pytest.fixture()
def umpire_app_with_temp_db(tmp_path, monkeypatch):
    db_path = tmp_path / "wyniki-umpire.sqlite3"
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


def _count_table(database, table_name: str, where_clause: str = "", params=()):
    with database.db_conn() as conn:
        cursor = conn.cursor()
        cursor.execute(f"SELECT COUNT(*) AS count FROM {table_name} {where_clause}", params)
        return cursor.fetchone()["count"]


def test_create_match_stores_mobile_client_audit(umpire_app_with_temp_db):
    from wyniki import database

    tournament_id = database.insert_tournament("Audit Cup", "2026-05-25", "2026-05-26", active=True)
    database.create_tournament_courts(tournament_id, 1)

    response = umpire_app_with_temp_db.test_client().post(
        "/api/matches",
        json={
            "court_id": f"t{tournament_id}-1",
            "player1_name": "Audit Player A",
            "player2_name": "Audit Player B",
            "status": "in_progress",
            "score": {
                "player1_sets": 0,
                "player2_sets": 0,
                "player1_games": 0,
                "player2_games": 0,
                "player1_points": 0,
                "player2_points": 0,
                "sets_history": [],
            },
        },
        headers={
            "X-Forwarded-For": "203.0.113.42, 10.0.0.1",
            "User-Agent": "TennisRefereeAndroid/5",
            "X-TennisReferee-Platform": "android",
            "X-TennisReferee-App-Version": "1.2.3",
            "X-TennisReferee-Device": "Samsung SM-X200",
            "X-TennisReferee-Country": "pl",
            "X-TennisReferee-Locale": "pl-PL",
        },
    )

    assert response.status_code == 201
    match_id = response.get_json()["id"]
    with database.db_conn() as conn:
        row = conn.execute(
            """
            SELECT client_info, client_ip, client_country, client_user_agent
            FROM matches
            WHERE id = ?
            """,
            (match_id,),
        ).fetchone()

    client_info = json.loads(row["client_info"])
    assert row["client_ip"] == "203.0.113.42"
    assert row["client_country"] == "PL"
    assert row["client_user_agent"] == "TennisRefereeAndroid/5"
    assert client_info["app"]["platform"] == "android"
    assert client_info["app"]["app_version"] == "1.2.3"
    assert client_info["app"]["device"] == "Samsung SM-X200"


def test_sync_live_score_keeps_in_progress_set_games():
    from types import SimpleNamespace

    from wyniki.api.umpire_api import _sync_live_score_to_court_state
    from wyniki.services.court_manager import _empty_court_state

    court = _empty_court_state()
    court["A"]["set1"] = 1
    court["A"]["points"] = "30"
    match = SimpleNamespace(
        player1_games=1,
        player2_games=0,
        player1_points=0,
        player2_points=0,
        sets_history="[]",
        status="in_progress",
    )

    _sync_live_score_to_court_state(court, match, {"player1_games": 1, "player2_games": 0})

    assert court["A"]["set1"] == 1
    assert court["B"]["set1"] == 0
    assert court["A"]["current_games"] == 1
    assert court["current_set"] == 1

    match.sets_history = json.dumps([{"set_number": 1, "player1_games": 4, "player2_games": 2}])
    match.player1_games = 2
    match.player2_games = 1
    _sync_live_score_to_court_state(court, match)

    assert court["A"]["set1"] == 4
    assert court["B"]["set1"] == 2
    assert court["A"]["set2"] == 2
    assert court["B"]["set2"] == 1
    assert court["current_set"] == 2


def test_sync_live_score_converts_raw_points_to_tennis_display():
    from types import SimpleNamespace

    from wyniki.api.umpire_api import _sync_live_score_to_court_state
    from wyniki.services.court_manager import _empty_court_state

    court = _empty_court_state()
    match = SimpleNamespace(
        player1_games=1,
        player2_games=0,
        player1_points=2,
        player2_points=0,
        sets_history="[]",
        status="in_progress",
    )
    _sync_live_score_to_court_state(court, match)

    assert court["A"]["points"] == "30"
    assert court["B"]["points"] == "0"
    assert court["tie"]["visible"] is False


def test_sync_live_score_keeps_numeric_points_in_set_tiebreak():
    from types import SimpleNamespace

    from wyniki.api.umpire_api import _sync_live_score_to_court_state
    from wyniki.services.court_manager import _empty_court_state

    court = _empty_court_state()
    match = SimpleNamespace(
        player1_games=4,
        player2_games=4,
        player1_points=2,
        player2_points=0,
        sets_history="[]",
        status="in_progress",
    )
    _sync_live_score_to_court_state(court, match, {"is_tiebreak": True})

    assert court["tie"]["visible"] is True
    assert court["tie"]["A"] == 2
    assert court["tie"]["B"] == 0
    assert court["A"]["points"] == "0"


def test_put_score_drops_previous_match_set_columns():
    from wyniki.api.umpire_api import _apply_umpire_put_sets
    from wyniki.services.court_manager import _empty_court_state

    court = _empty_court_state()
    court["A"]["set1"] = 4
    court["B"]["set1"] = 2
    court["A"]["set2"] = 4
    court["B"]["set2"] = 0
    court["sets_detail"] = [{"p1": 4, "p2": 2}, {"p1": 4, "p2": 0}]
    court["current_set"] = 2

    _apply_umpire_put_sets(
        court,
        {
            "player1_games": 1,
            "player2_games": 0,
            "player1_sets": 0,
            "player2_sets": 0,
            "sets_history": [],
        },
        is_super_tiebreak=False,
    )

    assert court["A"]["set1"] == 1
    assert court["B"]["set1"] == 0
    assert court["A"]["set2"] == 0
    assert court["B"]["set2"] == 0
    assert court["A"]["set3"] == 0
    assert court["B"]["set3"] == 0
    assert court["sets_detail"] == []
    assert court["current_set"] == 1


def test_create_match_sets_flags_from_tournament_players(umpire_app_with_temp_db):
    from wyniki import database
    from wyniki.services.court_manager import get_court_state

    tournament_id = database.insert_tournament("Flag Cup", "2026-06-10", "2026-06-11", active=True)
    database.create_tournament_courts(tournament_id, 1)
    database.insert_player(tournament_id, "Jan Kowalski", "B1", "PL", first_name="Jan", last_name="Kowalski", gender="M")
    database.insert_player(tournament_id, "Hans Mueller", "B1", "DE", first_name="Hans", last_name="Mueller", gender="M")

    client = umpire_app_with_temp_db.test_client()
    response = client.post(
        "/api/matches",
        json={
            "court_id": f"t{tournament_id}-1",
            "player1_name": "Jan Kowalski",
            "player2_name": "Hans Mueller",
            "status": "in_progress",
            "score": {
                "player1_sets": 0,
                "player2_sets": 0,
                "player1_games": 0,
                "player2_games": 0,
                "player1_points": 0,
                "player2_points": 0,
                "sets_history": [],
            },
        },
    )

    assert response.status_code == 201
    state = get_court_state(f"t{tournament_id}-1")
    assert state["A"]["flag_code"] == "PL"
    assert state["B"]["flag_code"] == "DE"
    assert "pl.png" in (state["A"]["flag_url"] or "")
    assert "de.png" in (state["B"]["flag_url"] or "")


def test_mobile_create_match_is_idempotent_by_client_uuid(umpire_app_with_temp_db):
    from wyniki import database

    tournament_id = database.insert_tournament("UUID Cup", "2026-05-25", "2026-05-26", active=True)
    database.create_tournament_courts(tournament_id, 1)
    client = umpire_app_with_temp_db.test_client()
    payload = {
        "client_match_uuid": "uuid-match-1",
        "court_id": f"t{tournament_id}-1",
        "player1_name": "UUID Player A",
        "player2_name": "UUID Player B",
        "status": "in_progress",
        "score": {"sets_history": []},
    }

    first = client.post("/api/matches", json=payload)
    second = client.post("/api/matches", json=payload)

    assert first.status_code == 201
    assert second.status_code == 200
    assert second.get_json()["id"] == first.get_json()["id"]
    assert _count_table(database, "matches") == 1


def test_mobile_finish_test_match_skips_history_statistics_and_schedule(umpire_app_with_temp_db):
    from wyniki import database

    tournament_id = database.insert_tournament("Test Finish Cup", "2026-05-25", "2026-05-26", active=True)
    database.create_tournament_courts(tournament_id, 1)
    player1_id = database.insert_player(tournament_id, "Test Player One", "B1", "PL", first_name="Test", last_name="Player One")
    player2_id = database.insert_player(tournament_id, "Test Player Two", "B1", "PL", first_name="Test", last_name="Player Two")
    database.save_bracket_groups(tournament_id, [{"name": "B1 — Grupa A", "players": [player1_id, player2_id]}])
    database.ensure_group_schedule_entries(tournament_id)
    client = umpire_app_with_temp_db.test_client()

    created = client.post("/api/matches", json={
        "client_match_uuid": "test-finish-uuid",
        "court_id": f"t{tournament_id}-1",
        "player1_name": "Test Player One",
        "player2_name": "Test Player Two",
        "status": "in_progress",
        "score": {"sets_history": []},
    })
    assert created.status_code == 201
    match_id = created.get_json()["id"]
    assert any(entry["match_id"] == match_id and entry["status"] == "in_progress" for entry in database.fetch_tournament_schedule(tournament_id))

    finished = client.post(f"/api/matches/{match_id}/finish", json={"finish_reason": "test"})
    stats = client.post("/api/match-statistics", json={"match_id": match_id})

    assert finished.status_code == 200
    assert finished.get_json()["finish_reason"] == "test"
    assert stats.status_code == 200
    assert database.fetch_court_history(tournament_id=tournament_id) == []
    assert _count_table(database, "match_statistics") == 0
    schedule = database.fetch_tournament_schedule(tournament_id)
    assert all(entry["match_id"] is None for entry in schedule)
    assert any(entry["status"] == "planned" for entry in schedule)


def test_mobile_finish_retirement_upserts_history_with_last_score(umpire_app_with_temp_db):
    from wyniki import database

    tournament_id = database.insert_tournament("Retirement Cup", "2026-05-25", "2026-05-26", active=True)
    database.create_tournament_courts(tournament_id, 1)
    client = umpire_app_with_temp_db.test_client()
    created = client.post("/api/matches", json={
        "court_id": f"t{tournament_id}-1",
        "player1_name": "Healthy Player",
        "player2_name": "Injured Player",
        "status": "in_progress",
        "score": {
            "player1_sets": 1,
            "player2_sets": 0,
            "player1_games": 2,
            "player2_games": 1,
            "sets_history": [{"set_number": 1, "player1_games": 4, "player2_games": 2}],
        },
    })
    match_id = created.get_json()["id"]

    first_finish = client.post(
        f"/api/matches/{match_id}/finish",
        json={"finish_reason": "retirement", "injured_player_name": "Injured Player"},
    )
    second_finish = client.post(
        f"/api/matches/{match_id}/finish",
        json={"finish_reason": "retirement", "injured_player_name": "Injured Player"},
    )

    assert first_finish.status_code == 200
    assert second_finish.status_code == 200
    history = database.fetch_court_history(tournament_id=tournament_id)
    assert len(history) == 1
    assert history[0]["finish_reason"] == "retirement"
    assert history[0]["winner_name"] == "Healthy Player"
    assert history[0]["injured_player_name"] == "Injured Player"
    assert history[0]["sets_history"][-1]["unfinished"] is True
    assert history[0]["score_a"] == [4, 2]
    assert history[0]["score_b"] == [2, 1]


def test_mobile_finish_keeps_match_names_when_court_shows_next_pair(umpire_app_with_temp_db):
    from wyniki import database
    from wyniki.services.court_manager import ensure_court_state

    tournament_id = database.insert_tournament("Name Shift Cup", "2026-05-25", "2026-05-26", active=True)
    database.create_tournament_courts(tournament_id, 1)
    court_id = f"t{tournament_id}-1"
    client = umpire_app_with_temp_db.test_client()
    created = client.post("/api/matches", json={
        "court_id": court_id,
        "player1_name": "Finished Player One",
        "player2_name": "Finished Player Two",
        "status": "in_progress",
        "score": {
            "player1_sets": 2,
            "player2_sets": 0,
            "player1_games": 0,
            "player2_games": 0,
            "sets_history": [
                {"set_number": 1, "player1_games": 4, "player2_games": 1},
                {"set_number": 2, "player1_games": 4, "player2_games": 0},
            ],
        },
    })
    match_id = created.get_json()["id"]

    # Next pair already on the overlay before finish POST arrives.
    court_state = ensure_court_state(court_id)
    court_state["A"]["full_name"] = "Next Player One"
    court_state["B"]["full_name"] = "Next Player Two"

    finished = client.post(f"/api/matches/{match_id}/finish", json={"finish_reason": "normal"})
    assert finished.status_code == 200

    history = database.fetch_court_history(tournament_id=tournament_id)
    assert len(history) == 1
    assert history[0]["player_a"] == "Finished Player One"
    assert history[0]["player_b"] == "Finished Player Two"
    assert history[0]["winner_name"] == "Finished Player One"
    assert history[0]["score_a"] == [4, 4]
    assert history[0]["score_b"] == [1, 0]


def test_mobile_finish_walkover_records_the_winner_without_a_score(umpire_app_with_temp_db):
    from wyniki import database

    tournament_id = database.insert_tournament("Walkover Cup", "2026-05-25", "2026-05-26", active=True)
    database.create_tournament_courts(tournament_id, 1)
    player1_id = database.insert_player(tournament_id, "Walk Player One", "B1", "PL", first_name="Walk", last_name="Player One")
    player2_id = database.insert_player(tournament_id, "Walk Player Two", "B1", "PL", first_name="Walk", last_name="Player Two")
    database.save_bracket_groups(tournament_id, [{"name": "B1 — Grupa A", "players": [player1_id, player2_id]}])
    database.ensure_group_schedule_entries(tournament_id)
    client = umpire_app_with_temp_db.test_client()
    created = client.post("/api/matches", json={
        "court_id": f"t{tournament_id}-1",
        "player1_name": "Walk Player One",
        "player2_name": "Walk Player Two",
        "status": "in_progress",
        "score": {"sets_history": []},
    })
    match_id = created.get_json()["id"]

    finished = client.post(
        f"/api/matches/{match_id}/finish",
        json={"finish_reason": "walkover", "winner_name": "Walk Player Two"},
    )

    assert finished.status_code == 200
    payload = finished.get_json()
    assert payload["finish_reason"] == "walkover"
    assert payload["winner_name"] == "Walk Player Two"
    assert payload["score"]["sets_history"] == []
    history = database.fetch_court_history(tournament_id=tournament_id)
    assert len(history) == 1
    assert history[0]["finish_reason"] == "walkover"
    assert history[0]["winner_name"] == "Walk Player Two"
    assert history[0]["score_a"] == []
    assert history[0]["score_b"] == []
    assert any(entry["match_id"] == match_id and entry["status"] == "completed" for entry in database.fetch_tournament_schedule(tournament_id))


def test_a_walkover_before_the_first_point_keeps_its_winner(umpire_app_with_temp_db):
    """The PWA opens the row only at the first point, so a walkover arrives as a create
    that already says "finished", then the finish. 3.12 live test: the row stayed
    "normal" with no winner, the schedule never closed and the court stayed live."""
    from wyniki import database

    tournament_id = database.insert_tournament("Early Walkover Cup", "2026-05-25", "2026-05-26", active=True)
    database.create_tournament_courts(tournament_id, 1)
    player1_id = database.insert_player(tournament_id, "Early One", "B1", "PL", first_name="Early", last_name="One")
    player2_id = database.insert_player(tournament_id, "Early Two", "B1", "PL", first_name="Early", last_name="Two")
    database.save_bracket_groups(tournament_id, [{"name": "B1 — Grupa A", "players": [player1_id, player2_id]}])
    database.ensure_group_schedule_entries(tournament_id)
    client = umpire_app_with_temp_db.test_client()
    created = client.post("/api/matches", json={
        "court_id": f"t{tournament_id}-1",
        "player1_name": "Early One",
        "player2_name": "Early Two",
        "status": "finished",
        "client_match_uuid": "early-walkover",
        "score": {"sets_history": []},
    })
    assert created.status_code == 201
    assert created.get_json()["status"] == "in_progress"

    finished = client.post(
        f"/api/matches/{created.get_json()['id']}/finish",
        json={"finish_reason": "walkover", "winner_name": "Early One"},
    )

    payload = finished.get_json()
    assert payload["status"] == "finished"
    assert payload["finish_reason"] == "walkover"
    assert payload["winner_name"] == "Early One"
    assert any(
        entry["match_id"] == payload["id"] and entry["status"] == "completed"
        for entry in database.fetch_tournament_schedule(tournament_id)
    )


def test_link_schedule_to_match_does_not_overwrite_different_match(umpire_app_with_temp_db):
    from wyniki import database

    tournament_id = database.insert_tournament("Schedule Guard Cup", "2026-05-25", "2026-05-26", active=True)
    player1_id = database.insert_player(tournament_id, "Guard Player One", "B1", "PL", first_name="Guard", last_name="Player One")
    player2_id = database.insert_player(tournament_id, "Guard Player Two", "B1", "PL", first_name="Guard", last_name="Player Two")
    database.save_bracket_groups(tournament_id, [{"name": "B1 — Grupa A", "players": [player1_id, player2_id]}])
    group_id = database.fetch_bracket_groups(tournament_id)[0]["id"]
    database.ensure_group_schedule_entries(tournament_id)

    first_link = database.link_schedule_to_match(
        tournament_id,
        101,
        player1_name="Guard Player One",
        player2_name="Guard Player Two",
        phase="Grupowa",
        bracket_group_id=group_id,
    )
    second_link = database.link_schedule_to_match(
        tournament_id,
        202,
        player1_name="Guard Player Two",
        player2_name="Guard Player One",
        phase="Grupowa",
        bracket_group_id=group_id,
    )

    assert first_link["match_id"] == 101
    assert second_link is None
    schedule = database.fetch_tournament_schedule(tournament_id)
    assert len(schedule) == 1
    assert schedule[0]["match_id"] == 101


def test_second_start_replaces_empty_shell_on_the_same_schedule_slot(umpire_app_with_temp_db):
    from wyniki import database

    tournament_id = database.insert_tournament("Restart Cup", "2026-09-26", "2026-09-26", active=True)
    database.upsert_court(f"t{tournament_id}-1", pin="1111", tournament_id=tournament_id, name="Kort 1", display_order=1)
    with database.db_conn() as conn:
        conn.execute(
            """
            INSERT INTO tournament_schedule (
                tournament_id, day_date, scheduled_time, court_id, court_label,
                phase, player1_name, player2_name, status, source_type, sort_order
            ) VALUES (?, '2026-09-26', '12:45', ?, '1', 'Grupowa', ?, ?, 'planned', 'manual', 1)
            """,
            (tournament_id, f"t{tournament_id}-1", "Katarzyna Pietruszyńska", "Justyna Stopierzyńska"),
        )
        conn.commit()
    schedule_id = database.fetch_tournament_schedule(tournament_id)[0]["id"]
    client = umpire_app_with_temp_db.test_client()
    empty = {
        "player1_sets": 0,
        "player2_sets": 0,
        "player1_games": 0,
        "player2_games": 0,
        "player1_points": 0,
        "player2_points": 0,
        "sets_history": [],
    }

    first = client.post("/api/matches", json={
        "court_id": f"t{tournament_id}-1",
        "schedule_id": schedule_id,
        "client_match_uuid": "leave-and-back",
        "player1_name": "Katarzyna Pietruszyńska",
        "player2_name": "Justyna Stopierzyńska",
        "status": "in_progress",
        "score": empty,
    })
    second = client.post("/api/matches", json={
        "court_id": f"t{tournament_id}-1",
        "schedule_id": schedule_id,
        "client_match_uuid": "real-start",
        "player1_name": "Justyna Stopierzyńska",
        "player2_name": "Katarzyna Pietruszyńska",
        "status": "in_progress",
        "score": empty,
    })

    assert first.status_code == 201
    assert second.status_code == 201
    first_id = first.get_json()["id"]
    second_id = second.get_json()["id"]
    assert first_id != second_id
    slot = database.fetch_tournament_schedule(tournament_id)[0]
    assert slot["match_id"] == second_id
    assert slot["status"] == "in_progress"
    with database.db_conn() as conn:
        shell = conn.execute(
            "SELECT status, finish_reason, schedule_id FROM matches WHERE id = ?",
            (first_id,),
        ).fetchone()
    assert shell["status"] == "finished"
    assert shell["finish_reason"] == "test"
    assert shell["schedule_id"] is None


def test_second_start_does_not_replace_a_match_that_already_has_points(umpire_app_with_temp_db):
    from wyniki import database

    tournament_id = database.insert_tournament("Live Guard Cup", "2026-09-26", "2026-09-26", active=True)
    database.upsert_court(f"t{tournament_id}-1", pin="1111", tournament_id=tournament_id, name="Kort 1", display_order=1)
    with database.db_conn() as conn:
        conn.execute(
            """
            INSERT INTO tournament_schedule (
                tournament_id, day_date, scheduled_time, court_id, court_label,
                phase, player1_name, player2_name, status, source_type, sort_order
            ) VALUES (?, '2026-09-26', '11:15', ?, '2', 'Grupowa', ?, ?, 'planned', 'manual', 1)
            """,
            (tournament_id, f"t{tournament_id}-1", "Michał Orchowski", "Tomasz Gawrych"),
        )
        conn.commit()
    schedule_id = database.fetch_tournament_schedule(tournament_id)[0]["id"]
    client = umpire_app_with_temp_db.test_client()

    first = client.post("/api/matches", json={
        "court_id": f"t{tournament_id}-1",
        "schedule_id": schedule_id,
        "client_match_uuid": "already-playing",
        "player1_name": "Michał Orchowski",
        "player2_name": "Tomasz Gawrych",
        "status": "in_progress",
        "score": {"player1_games": 2, "player2_games": 0, "sets_history": []},
    })
    second = client.post("/api/matches", json={
        "court_id": f"t{tournament_id}-1",
        "schedule_id": schedule_id,
        "client_match_uuid": "another-start",
        "player1_name": "Michał Orchowski",
        "player2_name": "Tomasz Gawrych",
        "status": "in_progress",
        "score": {"sets_history": []},
    })

    assert first.status_code == 201
    assert second.status_code == 201
    slot = database.fetch_tournament_schedule(tournament_id)[0]
    assert slot["match_id"] == first.get_json()["id"]
    with database.db_conn() as conn:
        kept = conn.execute("SELECT status FROM matches WHERE id = ?", (first.get_json()["id"],)).fetchone()
    assert kept["status"] == "in_progress"


def test_link_schedule_to_match_uses_explicit_schedule_id_before_name_heuristic(umpire_app_with_temp_db):
    from wyniki import database

    tournament_id = database.insert_tournament("Explicit Schedule Cup", "2026-05-29", "2026-05-29", active=True)
    database.upsert_tournament_schedule_entries(tournament_id, [
        {
            "day_date": "2026-05-29",
            "scheduled_time": "10:00",
            "court_id": f"t{tournament_id}-1",
            "player1_name": "Explicit Player One",
            "player2_name": "Explicit Player Two",
            "status": "planned",
            "sort_order": 1,
        },
    ])
    # upsert collapses the same pair+phase into one row; a second slot of the
    # same names (e.g. two planned meetings) must be inserted directly.
    with database.db_conn() as conn:
        cursor = conn.cursor()
        now = database._utc_now()
        cursor.execute(
            """
            INSERT INTO tournament_schedule (
                tournament_id, day_date, scheduled_time, court_id, phase,
                player1_name, player2_name, status, sort_order, created_at, updated_at
            ) VALUES (?, '2026-05-29', '11:00', ?, 'Grupowa', ?, ?, 'planned', 2, ?, ?)
            """,
            (
                tournament_id,
                f"t{tournament_id}-1",
                "Explicit Player One",
                "Explicit Player Two",
                now,
                now,
            ),
        )
        conn.commit()
    schedule = database.fetch_tournament_schedule(tournament_id)
    assert len(schedule) == 2
    explicit_schedule_id = schedule[1]["id"]

    linked = database.link_schedule_to_match(
        tournament_id,
        303,
        schedule_id=explicit_schedule_id,
        player1_name="Explicit Player One",
        player2_name="Explicit Player Two",
        status="in_progress",
    )

    assert linked["id"] == explicit_schedule_id
    refreshed = database.fetch_tournament_schedule(tournament_id)
    assert refreshed[0]["match_id"] is None
    assert refreshed[1]["match_id"] == 303
    assert refreshed[1]["status"] == "in_progress"


def test_mobile_suggested_match_uses_selected_court_and_nearest_time(umpire_app_with_temp_db):
    from wyniki import database

    app = umpire_app_with_temp_db
    tournament_id = database.insert_tournament("Suggestion Cup", "2026-05-29", "2026-05-29", active=True)
    database.upsert_court(f"t{tournament_id}-1", pin="1111", tournament_id=tournament_id, name="Kort 1", display_order=1)
    database.upsert_court(f"t{tournament_id}-2", pin="2222", tournament_id=tournament_id, name="Kort 2", display_order=2)
    for first_name, last_name in [
        ("Early", "One"),
        ("Early", "Two"),
        ("Nearest", "One"),
        ("Nearest", "Two"),
        ("OtherCourt", "One"),
        ("OtherCourt", "Two"),
    ]:
        database.insert_player(
            tournament_id,
            f"{first_name} {last_name}",
            "B1",
            "PL",
            first_name=first_name,
            last_name=last_name,
        )
    database.upsert_tournament_schedule_entries(tournament_id, [
        {
            "day_date": "2026-05-29",
            "scheduled_time": "09:00",
            "court_id": f"t{tournament_id}-1",
            "player1_name": "Early One",
            "player2_name": "Early Two",
            "status": "planned",
        },
        {
            "day_date": "2026-05-29",
            "scheduled_time": "10:30",
            "court_id": f"t{tournament_id}-1",
            "player1_name": "Nearest One",
            "player2_name": "Nearest Two",
            "status": "planned",
        },
        {
            "day_date": "2026-05-29",
            "scheduled_time": "10:25",
            "court_id": f"t{tournament_id}-2",
            "player1_name": "OtherCourt One",
            "player2_name": "OtherCourt Two",
            "status": "planned",
        },
    ])

    response = app.test_client().get(
        f"/api/courts/t{tournament_id}-1/suggested-match",
        query_string={"tournament_id": tournament_id, "at": "2026-05-29T10:20:00+00:00"},
    )

    assert response.status_code == 200
    suggestion = response.get_json()["suggestion"]
    assert suggestion["court_id"] == f"t{tournament_id}-1"
    assert suggestion["scheduled_time"] == "10:30"
    assert suggestion["player1_name"] == "Nearest One"
    assert suggestion["player2_name"] == "Nearest Two"
    assert suggestion["player1"]["full_name"] == "Nearest One"
    assert suggestion["player2"]["full_name"] == "Nearest Two"
    assert suggestion["is_doubles"] is False
    assert "partner" not in (suggestion["player1"] or {})
    assert "partner" not in (suggestion["player2"] or {})


def test_a_match_still_waiting_for_a_semifinal_loser_is_not_suggested(umpire_app_with_temp_db):
    """3.12 live test: the PWA offered "Daniel Reyes vs Przegrany: Półfinał 2"."""
    from wyniki import database

    tournament_id = database.insert_tournament("Placeholder Cup", "2026-05-29", "2026-05-29", active=True)
    database.upsert_court(f"t{tournament_id}-1", pin="1111", tournament_id=tournament_id, name="Kort 1", display_order=1)
    for name in ("Ready One", "Ready Two", "Waiting One"):
        first, last = name.split()
        database.insert_player(tournament_id, name, "B1", "PL", first_name=first, last_name=last)
    database.upsert_tournament_schedule_entries(tournament_id, [
        {"day_date": "2026-05-29", "scheduled_time": "10:00", "court_id": f"t{tournament_id}-1",
         "player1_name": "Waiting One", "player2_name": "Przegrany: Półfinał 2", "status": "planned"},
        {"day_date": "2026-05-29", "scheduled_time": "12:00", "court_id": f"t{tournament_id}-1",
         "player1_name": "Ready One", "player2_name": "Ready Two", "status": "planned"},
    ])

    suggestion = umpire_app_with_temp_db.test_client().get(
        f"/api/courts/t{tournament_id}-1/suggested-match",
        query_string={"tournament_id": tournament_id, "at": "2026-05-29T10:00:00+00:00"},
    ).get_json()["suggestion"]

    assert suggestion["player1_name"] == "Ready One"


def test_mobile_create_match_links_explicit_schedule_id(umpire_app_with_temp_db):
    from wyniki import database

    app = umpire_app_with_temp_db
    tournament_id = database.insert_tournament("Mobile Explicit Schedule Cup", "2026-05-29", "2026-05-29", active=True)
    database.upsert_court(f"t{tournament_id}-1", pin="1111", tournament_id=tournament_id, name="Kort 1", display_order=1)
    # Two assigned slots for the same pair: upsert would collapse them by phase+names.
    with database.db_conn() as conn:
        cursor = conn.cursor()
        court_id = f"t{tournament_id}-1"
        for sort_order, scheduled_time in enumerate(("09:00", "10:30"), start=1):
            cursor.execute(
                """
                INSERT INTO tournament_schedule (
                    tournament_id, day_date, scheduled_time, court_id, court_label,
                    phase, player1_name, player2_name, status, source_type, sort_order
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    tournament_id,
                    "2026-05-29",
                    scheduled_time,
                    court_id,
                    "Kort 1",
                    "Grupowa",
                    "Mobile Player One",
                    "Mobile Player Two",
                    "planned",
                    "manual",
                    sort_order,
                ),
            )
        conn.commit()
    schedule = database.fetch_tournament_schedule(tournament_id)
    assert len(schedule) == 2
    schedule_id = schedule[1]["id"]

    response = app.test_client().post("/api/matches", json={
        "court_id": f"t{tournament_id}-1",
        "schedule_id": schedule_id,
        "client_match_uuid": "mobile-schedule-uuid",
        "player1_name": "Mobile Player One",
        "player2_name": "Mobile Player Two",
        "status": "in_progress",
        "score": {"sets_history": []},
    })

    assert response.status_code == 201
    created = response.get_json()
    assert created["schedule_id"] == schedule_id
    refreshed = database.fetch_tournament_schedule(tournament_id)
    assert refreshed[0]["match_id"] is None
    assert refreshed[1]["match_id"] == created["id"]
    assert refreshed[1]["status"] == "in_progress"


def test_admin_courts_show_active_tournaments_only(app_with_temp_db):
    from wyniki import database

    active_id = database.insert_tournament("Active Cup", "2026-04-26", "2026-04-27", active=True)
    inactive_id = database.insert_tournament("Inactive Cup", "2026-04-26", "2026-04-27", active=False)
    database.create_tournament_courts(active_id, 1)
    database.create_tournament_courts(inactive_id, 3)

    response = app_with_temp_db.test_client().get("/admin/api/courts")

    assert response.status_code == 200
    courts = response.get_json()
    assert len(courts) == 1
    assert courts[0]["tournament_id"] == active_id


def test_delete_tournament_removes_owned_data(app_with_temp_db):
    from wyniki import database

    tournament_id = database.insert_tournament("Delete Me", "2026-04-26", "2026-04-27", active=False)
    database.create_tournament_courts(tournament_id, 2)
    player_id = database.insert_player(
        tournament_id,
        "Test Player",
        "E2E",
        "PL",
        first_name="Test",
        last_name="Player",
    )

    with database.db_conn() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO matches (court_id, player1_name, player2_name, status, tournament_id)
            VALUES (?, ?, ?, ?, ?)
            """,
            (f"t{tournament_id}-1", "Test Player", "Other Player", "finished", tournament_id),
        )
        match_id = cursor.lastrowid
        cursor.execute(
            """
            INSERT INTO match_statistics (match_id, winner, match_duration_ms, stats_mode)
            VALUES (?, ?, ?, ?)
            """,
            (match_id, "Test Player", 120000, "basic"),
        )
        cursor.execute(
            """
            INSERT INTO match_history (kort_id, ended_ts, duration_seconds, player_a, player_b, match_id, tournament_id)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (f"t{tournament_id}-1", "2026-04-26T00:00:00Z", 120, "Test Player", "Other Player", match_id, tournament_id),
        )
        cursor.execute(
            "INSERT INTO bracket_groups (tournament_id, name, order_num) VALUES (?, ?, ?)",
            (tournament_id, "A", 1),
        )
        group_id = cursor.lastrowid
        cursor.execute(
            "INSERT INTO bracket_group_players (group_id, player_id, player_name) VALUES (?, ?, ?)",
            (group_id, player_id, "Test Player"),
        )
        cursor.execute(
            """
            INSERT INTO bracket_knockout (tournament_id, phase, position, player1_name, player2_name)
            VALUES (?, ?, ?, ?, ?)
            """,
            (tournament_id, "final", 1, "Test Player", "Other Player"),
        )
        conn.commit()

    database.upsert_tournament_schedule_entries(
        tournament_id,
        [
            {
                "day_date": "2026-04-26",
                "scheduled_time": "10:00",
                "court_id": f"t{tournament_id}-1",
                "category_name": "E2E",
                "phase": "Grupowa",
                "player1_name": "Test Player",
                "player2_name": "Other Player",
                "status": "planned",
            }
        ],
    )

    assert database.delete_tournament(tournament_id) is True
    assert _count_table(database, "tournament_schedule", "WHERE tournament_id = ?", (tournament_id,)) == 0
    assert _count_table(database, "bracket_groups", "WHERE tournament_id = ?", (tournament_id,)) == 0


def test_public_schedule_respects_access_key_and_sorts_entries(full_app_with_temp_db):
    from wyniki import database

    tournament_id = database.insert_tournament(
        "Private Schedule Cup",
        "2026-05-10",
        "2026-05-11",
        active=True,
        is_public=False,
        access_key="schedule-key",
    )
    database.create_tournament_courts(tournament_id, 2)
    database.upsert_tournament_schedule_entries(
        tournament_id,
        [
            {
                "day_date": "2026-05-10",
                "scheduled_time": "11:00",
                "court_id": f"t{tournament_id}-2",
                "category_name": "B1 Kobiety",
                "phase": "Grupowa",
                "player1_name": "Anna A",
                "player2_name": "Anna B",
                "status": "planned",
            },
            {
                "day_date": "2026-05-10",
                "scheduled_time": "09:00",
                "court_id": f"t{tournament_id}-1",
                "category_name": "B1 Kobiety",
                "phase": "Grupowa",
                "player1_name": "Anna C",
                "player2_name": "Anna D",
                "status": "planned",
            },
            {
                "day_date": "2026-05-10",
                "scheduled_time": "08:30",
                "court_id": f"t{tournament_id}-1",
                "category_name": "B1 Kobiety",
                "phase": "Grupowa",
                "player1_name": "Draft A",
                "player2_name": "Draft B",
                "status": "draft",
            },
        ],
    )

    client = full_app_with_temp_db.test_client()
    assert client.get(f"/api/tournament/{tournament_id}/schedule").status_code == 404

    response = client.get(f"/api/tournament/{tournament_id}/schedule?access_key=schedule-key")

    assert response.status_code == 200
    payload = response.get_json()
    matches = payload["days"][0]["categories"][0]["matches"]
    assert [match["scheduled_time"] for match in matches] == ["09:00", "11:00"]
    assert {match["status"] for match in matches} == {"planned"}


def test_admin_planning_groups_endpoint_regenerates_group_schedule(full_app_with_temp_db):
    from wyniki import database

    tournament_id = database.insert_tournament("Planning Groups Cup", "2026-05-10", "2026-05-11", active=True)
    player_ids = [
        database.insert_player(tournament_id, "Alpha One", "B1", "PL", first_name="Alpha", last_name="One", gender="M"),
        database.insert_player(tournament_id, "Alpha Two", "B1", "PL", first_name="Alpha", last_name="Two", gender="M"),
        database.insert_player(tournament_id, "Beta One", "B1", "PL", first_name="Beta", last_name="One", gender="M"),
        database.insert_player(tournament_id, "Beta Two", "B1", "PL", first_name="Beta", last_name="Two", gender="M"),
    ]

    response = full_app_with_temp_db.test_client().put(
        f"/admin/api/tournaments/{tournament_id}/bracket/groups",
        json={
            "groups": [
                {"name": "B1 Mężczyźni — Grupa A", "players": player_ids[:2]},
                {"name": "B1 Mężczyźni — Grupa B", "players": player_ids[2:]},
            ]
        },
    )

    assert response.status_code == 200
    groups = database.fetch_bracket_groups(tournament_id)
    assert [group["name"] for group in groups] == ["B1 Mężczyźni — Grupa A", "B1 Mężczyźni — Grupa B"]
    schedule = database.fetch_tournament_schedule(tournament_id)
    group_entries = [entry for entry in schedule if entry["source_type"] == "group"]
    assert len(group_entries) == 2
    assert {entry["group_name"] for entry in group_entries} == {"B1 Mężczyźni — Grupa A", "B1 Mężczyźni — Grupa B"}


def test_player_import_preview_groups_players_by_start_category(app_with_temp_db):
    from wyniki import database

    tournament_id = database.insert_tournament("Import Preview Cup", "2026-04-26", "2026-04-27", active=True)

    response = app_with_temp_db.test_client().post(
        f"/admin/api/tournaments/{tournament_id}/players/parse-import",
        json={
            "text": "Jan Kowalski B1M PL\nAnna Nowak B1 K\nMaria Test kobiety B2 DE\nPiotr Example B3 men"
        },
    )

    assert response.status_code == 200
    payload = response.get_json()
    assert payload["count"] == 4
    assert {player["gender"] for player in payload["players"]} == {"K", "M"}
    assert {item["start_group"]: item["count"] for item in payload["summary"]} == {
        "B1K": 1,
        "B1M": 1,
        "B2K": 1,
        "B3M": 1,
    }


def test_bulk_import_players_normalizes_gender_category_and_country(app_with_temp_db):
    from wyniki import database

    tournament_id = database.insert_tournament("Import Bulk Cup", "2026-04-26", "2026-04-27", active=True)
    client = app_with_temp_db.test_client()

    response = client.post(
        f"/admin/api/tournaments/{tournament_id}/players/bulk",
        json={
            "players": [
                {
                    "first_name": "Anna",
                    "last_name": "Nowak",
                    "category": "b1",
                    "gender": "kobiety",
                    "country": "pl",
                },
                {
                    "first_name": "Piotr",
                    "last_name": "Kowalski",
                    "category": "B2",
                    "gender": "men",
                    "country": "de",
                },
            ]
        },
    )

    assert response.status_code == 200
    players = database.fetch_players(tournament_id)
    assert [(player["last_name"], player["category"], player["gender"], player["country"]) for player in players] == [
        ("Kowalski", "B2", "M", "DE"),
        ("Nowak", "B1", "K", "PL"),
    ]


def test_player_import_preview_supports_sectioned_start_list(app_with_temp_db):
    from wyniki import database

    tournament_id = database.insert_tournament("Import Sections Cup", "2026-05-22", "2026-05-24", active=True)

    text = """Ýzien dobry
Podaję listę startową Mistrzostw Polski w Blind Tenisie 22-24.05.2026
22.05 po klasyfikacji ok. 19:00 odbędzie się losowanie w kategoriach, gdzie jest zapisanych więcej niż 5 zawodników.
Ostateczny termin odwołań mija 15.05.2026 bez konsekwencji zwrotu kosztów.

B1 Kobiet
Justyna\tSzafranek
Magdalena Kokot-Rybińska
Monika\tDubiel

B1 Mężczyzn
ŝukasz  Chmielewski
Rafał Sudoł
Sławomir\tTolak – Ciszewski

B2 Kobiet
Małgorzata Ignasiak
Katarzyna Pietruszyńska
Justyna Stopierzyńska

B2 Mężczyzn
Mateusz\tCiborowski
Marian\tWywiórski
Michał\tOrchowski
Mariusz\tKowalski
ŝukasz\tKonklewski
Emil\tStopierzynski
Tomasz\tGawrych
Jarosław\tStopierzyński

B3 Kobiet
Kamilla  Malak
Aleksandra  Karakula
Małgorzata  Olkiewicz

B3 Mężczyzna
Damian\tHortecki
Michal\tStypa
Jakub\tMaciejewski
Piotr\tKopyciński
Tomasz\tBłoński
Marcin\tBłoński

B4 Kobiet
Oliwia\tMarciniak
Kinga\tPrzewoźna
Katarzyna\tAntczak

B4 Mężczyzna
Mateusz\tBalwierz
Zbigniew Haftka
Jarosław\tSkarżyński
Kamil\tSzulc
Miłosz\tOpoka
Michał\tStanisławski"""

    response = app_with_temp_db.test_client().post(
        f"/admin/api/tournaments/{tournament_id}/players/parse-import",
        json={"text": text},
    )

    assert response.status_code == 200
    payload = response.get_json()
    assert payload["count"] == 35
    assert payload["needs_attention_count"] == 0
    assert {item["start_group"]: item["count"] for item in payload["summary"]} == {
        "B1K": 3,
        "B1M": 3,
        "B2K": 3,
        "B2M": 8,
        "B3K": 3,
        "B3M": 6,
        "B4K": 3,
        "B4M": 6,
    }


def test_player_import_preview_groups_b34_as_mixed_only_for_configured_tournament(app_with_temp_db):
    from wyniki import database

    tournament_id = database.insert_tournament("Import B34 Mixed Cup", "2026-06-10", "2026-06-12", active=True)
    database.confirm_tournament_categories(
        tournament_id,
        [{"label": "B3/4 Mixed", "hint_bands": ["B3", "B4"]}],
    )

    text = """B3/4 Mixed
Anna Kowalska
Piotr Nowak

Jan Kowalski B34M PL
Maria Test B34 K DE"""

    response = app_with_temp_db.test_client().post(
        f"/admin/api/tournaments/{tournament_id}/players/parse-import",
        json={"text": text},
    )

    assert response.status_code == 200
    payload = response.get_json()
    assert payload["count"] == 4
    assert len(payload["tournament_categories"]) == 1
    assert {item["start_group"]: item["count"] for item in payload["summary"]} == {"B34": 4}


def test_player_import_preview_splits_b34_by_gender_without_mixed_config(app_with_temp_db):
    from wyniki import database

    tournament_id = database.insert_tournament("Import B34 Split Cup", "2026-06-10", "2026-06-12", active=True)

    response = app_with_temp_db.test_client().post(
        f"/admin/api/tournaments/{tournament_id}/players/parse-import",
        json={"text": "Jan Kowalski B34M PL\nMaria Test B34 K DE"},
    )

    assert response.status_code == 200
    payload = response.get_json()
    assert {item["start_group"]: item["count"] for item in payload["summary"]} == {
        "B34K": 1,
        "B34M": 1,
    }


def test_player_import_preview_uses_ai_to_fill_missing_country(app_with_temp_db, monkeypatch):
    from wyniki import database
    from wyniki.api import admin_tournaments

    tournament_id = database.insert_tournament("Import AI Cup", "2026-05-22", "2026-05-24", active=True)

    monkeypatch.setattr(admin_tournaments.settings, 'import_players_ai_api_key', 'test-key')
    monkeypatch.setattr(admin_tournaments.settings, 'import_players_ai_model', 'gemini-2.5-flash')
    monkeypatch.setattr(admin_tournaments.settings, 'import_players_ai_timeout_seconds', 5)

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "text": json.dumps(
                                        {
                                            "players": [
                                                {
                                                    "line_number": 1,
                                                    "first_name": "Jan",
                                                    "last_name": "Kowalski",
                                                    "category": "B1",
                                                    "gender": "M",
                                                    "country": "PL",
                                                    "notes": "Likely Polish player",
                                                },
                                                {
                                                    "line_number": 2,
                                                    "first_name": "Anna",
                                                    "last_name": "Nowak",
                                                    "category": "B1",
                                                    "gender": "K",
                                                    "country": "PL",
                                                    "notes": "Likely Polish player",
                                                },
                                            ]
                                        }
                                    )
                                }
                            ]
                        }
                    }
                ]
            }

    def fake_post(url, json=None, timeout=None, headers=None):
        assert 'gemini-2.5-flash:generateContent' in url
        # the key goes in a header; in the address it would reach the logs with every error
        assert 'test-key' not in url
        assert headers == {'x-goog-api-key': 'test-key'}
        assert json['generationConfig']['responseMimeType'] == 'application/json'
        assert timeout == 5
        return FakeResponse()

    from wyniki.api import player_import

    monkeypatch.setattr(player_import.requests, 'post', fake_post)

    response = app_with_temp_db.test_client().post(
        f"/admin/api/tournaments/{tournament_id}/players/parse-import",
        json={"text": "Jan Kowalski B1M\nAnna Nowak B1K"},
    )

    assert response.status_code == 200
    payload = response.get_json()
    assert payload['count'] == 2
    assert [player['country'] for player in payload['players']] == ['PL', 'PL']
    assert all(player['ai_assisted'] is True for player in payload['players'])
    assert all(player['warnings'] == [] for player in payload['players'])


def test_admin_create_simulation_sets_default_office_password(app_with_temp_db):
    from wyniki import database

    response = app_with_temp_db.test_client().post(
        "/admin/api/tournaments",
        json={
            "name": "Symulacja Office",
            "start_date": "2026-05-01",
            "end_date": "2026-05-02",
            "active": False,
            "court_count": 0,
            "is_simulation": True,
        },
    )

    assert response.status_code == 201
    payload = response.get_json()
    tournament = database.fetch_tournament(int(payload["id"]))
    assert tournament is not None
    assert tournament["has_office_password"] == 1

    with database.db_conn() as conn:
        row = conn.execute(
            "SELECT office_password_hash FROM tournaments WHERE id = ?",
            (int(payload["id"]),),
        ).fetchone()
    assert row is not None
    assert check_password_hash(row["office_password_hash"], "test")


def test_office_slot_auth_returns_token_and_dashboard(full_app_with_temp_db):
    from wyniki import database

    newer_id = database.insert_tournament(
        "Office New",
        "2026-06-10",
        "2026-06-12",
        active=True,
        office_password_hash=generate_password_hash("sekret"),
    )
    database.insert_tournament(
        "Office Old",
        "2026-05-10",
        "2026-05-12",
        active=True,
        office_password_hash=generate_password_hash("inne"),
    )

    client = full_app_with_temp_db.test_client()
    auth_response = client.post("/api/office/1/auth", json={"password": "sekret"})

    assert auth_response.status_code == 200
    auth_payload = auth_response.get_json()
    assert auth_payload["slot"] == 1
    assert auth_payload["tournament"]["id"] == newer_id
    assert auth_payload["token"]

    dashboard_response = client.get(
        "/api/office/1/dashboard",
        headers={"Authorization": f"Bearer {auth_payload['token']}"},
    )
    assert dashboard_response.status_code == 200
    dashboard_payload = dashboard_response.get_json()
    assert dashboard_payload["tournament"]["id"] == newer_id


def test_office_planning_configures_groups_and_schedule(full_app_with_temp_db):
    from wyniki import database

    tournament_id = database.insert_tournament(
        "Office Planning Cup",
        "2026-06-10",
        "2026-06-12",
        active=True,
        office_password_hash=generate_password_hash("sekret"),
    )
    database.create_tournament_courts(tournament_id, 1)
    player_ids = [
        database.insert_player(tournament_id, "Alpha One", "B1", "PL", first_name="Alpha", last_name="One", gender="M"),
        database.insert_player(tournament_id, "Alpha Two", "B1", "PL", first_name="Alpha", last_name="Two", gender="M"),
        database.insert_player(tournament_id, "Beta One", "B1", "PL", first_name="Beta", last_name="One", gender="M"),
        database.insert_player(tournament_id, "Beta Two", "B1", "PL", first_name="Beta", last_name="Two", gender="M"),
    ]

    client = full_app_with_temp_db.test_client()
    assert client.get("/api/office/1/planning").status_code == 401

    auth_response = client.post("/api/office/1/auth", json={"password": "sekret"})
    assert auth_response.status_code == 200
    headers = {"Authorization": f"Bearer {auth_response.get_json()['token']}"}

    planning_response = client.get("/api/office/1/planning", headers=headers)
    assert planning_response.status_code == 200
    assert len(planning_response.get_json()["players"]) == 4

    groups_response = client.put(
        "/api/office/1/planning/groups",
        headers=headers,
        json={
            "groups": [
                {"name": "B1 Mężczyźni — Grupa A", "players": player_ids[:2]},
                {"name": "B1 Mężczyźni — Grupa B", "players": player_ids[2:]},
            ]
        },
    )
    assert groups_response.status_code == 200
    assert [group["name"] for group in groups_response.get_json()["groups"]] == [
        "B1 Mężczyźni — Grupa A",
        "B1 Mężczyźni — Grupa B",
    ]
    group_entries = [entry for entry in database.fetch_tournament_schedule(tournament_id) if entry["source_type"] == "group"]
    assert len(group_entries) == 2

    manual_response = client.post(
        "/api/office/1/schedule",
        headers=headers,
        json={
            "day_date": "2026-06-10",
            "scheduled_time": "18:00",
            "court_id": f"t{tournament_id}-1",
            "category_name": "B1 Mężczyźni",
            "phase": "Dogrywka",
            "player1_name": "Alpha One",
            "player2_name": "Beta One",
            "status": "planned",
        },
    )
    assert manual_response.status_code == 200
    manual_entry = next(entry for entry in manual_response.get_json()["schedule"] if entry["source_type"] == "manual")
    assert manual_entry["scheduled_time"] == "18:00"

    delete_response = client.delete(f"/api/office/1/schedule/{manual_entry['id']}", headers=headers)
    assert delete_response.status_code == 200
    assert all(entry["id"] != manual_entry["id"] for entry in delete_response.get_json()["schedule"])


def test_office_slot_meta_includes_simulation_after_active_tournaments(full_app_with_temp_db):
    from wyniki import database

    with database.db_conn() as conn:
        conn.execute("UPDATE tournaments SET active = 0, is_simulation = 0")
        conn.commit()

    active_id = database.insert_tournament(
        "Office Active",
        "2026-06-10",
        "2026-06-12",
        active=True,
        office_password_hash=generate_password_hash("aktywny"),
    )
    simulation_id = database.insert_tournament(
        "Symulacja 3 MP — etap 2",
        "2026-06-10",
        "2026-06-12",
        active=False,
        is_simulation=True,
        office_password_hash=generate_password_hash("test"),
    )

    client = full_app_with_temp_db.test_client()
    active_meta = client.get("/api/office/1/meta")
    simulation_meta = client.get("/api/office/2/meta")

    assert active_meta.status_code == 200
    assert active_meta.get_json()["tournament"]["id"] == active_id
    assert active_meta.get_json()["tournament"]["active"] is True
    assert active_meta.get_json()["tournament"]["is_simulation"] is False

    assert simulation_meta.status_code == 200
    simulation_payload = simulation_meta.get_json()
    assert simulation_payload["tournament"]["id"] == simulation_id
    assert simulation_payload["tournament"]["active"] is False
    assert simulation_payload["tournament"]["is_simulation"] is True

    auth_response = client.post("/api/office/2/auth", json={"password": "test"})
    assert auth_response.status_code == 200
    assert auth_response.get_json()["tournament"]["id"] == simulation_id


def test_init_db_backfills_missing_simulation_office_password(app_with_temp_db):
    from wyniki import database

    simulation_id = database.insert_tournament(
        "Legacy Sim",
        "2026-07-01",
        "2026-07-02",
        active=False,
        is_simulation=False,
        office_password_hash='',
    )
    assert simulation_id is not None

    with database.db_conn() as conn:
        conn.execute(
            "UPDATE tournaments SET is_simulation = 1, office_password_hash = '' WHERE id = ?",
            (simulation_id,),
        )
        conn.commit()

    database.init_db()

    with database.db_conn() as conn:
        row = conn.execute(
            "SELECT office_password_hash FROM tournaments WHERE id = ?",
            (simulation_id,),
        ).fetchone()
    assert row is not None
    assert check_password_hash(row["office_password_hash"], "test")


def test_tournament_players_are_linked_to_global_players(app_with_temp_db):
    from wyniki import database

    tournament_id = database.insert_tournament("Players Cup", "2026-04-26", "2026-04-27", active=True)

    first_player_id = database.insert_player(
        tournament_id,
        "Ada Nowak",
        "B1",
        "PL",
        first_name="Ada",
        last_name="Nowak",
        gender="F",
    )
    inserted_count = database.bulk_insert_players(
        tournament_id,
        [
            {"first_name": "Ada", "last_name": "Nowak", "category": "B1", "country": "PL", "gender": "F"},
            {"name": "Jan Kowalski", "category": "B2", "country": "PL", "gender": "M"},
        ],
    )

    assert first_player_id is not None
    assert inserted_count == 2
    assert _count_table(database, "global_players") == 2

    players = database.fetch_players(tournament_id)
    assert len(players) == 3
    assert all(player["global_player_id"] for player in players)

    ada_global_ids = {player["global_player_id"] for player in players if player["last_name"] == "Nowak"}
    assert len(ada_global_ids) == 1


def test_simulation_tournament_players_are_not_linked_to_global_players(app_with_temp_db):
    from wyniki import database

    before = _count_table(database, "global_players")
    tournament_id = database.insert_tournament(
        "Simulation Players Cup",
        "2026-04-26",
        "2026-04-27",
        active=True,
        is_simulation=True,
    )
    inserted_count = database.bulk_insert_players(
        tournament_id,
        [
            {"first_name": "Test", "last_name": "Alpha", "category": "B1", "country": "PL", "gender": "M"},
            {"first_name": "Test", "last_name": "Beta", "category": "B2", "country": "PL", "gender": "K"},
        ],
    )

    assert inserted_count == 2
    assert _count_table(database, "global_players") == before

    players = database.fetch_players(tournament_id)
    assert len(players) == 2
    assert all(player["global_player_id"] is None for player in players)


def test_admin_player_routes_require_active_tournament(app_with_temp_db):
    from wyniki import database

    inactive_id = database.insert_tournament("Inactive Players", "2026-04-26", "2026-04-27", active=False)

    response = app_with_temp_db.test_client().get(f"/admin/api/tournaments/{inactive_id}/players")

    assert response.status_code == 409
    assert response.get_json()["error"] == "Tournament is inactive"


def test_admin_player_update_is_scoped_to_tournament(app_with_temp_db):
    from wyniki import database

    first_tournament = database.insert_tournament("First Cup", "2026-04-26", "2026-04-27", active=True)
    second_tournament = database.insert_tournament("Second Cup", "2026-04-26", "2026-04-27", active=True)
    player_id = database.insert_player(
        second_tournament,
        "Scoped Player",
        "B1",
        "PL",
        first_name="Scoped",
        last_name="Player",
    )

    response = app_with_temp_db.test_client().put(
        f"/admin/api/tournaments/{first_tournament}/players/{player_id}",
        json={"first_name": "Wrong", "last_name": "Tournament", "category": "B2", "country": "DE"},
    )

    assert response.status_code == 404
    unchanged = database.fetch_players(second_tournament)[0]
    assert unchanged["first_name"] == "Scoped"
    assert unchanged["country"] == "PL"


def test_mobile_created_player_is_linked_to_global_player(full_app_with_temp_db):
    from wyniki import database

    tournament_id = database.insert_tournament("Mobile Cup", "2026-04-26", "2026-04-27", active=True)
    database.upsert_court("mobile-1", pin="1234", name="1", tournament_id=tournament_id, display_order=1)

    response = full_app_with_temp_db.test_client().post(
        "/api/players",
        json={
            "kort_id": "mobile-1",
            "pin": "1234",
            "first_name": "Mobile",
            "last_name": "Player",
            "category": "B1",
            "country_code": "PL",
        },
    )

    assert response.status_code == 201
    players = database.fetch_players(tournament_id)
    assert len(players) == 1
    assert players[0]["global_player_id"] is not None
    assert _count_table(database, "global_players") == 1


def test_public_tournament_list_includes_inactive_tournaments_with_player_counts(full_app_with_temp_db):
    from wyniki import database

    active_id = database.insert_tournament("Active Public Cup", "2026-04-26", "2026-04-27", active=True)
    inactive_id = database.insert_tournament("Inactive Public Cup", "2026-03-26", "2026-03-27", active=False)
    database.insert_player(active_id, "Active Player", first_name="Active", last_name="Player", country="PL")
    database.insert_player(inactive_id, "Inactive Player", first_name="Inactive", last_name="Player", country="PL")

    response = full_app_with_temp_db.test_client().get("/api/tournament/list")

    assert response.status_code == 200
    tournaments = response.get_json()
    counts = {tournament["name"]: tournament["player_count"] for tournament in tournaments}
    assert counts["Active Public Cup"] == 1
    assert counts["Inactive Public Cup"] == 1


def test_private_simulation_is_hidden_from_public_tournament_endpoints(full_app_with_temp_db):
    from wyniki import database

    public_id = database.insert_tournament("Public Cup", "2026-04-26", "2026-04-27", active=True)
    private_id = database.insert_tournament(
        "Private Simulation",
        "2026-04-26",
        "2026-04-27",
        active=True,
        is_public=False,
        stats_enabled=False,
        is_simulation=True,
        access_key="secret-key",
    )
    stage_id = database.insert_tournament(
        "Private Simulation — etap 2",
        "2026-04-26",
        "2026-04-27",
        active=False,
        is_public=False,
        stats_enabled=False,
        is_simulation=True,
        access_key="secret-key",
    )
    database.insert_player(public_id, "Public Player", first_name="Public", last_name="Player", country="PL")
    database.insert_player(private_id, "Private Player", first_name="Private", last_name="Player", country="PL")
    database.insert_match_history({
        "kort_id": "private-1",
        "ended_ts": "2026-04-26T12:00:00Z",
        "duration_seconds": 1200,
        "player_a": "Private Player",
        "player_b": "Private Opponent",
        "score_a": [4, 4],
        "score_b": [1, 2],
        "category": "B1",
        "phase": "Grupowa",
        "tournament_id": private_id,
    })

    client = full_app_with_temp_db.test_client()
    list_response = client.get("/api/tournament/list")
    active_response = client.get("/api/tournaments/active")
    active_players_response = client.get("/api/players/active")
    hidden_bracket_response = client.get(f"/api/tournament/{private_id}/bracket")
    keyed_bracket_response = client.get(f"/api/tournament/{private_id}/bracket?access_key=secret-key")
    staged_bracket_response = client.get(f"/api/tournament/{private_id}/bracket?access_key=secret-key&etap=2")
    hidden_history_response = client.get(f"/api/tournament/{private_id}/history")
    keyed_history_response = client.get(f"/api/tournament/{private_id}/history?key=secret-key")

    assert list_response.status_code == 200
    public_names = {t["name"] for t in list_response.get_json()}
    active_names = {t["name"] for t in active_response.get_json()}
    assert "Public Cup" in public_names
    assert "Private Simulation" not in public_names
    assert "Public Cup" in active_names
    assert "Private Simulation" in active_names
    assert {p["name"] for p in active_players_response.get_json()} == {"Public Player", "Private Player"}
    assert hidden_bracket_response.status_code == 404
    assert keyed_bracket_response.status_code == 200
    assert keyed_bracket_response.get_json()["tournament"]["name"] == "Private Simulation"
    assert staged_bracket_response.status_code == 200
    assert staged_bracket_response.get_json()["tournament"]["id"] == stage_id
    assert staged_bracket_response.get_json()["tournament"]["name"] == "Private Simulation — etap 2"
    assert hidden_history_response.status_code == 404
    assert keyed_history_response.status_code == 200
    assert keyed_history_response.get_json()[0]["player_a"] == "Private Player"


def test_website_active_ignores_review_simulation_after_event_ends(full_app_with_temp_db):
    from datetime import date, timedelta
    from wyniki import database

    with database.db_conn() as conn:
        conn.execute("UPDATE tournaments SET active = 0")
        conn.commit()

    today = date.today()
    public_id = database.insert_tournament(
        "Finished Public Cup",
        (today - timedelta(days=6)).isoformat(),
        (today - timedelta(days=2)).isoformat(),
        active=True,
    )
    review_id = database.insert_tournament(
        "App Review Access",
        (today - timedelta(days=100)).isoformat(),
        (today + timedelta(days=365)).isoformat(),
        active=True,
        is_simulation=True,
    )
    client = full_app_with_temp_db.test_client()

    assert database.get_active_tournament_id(public_only=True) == public_id
    public_names = {tournament["name"] for tournament in client.get("/api/tournament/list").get_json()}
    assert "Finished Public Cup" in public_names
    assert "App Review Access" not in public_names
    umpire_names = {tournament["name"] for tournament in client.get("/api/tournaments/active").get_json()}
    assert "Finished Public Cup" in umpire_names
    assert "App Review Access" in umpire_names
    assert client.get("/api/tournament/bracket").get_json()["tournament"]["id"] == public_id
    assert client.get(f"/api/tournament/{review_id}/bracket").status_code == 404

    with database.db_conn() as conn:
        conn.execute("UPDATE tournaments SET is_public = 1 WHERE id = ?", (review_id,))
        conn.commit()
    assert database.get_active_tournament_id(public_only=True) == public_id
    assert "App Review Access" not in {
        tournament["name"] for tournament in client.get("/api/tournament/list").get_json()
    }


def test_public_homepage_keeps_finished_event_for_a_week_unless_another_is_live(full_app_with_temp_db):
    from datetime import date, timedelta
    from wyniki import database
    from wyniki.database.tournament_time import today_in, zone

    with database.db_conn() as conn:
        conn.execute("UPDATE tournaments SET active = 0")
        conn.commit()

    today = date.fromisoformat(today_in(zone(None)))  # the tournaments' calendar, not the process's
    finished_id = database.insert_tournament(
        "Just Finished Cup",
        (today - timedelta(days=5)).isoformat(),
        (today - timedelta(days=2)).isoformat(),
        active=True,
    )
    older_id = database.insert_tournament(
        "Older Finished Cup",
        (today - timedelta(days=20)).isoformat(),
        (today - timedelta(days=10)).isoformat(),
        active=True,
    )
    assert database.get_active_tournament_id(public_only=True) == finished_id

    live_id = database.insert_tournament(
        "Live Cup",
        today.isoformat(),
        (today + timedelta(days=2)).isoformat(),
        active=True,
    )
    assert database.get_active_tournament_id(public_only=True) == live_id
    assert database.get_active_tournament_id(public_only=True) != older_id


def test_public_history_defaults_to_active_public_tournament(full_app_with_temp_db):
    from wyniki import database

    with database.db_conn() as conn:
        conn.execute("UPDATE tournaments SET active = 0")
        conn.commit()

    inactive_id = database.insert_tournament("Inactive Public Cup", "2026-04-26", "2026-04-27", active=False)
    private_id = database.insert_tournament(
        "Private Simulation",
        "2026-04-26",
        "2026-04-27",
        active=True,
        is_public=False,
        stats_enabled=False,
        is_simulation=True,
        access_key="secret-key",
    )
    active_id = database.insert_tournament("Active Public Cup", "2026-04-26", "2026-04-27", active=True)
    database.insert_match_history({
        "kort_id": "inactive-1",
        "ended_ts": "2026-04-26T10:00:00Z",
        "duration_seconds": 1200,
        "player_a": "Inactive Player",
        "player_b": "Inactive Opponent",
        "score_a": [4, 4],
        "score_b": [1, 2],
        "category": "B1",
        "phase": "Grupowa",
        "tournament_id": inactive_id,
    })
    database.insert_match_history({
        "kort_id": "private-1",
        "ended_ts": "2026-04-26T11:00:00Z",
        "duration_seconds": 1200,
        "player_a": "Private Player",
        "player_b": "Private Opponent",
        "score_a": [4, 4],
        "score_b": [1, 2],
        "category": "B1",
        "phase": "Grupowa",
        "tournament_id": private_id,
    })
    database.insert_match_history({
        "kort_id": "active-1",
        "ended_ts": "2026-04-26T12:00:00Z",
        "duration_seconds": 1200,
        "player_a": "Active Player",
        "player_b": "Active Opponent",
        "score_a": [4, 4],
        "score_b": [1, 2],
        "category": "B1",
        "phase": "Grupowa",
        "tournament_id": active_id,
    })

    client = full_app_with_temp_db.test_client()
    default_response = client.get("/api/history")
    inactive_response = client.get(f"/api/history?tournament_id={inactive_id}")
    private_response = client.get(f"/api/history?tournament_id={private_id}")

    assert default_response.status_code == 200
    assert [match["player_a"] for match in default_response.get_json()] == ["Active Player"]

    assert inactive_response.status_code == 200
    assert [match["player_a"] for match in inactive_response.get_json()] == ["Inactive Player"]

    assert private_response.status_code == 200
    assert private_response.get_json() == []


def test_rehydrate_live_courts_skips_stale_in_progress_matches(full_app_with_temp_db):
    from wyniki import database
    from wyniki.init_state import rehydrate_live_courts
    from wyniki.services.court_manager import COURTS, STATE_LOCK, refresh_courts_from_db

    with database.db_conn() as conn:
        conn.execute("UPDATE tournaments SET active = 0")
        conn.commit()

    tournament_id = database.insert_tournament("Fresh Live Cup", "2026-05-25", "2026-05-25", active=True)
    database.create_tournament_courts(tournament_id, 2)
    now = datetime.now(UTC)
    stale_time = (now - timedelta(days=2)).isoformat()
    fresh_time = now.isoformat()

    with database.db_conn() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO matches (court_id, player1_name, player2_name, status, tournament_id, created_at, updated_at)
            VALUES (?, ?, ?, 'in_progress', ?, ?, ?)
            """,
            (f"t{tournament_id}-1", "Stale A", "Stale B", tournament_id, stale_time, stale_time),
        )
        cursor.execute(
            """
            INSERT INTO matches (court_id, player1_name, player2_name, status, tournament_id, created_at, updated_at)
            VALUES (?, ?, ?, 'in_progress', ?, ?, ?)
            """,
            (f"t{tournament_id}-2", "Fresh A", "Fresh B", tournament_id, fresh_time, fresh_time),
        )
        conn.commit()

    with STATE_LOCK:
        COURTS.clear()
    refresh_courts_from_db(database.fetch_courts(active_only=True))

    with full_app_with_temp_db.app_context():
        restored = rehydrate_live_courts()

    assert restored == 1
    assert COURTS[f"t{tournament_id}-1"]["match_status"]["active"] is False
    assert COURTS[f"t{tournament_id}-2"]["match_status"]["active"] is True
    assert COURTS[f"t{tournament_id}-2"]["A"]["surname"] == "Fresh A"


def test_stats_disabled_tournament_does_not_count_in_public_player_stats(full_app_with_temp_db):
    from wyniki import database

    public_id = database.insert_tournament("Stats Cup", "2026-04-26", "2026-04-27", active=True)
    simulation_id = database.insert_tournament(
        "Stats Simulation",
        "2026-04-26",
        "2026-04-27",
        active=False,
        is_public=False,
        stats_enabled=False,
        is_simulation=True,
        access_key="stats-key",
    )
    public_player_id = database.insert_player(
        public_id,
        "Ada Nowak",
        "B1",
        "PL",
        first_name="Ada",
        last_name="Nowak",
        gender="F",
    )
    database.insert_player(
        simulation_id,
        "Ada Nowak",
        "B1",
        "PL",
        first_name="Ada",
        last_name="Nowak",
        gender="F",
    )
    database.insert_match_history({
        "kort_id": "public-1",
        "ended_ts": "2026-04-26T10:00:00Z",
        "duration_seconds": 1200,
        "player_a": "Ada Nowak",
        "player_b": "Public Opponent",
        "score_a": [4, 4],
        "score_b": [1, 2],
        "category": "B1",
        "phase": "Grupowa",
        "tournament_id": public_id,
    })
    database.insert_match_history({
        "kort_id": "sim-1",
        "ended_ts": "2026-04-26T11:00:00Z",
        "duration_seconds": 1200,
        "player_a": "Ada Nowak",
        "player_b": "Simulation Opponent",
        "score_a": [4, 4],
        "score_b": [1, 2],
        "category": "B1",
        "phase": "Grupowa",
        "tournament_id": simulation_id,
    })

    public_player = next(p for p in database.fetch_players(public_id) if p["id"] == public_player_id)
    client = full_app_with_temp_db.test_client()

    players_response = client.get("/api/players/all")
    profile_response = client.get(f"/api/players/{public_player['global_player_id']}/profile?global=1")
    admin_global_response = client.get(f"/admin/api/global-players/{public_player['global_player_id']}")

    assert players_response.status_code == 200
    players = players_response.get_json()
    ada = next(player for player in players if player["name"] == "Ada Nowak")
    assert ada["matches_played"] == 1
    assert ada["wins"] == 1

    assert profile_response.status_code == 200
    profile = profile_response.get_json()
    assert profile["career"]["tournaments"] == 1
    assert profile["career"]["matches"] == 1
    assert [t["tournament_name"] for t in profile["tournaments"]] == ["Stats Cup"]

    assert admin_global_response.status_code == 200
    assert admin_global_response.get_json()["tournaments_count"] == 1


def test_group_completion_auto_generates_category_knockout_and_prefixed_semifinals_advance(full_app_with_temp_db):
    from wyniki import database

    tournament_id = database.insert_tournament("Auto Bracket Cup", "2026-04-26", "2026-04-27", active=True)

    players_by_group = {
        "B1 Kobiety — Grupa A": [
            database.insert_player(tournament_id, "Anna A1", "B1 Kobiety", "PL", first_name="Anna", last_name="A1"),
            database.insert_player(tournament_id, "Anna A2", "B1 Kobiety", "PL", first_name="Anna", last_name="A2"),
        ],
        "B1 Kobiety — Grupa B": [
            database.insert_player(tournament_id, "Anna B1", "B1 Kobiety", "PL", first_name="Anna", last_name="B1"),
            database.insert_player(tournament_id, "Anna B2", "B1 Kobiety", "PL", first_name="Anna", last_name="B2"),
        ],
        "B2 Mężczyźni — Grupa A": [
            database.insert_player(tournament_id, "Bartek A1", "B2 Mężczyźni", "PL", first_name="Bartek", last_name="A1"),
            database.insert_player(tournament_id, "Bartek A2", "B2 Mężczyźni", "PL", first_name="Bartek", last_name="A2"),
        ],
        "B2 Mężczyźni — Grupa B": [
            database.insert_player(tournament_id, "Bartek B1", "B2 Mężczyźni", "PL", first_name="Bartek", last_name="B1"),
            database.insert_player(tournament_id, "Bartek B2", "B2 Mężczyźni", "PL", first_name="Bartek", last_name="B2"),
        ],
    }
    database.save_bracket_groups(
        tournament_id,
        [{"name": group_name, "players": player_ids} for group_name, player_ids in players_by_group.items()],
    )
    group_ids = {group["name"]: group["id"] for group in database.fetch_bracket_groups(tournament_id)}

    with database.db_conn() as conn:
        cursor = conn.cursor()

        def insert_finished_match(player1: str, player2: str, phase: str, player1_sets: int, player2_sets: int, created_at: str, group_name: str | None = None) -> int:
            if player1_sets > player2_sets:
                set1 = {"set_number": 1, "player1_games": 4, "player2_games": 1}
                set2 = {"set_number": 2, "player1_games": 4, "player2_games": 2}
            else:
                set1 = {"set_number": 1, "player1_games": 1, "player2_games": 4}
                set2 = {"set_number": 2, "player1_games": 2, "player2_games": 4}
            cursor.execute(
                """
                INSERT INTO matches (
                    court_id, player1_name, player2_name, status, tournament_id, bracket_group_id, phase,
                    player1_sets, player2_sets, sets_history, created_at, updated_at
                ) VALUES (?, ?, ?, 'finished', ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    f"t{tournament_id}-1",
                    player1,
                    player2,
                    tournament_id,
                    group_ids.get(group_name),
                    phase,
                    player1_sets,
                    player2_sets,
                    json.dumps([set1, set2]),
                    created_at,
                    created_at,
                ),
            )
            return cursor.lastrowid

        insert_finished_match("Anna A1", "Anna A2", "Grupowa", 2, 0, "2026-04-26T09:00:00", "B1 Kobiety — Grupa A")
        insert_finished_match("Anna B1", "Anna B2", "Grupowa", 0, 2, "2026-04-26T10:00:00", "B1 Kobiety — Grupa B")
        insert_finished_match("Bartek A1", "Bartek A2", "Grupowa", 2, 0, "2026-04-26T11:00:00", "B2 Mężczyźni — Grupa A")
        conn.commit()

    first = database.maybe_generate_knockout_from_completed_groups(tournament_id)
    assert first["status"] == "ok"
    knockout_after_b1 = database.fetch_bracket_knockout(tournament_id)
    b1_semis_early = [slot for slot in knockout_after_b1 if slot["phase"] == "B1 Kobiety — Półfinał"]
    b2_semis_early = [slot for slot in knockout_after_b1 if slot["phase"] == "B2 Mężczyźni — Półfinał"]
    assert len(b1_semis_early) == 2
    assert b2_semis_early == []
    assert {(slot["player1_name"], slot["player2_name"]) for slot in b1_semis_early} == {
        ("Anna A1", "Anna B1"),
        ("Anna B2", "Anna A2"),
    }

    with database.db_conn() as conn:
        cursor = conn.cursor()
        insert_finished_match("Bartek B1", "Bartek B2", "Grupowa", 2, 0, "2026-04-26T12:00:00", "B2 Mężczyźni — Grupa B")
        conn.commit()

    generated = database.maybe_generate_knockout_from_completed_groups(tournament_id)
    assert generated["status"] == "ok"

    knockout_slots = database.fetch_bracket_knockout(tournament_id)
    assert len(knockout_slots) == 8
    b1_semis = [slot for slot in knockout_slots if slot["phase"] == "B1 Kobiety — Półfinał"]
    b2_semis = [slot for slot in knockout_slots if slot["phase"] == "B2 Mężczyźni — Półfinał"]
    assert {(slot["player1_name"], slot["player2_name"]) for slot in b1_semis} == {
        ("Anna A1", "Anna B1"),
        ("Anna B2", "Anna A2"),
    }
    assert {(slot["player1_name"], slot["player2_name"]) for slot in b2_semis} == {
        ("Bartek A1", "Bartek B2"),
        ("Bartek B1", "Bartek A2"),
    }

    with database.db_conn() as conn:
        cursor = conn.cursor()
        semifinal_slot = next(slot for slot in knockout_slots if slot["phase"] == "B1 Kobiety — Półfinał" and slot["position"] == 1)
        cursor.execute(
            """
            UPDATE bracket_knockout
            SET player1_name = ?, player2_name = ?
            WHERE tournament_id = ? AND phase = ? AND position = 1
            """,
            ("Zwycięzca PF1", "Zwycięzca PF2", tournament_id, "B1 Kobiety — Finał"),
        )
        cursor.execute(
            """
            UPDATE bracket_knockout
            SET player1_name = ?, player2_name = ?
            WHERE tournament_id = ? AND phase = ? AND position = 1
            """,
            ("Przegrany PF1", "Przegrany PF2", tournament_id, "B1 Kobiety — o 3. miejsce"),
        )
        match_id = insert_finished_match(
            semifinal_slot["player1_name"],
            semifinal_slot["player2_name"],
            "Pucharowa",
            2,
            0,
            "2026-04-26T13:00:00",
        )
        conn.commit()

    with full_app_with_temp_db.app_context():
        assert database.advance_knockout(match_id, tournament_id) is True

    refreshed_slots = database.fetch_bracket_knockout(tournament_id)
    b1_sf1 = next(slot for slot in refreshed_slots if slot["phase"] == "B1 Kobiety — Półfinał" and slot["position"] == 1)
    b1_final = next(slot for slot in refreshed_slots if slot["phase"] == "B1 Kobiety — Finał")
    b1_third = next(slot for slot in refreshed_slots if slot["phase"] == "B1 Kobiety — o 3. miejsce")
    assert b1_sf1["winner_name"] == "Anna A1"
    assert b1_final["player1_name"] == "Anna A1"
    assert b1_third["player1_name"] == "Anna B1"


def test_shifted_history_names_do_not_complete_unfinished_group(full_app_with_temp_db):
    """History linked to another match must not inflate this group's finished count."""
    from wyniki import database

    tournament_id = database.insert_tournament("Phantom History Cup", "2026-04-26", "2026-04-27", active=True)
    players = {
        "A1": database.insert_player(tournament_id, "Group A One", "B3", "PL", first_name="Group", last_name="A One"),
        "A2": database.insert_player(tournament_id, "Group A Two", "B3", "PL", first_name="Group", last_name="A Two"),
        "A3": database.insert_player(tournament_id, "Group A Three", "B3", "PL", first_name="Group", last_name="A Three"),
        "A4": database.insert_player(tournament_id, "Group A Four", "B3", "PL", first_name="Group", last_name="A Four"),
        "B1": database.insert_player(tournament_id, "Group B One", "B3", "PL", first_name="Group", last_name="B One"),
        "B2": database.insert_player(tournament_id, "Group B Two", "B3", "PL", first_name="Group", last_name="B Two"),
        "B3": database.insert_player(tournament_id, "Group B Three", "B3", "PL", first_name="Group", last_name="B Three"),
    }
    database.save_bracket_groups(
        tournament_id,
        [
            {"name": "B3 — Grupa A", "players": [players["A1"], players["A2"], players["A3"], players["A4"]]},
            {"name": "B3 — Grupa B", "players": [players["B1"], players["B2"], players["B3"]]},
        ],
    )
    groups = {group["name"]: group["id"] for group in database.fetch_bracket_groups(tournament_id)}
    group_a = groups["B3 — Grupa A"]
    group_b = groups["B3 — Grupa B"]

    with database.db_conn() as conn:
        cursor = conn.cursor()

        def insert_finished(player1, player2, group_id, created_at):
            cursor.execute(
                """
                INSERT INTO matches (
                    court_id, player1_name, player2_name, status, tournament_id, bracket_group_id, phase,
                    player1_sets, player2_sets, finish_reason, winner_name, sets_history, created_at, updated_at
                ) VALUES (?, ?, ?, 'finished', ?, ?, 'Grupowa', 2, 0, 'normal', ?, ?, ?, ?)
                """,
                (
                    f"t{tournament_id}-1",
                    player1,
                    player2,
                    tournament_id,
                    group_id,
                    player1,
                    json.dumps([
                        {"set_number": 1, "player1_games": 4, "player2_games": 0},
                        {"set_number": 2, "player1_games": 4, "player2_games": 1},
                    ]),
                    created_at,
                    created_at,
                ),
            )
            return cursor.lastrowid

        # Four of six group-A matches; two remain for Sunday.
        insert_finished("Group A One", "Group A Three", group_a, "2026-04-26T09:00:00")
        insert_finished("Group A Two", "Group A Four", group_a, "2026-04-26T10:00:00")
        insert_finished("Group A One", "Group A Four", group_a, "2026-04-26T11:00:00")
        insert_finished("Group A Two", "Group A Three", group_a, "2026-04-26T12:00:00")
        # Group B complete.
        insert_finished("Group B One", "Group B Two", group_b, "2026-04-26T13:00:00")
        insert_finished("Group B One", "Group B Three", group_b, "2026-04-26T14:00:00")
        foreign_match_id = insert_finished("Group B Two", "Group B Three", group_b, "2026-04-26T15:00:00")
        conn.commit()

    # Name-shifted history: foreign match_id, but both names from unfinished group A.
    database.insert_match_history({
        "kort_id": f"t{tournament_id}-1",
        "ended_ts": "2026-04-26T15:00:00Z",
        "duration_seconds": 1800,
        "player_a": "Group A Three",
        "player_b": "Group A Four",
        "score_a": [4, 4],
        "score_b": [0, 0],
        "category": "B3",
        "phase": "Grupowa",
        "tournament_id": tournament_id,
        "match_id": foreign_match_id,
        "winner_name": "Group B Two",
        "finish_reason": "normal",
    })
    # Second phantom row that used to push the count from 4 to 6.
    database.insert_match_history({
        "kort_id": f"t{tournament_id}-1",
        "ended_ts": "2026-04-26T15:30:00Z",
        "duration_seconds": 1800,
        "player_a": "Group A One",
        "player_b": "Group A Two",
        "score_a": [4, 4],
        "score_b": [0, 0],
        "category": "B3",
        "phase": "Grupowa",
        "tournament_id": tournament_id,
        "match_id": foreign_match_id,
        "winner_name": "Group B Two",
        "finish_reason": "normal",
    })

    assert database.count_finished_group_matches(tournament_id, group_a) == 4
    assert database.expected_group_matches_count(tournament_id, group_a, 4) == 6

    generated = database.maybe_generate_knockout_from_completed_groups(tournament_id)
    assert generated["status"] in {"ok", "skipped", "pending"}
    semis = [
        slot for slot in database.fetch_bracket_knockout(tournament_id)
        if slot["phase"] == "B3 — Półfinał"
    ]
    # Group A is incomplete, so the unit must not seed real A names into semis.
    real_a_names = {"Group A One", "Group A Two", "Group A Three", "Group A Four"}
    for slot in semis:
        assert slot["player1_name"] not in real_a_names
        assert slot["player2_name"] not in real_a_names


def test_legacy_history_without_a_match_does_not_count_toward_the_group(full_app_with_temp_db):
    from wyniki import database

    tournament_id = database.insert_tournament("Legacy Count Cup", "2026-04-26", "2026-04-27", active=True)
    p1 = database.insert_player(tournament_id, "Legacy One", "B1", "PL", first_name="Legacy", last_name="One")
    p2 = database.insert_player(tournament_id, "Legacy Two", "B1", "PL", first_name="Legacy", last_name="Two")
    p3 = database.insert_player(tournament_id, "Legacy Three", "B1", "PL", first_name="Legacy", last_name="Three")
    database.save_bracket_groups(
        tournament_id,
        [{"name": "B1 — Grupa A", "players": [p1, p2, p3]}],
    )
    group_id = database.fetch_bracket_groups(tournament_id)[0]["id"]
    database.insert_match_history({
        "kort_id": "legacy-1",
        "ended_ts": "2026-04-26T10:00:00Z",
        "duration_seconds": 1800,
        "player_a": "Legacy One",
        "player_b": "Legacy Two",
        "score_a": [4, 4],
        "score_b": [1, 2],
        "category": "B1",
        "phase": "Grupowa",
        "tournament_id": tournament_id,
        "finish_reason": "normal",
    })

    assert database.count_finished_group_matches(tournament_id, group_id) == 0


def test_schedule_office_and_knockout_flow_reaches_winners(full_app_with_temp_db):
    from wyniki import database

    with database.db_conn() as conn:
        conn.execute("UPDATE tournaments SET active = 0, is_simulation = 0")
        conn.commit()

    tournament_id = database.insert_tournament(
        "Schedule Flow Cup",
        "2026-05-10",
        "2026-05-11",
        active=True,
        office_password_hash=generate_password_hash("plan"),
    )
    courts = database.create_tournament_courts(tournament_id, 2)
    players = {
        "Alpha One": database.insert_player(tournament_id, "Alpha One", "B1", "PL", first_name="Alpha", last_name="One"),
        "Alpha Two": database.insert_player(tournament_id, "Alpha Two", "B1", "PL", first_name="Alpha", last_name="Two"),
        "Beta One": database.insert_player(tournament_id, "Beta One", "B1", "PL", first_name="Beta", last_name="One"),
        "Beta Two": database.insert_player(tournament_id, "Beta Two", "B1", "PL", first_name="Beta", last_name="Two"),
    }
    assert database.save_bracket_groups(
        tournament_id,
        [
            {"name": "B1 — Grupa A", "players": [players["Alpha One"], players["Alpha Two"]]},
            {"name": "B1 — Grupa B", "players": [players["Beta One"], players["Beta Two"]]},
        ],
    ) is True

    initial_schedule = database.fetch_tournament_schedule(tournament_id)
    group_entries = [entry for entry in initial_schedule if entry["source_type"] == "group"]
    assert len(group_entries) == 2
    assert {entry["status"] for entry in group_entries} == {"draft"}

    client = full_app_with_temp_db.test_client()
    auth_response = client.post("/api/office/1/auth", json={"password": "plan"})
    assert auth_response.status_code == 200
    token = auth_response.get_json()["token"]
    headers = {"Authorization": f"Bearer {token}"}

    first_entry = group_entries[0]
    schedule_update = client.patch(
        f"/api/office/1/schedule/{first_entry['id']}",
        headers=headers,
        json={
            "day_date": "2026-05-10",
            "scheduled_time": "09:30",
            "court_id": courts[0],
            "status": "planned",
            "notes_public": "Godzina orientacyjna",
        },
    )
    assert schedule_update.status_code == 200
    assert schedule_update.get_json()["schedule_entry"]["court_id"] == courts[0]

    public_schedule = client.get(f"/api/tournament/{tournament_id}/schedule")
    assert public_schedule.status_code == 200
    public_days = public_schedule.get_json()["days"]
    assert len(public_days) == 1
    public_matches = public_days[0]["categories"][0]["matches"]
    assert len(public_matches) == 1
    assert public_matches[0]["status"] == "planned"

    groups = database.fetch_bracket_groups(tournament_id)
    group_ids = {group["name"]: group["id"] for group in groups}

    def add_office_group_result(group_name: str, player1: str, player2: str):
        return client.post(
            "/api/office/1/group-matches",
            headers=headers,
            json={
                "group_id": group_ids[group_name],
                "player1_name": player1,
                "player2_name": player2,
                "sets": [
                    {"player1_games": 4, "player2_games": 1},
                    {"player1_games": 4, "player2_games": 2},
                ],
            },
        )

    first_group_result = add_office_group_result("B1 — Grupa A", "Alpha One", "Alpha Two")
    assert first_group_result.status_code == 201
    assert first_group_result.get_json()["knockout_generation"]["status"] == "pending"

    second_group_result = add_office_group_result("B1 — Grupa B", "Beta One", "Beta Two")
    assert second_group_result.status_code == 201
    assert second_group_result.get_json()["knockout_generation"]["status"] == "ok"

    schedule_after_groups = database.fetch_tournament_schedule(tournament_id)
    assert len([entry for entry in schedule_after_groups if entry["source_type"] == "group" and entry["status"] == "completed"]) == 2
    semifinal_entries = [entry for entry in schedule_after_groups if entry["source_type"] == "knockout" and "Półfinał" in entry["phase"]]
    assert len(semifinal_entries) == 2

    semifinal_update = client.patch(
        f"/api/office/1/schedule/{semifinal_entries[0]['id']}",
        headers=headers,
        json={"day_date": "2026-05-10", "scheduled_time": "12:00", "court_id": courts[1], "status": "planned"},
    )
    assert semifinal_update.status_code == 200

    from wyniki.db_models import Match, db

    def create_finished_knockout_match(player1: str, player2: str, player1_wins: bool, stamp: str) -> int:
        if player1_wins:
            player1_sets, player2_sets = 2, 0
            sets_history = [
                {"set_number": 1, "player1_games": 4, "player2_games": 1},
                {"set_number": 2, "player1_games": 4, "player2_games": 2},
            ]
        else:
            player1_sets, player2_sets = 0, 2
            sets_history = [
                {"set_number": 1, "player1_games": 1, "player2_games": 4},
                {"set_number": 2, "player1_games": 2, "player2_games": 4},
            ]
        match = Match(
            court_id=courts[0],
            player1_name=player1,
            player2_name=player2,
            status="finished",
            tournament_id=tournament_id,
            phase="Pucharowa",
            player1_sets=player1_sets,
            player2_sets=player2_sets,
            sets_history=json.dumps(sets_history),
            created_at=stamp,
            updated_at=stamp,
        )
        db.session.add(match)
        db.session.commit()
        return match.id

    with full_app_with_temp_db.app_context():
        assert database.advance_knockout(
            create_finished_knockout_match("Alpha One", "Beta Two", True, "2026-05-10T12:00:00"),
            tournament_id,
        ) is True
        assert database.advance_knockout(
            create_finished_knockout_match("Beta One", "Alpha Two", True, "2026-05-10T13:00:00"),
            tournament_id,
        ) is True

    schedule_after_semis = database.fetch_tournament_schedule(tournament_id)
    final_entry = next(entry for entry in schedule_after_semis if entry["source_type"] == "knockout" and entry["phase"] == "B1 — Finał")
    third_entry = next(entry for entry in schedule_after_semis if entry["source_type"] == "knockout" and entry["phase"] == "B1 — o 3. miejsce")
    assert (final_entry["player1_name"], final_entry["player2_name"]) == ("Alpha One", "Beta One")
    assert (third_entry["player1_name"], third_entry["player2_name"]) == ("Beta Two", "Alpha Two")

    client.patch(
        f"/api/office/1/schedule/{final_entry['id']}",
        headers=headers,
        json={"day_date": "2026-05-10", "scheduled_time": "15:00", "court_id": courts[0], "status": "planned"},
    )
    client.patch(
        f"/api/office/1/schedule/{third_entry['id']}",
        headers=headers,
        json={"day_date": "2026-05-10", "scheduled_time": "14:30", "court_id": courts[1], "status": "planned"},
    )

    with full_app_with_temp_db.app_context():
        assert database.advance_knockout(
            create_finished_knockout_match("Alpha One", "Beta One", True, "2026-05-10T15:00:00"),
            tournament_id,
        ) is True
        assert database.advance_knockout(
            create_finished_knockout_match("Beta Two", "Alpha Two", True, "2026-05-10T14:30:00"),
            tournament_id,
        ) is True

    final_slots = database.fetch_bracket_knockout(tournament_id)
    final_slot = next(slot for slot in final_slots if slot["phase"] == "B1 — Finał")
    third_slot = next(slot for slot in final_slots if slot["phase"] == "B1 — o 3. miejsce")
    assert final_slot["winner_name"] == "Alpha One"
    assert third_slot["winner_name"] == "Beta Two"

    office_dashboard = client.get("/api/office/1/dashboard", headers=headers)
    assert office_dashboard.status_code == 200
    office_schedule = office_dashboard.get_json()["schedule"]
    assert any(entry["phase"] == "B1 — Finał" and entry["status"] == "completed" for entry in office_schedule)
    assert any(entry["phase"] == "B1 — o 3. miejsce" and entry["status"] == "completed" for entry in office_schedule)


def test_office_dashboard_exposes_and_closes_generated_knockout_slot(full_app_with_temp_db):
    from wyniki import database

    with database.db_conn() as conn:
        conn.execute("UPDATE tournaments SET active = 0, is_simulation = 0")
        conn.commit()

    tournament_id = database.insert_tournament(
        "Office Knockout Cup",
        "2026-05-12",
        "2026-05-12",
        active=True,
        office_password_hash=generate_password_hash("office"),
    )
    court_id = database.create_tournament_courts(tournament_id, 1)[0]
    assert database.save_bracket_knockout(
        tournament_id,
        [
            {
                "phase": "B1 — Półfinał",
                "position": 1,
                "player1_name": "Alpha One",
                "player2_name": "Beta Two",
            }
        ],
    ) is True
    database.ensure_knockout_schedule_entries(tournament_id)

    client = full_app_with_temp_db.test_client()
    auth_response = client.post("/api/office/1/auth", json={"password": "office"})
    assert auth_response.status_code == 200
    headers = {"Authorization": f"Bearer {auth_response.get_json()['token']}"}

    dashboard_response = client.get("/api/office/1/dashboard", headers=headers)
    assert dashboard_response.status_code == 200
    dashboard = dashboard_response.get_json()
    knockout_progress = dashboard["progress"]["knockout"]
    assert knockout_progress["expected_matches"] == 1
    assert knockout_progress["finished_matches"] == 0
    assert knockout_progress["remaining_matches"] == 1
    slot = knockout_progress["matches"][0]
    assert slot["phase"] == "B1 — Półfinał"
    assert slot["source_type"] == "knockout"
    assert slot["schedule_id"]
    assert slot["match_id"] is None

    result_response = client.post(
        "/api/office/1/knockout-matches",
        headers=headers,
        json={
            "schedule_id": slot["schedule_id"],
            "court_id": court_id,
            "sets": [
                {"player1_games": 4, "player2_games": 1},
                {"player1_games": 4, "player2_games": 2},
            ],
        },
    )
    assert result_response.status_code == 201
    result_payload = result_response.get_json()
    assert result_payload["match"]["phase"] == "B1 — Półfinał"
    assert result_payload["match"]["winner_name"] == "Alpha One"
    updated_knockout = result_payload["dashboard"]["progress"]["knockout"]
    assert updated_knockout["finished_matches"] == 1
    assert updated_knockout["remaining_matches"] == 0
    assert updated_knockout["matches"][0]["status"] == "completed"
    assert updated_knockout["matches"][0]["winner_name"] == "Alpha One"

    schedule = database.fetch_tournament_schedule(tournament_id)
    linked_entry = next(entry for entry in schedule if int(entry["id"]) == int(slot["schedule_id"]))
    assert linked_entry["status"] == "completed"
    assert linked_entry["match_id"] == result_payload["match"]["match_id"]
    bracket_slot = database.fetch_bracket_knockout(tournament_id)[0]
    assert bracket_slot["winner_name"] == "Alpha One"


def test_tournament_office_dashboard_adds_walkover_and_edits_result(full_app_with_temp_db):
    from wyniki import database

    tournament_id = database.insert_tournament("Office Cup", "2026-04-26", "2026-04-27", active=True, office_password_hash=generate_password_hash("office"))
    player1_id = database.insert_player(
        tournament_id,
        "Office Player One",
        "B1",
        "PL",
        first_name="Office",
        last_name="Player One",
    )
    player2_id = database.insert_player(
        tournament_id,
        "Office Player Two",
        "B1",
        "PL",
        first_name="Office",
        last_name="Player Two",
    )
    database.save_bracket_groups(
        tournament_id,
        [{"name": "B1 — Grupa A", "players": [player1_id, player2_id]}],
    )
    group_id = database.fetch_bracket_groups(tournament_id)[0]["id"]
    client = full_app_with_temp_db.test_client()
    headers = _office_headers(client, "office")

    initial = client.get("/api/office/1/dashboard", headers=headers)
    assert initial.status_code == 200
    assert initial.get_json()["progress"]["expected_matches"] == 1
    assert initial.get_json()["progress"]["finished_matches"] == 0

    created = client.post(
        "/api/office/1/group-matches",
        headers=headers,
        json={
            "group_id": group_id,
            "player1_name": "Office Player One",
            "player2_name": "Office Player Two",
            "walkover": True,
            "winner_name": "Office Player Two",
        },
    )
    assert created.status_code == 201
    created_payload = created.get_json()
    assert created_payload["dashboard"]["progress"]["finished_matches"] == 1
    assert created_payload["dashboard"]["progress"]["complete"] is True
    match_id = created_payload["match"]["id"]
    assert created_payload["match"]["score_text"] == "Walkower"
    assert created_payload["match"]["sets_history"] == []

    duplicate = client.post(
        "/api/office/1/group-matches",
        headers=headers,
        json={
            "group_id": group_id,
            "player1_name": "Office Player Two",
            "player2_name": "Office Player One",
            "sets": [
                {"player1_games": 4, "player2_games": 0},
                {"player1_games": 4, "player2_games": 0},
            ],
        },
    )
    assert duplicate.status_code == 409

    edited = client.put(
        f"/api/office/1/matches/{match_id}",
        headers=headers,
        json={
            "sets": [
                {"player1_games": 4, "player2_games": 1},
                {"player1_games": 4, "player2_games": 2},
            ],
        },
    )
    assert edited.status_code == 200
    edited_payload = edited.get_json()
    assert edited_payload["match"]["winner_name"] == "Office Player One"
    assert edited_payload["match"]["score_text"] == "4:1  4:2"

    history = database.fetch_court_history(limit=10, tournament_id=tournament_id)
    assert len(history) == 1
    assert history[0]["match_id"] == match_id
    assert history[0]["score_a"] == [4, 4]
    assert history[0]["score_b"] == [1, 2]


def test_tournament_office_dashboard_uses_legacy_match_history_when_matches_are_missing(full_app_with_temp_db):
    from wyniki import database

    tournament_id = database.insert_tournament("Legacy Office Cup", "2026-04-26", "2026-04-27", active=True, office_password_hash=generate_password_hash("office"))
    player1_id = database.insert_player(
        tournament_id,
        "Legacy Player One",
        "B1",
        "PL",
        first_name="Legacy",
        last_name="Player One",
    )
    player2_id = database.insert_player(
        tournament_id,
        "Legacy Player Two",
        "B1",
        "PL",
        first_name="Legacy",
        last_name="Player Two",
    )
    player3_id = database.insert_player(
        tournament_id,
        "Legacy Player Three",
        "B1",
        "PL",
        first_name="Legacy",
        last_name="Player Three",
    )
    database.save_bracket_groups(
        tournament_id,
        [{"name": "B1 — Grupa A", "players": [player1_id, player2_id, player3_id]}],
    )
    database.insert_match_history({
        "kort_id": "legacy-1",
        "ended_ts": "2026-04-26T10:00:00Z",
        "duration_seconds": 1800,
        "player_a": "Legacy Player One",
        "player_b": "Legacy Player Two",
        "score_a": [4, 4],
        "score_b": [2, 1],
        "category": "B1",
        "phase": "Grupowa",
        "tournament_id": tournament_id,
    })

    client = full_app_with_temp_db.test_client()
    headers = _office_headers(client, "office")
    dashboard = client.get("/api/office/1/dashboard", headers=headers)

    assert dashboard.status_code == 200
    payload = dashboard.get_json()
    assert payload["progress"]["expected_matches"] == 3
    # The row is still listed from the archive. The count is finished matches.
    assert payload["progress"]["finished_matches"] == 0
    assert payload["progress"]["remaining_matches"] == 3
    assert payload["matches"][0]["source"] == "history"
    assert payload["matches"][0]["group_name"] == "B1 — Grupa A"
    assert payload["matches"][0]["score_text"] == "4:2  4:1"

    history_id = payload["matches"][0]["id"]
    edited = client.put(
        f"/api/office/1/matches/{history_id}",
        headers=headers,
        json={
            "source": "history",
            "sets": [
                {"player1_games": 4, "player2_games": 0},
                {"player1_games": 4, "player2_games": 3},
            ],
        },
    )

    assert edited.status_code == 200
    edited_payload = edited.get_json()
    assert edited_payload["match"]["source"] == "history"
    assert edited_payload["match"]["score_text"] == "4:0  4:3"


def test_tournament_office_dashboard_infers_group_for_matches_without_bracket_group_id(full_app_with_temp_db):
    from wyniki import database
    from wyniki.db_models import Match, db

    tournament_id = database.insert_tournament("Simulation Office Cup", "2026-04-26", "2026-04-27", active=True, office_password_hash=generate_password_hash("office"))
    player1_id = database.insert_player(tournament_id, "Sim Player One", "B1", "PL", first_name="Sim", last_name="One")
    player2_id = database.insert_player(tournament_id, "Sim Player Two", "B1", "PL", first_name="Sim", last_name="Two")
    player3_id = database.insert_player(tournament_id, "Sim Player Three", "B1", "PL", first_name="Sim", last_name="Three")
    database.save_bracket_groups(
        tournament_id,
        [{"name": "B1 — Grupa A", "players": [player1_id, player2_id, player3_id]}],
    )

    with full_app_with_temp_db.app_context():
        match = Match(
            court_id="SIM-1",
            player1_name="Sim Player One",
            player2_name="Sim Player Two",
            status='finished',
            tournament_id=tournament_id,
            bracket_group_id=None,
            phase='Grupowa',
            player1_sets=2,
            player2_sets=0,
            sets_history=json.dumps([
                {"set_number": 1, "player1_games": 4, "player2_games": 2},
                {"set_number": 2, "player1_games": 4, "player2_games": 1},
            ]),
            created_at='2026-04-26T10:00:00Z',
            updated_at='2026-04-26T10:00:00Z',
        )
        db.session.add(match)
        db.session.commit()

    client = full_app_with_temp_db.test_client()
    headers = _office_headers(client, "office")
    dashboard = client.get("/api/office/1/dashboard", headers=headers)

    assert dashboard.status_code == 200
    payload = dashboard.get_json()
    assert payload["progress"]["expected_matches"] == 3
    assert payload["progress"]["finished_matches"] == 1
    assert payload["matches"][0]["source"] == "match"
    assert payload["matches"][0]["group_name"] == "B1 — Grupa A"
    assert payload["matches"][0]["bracket_group_id"] is not None


def test_office_autoschedule_generate_apply_and_move(full_app_with_temp_db):
    from wyniki import database

    tournament_id = database.insert_tournament(
        "Autoschedule Cup",
        "2026-06-10",
        "2026-06-12",
        active=True,
        office_password_hash=generate_password_hash("auto"),
    )
    database.create_tournament_courts(tournament_id, 2)
    # B1 (court should become the longer-slot court) and B2 players.
    b1 = [
        database.insert_player(tournament_id, "B1 One", "B1", "PL", first_name="B1", last_name="One", gender="M"),
        database.insert_player(tournament_id, "B1 Two", "B1", "PL", first_name="B1", last_name="Two", gender="M"),
        database.insert_player(tournament_id, "B1 Three", "B1", "PL", first_name="B1", last_name="Three", gender="M"),
    ]
    b2 = [
        database.insert_player(tournament_id, "B2 One", "B2", "PL", first_name="B2", last_name="One", gender="M"),
        database.insert_player(tournament_id, "B2 Two", "B2", "PL", first_name="B2", last_name="Two", gender="M"),
    ]

    client = full_app_with_temp_db.test_client()
    auth = client.post("/api/office/1/auth", json={"password": "auto"})
    assert auth.status_code == 200
    headers = {"Authorization": f"Bearer {auth.get_json()['token']}"}

    database.save_bracket_groups(
        tournament_id,
        [
            {"name": "B1 Mężczyźni — Grupa A", "players": b1},
            {"name": "B2 Mężczyźni — Grupa A", "players": b2},
        ],
    )

    # Config endpoint: two courts, B1 mapped to the last court with a 75-min slot.
    config_resp = client.get("/api/office/1/autoschedule/config", headers=headers)
    assert config_resp.status_code == 200
    config_payload = config_resp.get_json()
    assert len(config_payload["courts"]) == 2
    assert config_payload["config"]["slot_minutes"]["B1"] == 75
    assert set(config_payload["bands"]) == {"B1", "B2"}

    courts = [court["kort_id"] for court in config_payload["courts"]]

    # Generate proposal for group phase only. Default play_format is groups+knockout,
    # which would also seed a provisional KO slot on the same day.
    gen = client.post(
        "/api/office/1/autoschedule/generate",
        headers=headers,
        json={
            "start_time": "09:30",
            "b1_court_id": courts[-1],
            "day_date": "2026-06-10",
            "phases": ["group"],
        },
    )
    assert gen.status_code == 200
    proposal = gen.get_json()
    placements = proposal["placements"]
    assert placements, "expected placements"
    # B1 entries should land on the chosen B1 court with 75-min cascade.
    b1_placements = sorted(
        [p for p in placements if (p["band"] == "B1" and p["scheduled_time"])],
        key=lambda p: p["scheduled_time"],
    )
    assert len(b1_placements) == 3  # round robin of 3 players = 3 matches
    assert all(p["court_id"] == courts[-1] for p in b1_placements)
    assert b1_placements[0]["scheduled_time"] == "09:30"
    assert b1_placements[1]["scheduled_time"] == "10:45"  # +75

    # Apply the proposal.
    applied = client.post(
        "/api/office/1/autoschedule/apply",
        headers=headers,
        json={"placements": placements},
    )
    assert applied.status_code == 200
    schedule = applied.get_json()["schedule"]
    b1_entries = sorted(
        [e for e in schedule if e["scheduled_time"] and "B1" in (e["category_name"] or "")],
        key=lambda e: e["scheduled_time"],
    )
    assert b1_entries[0]["scheduled_time"] == "09:30"
    assert b1_entries[0]["status"] == "planned"

    # Dragging one match must not pack or shift the others — the hole stays.
    others_before = sorted(
        (e["id"], e["scheduled_time"])
        for e in b1_entries[1:]
        if e["scheduled_time"]
    )
    target = b1_entries[0]
    moved = client.post(
        "/api/office/1/autoschedule/move",
        headers=headers,
        json={"schedule_id": target["id"], "court_id": courts[-1], "scheduled_time": "11:00"},
    )
    assert moved.status_code == 200
    moved_schedule = moved.get_json()["schedule"]
    moved_entry = next(e for e in moved_schedule if e["id"] == target["id"])
    assert moved_entry["scheduled_time"] == "11:00"
    others_after = sorted(
        (e["id"], e["scheduled_time"])
        for e in moved_schedule
        if e["id"] != target["id"] and e["scheduled_time"] and "B1" in (e["category_name"] or "")
    )
    assert others_after == others_before

    hole = next(e for e in b1_entries[1:] if e["scheduled_time"])
    pulled = client.post(
        "/api/office/1/autoschedule/unassign",
        headers=headers,
        json={"schedule_id": hole["id"]},
    )
    assert pulled.status_code == 200
    remaining = [
        (e["id"], e["scheduled_time"])
        for e in pulled.get_json()["schedule"]
        if e["scheduled_time"] and "B1" in (e["category_name"] or "")
    ]
    assert (target["id"], "11:00") in remaining
    assert hole["id"] not in [row[0] for row in remaining]
    assert (b1_entries[-1]["id"], b1_entries[-1]["scheduled_time"]) in remaining


def test_office_category_duration_reflows_placed_schedule(full_app_with_temp_db):
    from wyniki import database

    tournament_id = database.insert_tournament(
        "Category Duration Cup",
        "2026-06-10",
        "2026-06-12",
        active=True,
        office_password_hash=generate_password_hash("auto"),
    )
    database.create_tournament_courts(tournament_id, 2)
    b2 = [
        database.insert_player(tournament_id, "B2 One", "B2", "PL", first_name="B2", last_name="One", gender="M"),
        database.insert_player(tournament_id, "B2 Two", "B2", "PL", first_name="B2", last_name="Two", gender="M"),
        database.insert_player(tournament_id, "B2 Three", "B2", "PL", first_name="B2", last_name="Three", gender="M"),
    ]
    client = full_app_with_temp_db.test_client()
    auth = client.post("/api/office/1/auth", json={"password": "auto"})
    assert auth.status_code == 200
    headers = {"Authorization": f"Bearer {auth.get_json()['token']}"}
    database.save_bracket_groups(tournament_id, [{"name": "B2 Mężczyźni — Grupa A", "players": b2}])
    courts = [
        court["kort_id"]
        for court in client.get("/api/office/1/autoschedule/config", headers=headers).get_json()["courts"]
    ]
    gen = client.post(
        "/api/office/1/autoschedule/generate",
        headers=headers,
        json={"start_time": "09:30", "day_date": "2026-06-10", "phases": ["group"], "b1_court_id": courts[-1]},
    )
    assert gen.status_code == 200
    applied = client.post(
        "/api/office/1/autoschedule/apply",
        headers=headers,
        json={"placements": gen.get_json()["placements"]},
    )
    assert applied.status_code == 200
    placed = sorted(
        [row for row in applied.get_json()["schedule"] if row["scheduled_time"] and "B2" in (row["category_name"] or "")],
        key=lambda row: row["scheduled_time"],
    )
    assert [row["scheduled_time"] for row in placed[:2]] == ["09:30", "10:30"]

    saved = client.put(
        "/api/office/1/autoschedule/config",
        headers=headers,
        json={"category_slot_minutes": {"label:B2 Mężczyźni": 45}},
    )
    assert saved.status_code == 200
    assert saved.get_json()["config"]["category_slot_minutes"]["label:B2 Mężczyźni"] == 45
    reflowed = sorted(
        [row for row in saved.get_json()["schedule"] if row["scheduled_time"] and "B2" in (row["category_name"] or "")],
        key=lambda row: row["scheduled_time"],
    )
    assert [row["scheduled_time"] for row in reflowed[:2]] == ["09:30", "10:15"]


def test_office_schedule_publish_promotes_draft_entries(full_app_with_temp_db):
    from wyniki import database

    tournament_id = database.insert_tournament(
        "Publish Cup",
        "2026-06-10",
        "2026-06-11",
        active=True,
        office_password_hash=generate_password_hash("pub"),
    )
    database.create_tournament_courts(tournament_id, 1)
    players = [
        database.insert_player(tournament_id, "P One", "B1", "PL", first_name="P", last_name="One", gender="M"),
        database.insert_player(tournament_id, "P Two", "B1", "PL", first_name="P", last_name="Two", gender="M"),
        database.insert_player(tournament_id, "P Three", "B1", "PL", first_name="P", last_name="Three", gender="M"),
    ]

    client = full_app_with_temp_db.test_client()
    auth = client.post("/api/office/1/auth", json={"password": "pub"})
    assert auth.status_code == 200
    headers = {"Authorization": f"Bearer {auth.get_json()['token']}"}

    database.save_bracket_groups(tournament_id, [{"name": "B1 Mężczyźni — Grupa A", "players": players}])

    generated = client.post("/api/office/1/schedule/generate", headers=headers)
    assert generated.status_code == 200
    draft_schedule = generated.get_json()["schedule"]
    assert draft_schedule, "expected generated draft entries"
    assert any(entry["status"] == "draft" for entry in draft_schedule)

    published = client.post("/api/office/1/schedule/publish", headers=headers, json={})
    assert published.status_code == 200
    payload = published.get_json()
    assert payload["published"] >= 1
    assert all(entry["status"] != "draft" for entry in payload["schedule"])
    assert all(entry["status"] == "planned" for entry in payload["schedule"])


def test_office_autoschedule_knockout_phase_with_placeholders(full_app_with_temp_db):
    from wyniki import database

    tournament_id = database.insert_tournament(
        "Knockout Auto Cup",
        "2026-06-10",
        "2026-06-12",
        active=True,
        office_password_hash=generate_password_hash("ko"),
    )
    database.create_tournament_courts(tournament_id, 2)
    for idx in range(4):
        database.insert_player(tournament_id, f"B1 P{idx}", "B1", "PL", first_name="B1", last_name=f"P{idx}", gender="M")

    # Semifinal with real players (placed), final left empty (placeholder, still placed).
    with database.db_conn() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "INSERT INTO bracket_knockout (tournament_id, phase, position, player1_name, player2_name) VALUES (?, ?, ?, ?, ?)",
            (tournament_id, "B1 Mężczyźni — Półfinał", 1, "B1 P0", "B1 P1"),
        )
        cursor.execute(
            "INSERT INTO bracket_knockout (tournament_id, phase, position, player1_name, player2_name) VALUES (?, ?, ?, ?, ?)",
            (tournament_id, "B1 Mężczyźni — Finał", 1, "", ""),
        )
        conn.commit()

    client = full_app_with_temp_db.test_client()
    auth = client.post("/api/office/1/auth", json={"password": "ko"})
    headers = {"Authorization": f"Bearer {auth.get_json()['token']}"}

    courts = [c["kort_id"] for c in database.fetch_courts_for_tournament(tournament_id)]
    gen = client.post(
        "/api/office/1/autoschedule/generate",
        headers=headers,
        json={"start_time": "09:00", "b1_court_id": courts[-1], "day_date": "2026-06-12", "phases": ["knockout"]},
    )
    assert gen.status_code == 200
    placements = [p for p in gen.get_json()["placements"] if p["scheduled_time"]]
    # Only knockout entries (no group entries exist anyway), all on the B1 court on day 2.
    assert placements and all(p["court_id"] == courts[-1] for p in placements)
    assert all(p["day_date"] == "2026-06-12" for p in placements)
    phases = {p["phase"] for p in placements}
    assert any("Półfinał" in ph for ph in phases)
    assert any("Finał" in ph for ph in phases)
    # The final carries placeholder players because its pair is not resolved yet.
    final = next(p for p in placements if "Finał" in (p["phase"] or ""))
    assert "Zwycięzca PF" in (final["player1_name"] or "")
    assert "Zwycięzca PF" in (final["player2_name"] or "")


def test_office_autoschedule_knockout_seeds_from_groups_before_group_play(full_app_with_temp_db):
    from wyniki import database

    tournament_id = database.insert_tournament(
        "Provisional Knockout Cup",
        "2026-06-10",
        "2026-06-11",
        active=True,
        office_password_hash=generate_password_hash("seed"),
    )
    database.create_tournament_courts(tournament_id, 2)
    players = [
        database.insert_player(tournament_id, f"B1 P{idx}", "B1", "PL", first_name="B1", last_name=f"P{idx}", gender="M")
        for idx in range(4)
    ]
    database.save_bracket_groups(
        tournament_id,
        [{"name": "B1 Mężczyźni", "players": players}],
    )

    client = full_app_with_temp_db.test_client()
    auth = client.post("/api/office/1/auth", json={"password": "seed"})
    headers = {"Authorization": f"Bearer {auth.get_json()['token']}"}
    courts = [c["kort_id"] for c in database.fetch_courts_for_tournament(tournament_id)]

    gen = client.post(
        "/api/office/1/autoschedule/generate",
        headers=headers,
        json={"start_time": "10:00", "b1_court_id": courts[-1], "day_date": "2026-06-11", "phases": ["knockout"]},
    )
    assert gen.status_code == 200
    placements = [p for p in gen.get_json()["placements"] if p["scheduled_time"]]
    assert len(placements) == 2
    assert all(p["day_date"] == "2026-06-11" for p in placements)
    phases = {p["phase"] for p in placements}
    assert any("Finał" in ph for ph in phases)
    assert any("3. miejsce" in ph for ph in phases)

    knockout_rows = database.fetch_bracket_knockout(tournament_id)
    assert len(knockout_rows) == 2
    assert knockout_rows[0]["player1_name"] == "1. B1 Mężczyźni"
    assert knockout_rows[0]["player2_name"] == "2. B1 Mężczyźni"


def test_office_generate_rematch_for_selected_group(full_app_with_temp_db):
    from wyniki import database

    tournament_id = database.insert_tournament(
        "Rematch Cup",
        "2026-07-17",
        "2026-07-19",
        active=True,
        office_password_hash=generate_password_hash("rm"),
    )
    players = [
        database.insert_player(tournament_id, "A One", "B34", "DE", first_name="A", last_name="One"),
        database.insert_player(tournament_id, "B Two", "B34", "DE", first_name="B", last_name="Two"),
        database.insert_player(tournament_id, "C Three", "B34", "DE", first_name="C", last_name="Three"),
    ]
    database.save_bracket_groups(tournament_id, [{"name": "B3/4 Mixed", "players": players}])
    groups = database.fetch_bracket_groups(tournament_id)
    group_id = groups[0]["id"]

    database.ensure_group_schedule_entries(tournament_id)
    base_schedule = [entry for entry in database.fetch_tournament_schedule(tournament_id) if entry["phase"] == database.GROUP_PHASE]
    assert len(base_schedule) == 3

    client = full_app_with_temp_db.test_client()
    auth = client.post("/api/office/1/auth", json={"password": "rm"})
    headers = {"Authorization": f"Bearer {auth.get_json()['token']}"}

    response = client.post(
        "/api/office/1/schedule/generate-rematch",
        headers=headers,
        json={"group_ids": [group_id], "day_date": "2026-07-19"},
    )
    assert response.status_code == 200
    payload = response.get_json()
    assert payload["result"]["inserted"] == 3

    rematch_schedule = [
        entry for entry in database.fetch_tournament_schedule(tournament_id)
        if entry["phase"] == database.GROUP_REMATCH_PHASE
    ]
    assert len(rematch_schedule) == 3
    assert {(entry["player1_name"], entry["player2_name"]) for entry in rematch_schedule} == {
        ("A One", "B Two"),
        ("A One", "C Three"),
        ("B Two", "C Three"),
    }

    duplicate = client.post(
        "/api/office/1/schedule/generate-rematch",
        headers=headers,
        json={"group_ids": [group_id]},
    )
    assert duplicate.status_code == 200
    assert duplicate.get_json()["result"]["inserted"] == 0


def test_provisional_knockout_for_five_player_group(full_app_with_temp_db):
    from wyniki import database

    tournament_id = database.insert_tournament("Five Group", "2026-07-17", "2026-07-19", active=True)
    players = [
        database.insert_player(tournament_id, f"P{i}", "B2", "DE", first_name="P", last_name=str(i))
        for i in range(1, 6)
    ]
    database.save_bracket_groups(tournament_id, [{"name": "B2 Mixed", "players": players}])

    generated = database.seed_provisional_knockout_from_groups(tournament_id)
    assert generated["status"] == "ok"
    phases = {slot["phase"] for slot in generated["knockout"]}
    assert "B2 Mixed — Finał" in phases
    assert "B2 Mixed — o 3. miejsce" in phases


def test_office_create_player(full_app_with_temp_db):
    from wyniki import database

    tournament_id = database.insert_tournament(
        "Office Players",
        "2026-07-17",
        "2026-07-19",
        active=True,
        office_password_hash=generate_password_hash("pl"),
    )
    client = full_app_with_temp_db.test_client()
    auth = client.post("/api/office/1/auth", json={"password": "pl"})
    headers = {"Authorization": f"Bearer {auth.get_json()['token']}"}

    response = client.post(
        "/api/office/1/players",
        headers=headers,
        json={"first_name": "Lars", "last_name": "Stetten", "category": "B1", "country": "DE"},
    )
    assert response.status_code == 201
    players = database.fetch_players(tournament_id)
    assert any(player["last_name"] == "Stetten" for player in players)


def test_office_unassign_delete_unassigned_and_regenerate_schedule(full_app_with_temp_db):
    from wyniki import database

    tournament_id = database.insert_tournament(
        "Unassign Cup",
        "2026-07-18",
        "2026-07-19",
        active=True,
        office_password_hash=generate_password_hash("unassign"),
    )
    courts = database.create_tournament_courts(tournament_id, 2)
    players = [
        database.insert_player(tournament_id, "A One", "B1", "PL", first_name="A", last_name="One", gender="M"),
        database.insert_player(tournament_id, "A Two", "B1", "PL", first_name="A", last_name="Two", gender="M"),
        database.insert_player(tournament_id, "A Three", "B1", "PL", first_name="A", last_name="Three", gender="M"),
    ]

    client = full_app_with_temp_db.test_client()
    auth = client.post("/api/office/1/auth", json={"password": "unassign"})
    assert auth.status_code == 200
    headers = {"Authorization": f"Bearer {auth.get_json()['token']}"}

    database.save_bracket_groups(
        tournament_id,
        [{"name": "B1 Mężczyźni — Grupa A", "play_format": "round_robin", "players": players}],
    )
    generated = client.post("/api/office/1/schedule/generate", headers=headers)
    assert generated.status_code == 200
    schedule = generated.get_json()["schedule"]
    assert len(schedule) == 3

    target = schedule[0]
    moved = client.post(
        "/api/office/1/autoschedule/move",
        headers=headers,
        json={
            "schedule_id": target["id"],
            "court_id": courts[0],
            "scheduled_time": "09:30",
            "day_date": "2026-07-18",
        },
    )
    assert moved.status_code == 200
    moved_entry = next(e for e in moved.get_json()["schedule"] if e["id"] == target["id"])
    assert moved_entry["court_id"] == courts[0]

    unassigned = client.post(
        "/api/office/1/autoschedule/unassign",
        headers=headers,
        json={"schedule_id": target["id"], "day_date": "2026-07-18"},
    )
    assert unassigned.status_code == 200
    back = next(e for e in unassigned.get_json()["schedule"] if e["id"] == target["id"])
    assert not back.get("court_id")
    assert not back.get("scheduled_time")

    deleted = client.delete("/api/office/1/schedule/unassigned?day_date=2026-07-18", headers=headers)
    assert deleted.status_code == 200
    assert deleted.get_json()["deleted"] >= 3

    regenerated = client.post("/api/office/1/schedule/generate", headers=headers)
    assert regenerated.status_code == 200
    assert len(regenerated.get_json()["schedule"]) == 3


def test_manual_schedule_then_generate_does_not_duplicate_pairs(full_app_with_temp_db):
    from wyniki import database

    tournament_id = database.insert_tournament(
        "Manual Overflow Cup",
        "2026-07-18",
        "2026-07-19",
        active=True,
        office_password_hash=generate_password_hash("overflow"),
    )
    database.create_tournament_courts(tournament_id, 2)
    players = [
        database.insert_player(tournament_id, "A One", "B1", "PL", first_name="A", last_name="One", gender="M"),
        database.insert_player(tournament_id, "A Two", "B1", "PL", first_name="A", last_name="Two", gender="M"),
        database.insert_player(tournament_id, "A Three", "B1", "PL", first_name="A", last_name="Three", gender="M"),
    ]
    database.save_bracket_groups(
        tournament_id,
        [{"name": "B1 Mężczyźni — Grupa A", "play_format": "round_robin", "players": players}],
    )

    client = full_app_with_temp_db.test_client()
    auth = client.post("/api/office/1/auth", json={"password": "overflow"})
    assert auth.status_code == 200
    headers = {"Authorization": f"Bearer {auth.get_json()['token']}"}

    courts = database.fetch_courts_for_tournament(tournament_id)

    manual = client.post(
        "/api/office/1/schedule",
        headers=headers,
        json={
            "day_date": "2026-07-18",
            "scheduled_time": "10:00",
            "court_id": courts[0]["kort_id"],
            "phase": "Grupowa",
            "player1_name": "A One",
            "player2_name": "A Two",
            "status": "planned",
        },
    )
    assert manual.status_code == 200
    manual_schedule = manual.get_json()["schedule"]
    assert len(manual_schedule) == 3
    assigned = next(
        entry for entry in manual_schedule
        if {entry["player1_name"], entry["player2_name"]} == {"A One", "A Two"}
    )
    assert assigned["court_id"] == courts[0]["kort_id"]
    assert assigned["scheduled_time"] == "10:00"

    generated = client.post("/api/office/1/schedule/generate", headers=headers)
    assert generated.status_code == 200
    schedule = generated.get_json()["schedule"]
    assert len(schedule) == 3

    pair_counts = {}
    for entry in schedule:
        players_key = tuple(sorted([entry["player1_name"], entry["player2_name"]], key=str.casefold))
        key = (entry["phase"], players_key)
        pair_counts[key] = pair_counts.get(key, 0) + 1
    assert all(count == 1 for count in pair_counts.values())


def test_completed_group_match_is_not_counted_as_unassigned(full_app_with_temp_db):
    from wyniki import database

    tournament_id = database.insert_tournament(
        "Completed Unassigned Cup",
        "2026-07-18",
        "2026-07-19",
        active=True,
        office_password_hash=generate_password_hash("done"),
    )
    database.create_tournament_courts(tournament_id, 2)
    players = [
        database.insert_player(tournament_id, "A One", "B1", "PL", first_name="A", last_name="One", gender="M"),
        database.insert_player(tournament_id, "A Two", "B1", "PL", first_name="A", last_name="Two", gender="M"),
        database.insert_player(tournament_id, "A Three", "B1", "PL", first_name="A", last_name="Three", gender="M"),
    ]
    groups = [{"name": "B1 Mężczyźni — Grupa A", "play_format": "round_robin", "players": players}]
    database.save_bracket_groups(tournament_id, groups)
    group_id = database.fetch_bracket_groups(tournament_id)[0]["id"]

    client = full_app_with_temp_db.test_client()
    auth = client.post("/api/office/1/auth", json={"password": "done"})
    assert auth.status_code == 200
    headers = {"Authorization": f"Bearer {auth.get_json()['token']}"}

    generated = client.post("/api/office/1/schedule/generate", headers=headers)
    assert generated.status_code == 200

    result = client.post(
        "/api/office/1/group-matches",
        headers=headers,
        json={
            "group_id": group_id,
            "player1_name": "A One",
            "player2_name": "A Two",
            "sets": [
                {"player1_games": 4, "player2_games": 1},
                {"player1_games": 4, "player2_games": 2},
            ],
        },
    )
    assert result.status_code == 201

    schedule = database.fetch_tournament_schedule(tournament_id)
    completed = [entry for entry in schedule if entry["player1_name"] == "A One" and entry["player2_name"] == "A Two"]
    assert len(completed) == 1
    assert completed[0]["match_id"] is not None
    assert completed[0]["status"] == "completed"
    assert not database._schedule_entry_is_unplaced(
        court_id=completed[0]["court_id"],
        scheduled_time=completed[0]["scheduled_time"],
        match_id=completed[0]["match_id"],
        status=completed[0]["status"],
    )

    unassigned = [
        entry for entry in schedule
        if database._schedule_entry_is_unplaced(
            court_id=entry["court_id"],
            scheduled_time=entry["scheduled_time"],
            match_id=entry["match_id"],
            status=entry["status"],
        )
    ]
    assert len(unassigned) == 2

    deleted = database.delete_unassigned_schedule_entries(tournament_id)
    assert deleted == 2
    remaining = database.fetch_tournament_schedule(tournament_id)
    assert len(remaining) == 1
    assert remaining[0]["match_id"] is not None


def test_office_clear_day_moves_open_matches_back_to_pool(full_app_with_temp_db):
    from wyniki import database

    tournament_id = database.insert_tournament(
        "Clear Day Cup",
        "2026-07-18",
        "2026-07-19",
        active=True,
        office_password_hash=generate_password_hash("clear"),
    )
    database.create_tournament_courts(tournament_id, 2)
    players = [
        database.insert_player(tournament_id, f"P{i}", "B2", "PL", first_name="P", last_name=str(i), gender="M")
        for i in range(1, 5)
    ]
    database.save_bracket_groups(
        tournament_id,
        [{"name": "B2 Mężczyźni — Grupa A", "play_format": "round_robin", "players": players}],
    )
    group_id = database.fetch_bracket_groups(tournament_id)[0]["id"]

    client = full_app_with_temp_db.test_client()
    auth = client.post("/api/office/1/auth", json={"password": "clear"})
    assert auth.status_code == 200
    headers = {"Authorization": f"Bearer {auth.get_json()['token']}"}

    entries = sorted(database.fetch_tournament_schedule(tournament_id), key=lambda e: int(e["id"]))
    assert len(entries) == 6
    placements = {
        entries[0]["id"]: ("2026-07-18", "09:00", "planned"),
        entries[1]["id"]: ("2026-07-18", "10:00", "planned"),
        entries[2]["id"]: ("2026-07-18", "11:00", "in_progress"),
        entries[3]["id"]: ("2026-07-18", "12:00", "planned"),
        entries[4]["id"]: ("2026-07-19", "09:00", "planned"),
    }
    for schedule_id, (day, time, status) in placements.items():
        response = client.put(
            f"/api/office/1/schedule/{schedule_id}",
            headers=headers,
            json={"day_date": day, "scheduled_time": time, "court_id": "1", "status": status},
        )
        assert response.status_code == 200

    played = entries[3]
    result = client.post(
        "/api/office/1/group-matches",
        headers=headers,
        json={
            "group_id": group_id,
            "player1_name": played["player1_name"],
            "player2_name": played["player2_name"],
            "sets": [
                {"player1_games": 4, "player2_games": 1},
                {"player1_games": 4, "player2_games": 2},
            ],
        },
    )
    assert result.status_code == 201

    assert client.post("/api/office/1/schedule/clear-day", headers=headers, json={}).status_code == 400

    cleared = client.post("/api/office/1/schedule/clear-day", headers=headers, json={"day_date": "2026-07-18"})
    assert cleared.status_code == 200
    payload = cleared.get_json()
    assert payload["cleared"] == 2
    assert payload["kept"] == 2

    by_id = {int(entry["id"]): entry for entry in payload["schedule"]}
    for schedule_id in (entries[0]["id"], entries[1]["id"]):
        entry = by_id[int(schedule_id)]
        assert entry["court_id"] == ""
        assert entry["scheduled_time"] == ""
        assert entry["day_date"] == "2026-07-18"
    assert by_id[int(entries[2]["id"])]["scheduled_time"] == "11:00"
    played_after = [
        entry for entry in payload["schedule"]
        if entry["player1_name"] == played["player1_name"] and entry["player2_name"] == played["player2_name"]
    ]
    assert played_after and played_after[0]["scheduled_time"] == "12:00"
    assert by_id[int(entries[4]["id"])]["scheduled_time"] == "09:00"
    assert by_id[int(entries[4]["id"])]["day_date"] == "2026-07-19"


def _planner_cup(database, name, password, *, players=6, courts=2, start="2026-07-18", end="2026-07-19"):
    tournament_id = database.insert_tournament(
        name, start, end, active=True, office_password_hash=generate_password_hash(password),
    )
    database.create_tournament_courts(tournament_id, courts)
    ids = [
        database.insert_player(tournament_id, f"P{i}", "B2", "PL", first_name="P", last_name=str(i), gender="M")
        for i in range(1, players + 1)
    ]
    database.save_bracket_groups(
        tournament_id,
        [{"name": "B2 Mężczyźni — Grupa A", "play_format": "round_robin", "players": ids}],
    )
    return tournament_id


def _office_headers(client, password):
    auth = client.post("/api/office/1/auth", json={"password": password})
    assert auth.status_code == 200
    return {"Authorization": f"Bearer {auth.get_json()['token']}"}


def test_office_autoschedule_day_mode_leaves_overflow_unassigned(full_app_with_temp_db):
    from wyniki import database

    _planner_cup(database, "Day Window Cup", "window")
    client = full_app_with_temp_db.test_client()
    headers = _office_headers(client, "window")
    courts = [court["kort_id"] for court in client.get("/api/office/1/autoschedule/config", headers=headers).get_json()["courts"]]

    proposal = client.post(
        "/api/office/1/autoschedule/generate",
        headers=headers,
        json={"mode": "day", "day_date": "2026-07-18", "start_time": "09:00", "end_time": "11:00",
              "phases": ["group"], "b1_court_ids": [courts[-1]]},
    )
    assert proposal.status_code == 200
    body = proposal.get_json()
    placements = body["placements"]
    assert len(placements) == 15  # round robin of six
    placed = [p for p in placements if p["court_id"]]
    assert placed and all(p["day_date"] == "2026-07-18" for p in placed)
    assert all(p["scheduled_time"] < "11:00" for p in placed)
    assert body["summary"]["unplaced"] == len(placements) - len(placed) > 0
    assert client.get("/api/office/1/autoschedule/config", headers=headers).get_json()["config"]["end_time"] == "11:00"

    applied = client.post("/api/office/1/autoschedule/apply", headers=headers, json={"placements": placements})
    assert applied.status_code == 200
    schedule = applied.get_json()["schedule"]
    assert sum(1 for entry in schedule if entry["court_id"] and entry["scheduled_time"]) == len(placed)


def test_office_autoschedule_all_mode_spreads_over_tournament_days(full_app_with_temp_db):
    from wyniki import database

    _planner_cup(database, "Spread Cup", "spread")
    client = full_app_with_temp_db.test_client()
    headers = _office_headers(client, "spread")
    courts = [court["kort_id"] for court in client.get("/api/office/1/autoschedule/config", headers=headers).get_json()["courts"]]

    proposal = client.post(
        "/api/office/1/autoschedule/generate",
        headers=headers,
        json={"mode": "all", "start_time": "09:00", "end_time": "12:00", "phases": ["group"], "b1_court_ids": [courts[-1]]},
    )
    assert proposal.status_code == 200
    body = proposal.get_json()
    days = {p["day_date"] for p in body["placements"] if p["court_id"]}
    assert days == {"2026-07-18", "2026-07-19"}
    assert body["summary"]["days"] == ["2026-07-18", "2026-07-19"]

    # a played match keeps its slot and is never proposed again
    database_entries = database.fetch_tournament_schedule(database.get_active_tournament_id())
    locked = database_entries[0]
    client.put(f"/api/office/1/schedule/{locked['id']}", headers=headers,
               json={"day_date": "2026-07-18", "scheduled_time": "09:00", "court_id": courts[0], "status": "in_progress"})
    again = client.post(
        "/api/office/1/autoschedule/generate",
        headers=headers,
        json={"mode": "all", "start_time": "09:00", "end_time": "12:00", "phases": ["group"], "b1_court_ids": [courts[-1]]},
    ).get_json()
    assert all(p["schedule_id"] != locked["id"] for p in again["placements"])
    assert not any(p["court_id"] == courts[0] and p["day_date"] == "2026-07-18" and p["scheduled_time"] == "09:00" for p in again["placements"])


def test_office_delete_all_unassigned_stays_deleted_until_generate(full_app_with_temp_db):
    from wyniki import database

    tournament_id = _planner_cup(database, "Delete All Cup", "wipe", players=4)
    client = full_app_with_temp_db.test_client()
    headers = _office_headers(client, "wipe")
    assert len(client.get("/api/office/1/planning", headers=headers).get_json()["schedule"]) == 6

    deleted = client.delete("/api/office/1/schedule/unassigned", headers=headers)
    assert deleted.status_code == 200
    assert deleted.get_json()["deleted"] == 6

    # reads that used to rebuild fixtures leave them deleted
    assert client.get("/api/office/1/planning", headers=headers).get_json()["schedule"] == []
    assert client.get("/api/office/1/schedule", headers=headers).get_json()["schedule"] == []
    assert database.ensure_group_schedule_entries(tournament_id) == []

    regenerated = client.post("/api/office/1/schedule/generate", headers=headers, json={})
    assert regenerated.status_code == 200
    assert len(regenerated.get_json()["schedule"]) == 6

    # deleting one fixture also sticks
    one = regenerated.get_json()["schedule"][0]
    assert client.delete(f"/api/office/1/schedule/{one['id']}", headers=headers).status_code == 200
    assert len(client.get("/api/office/1/planning", headers=headers).get_json()["schedule"]) == 5


def test_office_results_support_retirement_and_set_tiebreaks(full_app_with_temp_db):
    from wyniki import database

    tournament_id = _planner_cup(database, "Retirement Cup", "krecz", players=3)
    client = full_app_with_temp_db.test_client()
    headers = _office_headers(client, "krecz")
    group_id = database.fetch_bracket_groups(tournament_id)[0]["id"]

    retired = client.post("/api/office/1/group-matches", headers=headers, json={
        "group_id": group_id, "player1_name": "P1", "player2_name": "P2",
        "retirement": True, "retired_player_name": "P1",
        "sets": [{"player1_games": 4, "player2_games": 2}, {"player1_games": 1, "player2_games": 1}],
    })
    assert retired.status_code == 201, retired.get_json()
    match = retired.get_json()["match"]
    assert match["winner_name"] == "P2"
    assert match["finish_reason"] == "retirement"
    assert match["injured_player_name"] == "P1"
    assert (match["player1_sets"], match["player2_sets"]) == (1, 0)

    tiebreak = client.post("/api/office/1/group-matches", headers=headers, json={
        "group_id": group_id, "player1_name": "P1", "player2_name": "P3",
        "sets": [
            {"player1_games": 4, "player2_games": 3, "tiebreak_loser_points": 5},
            {"player1_games": 2, "player2_games": 4},
            {"player1_games": 10, "player2_games": 8, "is_super_tiebreak": True},
        ],
    })
    assert tiebreak.status_code == 201, tiebreak.get_json()
    sets = tiebreak.get_json()["match"]["sets_history"]
    assert sets[0]["tiebreak_loser_points"] == 5
    assert sets[2]["is_super_tiebreak"] is True

    standings = {row["name"]: row for row in database.get_full_bracket(tournament_id)["groups"][0]["standings"]}
    assert standings["P2"]["wins"] == 1 and standings["P1"]["losses"] == 1
    assert standings["P1"]["wins"] == 1 and standings["P3"]["losses"] == 1

    # a normal result corrected to a retirement changes the winner
    match_id = tiebreak.get_json()["match"]["id"]
    corrected = client.put(f"/api/office/1/matches/{match_id}", headers=headers, json={
        "source": "match", "retirement": True, "retired_player_name": "P1",
        "sets": [{"player1_games": 4, "player2_games": 3, "tiebreak_loser_points": 5}, {"player1_games": 0, "player2_games": 2}],
    })
    assert corrected.status_code == 200, corrected.get_json()
    standings = {row["name"]: row for row in database.get_full_bracket(tournament_id)["groups"][0]["standings"]}
    assert standings["P3"]["wins"] == 1 and standings["P1"]["wins"] == 0

    bad = client.post("/api/office/1/group-matches", headers=headers, json={
        "group_id": group_id, "player1_name": "P2", "player2_name": "P3",
        "retirement": True, "retired_player_name": "Nobody",
        "sets": [{"player1_games": 1, "player2_games": 0}],
    })
    assert bad.status_code == 400


def test_office_group_rematch_after_first_leg(full_app_with_temp_db):
    from wyniki import database

    tournament_id = database.insert_tournament(
        "Rematch Entry Cup",
        "2026-07-18",
        "2026-07-19",
        active=True,
        office_password_hash=generate_password_hash("rematch-entry"),
    )
    database.create_tournament_courts(tournament_id, 2)
    players = [
        database.insert_player(tournament_id, "A One", "B1", "PL", first_name="A", last_name="One", gender="M"),
        database.insert_player(tournament_id, "A Two", "B1", "PL", first_name="A", last_name="Two", gender="M"),
        database.insert_player(tournament_id, "A Three", "B1", "PL", first_name="A", last_name="Three", gender="M"),
    ]
    database.save_bracket_groups(tournament_id, [{"name": "B1 Mężczyźni — Grupa A", "players": players}])
    group_id = database.fetch_bracket_groups(tournament_id)[0]["id"]

    client = full_app_with_temp_db.test_client()
    auth = client.post("/api/office/1/auth", json={"password": "rematch-entry"})
    assert auth.status_code == 200
    headers = {"Authorization": f"Bearer {auth.get_json()['token']}"}

    first_leg = client.post(
        "/api/office/1/group-matches",
        headers=headers,
        json={
            "group_id": group_id,
            "player1_name": "A One",
            "player2_name": "A Two",
            "phase": "Grupowa",
            "sets": [
                {"player1_games": 4, "player2_games": 1},
                {"player1_games": 4, "player2_games": 2},
            ],
        },
    )
    assert first_leg.status_code == 201

    rematch_schedule = database.upsert_tournament_schedule_entries(tournament_id, [{
        "day_date": "2026-07-19",
        "scheduled_time": "10:00",
        "court_id": database.fetch_courts_for_tournament(tournament_id)[0]["kort_id"],
        "phase": database.GROUP_REMATCH_PHASE,
        "bracket_group_id": group_id,
        "group_name": "B1 Mężczyźni — Grupa A",
        "player1_name": "A One",
        "player2_name": "A Two",
        "status": "planned",
        "source_type": "manual",
    }])
    rematch_id = next(entry["id"] for entry in rematch_schedule if entry["player1_name"] == "A One" and entry["phase"] == database.GROUP_REMATCH_PHASE)

    second_leg = client.post(
        "/api/office/1/group-matches",
        headers=headers,
        json={
            "group_id": group_id,
            "schedule_id": rematch_id,
            "player1_name": "A One",
            "player2_name": "A Two",
            "phase": "Grupowa — Rewanż",
            "sets": [
                {"player1_games": 1, "player2_games": 4},
                {"player1_games": 2, "player2_games": 4},
            ],
        },
    )
    assert second_leg.status_code == 201

    schedule = database.fetch_tournament_schedule(tournament_id)
    rematch_row = next(entry for entry in schedule if int(entry["id"]) == int(rematch_id))
    assert rematch_row["match_id"] is not None
    assert rematch_row["status"] == "completed"

    from wyniki.db_models import Match

    with full_app_with_temp_db.app_context():
        pair_matches = Match.query.filter_by(tournament_id=tournament_id, bracket_group_id=group_id).all()
        phases = sorted({
            match.phase
            for match in pair_matches
            if {match.player1_name, match.player2_name} == {"A One", "A Two"}
        })
        assert phases == ["Grupowa", database.GROUP_REMATCH_PHASE]


def test_office_manual_knockout_result_from_schedule(full_app_with_temp_db):
    from wyniki import database

    tournament_id = database.insert_tournament(
        "Manual Knockout Cup",
        "2026-07-18",
        "2026-07-19",
        active=True,
        office_password_hash=generate_password_hash("ko-manual"),
    )
    database.create_tournament_courts(tournament_id, 2)
    database.insert_player(tournament_id, "Final One", "B1", "DE", first_name="Final", last_name="One", gender="M")
    database.insert_player(tournament_id, "Final Two", "B1", "DE", first_name="Final", last_name="Two", gender="M")

    schedule = database.upsert_tournament_schedule_entries(tournament_id, [{
        "day_date": "2026-07-19",
        "scheduled_time": "11:10",
        "court_id": database.fetch_courts_for_tournament(tournament_id)[0]["kort_id"],
        "phase": "B1 Men — Finał",
        "player1_name": "Final One",
        "player2_name": "Final Two",
        "status": "planned",
        "source_type": "manual",
    }])
    schedule_id = schedule[0]["id"]

    client = full_app_with_temp_db.test_client()
    auth = client.post("/api/office/1/auth", json={"password": "ko-manual"})
    assert auth.status_code == 200
    headers = {"Authorization": f"Bearer {auth.get_json()['token']}"}

    response = client.post(
        "/api/office/1/knockout-matches",
        headers=headers,
        json={
            "schedule_id": schedule_id,
            "phase": "B1 Men — Finał",
            "player1_name": "Final One",
            "player2_name": "Final Two",
            "sets": [
                {"player1_games": 4, "player2_games": 2},
                {"player1_games": 4, "player2_games": 1},
            ],
        },
    )
    assert response.status_code == 201
    linked = next(entry for entry in database.fetch_tournament_schedule(tournament_id) if int(entry["id"]) == int(schedule_id))
    assert linked["match_id"] is not None
    assert linked["status"] == "completed"


def test_four_groups_build_vilnius_draw_and_move_winners_and_losers(full_app_with_temp_db):
    """Four groups of three: top two play a seeded main draw with places 5-8, thirds play consolation."""
    from wyniki import database

    tournament_id = database.insert_tournament(
        "Vilnius Draw Cup", "2026-07-20", "2026-07-22", active=True,
        office_password_hash=generate_password_hash("draw"),
    )
    database.create_tournament_courts(tournament_id, 4)
    groups = []
    for letter in "ABCD":
        ids = [
            database.insert_player(tournament_id, f"W{letter}{rank}", "B2", "PL", first_name="W", last_name=f"{letter}{rank}", gender="K")
            for rank in (1, 2, 3)
        ]
        groups.append({"name": f"B2 Kobiety — Grupa {letter}", "play_format": "groups_knockout", "players": ids})
    database.save_bracket_groups(tournament_id, groups)

    client = full_app_with_temp_db.test_client()
    headers = _office_headers(client, "draw")
    planning = client.get("/api/office/1/planning", headers=headers).get_json()
    group_ids = {group["name"]: group["id"] for group in planning["groups"]}

    database.seed_provisional_knockout_from_groups(tournament_id)
    provisional = {(slot["phase"], slot["position"]): slot for slot in database.fetch_bracket_knockout(tournament_id)}
    assert ("B2 Kobiety — Ćwierćfinał", 1) in provisional
    assert provisional[("B2 Kobiety — Ćwierćfinał", 1)]["player1_name"] == "1. B2 Kobiety — Grupa A"

    # the lower number wins every group match: W?1 first, W?2 second, W?3 third
    for entry in planning["schedule"]:
        if entry.get("source_type") != "group":
            continue
        a, b = entry["player1_name"], entry["player2_name"]
        winner_is_a = a[-1] < b[-1]
        response = client.post("/api/office/1/group-matches", headers=headers, json={
            "group_id": entry["bracket_group_id"], "schedule_id": entry["id"],
            "player1_name": a, "player2_name": b, "phase": "Grupowa",
            "sets": [
                {"player1_games": 4 if winner_is_a else 1, "player2_games": 1 if winner_is_a else 4},
                {"player1_games": 4 if winner_is_a else 2, "player2_games": 2 if winner_is_a else 4},
            ],
        })
        assert response.status_code == 201, response.get_json()

    slots = {(slot["phase"], slot["position"]): slot for slot in database.fetch_bracket_knockout(tournament_id)}
    semis = [slots[("B2 Kobiety — Półfinał", position)] for position in (1, 2)]
    all_quarters = [slot for key, slot in slots.items() if key[0] == "B2 Kobiety — Ćwierćfinał"]
    assert [(slot["player1_name"], slot["player2_name"]) for slot in sorted(all_quarters, key=lambda s: s["position"])] == [
        ("WA1", "WB2"), ("WD1", "WC2"), ("WB1", "WA2"), ("WC1", "WD2"),
    ]
    assert semis[0]["player1_name"] == "Zwycięzca: Ćwierćfinał 1"
    assert ("B2 Kobiety — o miejsca 5–8", 1) in slots
    consolation = [slot for key, slot in slots.items() if "Pocieszenie" in key[0]]
    assert {slot["phase"] for slot in consolation} == {
        "B2 Kobiety — Pocieszenie Półfinał", "B2 Kobiety — Pocieszenie Finał", "B2 Kobiety — Pocieszenie o 3. miejsce",
    }
    assert {name for slot in consolation for name in (slot["player1_name"], slot["player2_name"]) if name.startswith("W")} == {"WA3", "WB3", "WC3", "WD3"}
    assert group_ids

    dashboard = client.get("/api/office/1/dashboard", headers=headers).get_json()
    ko = {(row["phase"], row["position"]): row for row in dashboard["progress"]["knockout"]["matches"]}

    def play(phase, position, winner_first=True):
        row = ko[(phase, position)]
        response = client.post("/api/office/1/knockout-matches", headers=headers, json={
            "schedule_id": row["schedule_id"],
            "sets": [
                {"player1_games": 4 if winner_first else 2, "player2_games": 2 if winner_first else 4},
                {"player1_games": 4 if winner_first else 1, "player2_games": 1 if winner_first else 4},
            ],
        })
        assert response.status_code == 201, response.get_json()
        return client.get("/api/office/1/dashboard", headers=headers).get_json()

    for position in (1, 2):
        dashboard = play("B2 Kobiety — Ćwierćfinał", position, winner_first=(position == 1))
        ko = {(row["phase"], row["position"]): row for row in dashboard["progress"]["knockout"]["matches"]}
    semi = ko[("B2 Kobiety — Półfinał", 1)]
    place = ko[("B2 Kobiety — o miejsca 5–8", 1)]
    assert (semi["player1_name"], semi["player2_name"]) == ("WA1", "WC2")
    assert (place["player1_name"], place["player2_name"]) == ("WB2", "WD1")
    assert semi["ready"] and semi["schedule_id"]

    # correcting quarterfinal 1 (WA1 beat WB2) to WB2 swaps both players already moved on
    quarter = ko[("B2 Kobiety — Ćwierćfinał", 1)]
    corrected = client.put(f"/api/office/1/matches/{quarter['match_id']}", headers=headers, json={
        "sets": [{"player1_games": 2, "player2_games": 4}, {"player1_games": 1, "player2_games": 4}],
    })
    assert corrected.status_code == 200, corrected.get_json()
    ko = {(row["phase"], row["position"]): row for row in corrected.get_json()["dashboard"]["progress"]["knockout"]["matches"]}
    assert ko[("B2 Kobiety — Ćwierćfinał", 1)]["winner_name"] == "WB2"
    assert (ko[("B2 Kobiety — Półfinał", 1)]["player1_name"], ko[("B2 Kobiety — Półfinał", 1)]["player2_name"]) == ("WB2", "WC2")
    assert (ko[("B2 Kobiety — o miejsca 5–8", 1)]["player1_name"], ko[("B2 Kobiety — o miejsca 5–8", 1)]["player2_name"]) == ("WA1", "WD1")
    schedule_names = {
        (entry["phase"], entry["player1_name"], entry["player2_name"])
        for entry in client.get("/api/office/1/planning", headers=headers).get_json()["schedule"]
        if entry.get("source_type") == "knockout"
    }
    assert ("B2 Kobiety — Półfinał", "WB2", "WC2") in schedule_names

    # once the semifinal is played, quarterfinal 1 can no longer change its winner
    dashboard = play("B2 Kobiety — Półfinał", 1)
    blocked = client.put(f"/api/office/1/matches/{quarter['match_id']}", headers=headers, json={
        "sets": [{"player1_games": 4, "player2_games": 2}, {"player1_games": 4, "player2_games": 1}],
    })
    assert blocked.status_code == 409
    assert blocked.get_json()["blocked_by"] == "B2 Kobiety — Półfinał"
    # the same winner with a different score is still a valid correction
    rescored = client.put(f"/api/office/1/matches/{quarter['match_id']}", headers=headers, json={
        "sets": [{"player1_games": 3, "player2_games": 5, "tiebreak_loser_points": 3}, {"player1_games": 1, "player2_games": 4}],
    })
    assert rescored.status_code == 200, rescored.get_json()

    # before they play, two players of one category can swap places in the draw
    ko = {(row["phase"], row["position"]): row for row in rescored.get_json()["dashboard"]["progress"]["knockout"]["matches"]}
    third_quarter, fourth_quarter = ko[("B2 Kobiety — Ćwierćfinał", 3)], ko[("B2 Kobiety — Ćwierćfinał", 4)]
    swapped = client.post("/api/office/1/knockout/swap", headers=headers, json={
        "first": {"slot_id": third_quarter["slot_id"], "side": 2},
        "second": {"slot_id": fourth_quarter["slot_id"], "side": 2},
    })
    assert swapped.status_code == 200, swapped.get_json()
    ko = {(row["phase"], row["position"]): row for row in swapped.get_json()["dashboard"]["progress"]["knockout"]["matches"]}
    assert ko[("B2 Kobiety — Ćwierćfinał", 3)]["player2_name"] == fourth_quarter["player2_name"]
    assert ko[("B2 Kobiety — Ćwierćfinał", 4)]["player2_name"] == third_quarter["player2_name"]
    schedule_pairs = {
        frozenset((entry["player1_name"], entry["player2_name"]))
        for entry in client.get("/api/office/1/planning", headers=headers).get_json()["schedule"]
        if entry.get("source_type") == "knockout"
    }
    assert frozenset((third_quarter["player1_name"], fourth_quarter["player2_name"])) in schedule_pairs
    # a player who already played cannot be moved
    semi = ko[("B2 Kobiety — Półfinał", 2)]
    refused = client.post("/api/office/1/knockout/swap", headers=headers, json={
        "first": {"slot_id": third_quarter["slot_id"], "side": 1},
        "second": {"slot_id": ko[("B2 Kobiety — o miejsca 5–8", 1)]["slot_id"], "side": 1},
    })
    assert refused.status_code == 409 and refused.get_json()["error"] == "already_played"
    assert semi


def test_new_tournament_does_not_inherit_planner_settings_of_a_deleted_one(full_app_with_temp_db):
    from wyniki import database

    old_id = database.insert_tournament("Old Cup", "2026-07-01", "2026-07-02", active=True)
    database.create_tournament_courts(old_id, 11)
    old_courts = [court["kort_id"] for court in database.fetch_courts_for_tournament(old_id)]
    database.save_autoscheduler_config(old_id, {"b1_court_ids": old_courts[-3:], "end_time": "13:00"})
    assert database.delete_tournament(old_id)
    assert database.fetch_app_settings([f"autoscheduler:{old_id}"]).get(f"autoscheduler:{old_id}") is None

    # a stored config that names courts the tournament does not have is ignored
    new_id = database.insert_tournament("New Cup", "2026-07-03", "2026-07-04", active=True)
    database.create_tournament_courts(new_id, 4)
    database.upsert_app_settings({f"autoscheduler:{new_id}": json.dumps({"b1_court_ids": ["t999-9", "t999-10"]})})
    config = database.get_autoscheduler_config(new_id)
    courts = [court["kort_id"] for court in database.fetch_courts_for_tournament(new_id)]
    assert config["b1_court_ids"] and set(config["b1_court_ids"]) <= set(courts)


def test_saving_groups_keeps_planned_slots_and_played_matches_of_unchanged_pairs(full_app_with_temp_db):
    from wyniki import database

    tournament_id = database.insert_tournament(
        "Regroup Cup", "2026-07-25", "2026-07-26", active=True,
        office_password_hash=generate_password_hash("regroup"),
    )
    database.create_tournament_courts(tournament_id, 2)
    ids = {
        name: database.insert_player(tournament_id, name, "B2", "PL", first_name="R", last_name=name, gender="M")
        for name in ("RA1", "RA2", "RA3", "RB1", "RB2", "RB3")
    }
    def draw(group_a, group_b):
        database.save_bracket_groups(tournament_id, [
            {"name": "B2 Mężczyźni — Grupa A", "play_format": "round_robin", "players": [ids[n] for n in group_a]},
            {"name": "B2 Mężczyźni — Grupa B", "play_format": "round_robin", "players": [ids[n] for n in group_b]},
        ])

    draw(["RA1", "RA2", "RA3"], ["RB1", "RB2", "RB3"])
    client = full_app_with_temp_db.test_client()
    headers = _office_headers(client, "regroup")
    planning = client.get("/api/office/1/planning", headers=headers).get_json()
    group_a = next(group for group in planning["groups"] if group["name"].endswith("Grupa A"))
    pair = lambda entry: frozenset((entry["player1_name"], entry["player2_name"]))
    by_pair = {pair(entry): entry for entry in planning["schedule"] if entry.get("source_type") == "group"}
    court = client.get("/api/office/1/autoschedule/config", headers=headers).get_json()["courts"][0]["kort_id"]

    kept = by_pair[frozenset(("RA1", "RA2"))]
    moved_away = by_pair[frozenset(("RA1", "RA3"))]
    for entry, time in ((kept, "10:00"), (moved_away, "11:00")):
        response = client.put(f"/api/office/1/schedule/{entry['id']}", headers=headers, json={
            "day_date": "2026-07-25", "scheduled_time": time, "court_id": court,
        })
        assert response.status_code == 200, response.get_json()
    played = by_pair[frozenset(("RA2", "RA3"))]
    response = client.post("/api/office/1/group-matches", headers=headers, json={
        "group_id": group_a["id"], "schedule_id": played["id"], "player1_name": played["player1_name"],
        "player2_name": played["player2_name"], "phase": "Grupowa",
        "sets": [{"player1_games": 4, "player2_games": 1}, {"player1_games": 4, "player2_games": 2}],
    })
    assert response.status_code == 201, response.get_json()

    # RA3 and RB3 swap groups
    draw(["RA1", "RA2", "RB3"], ["RB1", "RB2", "RA3"])
    after = client.get("/api/office/1/planning", headers=headers).get_json()
    assert next(group for group in after["groups"] if group["name"].endswith("Grupa A"))["id"] == group_a["id"]
    rows = [entry for entry in after["schedule"] if entry.get("source_type") == "group"]
    after_by_pair = {}
    for entry in rows:
        after_by_pair.setdefault(pair(entry), []).append(entry)
    assert after_by_pair[frozenset(("RA1", "RA2"))][0]["id"] == kept["id"]
    assert after_by_pair[frozenset(("RA1", "RA2"))][0]["scheduled_time"] == "10:00"
    assert after_by_pair[frozenset(("RA1", "RA2"))][0]["court_id"] == court
    assert frozenset(("RA1", "RA3")) not in after_by_pair
    assert frozenset(("RA1", "RB3")) in after_by_pair and frozenset(("RB1", "RA3")) in after_by_pair
    assert after_by_pair[frozenset(("RA2", "RA3"))][0]["match_id"]
    assert len([entry for entry in rows if pair(entry) == frozenset(("RA1", "RA2"))]) == 1


def test_confirming_group_changes_replaces_laid_out_group_schedule(full_app_with_temp_db):
    from wyniki import database

    tournament_id = database.insert_tournament(
        "Replace Grid Cup", "2026-07-25", "2026-07-26", active=True,
        office_password_hash=generate_password_hash("replacegrid"),
    )
    database.create_tournament_courts(tournament_id, 2)
    ids = {
        name: database.insert_player(tournament_id, name, "B2", "PL", first_name="R", last_name=name, gender="M")
        for name in ("RA1", "RA2", "RA3", "RB1", "RB2", "RB3")
    }

    def groups_payload(group_a, group_b):
        return [
            {"name": "B2 Mężczyźni — Grupa A", "play_format": "round_robin", "players": [ids[n] for n in group_a]},
            {"name": "B2 Mężczyźni — Grupa B", "play_format": "round_robin", "players": [ids[n] for n in group_b]},
        ]

    client = full_app_with_temp_db.test_client()
    headers = _office_headers(client, "replacegrid")
    saved = client.put("/api/office/1/planning/groups", headers=headers, json={"groups": groups_payload(
        ["RA1", "RA2", "RA3"], ["RB1", "RB2", "RB3"],
    )})
    assert saved.status_code == 200, saved.get_json()
    assert saved.get_json().get("ask_replace_schedule") is False

    planning = client.get("/api/office/1/planning", headers=headers).get_json()
    group_a = next(group for group in planning["groups"] if group["name"].endswith("Grupa A"))
    pair = lambda entry: frozenset((entry["player1_name"], entry["player2_name"]))
    by_pair = {pair(entry): entry for entry in planning["schedule"] if entry.get("source_type") == "group"}
    court = client.get("/api/office/1/autoschedule/config", headers=headers).get_json()["courts"][0]["kort_id"]

    kept = by_pair[frozenset(("RA1", "RA2"))]
    moved_away = by_pair[frozenset(("RA1", "RA3"))]
    played = by_pair[frozenset(("RA2", "RA3"))]
    for entry, time in ((kept, "10:00"), (moved_away, "11:00"), (played, "12:00")):
        response = client.put(f"/api/office/1/schedule/{entry['id']}", headers=headers, json={
            "day_date": "2026-07-25", "scheduled_time": time, "court_id": court,
        })
        assert response.status_code == 200, response.get_json()
    response = client.post("/api/office/1/group-matches", headers=headers, json={
        "group_id": group_a["id"], "schedule_id": played["id"], "player1_name": played["player1_name"],
        "player2_name": played["player2_name"], "phase": "Grupowa",
        "sets": [{"player1_games": 4, "player2_games": 1}, {"player1_games": 4, "player2_games": 2}],
    })
    assert response.status_code == 201, response.get_json()

    swapped = client.put("/api/office/1/planning/groups", headers=headers, json={"groups": groups_payload(
        ["RA1", "RA2", "RB3"], ["RB1", "RB2", "RA3"],
    )})
    assert swapped.status_code == 200, swapped.get_json()
    payload = swapped.get_json()
    assert payload["ask_replace_schedule"] is True
    assert payload["schedule_replaced"] is False
    rows = [entry for entry in payload["schedule"] if entry.get("source_type") == "group"]
    after_by_pair = {}
    for entry in rows:
        after_by_pair.setdefault(pair(entry), []).append(entry)
    assert after_by_pair[frozenset(("RA1", "RA2"))][0]["scheduled_time"] == "10:00"
    assert after_by_pair[frozenset(("RA1", "RB3"))][0]["scheduled_time"] in (None, "")
    assert after_by_pair[frozenset(("RA2", "RA3"))][0]["match_id"]

    replaced = client.post("/api/office/1/planning/groups/replace-schedule", headers=headers)
    assert replaced.status_code == 200, replaced.get_json()
    assert replaced.get_json()["schedule_replaced"] is True
    placed = [entry for entry in replaced.get_json()["schedule"] if entry.get("source_type") == "group"]
    placed_by_pair = {}
    for entry in placed:
        placed_by_pair.setdefault(pair(entry), []).append(entry)
    for names in (("RA1", "RB3"), ("RA2", "RB3"), ("RB1", "RA3"), ("RB2", "RA3"), ("RA1", "RA2")):
        entry = placed_by_pair[frozenset(names)][0]
        assert entry["court_id"], names
        assert entry["scheduled_time"], names
    played_after = placed_by_pair[frozenset(("RA2", "RA3"))][0]
    assert played_after["match_id"]
    assert played_after["court_id"] == court
    assert played_after["scheduled_time"] == "12:00"


def test_office_lists_tournaments_and_a_session_survives_a_slot_shift(full_app_with_temp_db):
    from wyniki import database

    later = database.insert_tournament("Later Cup", "2026-08-10", "2026-08-11", active=True,
                                       office_password_hash=generate_password_hash("later"))
    client = full_app_with_temp_db.test_client()
    listed = client.get("/api/office/tournaments").get_json()["tournaments"]
    slot = next(item["slot"] for item in listed if item["id"] == later)
    token = client.post(f"/api/office/{slot}/auth", json={"password": "later"}).get_json()["token"]
    headers = {"Authorization": f"Bearer {token}"}

    # a newer tournament takes the slot; the session follows its tournament to the new slot
    database.insert_tournament("Newer Cup", "2026-09-01", "2026-09-02", active=True,
                               office_password_hash=generate_password_hash("newer"))
    listed = client.get("/api/office/tournaments").get_json()["tournaments"]
    new_slot = next(item["slot"] for item in listed if item["id"] == later)
    assert new_slot != slot
    assert client.get(f"/api/office/{new_slot}/dashboard", headers=headers).status_code == 200
    assert client.get(f"/api/office/{slot}/dashboard", headers=headers).status_code == 403
    session = client.post(f"/api/office/{new_slot}/session", headers=headers)
    assert session.status_code == 200
    assert f"office_stream_{new_slot}" in session.headers.get("Set-Cookie", "")


def test_office_clearing_the_last_groups_is_saved_only_when_asked(full_app_with_temp_db):
    from wyniki import database

    tournament_id = _planner_cup(database, "Clear Groups Cup", "clear")
    client = full_app_with_temp_db.test_client()
    headers = _office_headers(client, "clear")
    assert client.put("/api/office/1/planning/groups", headers=headers, json={"groups": []}).status_code == 400
    assert len(database.fetch_bracket_groups(tournament_id)) == 1
    cleared = client.put("/api/office/1/planning/groups", headers=headers, json={"groups": [], "allow_empty": True})
    assert cleared.status_code == 200, cleared.get_json()
    assert database.fetch_bracket_groups(tournament_id) == []
    assert [row for row in cleared.get_json()["schedule"] if row.get("source_type") == "group"] == []
