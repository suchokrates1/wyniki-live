"""A scheduled match keeps the plan's entrant ids when the tablet's spelling does not.

The insert trigger only fills an id from an exact name. The plan row already has
both ids. Creating and finishing that match must copy them, in the plan's order,
so the group table can count the result.
"""
from __future__ import annotations

from court_auth import court_headers


def test_a_scheduled_group_match_with_an_unresolved_spelling_keeps_the_plan_ids(full_app_with_temp_db):
    from wyniki import database

    app = full_app_with_temp_db
    with app.app_context():
        tournament_id = database.insert_tournament("Spell Cup", "2026-06-01", "2026-06-02", active=True)
        database.create_tournament_courts(tournament_id, 1)
        jan = database.insert_player(tournament_id, "Jan Nowak", "B1", "PL", first_name="Jan", last_name="Nowak")
        adam = database.insert_player(tournament_id, "Adam Lis", "B1", "PL", first_name="Adam", last_name="Lis")
        database.save_bracket_groups(tournament_id, [{"name": "B1 — Grupa A", "players": [jan, adam]}])
        database.ensure_group_schedule_entries(tournament_id)
        schedule = database.fetch_tournament_schedule(tournament_id)[0]
        with database.db_conn() as conn:
            jan_id, adam_id = (
                conn.execute("SELECT id FROM entrants WHERE player_id = ?", (player,)).fetchone()[0]
                for player in (jan, adam)
            )
        assert (schedule["entrant1_id"], schedule["entrant2_id"]) == (jan_id, adam_id)

        client = app.test_client()
        created = client.post("/api/matches", json={
            "court_id": f"t{tournament_id}-1",
            "schedule_id": schedule["id"],
            "player1_name": "J. Nowak",
            "player2_name": "A. Lis",
            "status": "in_progress",
            "score": {"sets_history": []},
            "match_config": {"games_per_set": 4, "sets_to_win": 2},
        }, headers=court_headers(f"t{tournament_id}-1"))
        assert created.status_code == 201, created.get_json()
        match_id = created.get_json()["id"]

        scored = client.put(f"/api/matches/{match_id}", json={
            "status": "in_progress",
            "score": {
                "player1_sets": 2,
                "player2_sets": 0,
                "sets_history": [
                    {"player1_games": 4, "player2_games": 1},
                    {"player1_games": 4, "player2_games": 2},
                ],
            },
        }, headers=court_headers(f"t{tournament_id}-1"))
        assert scored.status_code == 200, scored.get_json()
        finished = client.post(
            f"/api/matches/{match_id}/finish",
            json={"finish_reason": "normal"},
            headers=court_headers(f"t{tournament_id}-1"),
        )
        assert finished.status_code == 200, finished.get_json()

        with database.db_conn() as conn:
            row = conn.execute(
                "SELECT entrant1_id, entrant2_id, status FROM matches WHERE id = ?", (match_id,),
            ).fetchone()

        assert (row["entrant1_id"], row["entrant2_id"]) == (jan_id, adam_id)
        assert row["status"] == "finished"
        group = database.get_full_bracket(tournament_id)["groups"][0]
        assert group["matches"], "the result is on the group table"
        assert {row["name"]: row["wins"] for row in group["standings"]}["Jan Nowak"] == 1


def _cup(database, label):
    """One group fixture, Jan then Adam, and the client that will play it."""
    tournament_id = database.insert_tournament(label, "2026-06-01", "2026-06-02", active=True)
    database.create_tournament_courts(tournament_id, 1)
    jan = database.insert_player(tournament_id, "Jan Nowak", "B1", "PL", first_name="Jan", last_name="Nowak")
    adam = database.insert_player(tournament_id, "Adam Lis", "B1", "PL", first_name="Adam", last_name="Lis")
    database.save_bracket_groups(tournament_id, [{"name": "B1 — Grupa A", "players": [jan, adam]}])
    database.ensure_group_schedule_entries(tournament_id)
    schedule = database.fetch_tournament_schedule(tournament_id)[0]
    with database.db_conn() as conn:
        jan_id = conn.execute("SELECT id FROM entrants WHERE player_id = ?", (jan,)).fetchone()[0]
        adam_id = conn.execute("SELECT id FROM entrants WHERE player_id = ?", (adam,)).fetchone()[0]
    return tournament_id, schedule, jan_id, adam_id


