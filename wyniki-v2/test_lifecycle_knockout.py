import json
from werkzeug.security import generate_password_hash


def test_schedule_office_and_knockout_flow_reaches_winners(full_app_with_temp_db):
    from wyniki import database

    with database.db_conn() as conn:
        conn.execute("UPDATE tournaments SET active = 0, is_simulation = 0")
        conn.commit()

    tournament_id = database.insert_tournament(
        "Schedule Flow Cup",
        "2026-05-10",
        "2026-05-11",
        active=True,
        office_password_hash=generate_password_hash("plan"),
    )
    courts = database.create_tournament_courts(tournament_id, 2)
    players = {
        "Alpha One": database.insert_player(tournament_id, "Alpha One", "B1", "PL", first_name="Alpha", last_name="One"),
        "Alpha Two": database.insert_player(tournament_id, "Alpha Two", "B1", "PL", first_name="Alpha", last_name="Two"),
        "Beta One": database.insert_player(tournament_id, "Beta One", "B1", "PL", first_name="Beta", last_name="One"),
        "Beta Two": database.insert_player(tournament_id, "Beta Two", "B1", "PL", first_name="Beta", last_name="Two"),
    }
    assert database.save_bracket_groups(
        tournament_id,
        [
            {"name": "B1 — Grupa A", "players": [players["Alpha One"], players["Alpha Two"]]},
            {"name": "B1 — Grupa B", "players": [players["Beta One"], players["Beta Two"]]},
        ],
    ) is True

    initial_schedule = database.fetch_tournament_schedule(tournament_id)
    group_entries = [entry for entry in initial_schedule if entry["source_type"] == "group"]
    assert len(group_entries) == 2
    assert {entry["status"] for entry in group_entries} == {"draft"}

    client = full_app_with_temp_db.test_client()
    auth_response = client.post("/api/office/1/auth", json={"password": "plan"})
    assert auth_response.status_code == 200
    token = auth_response.get_json()["token"]
    headers = {"Authorization": f"Bearer {token}"}

    first_entry = group_entries[0]
    schedule_update = client.patch(
        f"/api/office/1/schedule/{first_entry['id']}",
        headers=headers,
        json={
            "day_date": "2026-05-10",
            "scheduled_time": "09:30",
            "court_id": courts[0],
            "status": "planned",
            "notes_public": "Godzina orientacyjna",
        },
    )
    assert schedule_update.status_code == 200
    assert schedule_update.get_json()["schedule_entry"]["court_id"] == courts[0]

    public_schedule = client.get(f"/api/tournament/{tournament_id}/schedule")
    assert public_schedule.status_code == 200
    public_days = public_schedule.get_json()["days"]
    assert len(public_days) == 1
    public_matches = public_days[0]["categories"][0]["matches"]
    assert len(public_matches) == 1
    assert public_matches[0]["status"] == "planned"

    groups = database.fetch_bracket_groups(tournament_id)
    group_ids = {group["name"]: group["id"] for group in groups}

    def add_office_group_result(group_name: str, player1: str, player2: str):
        return client.post(
            "/api/office/1/group-matches",
            headers=headers,
            json={
                "group_id": group_ids[group_name],
                "player1_name": player1,
                "player2_name": player2,
                "sets": [
                    {"player1_games": 4, "player2_games": 1},
                    {"player1_games": 4, "player2_games": 2},
                ],
            },
        )

    first_group_result = add_office_group_result("B1 — Grupa A", "Alpha One", "Alpha Two")
    assert first_group_result.status_code == 201
    assert first_group_result.get_json()["knockout_generation"]["status"] == "pending"

    second_group_result = add_office_group_result("B1 — Grupa B", "Beta One", "Beta Two")
    assert second_group_result.status_code == 201
    assert second_group_result.get_json()["knockout_generation"]["status"] == "ok"

    schedule_after_groups = database.fetch_tournament_schedule(tournament_id)
    assert len([entry for entry in schedule_after_groups if entry["source_type"] == "group" and entry["status"] == "completed"]) == 2
    semifinal_entries = [entry for entry in schedule_after_groups if entry["source_type"] == "knockout" and "Półfinał" in entry["phase"]]
    assert len(semifinal_entries) == 2

    semifinal_update = client.patch(
        f"/api/office/1/schedule/{semifinal_entries[0]['id']}",
        headers=headers,
        json={"day_date": "2026-05-10", "scheduled_time": "12:00", "court_id": courts[1], "status": "planned"},
    )
    assert semifinal_update.status_code == 200

    from wyniki.db_models import Match, db

    def create_finished_knockout_match(player1: str, player2: str, player1_wins: bool, stamp: str) -> int:
        if player1_wins:
            player1_sets, player2_sets = 2, 0
            sets_history = [
                {"set_number": 1, "player1_games": 4, "player2_games": 1},
                {"set_number": 2, "player1_games": 4, "player2_games": 2},
            ]
        else:
            player1_sets, player2_sets = 0, 2
            sets_history = [
                {"set_number": 1, "player1_games": 1, "player2_games": 4},
                {"set_number": 2, "player1_games": 2, "player2_games": 4},
            ]
        match = Match(
            court_id=courts[0],
            player1_name=player1,
            player2_name=player2,
            status="finished",
            tournament_id=tournament_id,
            phase="Pucharowa",
            player1_sets=player1_sets,
            player2_sets=player2_sets,
            sets_history=json.dumps(sets_history),
            created_at=stamp,
            updated_at=stamp,
        )
        db.session.add(match)
        db.session.commit()
        return match.id

    with full_app_with_temp_db.app_context():
        assert database.advance_knockout(
            create_finished_knockout_match("Alpha One", "Beta Two", True, "2026-05-10T12:00:00"),
            tournament_id,
        ) is True
        assert database.advance_knockout(
            create_finished_knockout_match("Beta One", "Alpha Two", True, "2026-05-10T13:00:00"),
            tournament_id,
        ) is True

    schedule_after_semis = database.fetch_tournament_schedule(tournament_id)
    final_entry = next(entry for entry in schedule_after_semis if entry["source_type"] == "knockout" and entry["phase"] == "B1 — Finał")
    third_entry = next(entry for entry in schedule_after_semis if entry["source_type"] == "knockout" and entry["phase"] == "B1 — o 3. miejsce")
    assert (final_entry["player1_name"], final_entry["player2_name"]) == ("Alpha One", "Beta One")
    assert (third_entry["player1_name"], third_entry["player2_name"]) == ("Beta Two", "Alpha Two")

    client.patch(
        f"/api/office/1/schedule/{final_entry['id']}",
        headers=headers,
        json={"day_date": "2026-05-10", "scheduled_time": "15:00", "court_id": courts[0], "status": "planned"},
    )
    client.patch(
        f"/api/office/1/schedule/{third_entry['id']}",
        headers=headers,
        json={"day_date": "2026-05-10", "scheduled_time": "14:30", "court_id": courts[1], "status": "planned"},
    )

    with full_app_with_temp_db.app_context():
        assert database.advance_knockout(
            create_finished_knockout_match("Alpha One", "Beta One", True, "2026-05-10T15:00:00"),
            tournament_id,
        ) is True
        assert database.advance_knockout(
            create_finished_knockout_match("Beta Two", "Alpha Two", True, "2026-05-10T14:30:00"),
            tournament_id,
        ) is True

    final_slots = database.fetch_bracket_knockout(tournament_id)
    final_slot = next(slot for slot in final_slots if slot["phase"] == "B1 — Finał")
    third_slot = next(slot for slot in final_slots if slot["phase"] == "B1 — o 3. miejsce")
    assert final_slot["winner_name"] == "Alpha One"
    assert third_slot["winner_name"] == "Beta Two"

    office_dashboard = client.get("/api/office/1/dashboard", headers=headers)
    assert office_dashboard.status_code == 200
    office_schedule = office_dashboard.get_json()["schedule"]
    assert any(entry["phase"] == "B1 — Finał" and entry["status"] == "completed" for entry in office_schedule)
    assert any(entry["phase"] == "B1 — o 3. miejsce" and entry["status"] == "completed" for entry in office_schedule)


