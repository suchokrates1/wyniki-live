"""A group with a rematch round: the knockout waits for the rematches and reads them."""
from werkzeug.security import generate_password_hash

from wyniki import database
from wyniki.database.connection import db_conn

FIRST_LEG = {("A One", "B Two"): "A One", ("A One", "C Three"): "A One", ("B Two", "C Three"): "B Two"}
# the rematch puts C second: A 3 wins, C 2, B 1
REMATCH = {("A One", "B Two"): "A One", ("A One", "C Three"): "C Three", ("B Two", "C Three"): "C Three"}


def _final(tournament_id):
    with db_conn() as conn:
        return [
            {row["player1_name"], row["player2_name"]}
            for row in conn.execute("SELECT * FROM bracket_knockout WHERE tournament_id = ?", (tournament_id,))
        ]


def _enter(client, headers, group_id, entry, phase, winner):
    a, b = entry["player1_name"], entry["player2_name"]
    sets = [[4, 1], [4, 2]] if winner == a else [[1, 4], [2, 4]]
    response = client.post("/api/office/1/group-matches", headers=headers, json={
        "group_id": group_id, "schedule_id": entry["id"], "player1_name": a, "player2_name": b, "phase": phase,
        "sets": [{"player1_games": x, "player2_games": y} for x, y in sets],
    })
    assert response.status_code == 201, response.get_json()


def test_the_knockout_waits_for_the_rematch_round_and_counts_it(full_app_with_temp_db):
    tournament_id = database.insert_tournament(
        "Rematch Knockout Cup", "2026-07-17", "2026-07-19", active=True,
        office_password_hash=generate_password_hash("rk"),
    )
    database.create_tournament_courts(tournament_id, 2)
    players = [
        database.insert_player(tournament_id, name, "B1", "PL", first_name=name.split()[0],
                               last_name=name.split()[1], gender="M")
        for name in ("A One", "B Two", "C Three")
    ]
    database.save_bracket_groups(tournament_id, [{"name": "B1 Mężczyźni — Grupa A", "players": players}])
    group_id = database.fetch_bracket_groups(tournament_id)[0]["id"]
    database.ensure_group_schedule_entries(tournament_id)
    client = full_app_with_temp_db.test_client()
    token = client.post("/api/office/1/auth", json={"password": "rk"}).get_json()["token"]
    headers = {"Authorization": f"Bearer {token}"}
    assert client.post("/api/office/1/schedule/generate-rematch", headers=headers,
                       json={"group_ids": [group_id]}).status_code == 200
    schedule = database.fetch_tournament_schedule(tournament_id)

    for entry in (e for e in schedule if e["phase"] == database.GROUP_PHASE):
        _enter(client, headers, group_id, entry, "Grupowa", FIRST_LEG[tuple(sorted((entry["player1_name"], entry["player2_name"])))])
    assert _final(tournament_id) == [], "the first round alone does not finish a group that has a rematch round"

    for entry in (e for e in schedule if e["phase"] == database.GROUP_REMATCH_PHASE):
        _enter(client, headers, group_id, entry, database.GROUP_REMATCH_PHASE,
               REMATCH[tuple(sorted((entry["player1_name"], entry["player2_name"])))])
    assert _final(tournament_id) == [{"A One", "C Three"}], "made once the rematches are in, from both rounds"