def _play(client, tournament_id, schedule_id, player1, player2, *, jan_wins_on_side):
    created = client.post("/api/matches", json={
        "court_id": f"t{tournament_id}-1",
        "schedule_id": schedule_id,
        "player1_name": player1,
        "player2_name": player2,
        "status": "in_progress",
        "score": {"sets_history": []},
        "match_config": {"games_per_set": 4, "sets_to_win": 2},
    }, headers=court_headers(f"t{tournament_id}-1"))
    assert created.status_code == 201, created.get_json()
    match_id = created.get_json()["id"]
    sets = (
        [{"player1_games": 4, "player2_games": 1}, {"player1_games": 4, "player2_games": 2}]
        if jan_wins_on_side == 1
        else [{"player1_games": 1, "player2_games": 4}, {"player1_games": 2, "player2_games": 4}]
    )
    score = {"player1_sets": 2 if jan_wins_on_side == 1 else 0, "player2_sets": 0 if jan_wins_on_side == 1 else 2, "sets_history": sets}
    headers = court_headers(f"t{tournament_id}-1")
    assert client.put(f"/api/matches/{match_id}", json={"status": "in_progress", "score": score}, headers=headers).status_code == 200
    assert client.post(f"/api/matches/{match_id}/finish", json={"finish_reason": "normal"}, headers=headers).status_code == 200
    return match_id


def test_one_exact_side_fills_the_alternate_side_and_the_table_counts_it(full_app_with_temp_db):
    from wyniki import database

    app = full_app_with_temp_db
    with app.app_context():
        tournament_id, schedule, jan_id, adam_id = _cup(database, "One Side Cup")
        match_id = _play(
            app.test_client(), tournament_id, schedule["id"], "Jan Nowak", "A. Lis", jan_wins_on_side=1,
        )
        with database.db_conn() as conn:
            row = conn.execute("SELECT entrant1_id, entrant2_id FROM matches WHERE id = ?", (match_id,)).fetchone()
        assert (row["entrant1_id"], row["entrant2_id"]) == (jan_id, adam_id)
        group = database.get_full_bracket(tournament_id)["groups"][0]
        assert {item["name"]: item["wins"] for item in group["standings"]}["Jan Nowak"] == 1


def test_one_exact_side_in_reverse_order_fills_the_other_id_reversed(full_app_with_temp_db):
    from wyniki import database

    app = full_app_with_temp_db
    with app.app_context():
        tournament_id, schedule, jan_id, adam_id = _cup(database, "Reverse Side Cup")
        match_id = _play(
            app.test_client(), tournament_id, schedule["id"], "A. Lis", "Jan Nowak", jan_wins_on_side=2,
        )
        with database.db_conn() as conn:
            row = conn.execute("SELECT entrant1_id, entrant2_id FROM matches WHERE id = ?", (match_id,)).fetchone()
        assert (row["entrant1_id"], row["entrant2_id"]) == (adam_id, jan_id)
        group = database.get_full_bracket(tournament_id)["groups"][0]
        assert {item["name"]: item["wins"] for item in group["standings"]}["Jan Nowak"] == 1


