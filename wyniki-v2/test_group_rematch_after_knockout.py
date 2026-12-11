"""A rematch added after the knockout exists: rebuild the draw, or leave it and warn.

The seating comes from the same generator as the first draw. Standing placeholders such as
"1. B1 Mężczyźni — Grupa A" are filled from the table the rematch produced.
"""
from werkzeug.security import generate_password_hash

from wyniki import database
from wyniki.database.connection import db_conn

CATEGORY = "B1 Mężczyźni"
GROUP = "B1 Mężczyźni — Grupa A"
FIRST_LEG = {("A One", "B Two"): "A One", ("A One", "C Three"): "A One", ("B Two", "C Three"): "B Two"}
# the rematch puts C second: A 3 wins, C 2, B 1
REMATCH = {("A One", "B Two"): "A One", ("A One", "C Three"): "C Three", ("B Two", "C Three"): "C Three"}


def _pairs(tournament_id):
    with db_conn() as conn:
        return [
            {row["player1_name"], row["player2_name"]}
            for row in conn.execute(
                "SELECT player1_name, player2_name FROM bracket_knockout WHERE tournament_id = ?",
                (tournament_id,),
            )
        ]


def _enter(client, headers, group_id, entry, phase, winner):
    left, right = entry["player1_name"], entry["player2_name"]
    sets = [[4, 1], [4, 2]] if winner == left else [[1, 4], [2, 4]]
    response = client.post("/api/office/1/group-matches", headers=headers, json={
        "group_id": group_id,
        "schedule_id": entry["id"],
        "player1_name": left,
        "player2_name": right,
        "phase": phase,
        "sets": [{"player1_games": games_a, "player2_games": games_b} for games_a, games_b in sets],
    })
    assert response.status_code == 201, response.get_json()
    return response.get_json()


def _open_group(full_app):
    tournament_id = database.insert_tournament(
        "Rematch After Knockout Cup", "2026-08-01", "2026-08-03", active=True,
        office_password_hash=generate_password_hash("rk"),
    )
    database.create_tournament_courts(tournament_id, 2)
    category = database.insert_tournament_category(tournament_id, label=CATEGORY)
    players = [
        database.insert_player(
            tournament_id, name, "B1", "PL", first_name=name.split()[0], last_name=name.split()[1], gender="M",
        )
        for name in ("A One", "B Two", "C Three")
    ]
    database.save_bracket_groups(tournament_id, [{
        "name": GROUP,
        "players": players,
        "tournament_category_id": category["id"],
    }])
    group_id = database.fetch_bracket_groups(tournament_id)[0]["id"]
    database.ensure_group_schedule_entries(tournament_id)
    client = full_app.test_client()
    token = client.post("/api/office/1/auth", json={"password": "rk"}).get_json()["token"]
    headers = {"Authorization": f"Bearer {token}"}
    schedule = database.fetch_tournament_schedule(tournament_id)
    for entry in (item for item in schedule if item["phase"] == database.GROUP_PHASE):
        pair = tuple(sorted((entry["player1_name"], entry["player2_name"])))
        _enter(client, headers, group_id, entry, "Grupowa", FIRST_LEG[pair])
    assert _pairs(tournament_id) == [{"A One", "B Two"}], "the first round, with no rematch yet, seats 1st and 2nd"
    return tournament_id, client, headers, group_id, category["id"]


def _play_rematch(client, headers, tournament_id, group_id):
    assert client.post(
        "/api/office/1/schedule/generate-rematch", headers=headers, json={"group_ids": [group_id]},
    ).status_code == 200
    schedule = database.fetch_tournament_schedule(tournament_id)
    last = None
    for entry in (item for item in schedule if item["phase"] == database.GROUP_REMATCH_PHASE):
        pair = tuple(sorted((entry["player1_name"], entry["player2_name"])))
        last = _enter(client, headers, group_id, entry, database.GROUP_REMATCH_PHASE, REMATCH[pair])
    assert last is not None
    return last


