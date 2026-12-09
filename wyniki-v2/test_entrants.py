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
    # these tests are about migrations 11-13, which ran before the dual-write triggers existed
    for (name,) in connection.execute("SELECT name FROM sqlite_master WHERE type = 'trigger' AND name LIKE 'trg_entrant_%'").fetchall():
        connection.execute(f"DROP TRIGGER {name}")
    yield connection
    connection.close()


def _tournament(conn, tid=40):
    conn.execute("INSERT INTO tournaments (id, name, start_date, end_date) VALUES (?, 'Cup', '2026-01-01', '2026-01-02')", (tid,))
    return tid


def _player(conn, tid, name, category="B2", first="", last=""):
    return conn.execute(
        "INSERT INTO players (tournament_id, name, category, first_name, last_name) VALUES (?, ?, ?, ?, ?)",
        (tid, name, category, first, last)).lastrowid


def _match(conn, tid, p1, p2, winner=None, mid=None, created=None):
    return conn.execute(
        "INSERT INTO matches (id, court_id, tournament_id, player1_name, player2_name, winner_name, status, created_at) "
        "VALUES (?, 'c1', ?, ?, ?, ?, 'finished', COALESCE(?, '2026-01-01T00:00:00+00:00'))",
        (mid, tid, p1, p2, winner, created)).lastrowid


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
    _match(conn, 2, "Ana E2E-20260726-x", "Bo E2E-20260726-x", mid=349, created="2026-07-26T14:16:24.956170+00:00")
    conn.execute("INSERT INTO match_history (kort_id, ended_ts, duration_seconds, match_id) VALUES ('c1', 'x', 1, 349)")
    for mid, created in ((229, "2026-05-23T07:33:40.028943+00:00"), (230, "2026-05-23T07:44:12.474546+00:00")):
        conn.execute("INSERT INTO matches (id, court_id, tournament_id, player1_name, player2_name, status, created_at) "
                     "VALUES (?, 't25-1', 25, 'A', 'B', 'abandoned', ?)", (mid, created))
    _match(conn, 25, "Real", "Match", mid=231)
    conn.execute("INSERT INTO matches (id, court_id, tournament_id, player1_name, player2_name, status, player1_sets, created_at) "
                 "VALUES (228, 't25-1', 25, 'A', 'B', 'abandoned', 1, '2026-05-23T07:33:40.028943+00:00')")  # played a set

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


def test_the_same_ids_on_another_database_are_left_alone(conn):
    """Ids are local: a match 229 created at another moment is someone's real match."""
    from wyniki.database.entrants import delete_junk_matches

    _tournament(conn, 25)
    conn.execute("INSERT INTO matches (id, court_id, tournament_id, player1_name, player2_name, status, created_at) "
                 "VALUES (229, 't25-1', 25, 'A', 'B', 'abandoned', '2027-03-01T10:00:00+00:00')")
    assert delete_junk_matches(conn.cursor()) == "none"


def test_duplicates_merge_only_within_one_category(conn):
    from wyniki.database.entrants import fill_entrants

    tid = _tournament(conn)
    b1 = _player(conn, tid, "Adam Kowalski", category="B1")
    b3 = _player(conn, tid, "Adam Kowalski", category="B3")
    b3_again = _player(conn, tid, "Kowalski Adam", category="B3")  # a second import, other word order
    blank = _player(conn, tid, "Adam Kowalski", category="")  # which of the two? stays its own
    fill_entrants(conn.cursor())

    entrant = {pid: _entrant_of_player_or_shared(conn, pid) for pid in (b1, b3, b3_again, blank)}
    assert entrant[b3] == entrant[b3_again]
    assert len({entrant[b1], entrant[b3], entrant[blank]}) == 3


def test_a_row_without_category_joins_the_only_category(conn):
    from wyniki.database.entrants import fill_entrants

    tid = _tournament(conn)
    with_category = _player(conn, tid, "Ewa Łyś", category="B2")
    without = _player(conn, tid, "ewa lys", category="")
    mid = _match(conn, tid, "Ewa Łyś", "x")
    fill_entrants(conn.cursor())

    assert conn.execute("SELECT COUNT(*) FROM entrants WHERE tournament_id = ?", (tid,)).fetchone()[0] == 1
    assert conn.execute("SELECT player_id FROM entrants WHERE tournament_id = ?", (tid,)).fetchone()[0] == with_category
    assert without != with_category
    assert conn.execute("SELECT entrant1_id FROM matches WHERE id = ?", (mid,)).fetchone()[0] == _entrant_of_player(conn, with_category)


