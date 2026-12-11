"""Court history reads finished matches. match_history is only the archive."""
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


def _insert_history(conn, tournament_id, player_a, player_b, winner, sets, ended, match_id):
    score_a = [item["player1_games"] for item in sets]
    score_b = [item["player2_games"] for item in sets]
    conn.execute(
        """
        INSERT INTO match_history (
            kort_id, ended_ts, duration_seconds, player_a, player_b, score_a, score_b,
            category, phase, match_id, tournament_id, finish_reason, winner_name, sets_history
        ) VALUES ('1', ?, 900, ?, ?, ?, ?, 'B1', 'Grupowa', ?, ?, 'normal', ?, ?)
        """,
        (
            ended, player_a, player_b, json.dumps(score_a), json.dumps(score_b),
            match_id, tournament_id, winner, json.dumps(sets),
        ),
    )


def test_a_score_corrected_only_on_the_match_shows_in_court_history(full_app_with_temp_db):
    from wyniki import database

    tournament_id = _cup(database)
    with database.db_conn() as conn:
        match_id = _insert_match(
            conn, tournament_id, "Maja Lorenc", "Iga Wolska", "Iga Wolska", STALE, "2026-06-01T10:00:00+00:00",
        )
        _insert_history(
            conn, tournament_id, "Maja Lorenc", "Iga Wolska", "Iga Wolska", STALE, "2026-06-01T10:00:00+00:00", match_id,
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
        stored = conn.execute(
            "SELECT winner_name, score_a FROM match_history WHERE match_id = ?", (match_id,),
        ).fetchone()
        stored_winner = stored["winner_name"]
        stored_score = json.loads(stored["score_a"])

    assert stored_winner == "Iga Wolska"
    assert stored_score == [1, 0]

    body = full_app_with_temp_db.test_client().get("/api/history").get_json()
    assert len(body) == 1
    assert body[0]["winner_name"] == "Maja Lorenc"
    assert body[0]["score_a"] == [4, 4]
    assert body[0]["score_b"] == [1, 2]
    assert body[0]["player_a"] == "Maja Lorenc"
    assert body[0]["player_b"] == "Iga Wolska"


def test_an_archive_row_with_no_match_keeps_its_place_by_end_time(full_app_with_temp_db):
    from wyniki import database

    tournament_id = _cup(database)
    with database.db_conn() as conn:
        _insert_match(
            conn, tournament_id, "Maja Lorenc", "Ewa Lis", "Maja Lorenc", CORRECTED, "2026-06-01T10:00:00+00:00",
        )
        _insert_history(
            conn, tournament_id, "Nora Kania", "Ewa Lis", "Nora Kania", CORRECTED, "2026-06-01T11:00:00+00:00", None,
        )
        _insert_history(
            conn, tournament_id, "Hanna Biel", "Ola Mróz", "Hanna Biel", CORRECTED, "2026-06-01T11:30:00+00:00", 999999,
        )
        _insert_match(
            conn, tournament_id, "Iga Wolska", "Maja Lorenc", "Iga Wolska", CORRECTED, "2026-06-01T12:00:00+00:00",
        )
        conn.commit()

    names = [row["player_a"] for row in full_app_with_temp_db.test_client().get("/api/history").get_json()]
    assert names == ["Iga Wolska", "Hanna Biel", "Nora Kania", "Maja Lorenc"]


def test_a_history_row_pointing_at_a_match_is_shown_once_from_the_match(full_app_with_temp_db):
    from wyniki import database

    tournament_id = _cup(database)
    # A history row in another cup, so this match's history id is not the match id.
    other = database.insert_tournament("Other Cup", "2026-06-01", "2026-06-02", active=False)
    with database.db_conn() as conn:
        _insert_history(conn, other, "Ewa Lis", "Ola Mróz", "Ewa Lis", STALE, "2026-06-01T08:00:00+00:00", None)
        match_id = _insert_match(
            conn, tournament_id, "Maja Lorenc", "Iga Wolska", "Maja Lorenc", CORRECTED, "2026-06-01T10:00:00+00:00",
        )
        _insert_history(
            conn, tournament_id, "Maja Lorenc", "Iga Wolska", "Iga Wolska", STALE, "2026-06-01T10:00:00+00:00", match_id,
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
