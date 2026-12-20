from werkzeug.security import check_password_hash
from lifecycle_helpers import app_with_temp_db, _count_table  # noqa: F401


def test_admin_courts_show_active_tournaments_only(app_with_temp_db):
    from wyniki import database

    active_id = database.insert_tournament("Active Cup", "2026-04-26", "2026-04-27", active=True)
    inactive_id = database.insert_tournament("Inactive Cup", "2026-04-26", "2026-04-27", active=False)
    database.create_tournament_courts(active_id, 1)
    database.create_tournament_courts(inactive_id, 3)

    response = app_with_temp_db.test_client().get("/admin/api/courts")

    assert response.status_code == 200
    courts = response.get_json()
    assert len(courts) == 1
    assert courts[0]["tournament_id"] == active_id


def test_delete_tournament_removes_owned_data(app_with_temp_db):
    from wyniki import database

    tournament_id = database.insert_tournament("Delete Me", "2026-04-26", "2026-04-27", active=False)
    database.create_tournament_courts(tournament_id, 2)
    player_id = database.insert_player(
        tournament_id,
        "Test Player",
        "E2E",
        "PL",
        first_name="Test",
        last_name="Player",
    )

    with database.db_conn() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO matches (court_id, player1_name, player2_name, status, tournament_id)
            VALUES (?, ?, ?, ?, ?)
            """,
            (f"t{tournament_id}-1", "Test Player", "Other Player", "finished", tournament_id),
        )
        match_id = cursor.lastrowid
        cursor.execute(
            """
            INSERT INTO match_statistics (match_id, winner, match_duration_ms, stats_mode)
            VALUES (?, ?, ?, ?)
            """,
            (match_id, "Test Player", 120000, "basic"),
        )
        cursor.execute(
            "INSERT INTO bracket_groups (tournament_id, name, order_num) VALUES (?, ?, ?)",
            (tournament_id, "A", 1),
        )
        group_id = cursor.lastrowid
        cursor.execute(
            "INSERT INTO bracket_group_players (group_id, player_id, player_name) VALUES (?, ?, ?)",
            (group_id, player_id, "Test Player"),
        )
        cursor.execute(
            """
            INSERT INTO bracket_knockout (tournament_id, phase, position, player1_name, player2_name)
            VALUES (?, ?, ?, ?, ?)
            """,
            (tournament_id, "final", 1, "Test Player", "Other Player"),
        )
        conn.commit()

    database.upsert_tournament_schedule_entries(
        tournament_id,
        [
            {
                "day_date": "2026-04-26",
                "scheduled_time": "10:00",
                "court_id": f"t{tournament_id}-1",
                "category_name": "E2E",
                "phase": "Grupowa",
                "player1_name": "Test Player",
                "player2_name": "Other Player",
                "status": "planned",
            }
        ],
    )

    assert database.delete_tournament(tournament_id) is True
    assert _count_table(database, "tournament_schedule", "WHERE tournament_id = ?", (tournament_id,)) == 0
    assert _count_table(database, "bracket_groups", "WHERE tournament_id = ?", (tournament_id,)) == 0


def test_admin_create_simulation_sets_default_office_password(app_with_temp_db):
    from wyniki import database

    response = app_with_temp_db.test_client().post(
        "/admin/api/tournaments",
        json={
            "name": "Symulacja Office",
            "start_date": "2026-05-01",
            "end_date": "2026-05-02",
            "active": False,
            "court_count": 0,
            "is_simulation": True,
        },
    )

    assert response.status_code == 201
    payload = response.get_json()
    tournament = database.fetch_tournament(int(payload["id"]))
    assert tournament is not None
    assert tournament["has_office_password"] == 1

    with database.db_conn() as conn:
        row = conn.execute(
            "SELECT office_password_hash FROM tournaments WHERE id = ?",
            (int(payload["id"]),),
        ).fetchone()
    assert row is not None
    assert check_password_hash(row["office_password_hash"], "test")


def test_init_db_backfills_missing_simulation_office_password(app_with_temp_db):
    from wyniki import database

    simulation_id = database.insert_tournament(
        "Legacy Sim",
        "2026-07-01",
        "2026-07-02",
        active=False,
        is_simulation=False,
        office_password_hash='',
    )
    assert simulation_id is not None

    with database.db_conn() as conn:
        conn.execute(
            "UPDATE tournaments SET is_simulation = 1, office_password_hash = '' WHERE id = ?",
            (simulation_id,),
        )
        conn.commit()

    database.init_db()

    with database.db_conn() as conn:
        row = conn.execute(
            "SELECT office_password_hash FROM tournaments WHERE id = ?",
            (simulation_id,),
        ).fetchone()
    assert row is not None
    assert check_password_hash(row["office_password_hash"], "test")
