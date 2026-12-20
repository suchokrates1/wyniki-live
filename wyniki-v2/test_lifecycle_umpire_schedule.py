from court_auth import court_headers
from lifecycle_helpers import umpire_app_with_temp_db  # noqa: F401


def test_link_schedule_to_match_does_not_overwrite_different_match(umpire_app_with_temp_db):
    from wyniki import database

    tournament_id = database.insert_tournament("Schedule Guard Cup", "2026-05-25", "2026-05-26", active=True)
    player1_id = database.insert_player(tournament_id, "Guard Player One", "B1", "PL", first_name="Guard", last_name="Player One")
    player2_id = database.insert_player(tournament_id, "Guard Player Two", "B1", "PL", first_name="Guard", last_name="Player Two")
    database.save_bracket_groups(tournament_id, [{"name": "B1 — Grupa A", "players": [player1_id, player2_id]}])
    group_id = database.fetch_bracket_groups(tournament_id)[0]["id"]
    database.ensure_group_schedule_entries(tournament_id)
    with database.db_conn() as conn:
        entrants = [
            conn.execute("SELECT id FROM entrants WHERE player_id = ?", (player_id,)).fetchone()[0]
            for player_id in (player1_id, player2_id)
        ]
        conn.execute(
            "INSERT INTO matches (id, court_id, tournament_id, status, phase, player1_name, player2_name, "
            "player1_sets, entrant1_id, entrant2_id) "
            "VALUES (101, 'c1', ?, 'in_progress', 'Grupowa', 'Guard Player One', 'Guard Player Two', 1, ?, ?)",
            (tournament_id, *entrants),
        )
        conn.execute(
            "INSERT INTO matches (id, court_id, tournament_id, status, phase, player1_name, player2_name, entrant1_id, entrant2_id) "
            "VALUES (202, 'c1', ?, 'in_progress', 'Grupowa', 'Guard Player Two', 'Guard Player One', ?, ?)",
            (tournament_id, entrants[1], entrants[0]),
        )
        conn.commit()

    first_link = database.link_schedule_to_match(
        tournament_id,
        101,
        player1_name="Guard Player One",
        player2_name="Guard Player Two",
        phase="Grupowa",
        bracket_group_id=group_id,
    )
    second_link = database.link_schedule_to_match(
        tournament_id,
        202,
        player1_name="Guard Player Two",
        player2_name="Guard Player One",
        phase="Grupowa",
        bracket_group_id=group_id,
    )

    assert first_link["match_id"] == 101
    assert second_link is None
    schedule = database.fetch_tournament_schedule(tournament_id)
    assert len(schedule) == 1
    assert schedule[0]["match_id"] == 101


