"""The public player directory: what the site uses to link a name to a profile."""
from __future__ import annotations


def test_the_directory_names_profiles_for_the_active_and_a_given_tournament(full_app_with_temp_db):
    from wyniki import database

    client = full_app_with_temp_db.test_client()
    tournament_id = database.insert_tournament("Link Cup", "2026-01-01", "2026-01-02", active=True)
    database.insert_player(tournament_id, "Ewa Kowalska", country="lt")

    active = client.get("/api/tournament/players")
    assert active.status_code == 200
    entry = active.get_json()["players"]["Ewa Kowalska"]
    assert entry["country"] == "LT" and entry["player_id"]

    given = client.get(f"/api/tournament/{tournament_id}/players").get_json()
    assert "Ewa Kowalska" in given["players"]
    assert client.get("/api/tournament/999999/players").status_code == 404
