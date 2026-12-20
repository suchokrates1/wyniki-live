import json
from werkzeug.security import generate_password_hash
from lifecycle_helpers import _planner_cup, _office_headers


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