def test_a_reversed_plan_swaps_the_ids_and_one_exact_name_orients_the_pair(tmp_path, monkeypatch):
    path = tmp_path / "linked.sqlite3"
    monkeypatch.setenv("DATABASE_PATH", str(path))
    from wyniki.config import settings

    settings.database_path = str(path)
    from wyniki import database
    from wyniki.database.linked_entrants import copy_linked_entrant_ids

    database.init_db()
    with database.db_conn() as conn:
        conn.execute(
            "INSERT INTO tournaments (id, name, start_date, end_date) VALUES (1, 'Cup', '2026-06-01', '2026-06-02')",
        )
        jan = conn.execute(
            "INSERT INTO players (tournament_id, name, category) VALUES (1, 'Jan Nowak', 'B1')",
        ).lastrowid
        adam = conn.execute(
            "INSERT INTO players (tournament_id, name, category) VALUES (1, 'Adam Lis', 'B1')",
        ).lastrowid
        jan_id = conn.execute("SELECT id FROM entrants WHERE player_id = ?", (jan,)).fetchone()[0]
        adam_id = conn.execute("SELECT id FROM entrants WHERE player_id = ?", (adam,)).fetchone()[0]
        plan = conn.execute(
            "INSERT INTO tournament_schedule (tournament_id, day_date, phase, player1_name, player2_name, "
            "entrant1_id, entrant2_id) VALUES (1, '2026-06-01', 'Grupowa', 'Jan Nowak', 'Adam Lis', ?, ?)",
            (jan_id, adam_id),
        ).lastrowid

        def played(p1, p2, e1=None, e2=None):
            match_id = conn.execute(
                "INSERT INTO matches (court_id, tournament_id, status, phase, player1_name, player2_name) "
                "VALUES ('c1', 1, 'in_progress', 'Grupowa', ?, ?)",
                (p1, p2),
            ).lastrowid
            conn.execute(
                "UPDATE matches SET entrant1_id = ?, entrant2_id = ?, schedule_id = ? WHERE id = ?",
                (e1, e2, plan, match_id),
            )
            return match_id

        reversed_id = played("Adam Lis", "Jan Nowak")
        one_side_id = played("Jan Nowak", "X")
        same_name_id = played("Jan Nowak", "Jan Nowak")
        kept_id = played("J. Nowak", "A. Lis", adam_id, jan_id)
        conn.commit()
        for match_id in (reversed_id, one_side_id, same_name_id, kept_id):
            copy_linked_entrant_ids(conn.cursor(), match_id, plan)
        conn.commit()
        rows = {
            row["id"]: (row["entrant1_id"], row["entrant2_id"])
            for row in conn.execute("SELECT id, entrant1_id, entrant2_id FROM matches")
        }

    assert rows[reversed_id] == (adam_id, jan_id)
    assert rows[one_side_id] == (jan_id, adam_id), "one exact name fixes the plan's order"
    assert rows[same_name_id] == (None, None), "both sides spelling one plan name contradict"
    assert rows[kept_id] == (adam_id, jan_id), "an id that is already set stays"


def test_an_id_from_outside_the_plan_copies_nothing(tmp_path, monkeypatch):
    path = tmp_path / "foreign.sqlite3"
    monkeypatch.setenv("DATABASE_PATH", str(path))
    from wyniki.config import settings

    settings.database_path = str(path)
    from wyniki import database
    from wyniki.database.linked_entrants import copy_linked_entrant_ids

    database.init_db()
    with database.db_conn() as conn:
        conn.execute(
            "INSERT INTO tournaments (id, name, start_date, end_date) VALUES (1, 'Cup', '2026-06-01', '2026-06-02')",
        )
        jan = conn.execute(
            "INSERT INTO players (tournament_id, name, category) VALUES (1, 'Jan Nowak', 'B1')",
        ).lastrowid
        adam = conn.execute(
            "INSERT INTO players (tournament_id, name, category) VALUES (1, 'Adam Lis', 'B1')",
        ).lastrowid
        ola = conn.execute(
            "INSERT INTO players (tournament_id, name, category) VALUES (1, 'Ola Mak', 'B1')",
        ).lastrowid
        jan_id = conn.execute("SELECT id FROM entrants WHERE player_id = ?", (jan,)).fetchone()[0]
        adam_id = conn.execute("SELECT id FROM entrants WHERE player_id = ?", (adam,)).fetchone()[0]
        ola_id = conn.execute("SELECT id FROM entrants WHERE player_id = ?", (ola,)).fetchone()[0]
        plan = conn.execute(
            "INSERT INTO tournament_schedule (tournament_id, day_date, phase, player1_name, player2_name, "
            "entrant1_id, entrant2_id) VALUES (1, '2026-06-01', 'Grupowa', 'Jan Nowak', 'Adam Lis', ?, ?)",
            (jan_id, adam_id),
        ).lastrowid
        match_id = conn.execute(
            "INSERT INTO matches (court_id, tournament_id, status, phase, player1_name, player2_name) "
            "VALUES ('c1', 1, 'in_progress', 'Grupowa', 'Jan Nowak', 'A. Lis')",
        ).lastrowid
        conn.execute(
            "UPDATE matches SET entrant1_id = ?, entrant2_id = NULL, schedule_id = ? WHERE id = ?",
            (ola_id, plan, match_id),
        )
        conn.commit()
        logged: list[str] = []
        monkeypatch.setattr(
            "wyniki.database.linked_entrants.missing_ids", lambda area, **_fields: logged.append(area),
        )
        copy_linked_entrant_ids(conn.cursor(), match_id, plan)
        conn.commit()
        row = conn.execute(
            "SELECT entrant1_id, entrant2_id FROM matches WHERE id = ?", (match_id,),
        ).fetchone()

    assert (row["entrant1_id"], row["entrant2_id"]) == (ola_id, None)
    assert logged == ["linked_entrants"]