def test_rematch_after_knockout_rebuilds_unstarted_slots(full_app_with_temp_db):
    tournament_id, client, headers, group_id, category_id = _open_group(full_app_with_temp_db)

    payload = _play_rematch(client, headers, tournament_id, group_id)

    assert _pairs(tournament_id) == [{"A One", "C Three"}]
    assert payload.get("knockout_stale") is not True
    assert payload["knockout_generation"].get("knockout_stale") is not True
    # the umpire finalize path calls the same generator; a second pass must not move the draw
    generation = database.maybe_generate_knockout_from_completed_groups(tournament_id)
    assert generation.get("knockout_stale") is not True
    assert _pairs(tournament_id) == [{"A One", "C Three"}]
    with db_conn() as conn:
        row = conn.execute(
            "SELECT category_id FROM bracket_knockout WHERE tournament_id = ?", (tournament_id,),
        ).fetchone()
    assert int(row["category_id"]) == category_id


def test_rebuild_refills_standing_placeholders_from_the_new_table(full_app_with_temp_db):
    """One side is still a standing placeholder; the other is a real name from the old table.

    The whole slot has to follow the new table. Replacing only the placeholder would seat
    the old real name next to the new one.
    """
    tournament_id, client, headers, group_id, _category_id = _open_group(full_app_with_temp_db)
    with db_conn() as conn:
        conn.execute(
            "UPDATE bracket_knockout SET player1_name = ?, player2_name = ? WHERE tournament_id = ?",
            ("B Two", f"2. {GROUP}", tournament_id),
        )
        conn.commit()

    _play_rematch(client, headers, tournament_id, group_id)

    assert _pairs(tournament_id) == [{"A One", "C Three"}]


def test_rematch_after_a_played_knockout_match_is_left_and_flagged(full_app_with_temp_db):
    tournament_id, client, headers, group_id, category_id = _open_group(full_app_with_temp_db)
    slot = database.fetch_bracket_knockout(tournament_id)[0]
    played = client.post("/api/office/1/knockout-matches", headers=headers, json={
        "knockout_slot_id": slot["id"],
        "player1_name": slot["player1_name"],
        "player2_name": slot["player2_name"],
        "phase": slot["phase"],
        "sets": [{"player1_games": 4, "player2_games": 1}, {"player1_games": 4, "player2_games": 2}],
    })
    assert played.status_code == 201, played.get_json()

    payload = _play_rematch(client, headers, tournament_id, group_id)

    assert _pairs(tournament_id) == [{"A One", "B Two"}]
    assert payload["knockout_stale"] is True
    assert payload["category"] == CATEGORY
    assert payload["category_id"] == category_id
    assert payload["knockout_generation"]["knockout_stale"] is True
    assert payload["knockout_generation"]["category"] == CATEGORY
    assert payload["stale_categories"] == [{"category": CATEGORY, "category_id": category_id}]


def test_rematch_after_a_live_knockout_match_is_left_and_flagged(full_app_with_temp_db):
    tournament_id, client, headers, group_id, category_id = _open_group(full_app_with_temp_db)
    slot = database.fetch_bracket_knockout(tournament_id)[0]
    with db_conn() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO matches (
                court_id, player1_name, player2_name, status, tournament_id, phase, finish_reason
            ) VALUES (?, ?, ?, 'in_progress', ?, ?, 'normal')
            """,
            (f"t{tournament_id}-1", slot["player1_name"], slot["player2_name"], tournament_id, slot["phase"]),
        )
        match_id = cursor.lastrowid
        cursor.execute(
            """
            UPDATE tournament_schedule
            SET match_id = ?
            WHERE tournament_id = ? AND source_type = 'knockout' AND source_ref_id = ?
            """,
            (match_id, tournament_id, slot["id"]),
        )
        conn.commit()

    payload = _play_rematch(client, headers, tournament_id, group_id)

    assert _pairs(tournament_id) == [{"A One", "B Two"}]
    assert payload["knockout_stale"] is True
    assert payload["category_id"] == category_id
    again = database.maybe_generate_knockout_from_completed_groups(tournament_id)
    assert again["knockout_stale"] is True
    assert _pairs(tournament_id) == [{"A One", "B Two"}]
