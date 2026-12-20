import json


def test_group_completion_auto_generates_category_knockout_and_prefixed_semifinals_advance(full_app_with_temp_db):
    from wyniki import database

    tournament_id = database.insert_tournament("Auto Bracket Cup", "2026-04-26", "2026-04-27", active=True)

    players_by_group = {
        "B1 Kobiety — Grupa A": [
            database.insert_player(tournament_id, "Anna A1", "B1 Kobiety", "PL", first_name="Anna", last_name="A1"),
            database.insert_player(tournament_id, "Anna A2", "B1 Kobiety", "PL", first_name="Anna", last_name="A2"),
        ],
        "B1 Kobiety — Grupa B": [
            database.insert_player(tournament_id, "Anna B1", "B1 Kobiety", "PL", first_name="Anna", last_name="B1"),
            database.insert_player(tournament_id, "Anna B2", "B1 Kobiety", "PL", first_name="Anna", last_name="B2"),
        ],
        "B2 Mężczyźni — Grupa A": [
            database.insert_player(tournament_id, "Bartek A1", "B2 Mężczyźni", "PL", first_name="Bartek", last_name="A1"),
            database.insert_player(tournament_id, "Bartek A2", "B2 Mężczyźni", "PL", first_name="Bartek", last_name="A2"),
        ],
        "B2 Mężczyźni — Grupa B": [
            database.insert_player(tournament_id, "Bartek B1", "B2 Mężczyźni", "PL", first_name="Bartek", last_name="B1"),
            database.insert_player(tournament_id, "Bartek B2", "B2 Mężczyźni", "PL", first_name="Bartek", last_name="B2"),
        ],
    }
    database.save_bracket_groups(
        tournament_id,
        [{"name": group_name, "players": player_ids} for group_name, player_ids in players_by_group.items()],
    )
    group_ids = {group["name"]: group["id"] for group in database.fetch_bracket_groups(tournament_id)}

    with database.db_conn() as conn:
        cursor = conn.cursor()

        def insert_finished_match(player1: str, player2: str, phase: str, player1_sets: int, player2_sets: int, created_at: str, group_name: str | None = None) -> int:
            if player1_sets > player2_sets:
                set1 = {"set_number": 1, "player1_games": 4, "player2_games": 1}
                set2 = {"set_number": 2, "player1_games": 4, "player2_games": 2}
            else:
                set1 = {"set_number": 1, "player1_games": 1, "player2_games": 4}
                set2 = {"set_number": 2, "player1_games": 2, "player2_games": 4}
            cursor.execute(
                """
                INSERT INTO matches (
                    court_id, player1_name, player2_name, status, tournament_id, bracket_group_id, phase,
                    player1_sets, player2_sets, sets_history, created_at, updated_at
                ) VALUES (?, ?, ?, 'finished', ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    f"t{tournament_id}-1",
                    player1,
                    player2,
                    tournament_id,
                    group_ids.get(group_name),
                    phase,
                    player1_sets,
                    player2_sets,
                    json.dumps([set1, set2]),
                    created_at,
                    created_at,
                ),
            )
            return cursor.lastrowid

        insert_finished_match("Anna A1", "Anna A2", "Grupowa", 2, 0, "2026-04-26T09:00:00", "B1 Kobiety — Grupa A")
        insert_finished_match("Anna B1", "Anna B2", "Grupowa", 0, 2, "2026-04-26T10:00:00", "B1 Kobiety — Grupa B")
        insert_finished_match("Bartek A1", "Bartek A2", "Grupowa", 2, 0, "2026-04-26T11:00:00", "B2 Mężczyźni — Grupa A")
        conn.commit()

    first = database.maybe_generate_knockout_from_completed_groups(tournament_id)
    assert first["status"] == "ok"
    knockout_after_b1 = database.fetch_bracket_knockout(tournament_id)
    b1_semis_early = [slot for slot in knockout_after_b1 if slot["phase"] == "B1 Kobiety — Półfinał"]
    b2_semis_early = [slot for slot in knockout_after_b1 if slot["phase"] == "B2 Mężczyźni — Półfinał"]
    assert len(b1_semis_early) == 2
    assert b2_semis_early == []
    assert {(slot["player1_name"], slot["player2_name"]) for slot in b1_semis_early} == {
        ("Anna A1", "Anna B1"),
        ("Anna B2", "Anna A2"),
    }

    with database.db_conn() as conn:
        cursor = conn.cursor()
        insert_finished_match("Bartek B1", "Bartek B2", "Grupowa", 2, 0, "2026-04-26T12:00:00", "B2 Mężczyźni — Grupa B")
        conn.commit()

    generated = database.maybe_generate_knockout_from_completed_groups(tournament_id)
    assert generated["status"] == "ok"

    knockout_slots = database.fetch_bracket_knockout(tournament_id)
    assert len(knockout_slots) == 8
    b1_semis = [slot for slot in knockout_slots if slot["phase"] == "B1 Kobiety — Półfinał"]
    b2_semis = [slot for slot in knockout_slots if slot["phase"] == "B2 Mężczyźni — Półfinał"]
    assert {(slot["player1_name"], slot["player2_name"]) for slot in b1_semis} == {
        ("Anna A1", "Anna B1"),
        ("Anna B2", "Anna A2"),
    }
    assert {(slot["player1_name"], slot["player2_name"]) for slot in b2_semis} == {
        ("Bartek A1", "Bartek B2"),
        ("Bartek B1", "Bartek A2"),
    }

    with database.db_conn() as conn:
        cursor = conn.cursor()
        semifinal_slot = next(slot for slot in knockout_slots if slot["phase"] == "B1 Kobiety — Półfinał" and slot["position"] == 1)
        cursor.execute(
            """
            UPDATE bracket_knockout
            SET player1_name = ?, player2_name = ?
            WHERE tournament_id = ? AND phase = ? AND position = 1
            """,
            ("Zwycięzca PF1", "Zwycięzca PF2", tournament_id, "B1 Kobiety — Finał"),
        )
        cursor.execute(
            """
            UPDATE bracket_knockout
            SET player1_name = ?, player2_name = ?
            WHERE tournament_id = ? AND phase = ? AND position = 1
            """,
            ("Przegrany PF1", "Przegrany PF2", tournament_id, "B1 Kobiety — o 3. miejsce"),
        )
        match_id = insert_finished_match(
            semifinal_slot["player1_name"],
            semifinal_slot["player2_name"],
            "Pucharowa",
            2,
            0,
            "2026-04-26T13:00:00",
        )
        conn.commit()

    with full_app_with_temp_db.app_context():
        assert database.advance_knockout(match_id, tournament_id) is True

    refreshed_slots = database.fetch_bracket_knockout(tournament_id)
    b1_sf1 = next(slot for slot in refreshed_slots if slot["phase"] == "B1 Kobiety — Półfinał" and slot["position"] == 1)
    b1_final = next(slot for slot in refreshed_slots if slot["phase"] == "B1 Kobiety — Finał")
    b1_third = next(slot for slot in refreshed_slots if slot["phase"] == "B1 Kobiety — o 3. miejsce")
    assert b1_sf1["winner_name"] == "Anna A1"
    assert b1_final["player1_name"] == "Anna A1"
    assert b1_third["player1_name"] == "Anna B1"


def test_shifted_history_names_do_not_complete_unfinished_group(full_app_with_temp_db):
    """History linked to another match must not inflate this group's finished count."""
    from wyniki import database

    tournament_id = database.insert_tournament("Phantom History Cup", "2026-04-26", "2026-04-27", active=True)
    players = {
        "A1": database.insert_player(tournament_id, "Group A One", "B3", "PL", first_name="Group", last_name="A One"),
        "A2": database.insert_player(tournament_id, "Group A Two", "B3", "PL", first_name="Group", last_name="A Two"),
        "A3": database.insert_player(tournament_id, "Group A Three", "B3", "PL", first_name="Group", last_name="A Three"),
        "A4": database.insert_player(tournament_id, "Group A Four", "B3", "PL", first_name="Group", last_name="A Four"),
        "B1": database.insert_player(tournament_id, "Group B One", "B3", "PL", first_name="Group", last_name="B One"),
        "B2": database.insert_player(tournament_id, "Group B Two", "B3", "PL", first_name="Group", last_name="B Two"),
        "B3": database.insert_player(tournament_id, "Group B Three", "B3", "PL", first_name="Group", last_name="B Three"),
    }
    database.save_bracket_groups(
        tournament_id,
        [
            {"name": "B3 — Grupa A", "players": [players["A1"], players["A2"], players["A3"], players["A4"]]},
            {"name": "B3 — Grupa B", "players": [players["B1"], players["B2"], players["B3"]]},
        ],
    )
    groups = {group["name"]: group["id"] for group in database.fetch_bracket_groups(tournament_id)}
    group_a = groups["B3 — Grupa A"]
    group_b = groups["B3 — Grupa B"]

    with database.db_conn() as conn:
        cursor = conn.cursor()

        def insert_finished(player1, player2, group_id, created_at):
            cursor.execute(
                """
                INSERT INTO matches (
                    court_id, player1_name, player2_name, status, tournament_id, bracket_group_id, phase,
                    player1_sets, player2_sets, finish_reason, winner_name, sets_history, created_at, updated_at
                ) VALUES (?, ?, ?, 'finished', ?, ?, 'Grupowa', 2, 0, 'normal', ?, ?, ?, ?)
                """,
                (
                    f"t{tournament_id}-1",
                    player1,
                    player2,
                    tournament_id,
                    group_id,
                    player1,
                    json.dumps([
                        {"set_number": 1, "player1_games": 4, "player2_games": 0},
                        {"set_number": 2, "player1_games": 4, "player2_games": 1},
                    ]),
                    created_at,
                    created_at,
                ),
            )
            return cursor.lastrowid

        # Four of six group-A matches; two remain for Sunday.
        insert_finished("Group A One", "Group A Three", group_a, "2026-04-26T09:00:00")
        insert_finished("Group A Two", "Group A Four", group_a, "2026-04-26T10:00:00")
        insert_finished("Group A One", "Group A Four", group_a, "2026-04-26T11:00:00")
        insert_finished("Group A Two", "Group A Three", group_a, "2026-04-26T12:00:00")
        # Group B complete.
        insert_finished("Group B One", "Group B Two", group_b, "2026-04-26T13:00:00")
        insert_finished("Group B One", "Group B Three", group_b, "2026-04-26T14:00:00")
        insert_finished("Group B Two", "Group B Three", group_b, "2026-04-26T15:00:00")
        conn.commit()

    assert database.count_finished_group_matches(tournament_id, group_a) == 4
    assert database.expected_group_matches_count(tournament_id, group_a, 4) == 6

    generated = database.maybe_generate_knockout_from_completed_groups(tournament_id)
    assert generated["status"] in {"ok", "skipped", "pending"}
    semis = [
        slot for slot in database.fetch_bracket_knockout(tournament_id)
        if slot["phase"] == "B3 — Półfinał"
    ]
    # Group A is incomplete, so the unit must not seed real A names into semis.
    real_a_names = {"Group A One", "Group A Two", "Group A Three", "Group A Four"}
    for slot in semis:
        assert slot["player1_name"] not in real_a_names
        assert slot["player2_name"] not in real_a_names


def test_legacy_history_without_a_match_does_not_count_toward_the_group(full_app_with_temp_db):
    from wyniki import database

    tournament_id = database.insert_tournament("Legacy Count Cup", "2026-04-26", "2026-04-27", active=True)
    p1 = database.insert_player(tournament_id, "Legacy One", "B1", "PL", first_name="Legacy", last_name="One")
    p2 = database.insert_player(tournament_id, "Legacy Two", "B1", "PL", first_name="Legacy", last_name="Two")
    p3 = database.insert_player(tournament_id, "Legacy Three", "B1", "PL", first_name="Legacy", last_name="Three")
    database.save_bracket_groups(
        tournament_id,
        [{"name": "B1 — Grupa A", "players": [p1, p2, p3]}],
    )
    group_id = database.fetch_bracket_groups(tournament_id)[0]["id"]

    assert database.count_finished_group_matches(tournament_id, group_id) == 0
