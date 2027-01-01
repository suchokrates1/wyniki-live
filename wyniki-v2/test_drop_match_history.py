"""The history copy is gone. These checks fail while the table is still a result."""
from __future__ import annotations

import json
import sqlite3

from court_auth import court_headers
from wyniki.database.migrations import MIGRATIONS, migrate


def _counts(connection: sqlite3.Connection) -> dict[str, int]:
    tables = [
        row[0]
        for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
        )
    ]
    return {
        table: connection.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]
        for table in tables
        if table not in {"match_history", "schema_migrations", "player_data_restrictions", "published_rankings", "ranking_rules"}
    }


def test_stats_mode_moves_and_the_copy_goes(tmp_path):
    connection = sqlite3.connect(tmp_path / "copies.sqlite3")
    connection.row_factory = sqlite3.Row
    migrate(connection, tuple(step for step in MIGRATIONS if step.number < 18))
    connection.execute(
        "INSERT INTO matches (court_id, player1_name, player2_name, status) VALUES ('c1', 'Ada Kol', 'Ewa Lis', 'finished')"
    )
    bare = connection.execute("SELECT last_insert_rowid()").fetchone()[0]
    connection.execute(
        "INSERT INTO matches (court_id, player1_name, player2_name, status) VALUES ('c1', 'Nina Pol', 'Zofia Kruk', 'finished')"
    )
    timed = connection.execute("SELECT last_insert_rowid()").fetchone()[0]
    connection.execute("INSERT INTO match_statistics (match_id, stats_mode) VALUES (?, 'ADVANCED')", (timed,))
    connection.execute("INSERT INTO courts (kort_id, name) VALUES ('c1', 'Kort 1')")
    for mode, category in (("standard", "B1"), ("BASIC", "B2"), ("", None)):
        connection.execute(
            """
            INSERT INTO match_history (kort_id, ended_ts, duration_seconds, match_id, stats_mode, category)
            VALUES ('c1', '2026-06-01T10:00:00', 1, ?, ?, ?)
            """,
            (bare, mode, category),
        )
    connection.execute(
        """
        INSERT INTO match_history (kort_id, ended_ts, duration_seconds, match_id, stats_mode)
        VALUES ('c1', '2026-06-01T11:00:00', 1, ?, 'standard')
        """,
        (timed,),
    )
    connection.commit()
    before = _counts(connection)

    assert migrate(connection, MIGRATIONS) == [
        "drop_match_history", "add_series_host", "add_series_brand", "player_data_restrictions",
        "add_push_subscription_series", "published_rankings", "ranking_rules",
    ]

    assert connection.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'match_history'"
    ).fetchone() is None
    copied = connection.execute("SELECT stats_mode, category FROM matches WHERE id = ?", (bare,)).fetchone()
    assert copied["stats_mode"] == "BASIC"
    assert copied["category"] == "B2"
    untouched = connection.execute("SELECT stats_mode FROM matches WHERE id = ?", (timed,)).fetchone()
    assert untouched["stats_mode"] is None
    assert _counts(connection) == before
    assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
    connection.close()


def test_a_fresh_database_ends_without_the_history_table(tmp_path):
    connection = sqlite3.connect(tmp_path / "fresh.sqlite3")
    migrate(connection)
    names = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    columns = {row[1] for row in connection.execute("PRAGMA table_info(matches)")}
    assert "match_history" not in names
    assert "stats_mode" in columns
    assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
    connection.close()


def test_court_history_reads_stats_mode_from_the_match(full_app_with_temp_db):
    from wyniki import database

    tournament_id = database.insert_tournament("Mode Cup", "2026-06-01", "2026-06-02", active=True)
    with database.db_conn() as conn:
        match_id = conn.execute(
            """
            INSERT INTO matches (
                court_id, player1_name, player2_name, status, tournament_id, phase,
                finish_reason, winner_name, sets_history, finished_at, updated_at, stats_mode
            ) VALUES ('1', 'Nina Polak', 'Zofia Kruk', 'finished', ?, 'Grupowa',
                      'normal', 'Nina Polak', ?, '2026-06-01T10:00:00+00:00', '2026-06-01T10:00:00+00:00', 'BASIC')
            """,
            (tournament_id, json.dumps([
                {"set_number": 1, "player1_games": 4, "player2_games": 1},
                {"set_number": 2, "player1_games": 4, "player2_games": 2},
            ])),
        ).lastrowid
        conn.commit()

    body = full_app_with_temp_db.test_client().get("/api/history").get_json()
    assert len(body) == 1
    assert body[0]["match_id"] == match_id
    assert body[0]["stats_mode"] == "BASIC"


def test_tablet_finish_keeps_the_response_and_writes_no_copy(full_app_with_temp_db):
    from wyniki import database

    tournament_id = database.insert_tournament("Finish Cup", "2026-06-01", "2026-06-02", active=True)
    database.create_tournament_courts(tournament_id, 1)
    client = full_app_with_temp_db.test_client()
    court_id = f"t{tournament_id}-1"
    created = client.post("/api/matches", json={
        "court_id": court_id,
        "player1_name": "Ada Kol",
        "player2_name": "Ewa Lis",
        "status": "in_progress",
        "score": {
            "player1_sets": 2,
            "player2_sets": 0,
            "sets_history": [
                {"set_number": 1, "player1_games": 4, "player2_games": 1},
                {"set_number": 2, "player1_games": 4, "player2_games": 2},
            ],
        },
    }, headers=court_headers(court_id))
    assert created.status_code == 201
    match_id = created.get_json()["id"]

    finished = client.post(
        f"/api/matches/{match_id}/finish",
        json={"finish_reason": "normal"},
        headers=court_headers(court_id),
    )
    assert finished.status_code == 200
    body = finished.get_json()
    assert body["id"] == match_id
    assert body["status"] == "finished"
    assert body["player1_name"] == "Ada Kol"
    assert body["player2_name"] == "Ewa Lis"
    assert "stats_mode" not in body

    with database.db_conn() as conn:
        assert conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'match_history'"
        ).fetchone() is None
        stored = conn.execute(
            "SELECT finished_at, duration_seconds, status FROM matches WHERE id = ?", (match_id,),
        ).fetchone()
    assert stored["status"] == "finished"
    assert stored["finished_at"]
    assert stored["duration_seconds"] is not None


def test_e2e_artifacts_list_a_finished_match_by_its_id(full_app_with_temp_db):
    from wyniki import database

    tournament_id = database.insert_tournament("E2E-artifacts", "2026-06-01", "2026-06-02", active=True)
    with database.db_conn() as conn:
        match_id = conn.execute(
            """
            INSERT INTO matches (
                court_id, player1_name, player2_name, status, tournament_id, phase,
                finish_reason, winner_name, finished_at, updated_at
            ) VALUES ('1', 'E2E-Ada Kol', 'Ewa Lis', 'finished', ?, 'Grupowa',
                      'normal', 'E2E-Ada Kol', '2026-06-01T10:00:00+00:00', '2026-06-01T10:00:00+00:00')
            """,
            (tournament_id,),
        ).lastrowid
        conn.commit()

    body = full_app_with_temp_db.test_client().get("/admin/api/e2e/artifacts?marker=E2E-Ada").get_json()
    found = [row for row in body["history"] if row.get("match_id") == match_id]
    assert len(found) == 1
    assert found[0]["player_a"] == "E2E-Ada Kol"
    assert found[0]["id"] == match_id
