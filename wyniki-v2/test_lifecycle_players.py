from werkzeug.security import generate_password_hash
from lifecycle_helpers import app_with_temp_db, _count_table  # noqa: F401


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

    from court_auth import court_headers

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
        headers=court_headers("mobile-1"),
    )

    assert response.status_code == 201
    players = database.fetch_players(tournament_id)
    assert len(players) == 1
    assert players[0]["global_player_id"] is not None
    assert _count_table(database, "global_players") == 1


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
