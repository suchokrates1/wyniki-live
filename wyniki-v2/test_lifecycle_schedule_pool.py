from werkzeug.security import generate_password_hash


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
