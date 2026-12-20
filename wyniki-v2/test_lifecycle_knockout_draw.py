from werkzeug.security import generate_password_hash
from lifecycle_helpers import _office_headers


def test_office_autoschedule_knockout_phase_with_placeholders(full_app_with_temp_db):
    from wyniki import database

    tournament_id = database.insert_tournament(
        "Knockout Auto Cup",
        "2026-06-10",
        "2026-06-12",
        active=True,
        office_password_hash=generate_password_hash("ko"),
    )
    database.create_tournament_courts(tournament_id, 2)
    for idx in range(4):
        database.insert_player(tournament_id, f"B1 P{idx}", "B1", "PL", first_name="B1", last_name=f"P{idx}", gender="M")

    # Semifinal with real players (placed), final left empty (placeholder, still placed).
    with database.db_conn() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "INSERT INTO bracket_knockout (tournament_id, phase, position, player1_name, player2_name) VALUES (?, ?, ?, ?, ?)",
            (tournament_id, "B1 Mężczyźni — Półfinał", 1, "B1 P0", "B1 P1"),
        )
        cursor.execute(
            "INSERT INTO bracket_knockout (tournament_id, phase, position, player1_name, player2_name) VALUES (?, ?, ?, ?, ?)",
            (tournament_id, "B1 Mężczyźni — Finał", 1, "", ""),
        )
        conn.commit()

    client = full_app_with_temp_db.test_client()
    auth = client.post("/api/office/1/auth", json={"password": "ko"})
    headers = {"Authorization": f"Bearer {auth.get_json()['token']}"}

    courts = [c["kort_id"] for c in database.fetch_courts_for_tournament(tournament_id)]
    gen = client.post(
        "/api/office/1/autoschedule/generate",
        headers=headers,
        json={"start_time": "09:00", "b1_court_id": courts[-1], "day_date": "2026-06-12", "phases": ["knockout"]},
    )
    assert gen.status_code == 200
    placements = [p for p in gen.get_json()["placements"] if p["scheduled_time"]]
    # Only knockout entries (no group entries exist anyway), all on the B1 court on day 2.
    assert placements and all(p["court_id"] == courts[-1] for p in placements)
    assert all(p["day_date"] == "2026-06-12" for p in placements)
    phases = {p["phase"] for p in placements}
    assert any("Półfinał" in ph for ph in phases)
    assert any("Finał" in ph for ph in phases)
    # The final carries placeholder players because its pair is not resolved yet.
    final = next(p for p in placements if "Finał" in (p["phase"] or ""))
    assert "Zwycięzca PF" in (final["player1_name"] or "")
    assert "Zwycięzca PF" in (final["player2_name"] or "")


def test_office_autoschedule_knockout_seeds_from_groups_before_group_play(full_app_with_temp_db):
    from wyniki import database

    tournament_id = database.insert_tournament(
        "Provisional Knockout Cup",
        "2026-06-10",
        "2026-06-11",
        active=True,
        office_password_hash=generate_password_hash("seed"),
    )
    database.create_tournament_courts(tournament_id, 2)
    players = [
        database.insert_player(tournament_id, f"B1 P{idx}", "B1", "PL", first_name="B1", last_name=f"P{idx}", gender="M")
        for idx in range(4)
    ]
    database.save_bracket_groups(
        tournament_id,
        [{"name": "B1 Mężczyźni", "players": players}],
    )

    client = full_app_with_temp_db.test_client()
    auth = client.post("/api/office/1/auth", json={"password": "seed"})
    headers = {"Authorization": f"Bearer {auth.get_json()['token']}"}
    courts = [c["kort_id"] for c in database.fetch_courts_for_tournament(tournament_id)]

    gen = client.post(
        "/api/office/1/autoschedule/generate",
        headers=headers,
        json={"start_time": "10:00", "b1_court_id": courts[-1], "day_date": "2026-06-11", "phases": ["knockout"]},
    )
    assert gen.status_code == 200
    placements = [p for p in gen.get_json()["placements"] if p["scheduled_time"]]
    assert len(placements) == 2
    assert all(p["day_date"] == "2026-06-11" for p in placements)
    phases = {p["phase"] for p in placements}
    assert any("Finał" in ph for ph in phases)
    assert any("3. miejsce" in ph for ph in phases)

    knockout_rows = database.fetch_bracket_knockout(tournament_id)
    assert len(knockout_rows) == 2
    assert knockout_rows[0]["player1_name"] == "1. B1 Mężczyźni"
    assert knockout_rows[0]["player2_name"] == "2. B1 Mężczyźni"


