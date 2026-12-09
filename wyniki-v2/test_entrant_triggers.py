"""Dual write by triggers: whatever writes a name, the database writes the entrant id."""
from __future__ import annotations

import sqlite3

import pytest


@pytest.fixture()
def conn(tmp_path, monkeypatch):
    db_path = tmp_path / "entrant-triggers.sqlite3"
    monkeypatch.setenv("DATABASE_PATH", str(db_path))
    from wyniki.config import settings

    settings.database_path = str(db_path)
    from wyniki import database

    database.init_db()
    connection = sqlite3.connect(str(db_path))
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("INSERT INTO tournaments (id, name, start_date, end_date) VALUES (50, 'Cup', '2026-01-01', '2026-01-02')")
    yield connection
    connection.close()


def _player(conn, name, category="B2"):
    pid = conn.execute("INSERT INTO players (tournament_id, name, category) VALUES (50, ?, ?)", (name, category)).lastrowid
    return conn.execute("SELECT id FROM entrants WHERE player_id = ?", (pid,)).fetchone()[0], pid


def _sides(conn, table, row_id, columns="entrant1_id, entrant2_id"):
    return conn.execute(f"SELECT {columns} FROM {table} WHERE id = ?", (row_id,)).fetchone()


def test_a_new_player_is_an_entrant_and_a_new_match_gets_both_ids(conn):
    jan, _ = _player(conn, "Jan Nowak")
    adam, _ = _player(conn, "Adam Lis")
    mid = conn.execute("INSERT INTO matches (court_id, tournament_id, player1_name, player2_name) "
                       "VALUES ('c1', 50, 'jan nowak', 'Adam Lis ')").lastrowid
    assert _sides(conn, "matches", mid) == (jan, adam)
    conn.execute("UPDATE matches SET winner_name = 'Adam Lis' WHERE id = ?", (mid,))
    assert _sides(conn, "matches", mid, "winner_entrant_id")[0] == adam


def test_the_tablet_through_the_orm_gets_the_ids_too(conn, tmp_path):
    from app import create_app
    from wyniki.db_models import Match, db

    jan, _ = _player(conn, "Jan Nowak")
    conn.commit()
    app = create_app()
    with app.app_context():
        match = Match(court_id="c1", tournament_id=50, player1_name="Jan Nowak", player2_name="Nobody Here")
        db.session.add(match)
        db.session.commit()
        mid = match.id
    assert _sides(conn, "matches", mid) == (jan, None), "an unknown name stays empty"


def test_a_changed_name_moves_the_id_and_a_placeholder_has_none(conn):
    jan, _ = _player(conn, "Jan Nowak")
    adam, _ = _player(conn, "Adam Lis")
    slot = conn.execute("INSERT INTO bracket_knockout (tournament_id, phase, player1_name, player2_name) "
                        "VALUES (50, 'B2 — Finał', 'Zwycięzca: Półfinał 1', 'Adam Lis')").lastrowid
    assert _sides(conn, "bracket_knockout", slot) == (None, adam)
    conn.execute("UPDATE bracket_knockout SET player1_name = 'Jan Nowak' WHERE id = ?", (slot,))
    assert _sides(conn, "bracket_knockout", slot) == (jan, adam)
    conn.execute("UPDATE bracket_knockout SET player2_name = '' WHERE id = ?", (slot,))
    assert _sides(conn, "bracket_knockout", slot) == (jan, None)


def test_a_name_shared_by_two_entries_stays_empty(conn):
    _player(conn, "Ola Mak", "B1")
    _player(conn, "Ola Mak", "B3")
    plan = conn.execute("INSERT INTO tournament_schedule (tournament_id, day_date, player1_name, player2_name) "
                        "VALUES (50, '2026-01-01', 'Ola Mak', 'x')").lastrowid
    assert _sides(conn, "tournament_schedule", plan) == (None, None)


def test_a_plan_made_before_the_pair_is_filled_when_the_pair_is_entered(conn):
    _, a = _player(conn, "Jan Nowak")
    _, b = _player(conn, "Piotr Lis")
    plan = conn.execute("INSERT INTO tournament_schedule (tournament_id, day_date, player1_name, player2_name) "
                        "VALUES (50, '2026-01-01', 'Piotr Lis / Jan Nowak', '')").lastrowid
    assert _sides(conn, "tournament_schedule", plan)[0] is None
    category = conn.execute("INSERT INTO tournament_categories (tournament_id, label, is_doubles) VALUES (50, 'Debel', 1)").lastrowid
    team = conn.execute("INSERT INTO tournament_teams (tournament_id, category_id, player1_id, player2_id, display_name, pair_key) "
                        "VALUES (50, ?, ?, ?, 'Jan Nowak / Piotr Lis', ?)", (category, a, b, f"{a}:{b}")).lastrowid
    pair = conn.execute("SELECT id, category_id FROM entrants WHERE team_id = ?", (team,)).fetchone()
    assert pair[1] == category
    assert _sides(conn, "tournament_schedule", plan)[0] == pair[0], "either order of the pair"


def test_a_group_row_takes_the_entrant_of_its_player(conn):
    jan, pid = _player(conn, "Jan Nowak")
    group = conn.execute("INSERT INTO bracket_groups (tournament_id, name) VALUES (50, 'A')").lastrowid
    row = conn.execute("INSERT INTO bracket_group_players (group_id, player_id, player_name) VALUES (?, ?, 'Renamed Later')",
                       (group, pid)).lastrowid
    assert conn.execute("SELECT entrant_id FROM bracket_group_players WHERE id = ?", (row,)).fetchone()[0] == jan


def test_an_explicit_id_is_kept(conn):
    jan, _ = _player(conn, "Jan Nowak")
    adam, _ = _player(conn, "Adam Lis")
    mid = conn.execute("INSERT INTO matches (court_id, tournament_id, player1_name, player2_name, entrant1_id) "
                       "VALUES ('c1', 50, 'Jan Nowak', 'Adam Lis', ?)", (adam,)).lastrowid
    assert _sides(conn, "matches", mid) == (adam, adam), "a writer that knows the id wins over the name"
    del jan


def test_an_id_set_with_the_new_name_is_kept(conn):
    jan, _ = _player(conn, "Jan Nowak")
    adam, _ = _player(conn, "Adam Lis")
    mid = conn.execute("INSERT INTO matches (court_id, tournament_id, player1_name, player2_name) "
                       "VALUES ('c1', 50, 'Jan Nowak', 'x')").lastrowid
    conn.execute("UPDATE matches SET player1_name = 'A. Lis', entrant1_id = ? WHERE id = ?", (adam, mid))
    assert _sides(conn, "matches", mid)[0] == adam, "the writer's id wins over the name"
    del jan
