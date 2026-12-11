"""An office result is one transaction, and it does not write match_history.

A failure in the bracket step rolls the match, the schedule link and the
bracket back. The office answers 500 and leaves those tables as they were.
``finished_at`` is set on the first write and stays there.
"""
from __future__ import annotations

import sqlite3

from werkzeug.security import generate_password_hash

from wyniki import database
from wyniki.database.connection import db_conn

ADA = "Ada Testowa"
EWA = "Ewa Probna"
GROUP = "B1 — Grupa A"
SETS = [{"player1_games": 4, "player2_games": 1}, {"player1_games": 4, "player2_games": 2}]
CORRECTED = [{"player1_games": 4, "player2_games": 2}, {"player1_games": 4, "player2_games": 0}]


def _rows(conn: sqlite3.Connection, sql: str, tournament_id: int) -> list[tuple]:
    return [tuple(row) for row in conn.execute(sql, (tournament_id,)).fetchall()]


def _snapshot(tournament_id: int) -> dict[str, list[tuple]]:
    with db_conn() as conn:
        return {
            "matches": _rows(conn, "SELECT * FROM matches WHERE tournament_id = ? ORDER BY id", tournament_id),
            "tournament_schedule": _rows(
                conn,
                "SELECT * FROM tournament_schedule WHERE tournament_id = ? ORDER BY id",
                tournament_id,
            ),
            "bracket_knockout": _rows(
                conn,
                "SELECT * FROM bracket_knockout WHERE tournament_id = ? ORDER BY id",
                tournament_id,
            ),
            "match_history": _rows(
                conn,
                "SELECT * FROM match_history WHERE tournament_id = ? ORDER BY id",
                tournament_id,
            ),
        }


def _cup(name: str) -> int:
    with db_conn() as conn:
        conn.execute("UPDATE tournaments SET active = 0")
        conn.commit()
    return database.insert_tournament(
        name, "2026-08-01", "2026-08-03", active=True,
        office_password_hash=generate_password_hash("office"),
    )


def _group(tournament_id: int) -> int:
    category = database.insert_tournament_category(tournament_id, label="B1")
    players = [
        database.insert_player(
            tournament_id, name, "B1", "PL",
            first_name=name.split()[0], last_name=name.split()[1], gender="F",
        )
        for name in (ADA, EWA)
    ]
    database.save_bracket_groups(tournament_id, [{
        "name": GROUP,
        "players": players,
        "tournament_category_id": category["id"],
    }])
    database.ensure_group_schedule_entries(tournament_id)
    return int(database.fetch_bracket_groups(tournament_id)[0]["id"])


def _office(client):
    token = client.post("/api/office/1/auth", json={"password": "office"}).get_json()["token"]
    return {"Authorization": f"Bearer {token}"}


def _raise_bracket(*_args, **_kwargs):
    raise RuntimeError("bracket step failed")


def test_a_group_result_rolls_back_when_the_bracket_step_fails(full_app_with_temp_db, monkeypatch):
    tournament_id = _cup("Rollback Group")
    group_id = _group(tournament_id)
    before = _snapshot(tournament_id)
    monkeypatch.setattr(
        "wyniki.services.result_writer.maybe_generate_knockout_from_completed_groups",
        _raise_bracket,
    )
    client = full_app_with_temp_db.test_client()
    response = client.post("/api/office/1/group-matches", headers=_office(client), json={
        "group_id": group_id,
        "player1_name": ADA,
        "player2_name": EWA,
        "sets": SETS,
    })
    assert response.status_code == 500
    assert response.get_json() == {"error": "Internal error"}
    assert _snapshot(tournament_id) == before


def test_a_knockout_correction_rolls_back_when_the_bracket_step_fails(full_app_with_temp_db, monkeypatch):
    tournament_id = _cup("Rollback Knockout")
    database.save_bracket_knockout(tournament_id, [{
        "phase": "B1 — Finał",
        "position": 1,
        "player1_name": ADA,
        "player2_name": EWA,
    }])
    database.ensure_knockout_schedule_entries(tournament_id)
    slot = database.fetch_bracket_knockout(tournament_id)[0]
    client = full_app_with_temp_db.test_client()
    headers = _office(client)
    created = client.post("/api/office/1/knockout-matches", headers=headers, json={
        "knockout_slot_id": slot["id"],
        "player1_name": slot["player1_name"],
        "player2_name": slot["player2_name"],
        "phase": slot["phase"],
        "sets": SETS,
    })
    assert created.status_code == 201, created.get_json()
    match_id = created.get_json()["match"]["id"]
    before = _snapshot(tournament_id)
    monkeypatch.setattr(
        "wyniki.services.result_writer.correct_knockout_result",
        _raise_bracket,
    )
    response = client.put(f"/api/office/1/matches/{match_id}", headers=headers, json={"sets": CORRECTED})
    assert response.status_code == 500
    assert response.get_json() == {"error": "Internal error"}
    assert _snapshot(tournament_id) == before


def test_an_office_result_does_not_write_history_and_keeps_finished_at(full_app_with_temp_db):
    tournament_id = _cup("No History Copy")
    group_id = _group(tournament_id)
    client = full_app_with_temp_db.test_client()
    headers = _office(client)
    created = client.post("/api/office/1/group-matches", headers=headers, json={
        "group_id": group_id,
        "player1_name": ADA,
        "player2_name": EWA,
        "sets": SETS,
    })
    assert created.status_code == 201, created.get_json()
    match_id = created.get_json()["match"]["id"]
    with db_conn() as conn:
        row = conn.execute("SELECT finished_at, updated_at FROM matches WHERE id = ?", (match_id,)).fetchone()
        history = conn.execute("SELECT COUNT(*) FROM match_history WHERE tournament_id = ?", (tournament_id,)).fetchone()[0]
        conn.execute(
            """
            INSERT INTO match_history (
                kort_id, ended_ts, duration_seconds, player_a, player_b, score_a, score_b,
                phase, match_id, tournament_id, finish_reason, winner_name
            ) VALUES ('1', '2026-08-01T09:00:00', 0, ?, ?, '[1, 2]', '[4, 4]',
                      'Grupowa', ?, ?, 'normal', ?)
            """,
            (ADA, EWA, match_id, tournament_id, EWA),
        )
        conn.commit()
    assert row["finished_at"]
    assert history == 0
    first_finish = row["finished_at"]

    corrected = client.put(f"/api/office/1/matches/{match_id}", headers=headers, json={"sets": CORRECTED})
    assert corrected.status_code == 200, corrected.get_json()
    with db_conn() as conn:
        after = conn.execute(
            "SELECT finished_at, player1_sets FROM matches WHERE id = ?", (match_id,),
        ).fetchone()
        copy = conn.execute(
            "SELECT score_a, winner_name, ended_ts FROM match_history WHERE match_id = ?", (match_id,),
        ).fetchone()
    assert after["finished_at"] == first_finish
    assert after["player1_sets"] == 2
    assert copy["score_a"] == "[1, 2]"
    assert copy["winner_name"] == EWA
    assert copy["ended_ts"] == "2026-08-01T09:00:00"
