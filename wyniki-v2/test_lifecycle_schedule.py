from werkzeug.security import generate_password_hash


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