def test_second_start_replaces_empty_shell_on_the_same_schedule_slot(umpire_app_with_temp_db):
    from wyniki import database

    tournament_id = database.insert_tournament("Restart Cup", "2026-09-26", "2026-09-26", active=True)
    database.upsert_court(f"t{tournament_id}-1", pin="1111", tournament_id=tournament_id, name="Kort 1", display_order=1)
    with database.db_conn() as conn:
        conn.execute(
            """
            INSERT INTO tournament_schedule (
                tournament_id, day_date, scheduled_time, court_id, court_label,
                phase, player1_name, player2_name, status, source_type, sort_order
            ) VALUES (?, '2026-09-26', '12:45', ?, '1', 'Grupowa', ?, ?, 'planned', 'manual', 1)
            """,
            (tournament_id, f"t{tournament_id}-1", "Katarzyna Pietruszyńska", "Justyna Stopierzyńska"),
        )
        conn.commit()
    schedule_id = database.fetch_tournament_schedule(tournament_id)[0]["id"]
    client = umpire_app_with_temp_db.test_client()
    empty = {
        "player1_sets": 0,
        "player2_sets": 0,
        "player1_games": 0,
        "player2_games": 0,
        "player1_points": 0,
        "player2_points": 0,
        "sets_history": [],
    }

    first = client.post("/api/matches", json={
        "court_id": f"t{tournament_id}-1",
        "schedule_id": schedule_id,
        "client_match_uuid": "leave-and-back",
        "player1_name": "Katarzyna Pietruszyńska",
        "player2_name": "Justyna Stopierzyńska",
        "status": "in_progress",
        "score": empty,
    }, headers=court_headers(f"t{tournament_id}-1"))
    second = client.post("/api/matches", json={
        "court_id": f"t{tournament_id}-1",
        "schedule_id": schedule_id,
        "client_match_uuid": "real-start",
        "player1_name": "Justyna Stopierzyńska",
        "player2_name": "Katarzyna Pietruszyńska",
        "status": "in_progress",
        "score": empty,
    }, headers=court_headers(f"t{tournament_id}-1"))

    assert first.status_code == 201
    assert second.status_code == 201
    first_id = first.get_json()["id"]
    second_id = second.get_json()["id"]
    assert first_id != second_id
    slot = database.fetch_tournament_schedule(tournament_id)[0]
    assert slot["match_id"] == second_id
    assert slot["status"] == "in_progress"
    with database.db_conn() as conn:
        shell = conn.execute(
            "SELECT status, finish_reason, schedule_id FROM matches WHERE id = ?",
            (first_id,),
        ).fetchone()
    assert shell["status"] == "finished"
    assert shell["finish_reason"] == "test"
    assert shell["schedule_id"] is None


def test_second_start_does_not_replace_a_match_that_already_has_points(umpire_app_with_temp_db):
    from wyniki import database

    tournament_id = database.insert_tournament("Live Guard Cup", "2026-09-26", "2026-09-26", active=True)
    database.upsert_court(f"t{tournament_id}-1", pin="1111", tournament_id=tournament_id, name="Kort 1", display_order=1)
    with database.db_conn() as conn:
        conn.execute(
            """
            INSERT INTO tournament_schedule (
                tournament_id, day_date, scheduled_time, court_id, court_label,
                phase, player1_name, player2_name, status, source_type, sort_order
            ) VALUES (?, '2026-09-26', '11:15', ?, '2', 'Grupowa', ?, ?, 'planned', 'manual', 1)
            """,
            (tournament_id, f"t{tournament_id}-1", "Michał Orchowski", "Tomasz Gawrych"),
        )
        conn.commit()
    schedule_id = database.fetch_tournament_schedule(tournament_id)[0]["id"]
    client = umpire_app_with_temp_db.test_client()

    first = client.post("/api/matches", json={
        "court_id": f"t{tournament_id}-1",
        "schedule_id": schedule_id,
        "client_match_uuid": "already-playing",
        "player1_name": "Michał Orchowski",
        "player2_name": "Tomasz Gawrych",
        "status": "in_progress",
        "score": {"player1_games": 2, "player2_games": 0, "sets_history": []},
    }, headers=court_headers(f"t{tournament_id}-1"))
    second = client.post("/api/matches", json={
        "court_id": f"t{tournament_id}-1",
        "schedule_id": schedule_id,
        "client_match_uuid": "another-start",
        "player1_name": "Michał Orchowski",
        "player2_name": "Tomasz Gawrych",
        "status": "in_progress",
        "score": {"sets_history": []},
    }, headers=court_headers(f"t{tournament_id}-1"))

    assert first.status_code == 201
    assert second.status_code == 201
    slot = database.fetch_tournament_schedule(tournament_id)[0]
    assert slot["match_id"] == first.get_json()["id"]
    with database.db_conn() as conn:
        kept = conn.execute("SELECT status FROM matches WHERE id = ?", (first.get_json()["id"],)).fetchone()
    assert kept["status"] == "in_progress"


