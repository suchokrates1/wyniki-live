"""Stage 3.1, part one: entrants exist and every side that names one gets its id.

Resolution is strict on purpose: a name that could mean two entries stays empty and is listed.
"""
from __future__ import annotations

import sqlite3

import pytest


@pytest.fixture()
def conn(tmp_path, monkeypatch):
    db_path = tmp_path / "entrants.sqlite3"
    monkeypatch.setenv("DATABASE_PATH", str(db_path))
    from wyniki.config import settings

    settings.database_path = str(db_path)
    from wyniki import database

    database.init_db()
    connection = sqlite3.connect(str(db_path))
    connection.execute("PRAGMA foreign_keys = ON")
    yield connection
    connection.close()


def _tournament(conn, tid=40):
    conn.execute("INSERT INTO tournaments (id, name, start_date, end_date) VALUES (?, 'Cup', '2026-01-01', '2026-01-02')", (tid,))
    return tid


def _player(conn, tid, name, category="B2", first="", last=""):
    return conn.execute(
        "INSERT INTO players (tournament_id, name, category, first_name, last_name) VALUES (?, ?, ?, ?, ?)",
        (tid, name, category, first, last)).lastrowid


def _match(conn, tid, p1, p2, winner=None, mid=None):
    return conn.execute(
        "INSERT INTO matches (id, court_id, tournament_id, player1_name, player2_name, winner_name, status) "
        "VALUES (?, 'c1', ?, ?, ?, ?, 'finished')", (mid, tid, p1, p2, winner)).lastrowid


def _entrant_of_player(conn, player_id):
    return conn.execute("SELECT id FROM entrants WHERE player_id = ?", (player_id,)).fetchone()[0]


def test_the_registry_creates_the_table_and_empty_columns(conn):
    tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert "entrants" in tables
    for table, columns in {
        "matches": {"entrant1_id", "entrant2_id", "winner_entrant_id"},
        "bracket_knockout": {"entrant1_id", "entrant2_id", "winner_entrant_id"},
        "tournament_schedule": {"entrant1_id", "entrant2_id"},
        "bracket_group_players": {"entrant_id"},
    }.items():
        assert columns <= {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}


def test_sides_get_the_entrant_by_exact_name_case_accents_or_word_order(conn):
    from wyniki.database.entrants import fill_entrants

    tid = _tournament(conn)
    anna = _player(conn, tid, "Anna Łącka", first="Anna", last="Łącka")
    jan = _player(conn, tid, "Jan Nowak")
    mid = _match(conn, tid, "anna lacka", "Nowak Jan", winner="Jan Nowak")
    fill_entrants(conn.cursor())

    row = conn.execute("SELECT entrant1_id, entrant2_id, winner_entrant_id FROM matches WHERE id = ?", (mid,)).fetchone()
    assert row == (_entrant_of_player(conn, anna), _entrant_of_player(conn, jan), _entrant_of_player(conn, jan))
    assert conn.execute("SELECT display_name FROM entrants WHERE player_id = ?", (anna,)).fetchone()[0] == "Anna Łącka"


def test_an_ambiguous_or_unknown_name_stays_empty_and_is_listed(conn):
    from wyniki.database.entrants import fill_entrants, unresolved_sides

    tid = _tournament(conn)
    _player(conn, tid, "Adam Kowalski", category="B1")
    _player(conn, tid, "Adam Kowalski", category="B3")  # two entries in two categories
    _player(conn, tid, "Ewa Lis")
    mid = _match(conn, tid, "Adam Kowalski", "Kowalski")
    conn.execute(
        "INSERT INTO bracket_knockout (tournament_id, phase, player1_name, player2_name) VALUES (?, 'B1 — Finał', 'Ewa Lis', 'Zwycięzca: Półfinał 2')",
        (tid,))
    fill_entrants(conn.cursor())

    assert conn.execute("SELECT entrant1_id, entrant2_id FROM matches WHERE id = ?", (mid,)).fetchone() == (None, None)
    listed = {(item["table"], item["column"]) for item in unresolved_sides(conn.cursor(), tid)}
    assert listed == {("matches", "player1_name"), ("matches", "player2_name")}, "a placeholder is not a missing entrant"


