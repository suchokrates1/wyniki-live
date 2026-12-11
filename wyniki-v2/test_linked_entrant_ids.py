"""A scheduled match keeps the plan's entrant ids when the tablet's spelling does not.

The insert trigger only fills an id from an exact name. The plan row already has
both ids. Creating and finishing that match must copy them, in the plan's order,
so the group table can count the result.
"""
from __future__ import annotations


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
        })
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
        })
        assert scored.status_code == 200, scored.get_json()
        finished = client.post(f"/api/matches/{match_id}/finish", json={"finish_reason": "normal"})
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


def test_a_reversed_plan_swaps_the_ids_and_a_partial_name_does_not(tmp_path, monkeypatch):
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
        partial_id = played("Jan Nowak", "X")
        kept_id = played("J. Nowak", "A. Lis", adam_id, jan_id)
        conn.commit()
        copy_linked_entrant_ids(conn.cursor(), reversed_id, plan)
        copy_linked_entrant_ids(conn.cursor(), partial_id, plan)
        copy_linked_entrant_ids(conn.cursor(), kept_id, plan)
        conn.commit()
        rows = {
            row["id"]: (row["entrant1_id"], row["entrant2_id"])
            for row in conn.execute("SELECT id, entrant1_id, entrant2_id FROM matches")
        }

    assert rows[reversed_id] == (adam_id, jan_id)
    assert rows[partial_id] == (None, None)
    assert rows[kept_id] == (adam_id, jan_id), "an id that is already set stays"
