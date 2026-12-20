"""Court history reads finished matches."""
import json

CORRECTED = [
    {"set_number": 1, "player1_games": 4, "player2_games": 1},
    {"set_number": 2, "player1_games": 4, "player2_games": 2},
]
STALE = [
    {"set_number": 1, "player1_games": 1, "player2_games": 4},
    {"set_number": 2, "player1_games": 0, "player2_games": 4},
]


def _cup(database):
    with database.db_conn() as conn:
        conn.execute("UPDATE tournaments SET active = 0")
        conn.commit()
    return database.insert_tournament("History Cup", "2026-06-01", "2026-06-02", active=True)


def _insert_match(conn, tournament_id, player_a, player_b, winner, sets, ended):
    wins_a = sum(1 for item in sets if item["player1_games"] > item["player2_games"])
    wins_b = sum(1 for item in sets if item["player2_games"] > item["player1_games"])
    cursor = conn.execute(
        """
        INSERT INTO matches (
            court_id, player1_name, player2_name, status, tournament_id, phase,
            finish_reason, winner_name, sets_history, player1_sets, player2_sets,
            created_at, updated_at, started_at
        ) VALUES ('1', ?, ?, 'finished', ?, 'Grupowa', 'normal', ?, ?, ?, ?, ?, ?, ?)
        """,
        (player_a, player_b, tournament_id, winner, json.dumps(sets), wins_a, wins_b, ended, ended, ended),
    )
    return cursor.lastrowid


def test_a_score_corrected_only_on_the_match_shows_in_court_history(full_app_with_temp_db):
    from wyniki import database

    tournament_id = _cup(database)
    with database.db_conn() as conn:
        match_id = _insert_match(
            conn, tournament_id, "Maja Lorenc", "Iga Wolska", "Iga Wolska", STALE, "2026-06-01T10:00:00+00:00",
        )
        conn.execute(
            """
            UPDATE matches
            SET winner_name = ?, sets_history = ?, player1_sets = 2, player2_sets = 0
            WHERE id = ?
            """,
            ("Maja Lorenc", json.dumps(CORRECTED), match_id),
        )
        conn.commit()

    body = full_app_with_temp_db.test_client().get("/api/history").get_json()
    assert len(body) == 1
    assert body[0]["winner_name"] == "Maja Lorenc"
    assert body[0]["score_a"] == [4, 4]
    assert body[0]["score_b"] == [1, 2]
    assert body[0]["player_a"] == "Maja Lorenc"
    assert body[0]["player_b"] == "Iga Wolska"


def test_finished_matches_are_ordered_by_end_time(full_app_with_temp_db):
    from wyniki import database

    tournament_id = _cup(database)
    with database.db_conn() as conn:
        _insert_match(
            conn, tournament_id, "Maja Lorenc", "Ewa Lis", "Maja Lorenc", CORRECTED, "2026-06-01T10:00:00+00:00",
        )
        _insert_match(
            conn, tournament_id, "Iga Wolska", "Maja Lorenc", "Iga Wolska", CORRECTED, "2026-06-01T12:00:00+00:00",
        )
        conn.commit()

    names = [row["player_a"] for row in full_app_with_temp_db.test_client().get("/api/history").get_json()]
    assert names == ["Iga Wolska", "Maja Lorenc"]


def test_a_history_row_pointing_at_a_match_is_shown_once_from_the_match(full_app_with_temp_db):
    from wyniki import database

    tournament_id = _cup(database)
    with database.db_conn() as conn:
        match_id = _insert_match(
            conn, tournament_id, "Maja Lorenc", "Iga Wolska", "Maja Lorenc", CORRECTED, "2026-06-01T10:00:00+00:00",
        )
        conn.commit()

    body = full_app_with_temp_db.test_client().get("/api/history").get_json()
    shown = [row for row in body if row["player_a"] == "Maja Lorenc"]
    assert len(shown) == 1
    assert shown[0]["id"] == match_id
    assert shown[0]["match_id"] == match_id
    assert shown[0]["winner_name"] == "Maja Lorenc"
    assert shown[0]["score_a"] == [4, 4]
    assert all(row["winner_name"] != "Iga Wolska" for row in body)


STB = [
    {"set_number": 1, "player1_games": 5, "player2_games": 4},
    {"set_number": 2, "player1_games": 4, "player2_games": 5},
    {
        "set_number": 3,
        "player1_games": 0,
        "player2_games": 1,
        "is_super_tiebreak": True,
        "tiebreak_loser_points": 6,
    },
]