def _entrant_of_player_or_shared(conn, player_id):
    """The entrant a player row belongs to: its own, or the one of the row it was merged into."""
    own = conn.execute("SELECT id FROM entrants WHERE player_id = ?", (player_id,)).fetchone()
    if own:
        return own[0]
    name, category, tid = conn.execute("SELECT name, category, tournament_id FROM players WHERE id = ?", (player_id,)).fetchone()
    rows = conn.execute(
        "SELECT e.id FROM entrants e JOIN players p ON p.id = e.player_id WHERE e.tournament_id = ? AND p.category = ?",
        (tid, category)).fetchall()
    return rows[0][0] if len(rows) == 1 else None


def test_a_pair_played_without_a_team_becomes_one_under_its_doubles_category(conn):
    from wyniki.database.entrant_pairs import create_pair_entrants
    from wyniki.database.entrants import fill_entrants, unresolved_sides

    tid = _tournament(conn)
    a, b = _player(conn, tid, "Jan Nowak", "B3"), _player(conn, tid, "Piotr Lis", "B4")
    c, d = _player(conn, tid, "Ola Mak", "B1"), _player(conn, tid, "Ewa Lis", "B1")
    final = conn.execute(
        "INSERT INTO matches (court_id, tournament_id, player1_name, player2_name, winner_name, phase, status) "
        "VALUES ('c1', ?, 'Jan Nowak / Piotr Lis', 'Ola Mak / Ewa Lis', 'Piotr Lis / Jan Nowak', "
        "'B3/B4 Men Doubles — Finał', 'finished')", (tid,)).lastrowid
    plan = conn.execute(
        "INSERT INTO tournament_schedule (tournament_id, day_date, player1_name, player2_name, phase) "
        "VALUES (?, '2026-01-02', 'Piotr Lis / Jan Nowak', 'Ola Mak / Ewa Lis', 'Pucharowa')", (tid,)).lastrowid
    conn.execute(
        "INSERT INTO bracket_knockout (tournament_id, phase, player1_name, player2_name) "
        "VALUES (?, 'B4 - B3 MEN DOUBLES — Finał', 'Jan Nowak / Piotr Lis', 'Ola Mak / Ewa Lis')", (tid,))
    fill_entrants(conn.cursor())
    assert len(unresolved_sides(conn.cursor(), tid)) == 7

    create_pair_entrants(conn.cursor())

    category = conn.execute("SELECT id, label, is_doubles FROM tournament_categories WHERE tournament_id = ?", (tid,)).fetchall()
    assert [(label, doubles) for _id, label, doubles in category] == [("B3/B4 Men Doubles", 1)], "one category, two spellings"
    team = conn.execute("SELECT e.id FROM entrants e JOIN tournament_teams t ON t.id = e.team_id "
                        "WHERE t.pair_key = ?", (f"{min(a, b)}:{max(a, b)}",)).fetchone()[0]
    other = conn.execute("SELECT e.id FROM entrants e JOIN tournament_teams t ON t.id = e.team_id "
                         "WHERE t.pair_key = ?", (f"{min(c, d)}:{max(c, d)}",)).fetchone()[0]
    assert conn.execute("SELECT entrant1_id, entrant2_id, winner_entrant_id FROM matches WHERE id = ?",
                        (final,)).fetchone() == (team, other, team)
    assert conn.execute("SELECT entrant1_id FROM tournament_schedule WHERE id = ?", (plan,)).fetchone()[0] == team, \
        "a plan row labelled only 'Pucharowa' takes the pair's category from its other matches"
    assert unresolved_sides(conn.cursor(), tid) == []


def test_a_pair_with_an_unknown_half_stays_listed(conn):
    from wyniki.database.entrant_pairs import create_pair_entrants
    from wyniki.database.entrants import fill_entrants, unresolved_sides

    tid = _tournament(conn)
    _player(conn, tid, "Jan Nowak")
    conn.execute("INSERT INTO matches (court_id, tournament_id, player1_name, player2_name, phase, status) "
                 "VALUES ('c1', ?, 'Jan Nowak / Nobody Known', 'x', 'B1 Men Doubles — Finał', 'finished')", (tid,))
    fill_entrants(conn.cursor())
    assert create_pair_entrants(conn.cursor()) == "teams 0, doubles categories 0, sides 0"
    assert ("matches", "player1_name") in {(i["table"], i["column"]) for i in unresolved_sides(conn.cursor(), tid)}