def test_office_manual_knockout_result_from_schedule(full_app_with_temp_db):
    from wyniki import database

    tournament_id = database.insert_tournament(
        "Manual Knockout Cup",
        "2026-07-18",
        "2026-07-19",
        active=True,
        office_password_hash=generate_password_hash("ko-manual"),
    )
    database.create_tournament_courts(tournament_id, 2)
    database.insert_player(tournament_id, "Final One", "B1", "DE", first_name="Final", last_name="One", gender="M")
    database.insert_player(tournament_id, "Final Two", "B1", "DE", first_name="Final", last_name="Two", gender="M")

    schedule = database.upsert_tournament_schedule_entries(tournament_id, [{
        "day_date": "2026-07-19",
        "scheduled_time": "11:10",
        "court_id": database.fetch_courts_for_tournament(tournament_id)[0]["kort_id"],
        "phase": "B1 Men — Finał",
        "player1_name": "Final One",
        "player2_name": "Final Two",
        "status": "planned",
        "source_type": "manual",
    }])
    schedule_id = schedule[0]["id"]

    client = full_app_with_temp_db.test_client()
    auth = client.post("/api/office/1/auth", json={"password": "ko-manual"})
    assert auth.status_code == 200
    headers = {"Authorization": f"Bearer {auth.get_json()['token']}"}

    response = client.post(
        "/api/office/1/knockout-matches",
        headers=headers,
        json={
            "schedule_id": schedule_id,
            "phase": "B1 Men — Finał",
            "player1_name": "Final One",
            "player2_name": "Final Two",
            "sets": [
                {"player1_games": 4, "player2_games": 2},
                {"player1_games": 4, "player2_games": 1},
            ],
        },
    )
    assert response.status_code == 201
    linked = next(entry for entry in database.fetch_tournament_schedule(tournament_id) if int(entry["id"]) == int(schedule_id))
    assert linked["match_id"] is not None
    assert linked["status"] == "completed"