def test_link_schedule_to_match_uses_explicit_schedule_id_before_name_heuristic(umpire_app_with_temp_db):
    from wyniki import database

    tournament_id = database.insert_tournament("Explicit Schedule Cup", "2026-05-29", "2026-05-29", active=True)
    database.upsert_tournament_schedule_entries(tournament_id, [
        {
            "day_date": "2026-05-29",
            "scheduled_time": "10:00",
            "court_id": f"t{tournament_id}-1",
            "player1_name": "Explicit Player One",
            "player2_name": "Explicit Player Two",
            "status": "planned",
            "sort_order": 1,
        },
    ])
    # upsert collapses the same pair+phase into one row; a second slot of the
    # same names (e.g. two planned meetings) must be inserted directly.
    with database.db_conn() as conn:
        cursor = conn.cursor()
        now = database._utc_now()
        cursor.execute(
            """
            INSERT INTO tournament_schedule (
                tournament_id, day_date, scheduled_time, court_id, phase,
                player1_name, player2_name, status, sort_order, created_at, updated_at
            ) VALUES (?, '2026-05-29', '11:00', ?, 'Grupowa', ?, ?, 'planned', 2, ?, ?)
            """,
            (
                tournament_id,
                f"t{tournament_id}-1",
                "Explicit Player One",
                "Explicit Player Two",
                now,
                now,
            ),
        )
        conn.commit()
    schedule = database.fetch_tournament_schedule(tournament_id)
    assert len(schedule) == 2
    explicit_schedule_id = schedule[1]["id"]

    linked = database.link_schedule_to_match(
        tournament_id,
        303,
        schedule_id=explicit_schedule_id,
        player1_name="Explicit Player One",
        player2_name="Explicit Player Two",
        status="in_progress",
    )

    assert linked["id"] == explicit_schedule_id
    refreshed = database.fetch_tournament_schedule(tournament_id)
    assert refreshed[0]["match_id"] is None
    assert refreshed[1]["match_id"] == 303
    assert refreshed[1]["status"] == "in_progress"


def test_mobile_suggested_match_uses_selected_court_and_nearest_time(umpire_app_with_temp_db):
    from wyniki import database

    app = umpire_app_with_temp_db
    tournament_id = database.insert_tournament("Suggestion Cup", "2026-05-29", "2026-05-29", active=True)
    database.upsert_court(f"t{tournament_id}-1", pin="1111", tournament_id=tournament_id, name="Kort 1", display_order=1)
    database.upsert_court(f"t{tournament_id}-2", pin="2222", tournament_id=tournament_id, name="Kort 2", display_order=2)
    for first_name, last_name in [
        ("Early", "One"),
        ("Early", "Two"),
        ("Nearest", "One"),
        ("Nearest", "Two"),
        ("OtherCourt", "One"),
        ("OtherCourt", "Two"),
    ]:
        database.insert_player(
            tournament_id,
            f"{first_name} {last_name}",
            "B1",
            "PL",
            first_name=first_name,
            last_name=last_name,
        )
    database.upsert_tournament_schedule_entries(tournament_id, [
        {
            "day_date": "2026-05-29",
            "scheduled_time": "09:00",
            "court_id": f"t{tournament_id}-1",
            "player1_name": "Early One",
            "player2_name": "Early Two",
            "status": "planned",
        },
        {
            "day_date": "2026-05-29",
            "scheduled_time": "10:30",
            "court_id": f"t{tournament_id}-1",
            "player1_name": "Nearest One",
            "player2_name": "Nearest Two",
            "status": "planned",
        },
        {
            "day_date": "2026-05-29",
            "scheduled_time": "10:25",
            "court_id": f"t{tournament_id}-2",
            "player1_name": "OtherCourt One",
            "player2_name": "OtherCourt Two",
            "status": "planned",
        },
    ])

    response = app.test_client().get(
        f"/api/courts/t{tournament_id}-1/suggested-match",
        query_string={"tournament_id": tournament_id, "at": "2026-05-29T10:20:00+00:00"},
    )

    assert response.status_code == 200
    suggestion = response.get_json()["suggestion"]
    assert suggestion["court_id"] == f"t{tournament_id}-1"
    assert suggestion["scheduled_time"] == "10:30"
    assert suggestion["player1_name"] == "Nearest One"
    assert suggestion["player2_name"] == "Nearest Two"
    assert suggestion["player1"]["full_name"] == "Nearest One"
    assert suggestion["player2"]["full_name"] == "Nearest Two"
    assert suggestion["is_doubles"] is False
    assert "partner" not in (suggestion["player1"] or {})
    assert "partner" not in (suggestion["player2"] or {})