def test_the_manual_list_touches_only_rows_holding_the_exact_text(conn):
    from wyniki.database.entrant_pairs import resolve_manual_sides

    assert resolve_manual_sides(conn.cursor()) == "none", "no such tournament here"
    conn.execute("INSERT INTO tournaments (id, name, start_date, end_date) VALUES (31, 'W', '2026-08-25', '2026-08-29')")
    conn.execute("INSERT INTO players (id, tournament_id, name) VALUES (565, 31, 'P')")
    conn.execute("INSERT INTO entrants (tournament_id, player_id, display_name) VALUES (31, 565, 'P')")
    conn.execute("INSERT INTO tournament_schedule (id, tournament_id, day_date, player2_name) VALUES (1094, 31, 'd', 'Someone else')")
    assert resolve_manual_sides(conn.cursor()) == "resolved 0 of 3", "a different name in that row is left alone"
def test_the_grouped_row_is_kept_even_without_a_category(conn):
    from wyniki.database.entrants import fill_entrants

    tid = _tournament(conn)
    category = conn.execute("INSERT INTO tournament_categories (tournament_id, label) VALUES (?, 'B2 Women')", (tid,)).lastrowid
    _player(conn, tid, "Ewa Lis", category="B2")
    blank = _player(conn, tid, "Ewa Lis", category="")
    group = conn.execute("INSERT INTO bracket_groups (tournament_id, name, tournament_category_id) VALUES (?, 'A', ?)",
                         (tid, category)).lastrowid
    conn.execute("INSERT INTO bracket_group_players (group_id, player_id, player_name) VALUES (?, ?, 'Ewa Lis')", (group, blank))
    fill_entrants(conn.cursor())

    assert conn.execute("SELECT player_id, category_id FROM entrants WHERE tournament_id = ?", (tid,)).fetchall() == [(blank, category)]


def test_a_pair_reuses_a_category_of_that_name_and_gets_a_start_number(conn):
    from wyniki.database.entrant_pairs import create_pair_entrants
    from wyniki.database.entrants import fill_entrants

    tid = _tournament(conn)
    existing = conn.execute("INSERT INTO tournament_categories (tournament_id, label, is_doubles) "
                            "VALUES (?, 'B1 Men Doubles', 0)", (tid,)).lastrowid  # not flagged
    _player(conn, tid, "Jan Nowak", "B1")
    _player(conn, tid, "Adam Lis", "B1")
    conn.execute("INSERT INTO matches (court_id, tournament_id, player1_name, player2_name, phase, status) "
                 "VALUES ('c1', ?, 'Jan Nowak / Adam Lis', 'x', 'B1 Men Doubles — Finał', 'finished')", (tid,))
    fill_entrants(conn.cursor())

    assert create_pair_entrants(conn.cursor()) == "teams 1, doubles categories 0, sides 1"
    team = conn.execute("SELECT id, category_id FROM tournament_teams WHERE tournament_id = ?", (tid,)).fetchone()
    assert team[1] == existing
    assert conn.execute("SELECT is_doubles FROM tournament_categories WHERE id = ?", (existing,)).fetchone()[0] == 1
    assert conn.execute("SELECT start_number FROM category_start_numbers WHERE kind = 'team' AND competitor_id = ?",
                        (team[0],)).fetchone()[0] == 1


def test_the_app_start_leaves_the_entrants_table_to_the_migration(tmp_path, monkeypatch):
    """create_all() runs before the migrations; a mapped entrants table would lose its keys."""
    db_path = tmp_path / "app-start.sqlite3"
    monkeypatch.setenv("DATABASE_PATH", str(db_path))
    from wyniki.config import settings

    settings.database_path = str(db_path)
    from app import create_app

    create_app()
    connection = sqlite3.connect(str(db_path))
    try:
        ddl = connection.execute("SELECT sql FROM sqlite_master WHERE name = 'entrants'").fetchone()[0]
        keys = {(row[2], row[3], row[6]) for row in connection.execute("PRAGMA foreign_key_list(entrants)")}
        match_keys = {(row[2], row[3], row[6]) for row in connection.execute("PRAGMA foreign_key_list(matches)")}
    finally:
        connection.close()
    assert "CHECK" in ddl
    assert ("tournament_teams", "team_id", "CASCADE") in keys
    assert ("players", "player_id", "CASCADE") in keys
    assert ("entrants", "entrant1_id", "SET NULL") in match_keys
