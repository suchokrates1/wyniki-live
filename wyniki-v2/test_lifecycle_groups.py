from werkzeug.security import generate_password_hash
from lifecycle_helpers import _planner_cup, _office_headers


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
