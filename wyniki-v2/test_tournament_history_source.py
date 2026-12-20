"""Tournament history reads finished matches."""
import json

from wyniki.services.office_result_create import _create_office_group_match
from wyniki.services.office_result_edit import _update_office_match

CORRECTED = [
    {"set_number": 1, "player1_games": 4, "player2_games": 1},
    {"set_number": 2, "player1_games": 4, "player2_games": 2},
]
def _insert_match(conn, tournament_id, player_a, player_b, winner, sets, ended):
    wins_a = sum(1 for item in sets if item["player1_games"] > item["player2_games"])
    wins_b = sum(1 for item in sets if item["player2_games"] > item["player1_games"])
    cursor = conn.execute(
        """
        INSERT INTO matches (
            court_id, player1_name, player2_name, status, tournament_id, phase,
            finish_reason, winner_name, sets_history, player1_sets, player2_sets,
            created_at, updated_at, started_at, finished_at
        ) VALUES ('page-1', ?, ?, 'finished', ?, 'Grupowa', 'normal', ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (player_a, player_b, tournament_id, winner, json.dumps(sets), wins_a, wins_b, ended, ended, ended, ended),
    )
    return cursor.lastrowid


def test_tournament_history_shows_the_corrected_match_and_orders_by_finished_at(full_app_with_temp_db):
    """A score on the match shows. No end time sorts last."""
    from wyniki import database

    tournament_id = database.insert_tournament("Page Cup", "2026-06-02", "2026-06-03", active=True)
    with database.db_conn() as conn:
        ada = _insert_match(
            conn, tournament_id, "Ada Berg", "Lena Frost", "Ada Berg", CORRECTED, "2026-06-02T10:00:00+00:00",
        )
        _insert_match(
            conn, tournament_id, "Mira Holm", "Thea Lind", "Mira Holm", CORRECTED, "2026-06-02T12:00:00+00:00",
        )
        # Imported finished match: no dates at all.
        conn.execute(
            """
            INSERT INTO matches (
                court_id, player1_name, player2_name, status, tournament_id, phase,
                finish_reason, winner_name, sets_history, player1_sets, player2_sets,
                created_at, updated_at, started_at, finished_at
            ) VALUES ('page-1', 'Inga Sadowska', 'Pola Wierzbicka', 'finished', ?, 'Grupowa',
                      'normal', 'Inga Sadowska', ?, 2, 0, NULL, NULL, NULL, NULL)
            """,
            (tournament_id, json.dumps(CORRECTED)),
        )
        conn.commit()

    response = full_app_with_temp_db.test_client().get(f"/api/tournament/{tournament_id}/history")
    assert response.status_code == 200
    body = response.get_json()
    assert [row["player_a"] for row in body] == ["Mira Holm", "Ada Berg", "Inga Sadowska"]
    assert [row["ended_ts"] for row in body] == [
        "2026-06-02T12:00:00+00:00",
        "2026-06-02T10:00:00+00:00",
        None,
    ]

    ada_row = next(row for row in body if row["player_a"] == "Ada Berg")
    assert ada_row["winner_name"] == "Ada Berg"
    assert ada_row["score_a"] == [4, 4]
    assert ada_row["score_b"] == [1, 2]
    assert ada_row["match_id"] == ada

    undated = body[-1]
    assert undated["player_a"] == "Inga Sadowska"
    assert undated["winner_name"] == "Inga Sadowska"
    assert undated["score_a"] == [4, 4]
    assert all(row["winner_name"] != "Lena Frost" for row in body)
    assert all(row["winner_name"] != "Pola Wierzbicka" for row in body)


def _history(client, tournament_id):
    response = client.get(f"/api/tournament/{tournament_id}/history")
    assert response.status_code == 200
    return response.get_json()


def test_office_group_result_carries_the_group_category(full_app_with_temp_db):
    """An office group result takes its category from the group."""
    from wyniki import database

    tournament_id = database.insert_tournament("Category Cup", "2026-07-01", "2026-07-02", active=True)
    category = database.insert_tournament_category(tournament_id, label="B2 Open")
    nela = database.insert_player(tournament_id, "Nela Voss", "B2", "PL", first_name="Nela", last_name="Voss")
    mila = database.insert_player(tournament_id, "Mila Kern", "B2", "PL", first_name="Mila", last_name="Kern")
    database.save_bracket_groups(tournament_id, [{
        "name": "B2 Open — Grupa A",
        "players": [nela, mila],
        "tournament_category_id": category["id"],
    }])
    group_id = database.fetch_bracket_groups(tournament_id)[0]["id"]
    client = full_app_with_temp_db.test_client()

    with full_app_with_temp_db.app_context():
        created, status = _create_office_group_match(tournament_id, {
            "group_id": group_id,
            "player1_name": "Nela Voss",
            "player2_name": "Mila Kern",
            "sets": [
                {"player1_games": 4, "player2_games": 0},
                {"player1_games": 4, "player2_games": 0},
            ],
        })
    assert status == 201
    match_id = created["match"]["id"]
    entered = _history(client, tournament_id)
    assert entered[0]["category"] == "B2 Open"
    assert entered[0]["category_id"] == category["id"]

    with full_app_with_temp_db.app_context():
        _update_office_match(tournament_id, match_id, {
            "sets": [
                {"player1_games": 4, "player2_games": 1},
                {"player1_games": 4, "player2_games": 2},
            ],
        })

    corrected = _history(client, tournament_id)
    assert corrected[0]["category"] == "B2 Open"
    assert corrected[0]["category_id"] == category["id"]
    assert corrected[0]["score_a"] == [4, 4]
    assert corrected[0]["score_b"] == [1, 2]
