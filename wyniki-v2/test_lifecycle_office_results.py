import json
from werkzeug.security import generate_password_hash
from lifecycle_helpers import _planner_cup, _office_headers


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


def test_the_office_dashboard_has_no_archive_row_to_correct(full_app_with_temp_db):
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

    client = full_app_with_temp_db.test_client()
    headers = _office_headers(client, "office")
    dashboard = client.get("/api/office/1/dashboard", headers=headers)

    assert dashboard.status_code == 200
    payload = dashboard.get_json()
    assert payload["progress"]["expected_matches"] == 3
    assert payload["progress"]["finished_matches"] == 0
    assert payload["progress"]["remaining_matches"] == 3
    assert payload["matches"] == []

    edited = client.put(
        "/api/office/1/matches/1",
        headers=headers,
        json={
            "source": "history",
            "sets": [
                {"player1_games": 4, "player2_games": 0},
                {"player1_games": 4, "player2_games": 3},
            ],
        },
    )
    assert edited.status_code == 404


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