def test_office_dashboard_exposes_and_closes_generated_knockout_slot(full_app_with_temp_db):
    from wyniki import database

    with database.db_conn() as conn:
        conn.execute("UPDATE tournaments SET active = 0, is_simulation = 0")
        conn.commit()

    tournament_id = database.insert_tournament(
        "Office Knockout Cup",
        "2026-05-12",
        "2026-05-12",
        active=True,
        office_password_hash=generate_password_hash("office"),
    )
    court_id = database.create_tournament_courts(tournament_id, 1)[0]
    database.insert_player(tournament_id, "Alpha One", "B1", "PL", first_name="Alpha", last_name="One")
    database.insert_player(tournament_id, "Beta Two", "B1", "PL", first_name="Beta", last_name="Two")
    assert database.save_bracket_knockout(
        tournament_id,
        [
            {
                "phase": "B1 — Półfinał",
                "position": 1,
                "player1_name": "Alpha One",
                "player2_name": "Beta Two",
            }
        ],
    ) is True
    database.ensure_knockout_schedule_entries(tournament_id)

    client = full_app_with_temp_db.test_client()
    auth_response = client.post("/api/office/1/auth", json={"password": "office"})
    assert auth_response.status_code == 200
    headers = {"Authorization": f"Bearer {auth_response.get_json()['token']}"}

    dashboard_response = client.get("/api/office/1/dashboard", headers=headers)
    assert dashboard_response.status_code == 200
    dashboard = dashboard_response.get_json()
    knockout_progress = dashboard["progress"]["knockout"]
    assert knockout_progress["expected_matches"] == 1
    assert knockout_progress["finished_matches"] == 0
    assert knockout_progress["remaining_matches"] == 1
    slot = knockout_progress["matches"][0]
    assert slot["phase"] == "B1 — Półfinał"
    assert slot["source_type"] == "knockout"
    assert slot["schedule_id"]
    assert slot["match_id"] is None

    result_response = client.post(
        "/api/office/1/knockout-matches",
        headers=headers,
        json={
            "schedule_id": slot["schedule_id"],
            "court_id": court_id,
            "sets": [
                {"player1_games": 4, "player2_games": 1},
                {"player1_games": 4, "player2_games": 2},
            ],
        },
    )
    assert result_response.status_code == 201
    result_payload = result_response.get_json()
    assert result_payload["match"]["phase"] == "B1 — Półfinał"
    assert result_payload["match"]["winner_name"] == "Alpha One"
    updated_knockout = result_payload["dashboard"]["progress"]["knockout"]
    assert updated_knockout["finished_matches"] == 1
    assert updated_knockout["remaining_matches"] == 0
    assert updated_knockout["matches"][0]["status"] == "completed"
    assert updated_knockout["matches"][0]["winner_name"] == "Alpha One"

    schedule = database.fetch_tournament_schedule(tournament_id)
    linked_entry = next(entry for entry in schedule if int(entry["id"]) == int(slot["schedule_id"]))
    assert linked_entry["status"] == "completed"
    assert linked_entry["match_id"] == result_payload["match"]["match_id"]
    bracket_slot = database.fetch_bracket_knockout(tournament_id)[0]
    assert bracket_slot["winner_name"] == "Alpha One"


def test_provisional_knockout_for_five_player_group(full_app_with_temp_db):
    from wyniki import database

    tournament_id = database.insert_tournament("Five Group", "2026-07-17", "2026-07-19", active=True)
    players = [
        database.insert_player(tournament_id, f"P{i}", "B2", "DE", first_name="P", last_name=str(i))
        for i in range(1, 6)
    ]
    database.save_bracket_groups(tournament_id, [{"name": "B2 Mixed", "players": players}])

    generated = database.seed_provisional_knockout_from_groups(tournament_id)
    assert generated["status"] == "ok"
    phases = {slot["phase"] for slot in generated["knockout"]}
    assert "B2 Mixed — Finał" in phases
    assert "B2 Mixed — o 3. miejsce" in phases