def test_four_groups_build_vilnius_draw_and_move_winners_and_losers(full_app_with_temp_db):
    """Four groups of three: top two play a seeded main draw with places 5-8, thirds play consolation."""
    from wyniki import database

    tournament_id = database.insert_tournament(
        "Vilnius Draw Cup", "2026-07-20", "2026-07-22", active=True,
        office_password_hash=generate_password_hash("draw"),
    )
    database.create_tournament_courts(tournament_id, 4)
    groups = []
    for letter in "ABCD":
        ids = [
            database.insert_player(tournament_id, f"W{letter}{rank}", "B2", "PL", first_name="W", last_name=f"{letter}{rank}", gender="K")
            for rank in (1, 2, 3)
        ]
        groups.append({"name": f"B2 Kobiety — Grupa {letter}", "play_format": "groups_knockout", "players": ids})
    database.save_bracket_groups(tournament_id, groups)

    client = full_app_with_temp_db.test_client()
    headers = _office_headers(client, "draw")
    planning = client.get("/api/office/1/planning", headers=headers).get_json()
    group_ids = {group["name"]: group["id"] for group in planning["groups"]}

    database.seed_provisional_knockout_from_groups(tournament_id)
    provisional = {(slot["phase"], slot["position"]): slot for slot in database.fetch_bracket_knockout(tournament_id)}
    assert ("B2 Kobiety — Ćwierćfinał", 1) in provisional
    assert provisional[("B2 Kobiety — Ćwierćfinał", 1)]["player1_name"] == "1. B2 Kobiety — Grupa A"

    # the lower number wins every group match: W?1 first, W?2 second, W?3 third
    for entry in planning["schedule"]:
        if entry.get("source_type") != "group":
            continue
        a, b = entry["player1_name"], entry["player2_name"]
        winner_is_a = a[-1] < b[-1]
        response = client.post("/api/office/1/group-matches", headers=headers, json={
            "group_id": entry["bracket_group_id"], "schedule_id": entry["id"],
            "player1_name": a, "player2_name": b, "phase": "Grupowa",
            "sets": [
                {"player1_games": 4 if winner_is_a else 1, "player2_games": 1 if winner_is_a else 4},
                {"player1_games": 4 if winner_is_a else 2, "player2_games": 2 if winner_is_a else 4},
            ],
        })
        assert response.status_code == 201, response.get_json()

    slots = {(slot["phase"], slot["position"]): slot for slot in database.fetch_bracket_knockout(tournament_id)}
    semis = [slots[("B2 Kobiety — Półfinał", position)] for position in (1, 2)]
    all_quarters = [slot for key, slot in slots.items() if key[0] == "B2 Kobiety — Ćwierćfinał"]
    assert [(slot["player1_name"], slot["player2_name"]) for slot in sorted(all_quarters, key=lambda s: s["position"])] == [
        ("WA1", "WB2"), ("WD1", "WC2"), ("WB1", "WA2"), ("WC1", "WD2"),
    ]
    assert semis[0]["player1_name"] == "Zwycięzca: Ćwierćfinał 1"
    assert ("B2 Kobiety — o miejsca 5–8", 1) in slots
    consolation = [slot for key, slot in slots.items() if "Pocieszenie" in key[0]]
    assert {slot["phase"] for slot in consolation} == {
        "B2 Kobiety — Pocieszenie Półfinał", "B2 Kobiety — Pocieszenie Finał", "B2 Kobiety — Pocieszenie o 3. miejsce",
    }
    assert {name for slot in consolation for name in (slot["player1_name"], slot["player2_name"]) if name.startswith("W")} == {"WA3", "WB3", "WC3", "WD3"}
    assert group_ids

    dashboard = client.get("/api/office/1/dashboard", headers=headers).get_json()
    ko = {(row["phase"], row["position"]): row for row in dashboard["progress"]["knockout"]["matches"]}

    def play(phase, position, winner_first=True):
        row = ko[(phase, position)]
        response = client.post("/api/office/1/knockout-matches", headers=headers, json={
            "schedule_id": row["schedule_id"],
            "sets": [
                {"player1_games": 4 if winner_first else 2, "player2_games": 2 if winner_first else 4},
                {"player1_games": 4 if winner_first else 1, "player2_games": 1 if winner_first else 4},
            ],
        })
        assert response.status_code == 201, response.get_json()
        return client.get("/api/office/1/dashboard", headers=headers).get_json()

    for position in (1, 2):
        dashboard = play("B2 Kobiety — Ćwierćfinał", position, winner_first=(position == 1))
        ko = {(row["phase"], row["position"]): row for row in dashboard["progress"]["knockout"]["matches"]}
    semi = ko[("B2 Kobiety — Półfinał", 1)]
    place = ko[("B2 Kobiety — o miejsca 5–8", 1)]
    assert (semi["player1_name"], semi["player2_name"]) == ("WA1", "WC2")
    assert (place["player1_name"], place["player2_name"]) == ("WB2", "WD1")
    assert semi["ready"] and semi["schedule_id"]

    # correcting quarterfinal 1 (WA1 beat WB2) to WB2 swaps both players already moved on
    quarter = ko[("B2 Kobiety — Ćwierćfinał", 1)]
    corrected = client.put(f"/api/office/1/matches/{quarter['match_id']}", headers=headers, json={
        "sets": [{"player1_games": 2, "player2_games": 4}, {"player1_games": 1, "player2_games": 4}],
    })
    assert corrected.status_code == 200, corrected.get_json()
    ko = {(row["phase"], row["position"]): row for row in corrected.get_json()["dashboard"]["progress"]["knockout"]["matches"]}
    assert ko[("B2 Kobiety — Ćwierćfinał", 1)]["winner_name"] == "WB2"
    assert (ko[("B2 Kobiety — Półfinał", 1)]["player1_name"], ko[("B2 Kobiety — Półfinał", 1)]["player2_name"]) == ("WB2", "WC2")
    assert (ko[("B2 Kobiety — o miejsca 5–8", 1)]["player1_name"], ko[("B2 Kobiety — o miejsca 5–8", 1)]["player2_name"]) == ("WA1", "WD1")
    schedule_names = {
        (entry["phase"], entry["player1_name"], entry["player2_name"])
        for entry in client.get("/api/office/1/planning", headers=headers).get_json()["schedule"]
        if entry.get("source_type") == "knockout"
    }
    assert ("B2 Kobiety — Półfinał", "WB2", "WC2") in schedule_names

    # once the semifinal is played, quarterfinal 1 can no longer change its winner
    dashboard = play("B2 Kobiety — Półfinał", 1)
    blocked = client.put(f"/api/office/1/matches/{quarter['match_id']}", headers=headers, json={
        "sets": [{"player1_games": 4, "player2_games": 2}, {"player1_games": 4, "player2_games": 1}],
    })
    assert blocked.status_code == 409
    assert blocked.get_json()["blocked_by"] == "B2 Kobiety — Półfinał"
    # the same winner with a different score is still a valid correction
    rescored = client.put(f"/api/office/1/matches/{quarter['match_id']}", headers=headers, json={
        "sets": [{"player1_games": 3, "player2_games": 5, "tiebreak_loser_points": 3}, {"player1_games": 1, "player2_games": 4}],
    })
    assert rescored.status_code == 200, rescored.get_json()

    # before they play, two players of one category can swap places in the draw
    ko = {(row["phase"], row["position"]): row for row in rescored.get_json()["dashboard"]["progress"]["knockout"]["matches"]}
    third_quarter, fourth_quarter = ko[("B2 Kobiety — Ćwierćfinał", 3)], ko[("B2 Kobiety — Ćwierćfinał", 4)]
    swapped = client.post("/api/office/1/knockout/swap", headers=headers, json={
        "first": {"slot_id": third_quarter["slot_id"], "side": 2},
        "second": {"slot_id": fourth_quarter["slot_id"], "side": 2},
    })
    assert swapped.status_code == 200, swapped.get_json()
    ko = {(row["phase"], row["position"]): row for row in swapped.get_json()["dashboard"]["progress"]["knockout"]["matches"]}
    assert ko[("B2 Kobiety — Ćwierćfinał", 3)]["player2_name"] == fourth_quarter["player2_name"]
    assert ko[("B2 Kobiety — Ćwierćfinał", 4)]["player2_name"] == third_quarter["player2_name"]
    schedule_pairs = {
        frozenset((entry["player1_name"], entry["player2_name"]))
        for entry in client.get("/api/office/1/planning", headers=headers).get_json()["schedule"]
        if entry.get("source_type") == "knockout"
    }
    assert frozenset((third_quarter["player1_name"], fourth_quarter["player2_name"])) in schedule_pairs
    # a player who already played cannot be moved
    semi = ko[("B2 Kobiety — Półfinał", 2)]
    refused = client.post("/api/office/1/knockout/swap", headers=headers, json={
        "first": {"slot_id": third_quarter["slot_id"], "side": 1},
        "second": {"slot_id": ko[("B2 Kobiety — o miejsca 5–8", 1)]["slot_id"], "side": 1},
    })
    assert refused.status_code == 409 and refused.get_json()["error"] == "already_played"
    assert semi
