import json
from court_auth import court_headers
from lifecycle_helpers import umpire_app_with_temp_db, _count_table  # noqa: F401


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
        headers=court_headers(f"t{tournament_id}-1", {
            "X-Forwarded-For": "203.0.113.42, 10.0.0.1",
            "User-Agent": "TennisRefereeAndroid/5",
            "X-TennisReferee-Platform": "android",
            "X-TennisReferee-App-Version": "1.2.3",
            "X-TennisReferee-Device": "Samsung SM-X200",
            "X-TennisReferee-Country": "pl",
            "X-TennisReferee-Locale": "pl-PL",
        }),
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
        headers=court_headers(f"t{tournament_id}-1"),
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

    headers = court_headers(f"t{tournament_id}-1")
    first = client.post("/api/matches", json=payload, headers=headers)
    second = client.post("/api/matches", json=payload, headers=headers)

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
    }, headers=court_headers(f"t{tournament_id}-1"))
    assert created.status_code == 201
    match_id = created.get_json()["id"]
    assert any(entry["match_id"] == match_id and entry["status"] == "in_progress" for entry in database.fetch_tournament_schedule(tournament_id))

    headers = court_headers(f"t{tournament_id}-1")
    finished = client.post(f"/api/matches/{match_id}/finish", json={"finish_reason": "test"}, headers=headers)
    stats = client.post("/api/match-statistics", json={"match_id": match_id}, headers=headers)

    assert finished.status_code == 200
    assert finished.get_json()["finish_reason"] == "test"
    assert stats.status_code == 200
    assert database.fetch_court_history(tournament_id=tournament_id) == []
    assert _count_table(database, "match_statistics") == 0
    schedule = database.fetch_tournament_schedule(tournament_id)
    assert all(entry["match_id"] is None for entry in schedule)
    assert any(entry["status"] == "planned" for entry in schedule)