def test_a_match_still_waiting_for_a_semifinal_loser_is_not_suggested(umpire_app_with_temp_db):
    """3.12 live test: the PWA offered "Daniel Reyes vs Przegrany: Półfinał 2"."""
    from wyniki import database

    tournament_id = database.insert_tournament("Placeholder Cup", "2026-05-29", "2026-05-29", active=True)
    database.upsert_court(f"t{tournament_id}-1", pin="1111", tournament_id=tournament_id, name="Kort 1", display_order=1)
    for name in ("Ready One", "Ready Two", "Waiting One"):
        first, last = name.split()
        database.insert_player(tournament_id, name, "B1", "PL", first_name=first, last_name=last)
    database.upsert_tournament_schedule_entries(tournament_id, [
        {"day_date": "2026-05-29", "scheduled_time": "10:00", "court_id": f"t{tournament_id}-1",
         "player1_name": "Waiting One", "player2_name": "Przegrany: Półfinał 2", "status": "planned"},
        {"day_date": "2026-05-29", "scheduled_time": "12:00", "court_id": f"t{tournament_id}-1",
         "player1_name": "Ready One", "player2_name": "Ready Two", "status": "planned"},
    ])

    suggestion = umpire_app_with_temp_db.test_client().get(
        f"/api/courts/t{tournament_id}-1/suggested-match",
        query_string={"tournament_id": tournament_id, "at": "2026-05-29T10:00:00+00:00"},
    ).get_json()["suggestion"]

    assert suggestion["player1_name"] == "Ready One"


def test_mobile_create_match_links_explicit_schedule_id(umpire_app_with_temp_db):
    from wyniki import database

    app = umpire_app_with_temp_db
    tournament_id = database.insert_tournament("Mobile Explicit Schedule Cup", "2026-05-29", "2026-05-29", active=True)
    database.upsert_court(f"t{tournament_id}-1", pin="1111", tournament_id=tournament_id, name="Kort 1", display_order=1)
    # Two assigned slots for the same pair: upsert would collapse them by phase+names.
    with database.db_conn() as conn:
        cursor = conn.cursor()
        court_id = f"t{tournament_id}-1"
        for sort_order, scheduled_time in enumerate(("09:00", "10:30"), start=1):
            cursor.execute(
                """
                INSERT INTO tournament_schedule (
                    tournament_id, day_date, scheduled_time, court_id, court_label,
                    phase, player1_name, player2_name, status, source_type, sort_order
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    tournament_id,
                    "2026-05-29",
                    scheduled_time,
                    court_id,
                    "Kort 1",
                    "Grupowa",
                    "Mobile Player One",
                    "Mobile Player Two",
                    "planned",
                    "manual",
                    sort_order,
                ),
            )
        conn.commit()
    schedule = database.fetch_tournament_schedule(tournament_id)
    assert len(schedule) == 2
    schedule_id = schedule[1]["id"]

    response = app.test_client().post("/api/matches", json={
        "court_id": f"t{tournament_id}-1",
        "schedule_id": schedule_id,
        "client_match_uuid": "mobile-schedule-uuid",
        "player1_name": "Mobile Player One",
        "player2_name": "Mobile Player Two",
        "status": "in_progress",
        "score": {"sets_history": []},
    }, headers=court_headers(f"t{tournament_id}-1"))

    assert response.status_code == 201
    created = response.get_json()
    assert created["schedule_id"] == schedule_id
    refreshed = database.fetch_tournament_schedule(tournament_id)
    assert refreshed[0]["match_id"] is None
    assert refreshed[1]["match_id"] == created["id"]
    assert refreshed[1]["status"] == "in_progress"
