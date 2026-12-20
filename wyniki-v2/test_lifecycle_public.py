from datetime import datetime, timedelta, UTC
from lifecycle_helpers import _public_result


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
    _public_result(database, private_id, "Private Player", "Private Opponent", "2026-04-26T12:00:00Z", "private-1")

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
    _public_result(database, inactive_id, "Inactive Player", "Inactive Opponent", "2026-04-26T10:00:00Z", "inactive-1")
    _public_result(database, private_id, "Private Player", "Private Opponent", "2026-04-26T11:00:00Z", "private-1")
    _public_result(database, active_id, "Active Player", "Active Opponent", "2026-04-26T12:00:00Z", "active-1")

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
    _public_result(database, public_id, "Ada Nowak", "Public Opponent", "2026-04-26T10:00:00Z", "public-1")
    _public_result(database, simulation_id, "Ada Nowak", "Simulation Opponent", "2026-04-26T11:00:00Z", "sim-1")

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