def test_the_end_time_stays_when_the_result_is_corrected_later(full_app_with_temp_db):
    from wyniki import database
    tournament_id = _cup(database)
    with database.db_conn() as conn:
        early = _insert_match(
            conn, tournament_id, "Nina Polak", "Zofia Kruk", "Nina Polak", CORRECTED, "2026-06-20T18:00:00+00:00",
        )
        conn.execute(
            "UPDATE matches SET finished_at = ? WHERE id = ?",
            ("2026-06-01T10:00:00+00:00", early),
        )
        late = _insert_match(
            conn, tournament_id, "Hania Bąk", "Tosia Wrona", "Hania Bąk", CORRECTED, "2026-06-01T12:00:00+00:00",
        )
        conn.execute(
            "UPDATE matches SET finished_at = ? WHERE id = ?",
            ("2026-06-01T12:00:00+00:00", late),
        )
        conn.commit()

    client = full_app_with_temp_db.test_client()
    names = [row["player_a"] for row in client.get("/api/history").get_json()]
    assert names == ["Hania Bąk", "Nina Polak"]

    with database.db_conn() as conn:
        conn.execute(
            "UPDATE matches SET updated_at = ? WHERE id = ?",
            ("2026-06-20T18:00:00+00:00", early),
        )
        conn.commit()
        after = conn.execute("SELECT finished_at, updated_at FROM matches WHERE id = ?", (early,)).fetchone()

    assert after["finished_at"] == "2026-06-01T10:00:00+00:00"
    assert after["updated_at"] == "2026-06-20T18:00:00+00:00"
    with full_app_with_temp_db.app_context():
        from wyniki.services.office_result_edit import _update_office_match

        _update_office_match(tournament_id, early, {
            "sets": [
                {"player1_games": 4, "player2_games": 2},
                {"player1_games": 4, "player2_games": 1},
            ],
        })
    with database.db_conn() as conn:
        kept = conn.execute("SELECT finished_at FROM matches WHERE id = ?", (early,)).fetchone()
    assert kept["finished_at"] == "2026-06-01T10:00:00+00:00"
    again = [row["player_a"] for row in client.get("/api/history").get_json()]
    assert again == ["Hania Bąk", "Nina Polak"]
    nina = next(row for row in client.get("/api/history").get_json() if row["player_a"] == "Nina Polak")
    assert nina["ended_ts"] == "2026-06-01T10:00:00+00:00"


def test_duration_without_statistics_comes_from_the_match(full_app_with_temp_db):
    from wyniki import database

    tournament_id = _cup(database)
    with database.db_conn() as conn:
        match_id = _insert_match(
            conn, tournament_id, "Nina Polak", "Zofia Kruk", "Nina Polak", CORRECTED, "2026-06-01T10:00:00+00:00",
        )
        conn.execute(
            "UPDATE matches SET duration_seconds = 6953, started_at = NULL, finished_at = ? WHERE id = ?",
            ("2026-06-01T10:00:00+00:00", match_id),
        )
        conn.commit()

    body = full_app_with_temp_db.test_client().get("/api/history").get_json()
    assert body[0]["duration_seconds"] == 6953


def test_stats_mode_without_statistics_is_the_one_the_history_writer_stored(full_app_with_temp_db):
    from wyniki import database

    tournament_id = _cup(database)
    with database.db_conn() as conn:
        match_id = _insert_match(
            conn, tournament_id, "Nina Polak", "Zofia Kruk", "Nina Polak", CORRECTED, "2026-06-01T10:00:00+00:00",
        )
        conn.execute(
            "UPDATE matches SET finished_at = ?, stats_mode = 'BASIC' WHERE id = ?",
            ("2026-06-01T10:00:00+00:00", match_id),
        )
        conn.commit()

    body = full_app_with_temp_db.test_client().get("/api/history").get_json()
    assert len(body) == 1
    assert body[0]["stats_mode"] == "BASIC"


def test_a_super_tiebreak_is_not_a_games_set_in_the_score(full_app_with_temp_db):
    from wyniki import database

    tournament_id = _cup(database)
    with database.db_conn() as conn:
        match_id = _insert_match(
            conn, tournament_id, "Nina Polak", "Zofia Kruk", "Zofia Kruk", STB, "2026-06-01T10:00:00+00:00",
        )
        conn.execute("UPDATE matches SET finished_at = ? WHERE id = ?", ("2026-06-01T10:00:00+00:00", match_id))
        conn.commit()

    body = full_app_with_temp_db.test_client().get("/api/history").get_json()
    assert body[0]["score_a"] == [5, 4]
    assert body[0]["score_b"] == [4, 5]
    assert body[0]["sets_history"][-1]["is_super_tiebreak"] is True
