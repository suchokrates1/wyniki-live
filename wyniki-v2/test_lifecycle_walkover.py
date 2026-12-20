from court_auth import court_headers
from lifecycle_helpers import umpire_app_with_temp_db  # noqa: F401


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
    }, headers=court_headers(f"t{tournament_id}-1"))
    match_id = created.get_json()["id"]

    headers = court_headers(f"t{tournament_id}-1")
    first_finish = client.post(
        f"/api/matches/{match_id}/finish",
        json={"finish_reason": "retirement", "injured_player_name": "Injured Player"},
        headers=headers,
    )
    second_finish = client.post(
        f"/api/matches/{match_id}/finish",
        json={"finish_reason": "retirement", "injured_player_name": "Injured Player"},
        headers=headers,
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
    }, headers=court_headers(court_id))
    match_id = created.get_json()["id"]

    # Next pair already on the overlay before finish POST arrives.
    court_state = ensure_court_state(court_id)
    court_state["A"]["full_name"] = "Next Player One"
    court_state["B"]["full_name"] = "Next Player Two"

    finished = client.post(
        f"/api/matches/{match_id}/finish",
        json={"finish_reason": "normal"},
        headers=court_headers(court_id),
    )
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
    }, headers=court_headers(f"t{tournament_id}-1"))
    match_id = created.get_json()["id"]

    finished = client.post(
        f"/api/matches/{match_id}/finish",
        json={"finish_reason": "walkover", "winner_name": "Walk Player Two"},
        headers=court_headers(f"t{tournament_id}-1"),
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
    }, headers=court_headers(f"t{tournament_id}-1"))
    assert created.status_code == 201
    assert created.get_json()["status"] == "in_progress"

    finished = client.post(
        f"/api/matches/{created.get_json()['id']}/finish",
        json={"finish_reason": "walkover", "winner_name": "Early One"},
        headers=court_headers(f"t{tournament_id}-1"),
    )

    payload = finished.get_json()
    assert payload["status"] == "finished"
    assert payload["finish_reason"] == "walkover"
    assert payload["winner_name"] == "Early One"
    assert any(
        entry["match_id"] == payload["id"] and entry["status"] == "completed"
        for entry in database.fetch_tournament_schedule(tournament_id)
    )