def test_a_player_imported_twice_in_one_category_is_one_entrant(conn):
    from wyniki.database.entrants import fill_entrants

    tid = _tournament(conn)
    first = _player(conn, tid, "Ola Mak")
    second = _player(conn, tid, "Ola Mak")
    group = conn.execute("INSERT INTO bracket_groups (tournament_id, name) VALUES (?, 'A')", (tid,)).lastrowid
    conn.execute("INSERT INTO bracket_group_players (group_id, player_id, player_name) VALUES (?, ?, 'Ola Mak')", (group, second))
    mid = _match(conn, tid, "Ola Mak", "Ola Mak")
    fill_entrants(conn.cursor())

    entrants = conn.execute("SELECT player_id FROM entrants WHERE tournament_id = ?", (tid,)).fetchall()
    assert entrants == [(second,)], "the row the group points at is kept"
    assert first != second
    one = _entrant_of_player(conn, second)
    assert conn.execute("SELECT entrant1_id, entrant2_id FROM matches WHERE id = ?", (mid,)).fetchone() == (one, one)
    assert conn.execute("SELECT entrant_id FROM bracket_group_players").fetchone()[0] == one


def test_a_pair_resolves_to_its_team_in_either_order(conn):
    from wyniki.database.entrants import fill_entrants

    tid = _tournament(conn)
    category = conn.execute(
        "INSERT INTO tournament_categories (tournament_id, label, is_doubles) VALUES (?, 'Debel', 1)", (tid,)).lastrowid
    a, b = _player(conn, tid, "Jan Nowak"), _player(conn, tid, "Piotr Lis")
    team = conn.execute(
        "INSERT INTO tournament_teams (tournament_id, category_id, player1_id, player2_id, display_name, pair_key) "
        "VALUES (?, ?, ?, ?, 'Jan Nowak / Piotr Lis', ?)", (tid, category, a, b, f"{a}:{b}")).lastrowid
    mid = _match(conn, tid, "Piotr Lis / Jan Nowak", "Jan Nowak")
    fill_entrants(conn.cursor())

    pair = conn.execute("SELECT id, category_id FROM entrants WHERE team_id = ?", (team,)).fetchone()
    assert pair[1] == category
    assert conn.execute("SELECT entrant1_id FROM matches WHERE id = ?", (mid,)).fetchone()[0] == pair[0]


def test_only_the_three_known_junk_matches_are_deleted(conn):
    from wyniki.database.entrants import delete_junk_matches

    _tournament(conn, 2)
    _tournament(conn, 25)
    _match(conn, 2, "Ana E2E-20260726-x", "Bo E2E-20260726-x", mid=349)
    conn.execute("INSERT INTO match_history (kort_id, ended_ts, duration_seconds, match_id) VALUES ('c1', 'x', 1, 349)")
    for mid in (229, 230):
        conn.execute("INSERT INTO matches (id, court_id, tournament_id, player1_name, player2_name, status) "
                     "VALUES (?, 'c1', 25, 'A', 'B', 'abandoned')", (mid,))
    _match(conn, 25, "Real", "Match", mid=231)
    conn.execute("INSERT INTO matches (id, court_id, tournament_id, player1_name, player2_name, status, player1_sets) "
                 "VALUES (228, 'c1', 25, 'A', 'B', 'abandoned', 1)")  # played a set: not junk

    assert delete_junk_matches(conn.cursor()) == "deleted 3"
    assert {row[0] for row in conn.execute("SELECT id FROM matches")} == {228, 231}
    assert conn.execute("SELECT COUNT(*) FROM match_history").fetchone()[0] == 0
    assert delete_junk_matches(conn.cursor()) == "none"


def test_deleting_a_player_clears_the_id_but_keeps_the_match(conn):
    from wyniki.database.entrants import fill_entrants

    tid = _tournament(conn)
    pid = _player(conn, tid, "Jan Nowak")
    mid = _match(conn, tid, "Jan Nowak", "Someone")
    fill_entrants(conn.cursor())
    conn.execute("DELETE FROM players WHERE id = ?", (pid,))
    assert conn.execute("SELECT player1_name, entrant1_id FROM matches WHERE id = ?", (mid,)).fetchone() == ("Jan Nowak", None)
