"""The group table by entrant id: matches found by who played, named as the group names them."""
from __future__ import annotations

import sqlite3

import pytest


@pytest.fixture()
def conn(tmp_path, monkeypatch):
    db_path = tmp_path / "entrant-groups.sqlite3"
    monkeypatch.setenv("DATABASE_PATH", str(db_path))
    from wyniki.config import settings

    settings.database_path = str(db_path)
    from wyniki import database

    database.init_db()
    connection = sqlite3.connect(str(db_path), isolation_level=None)
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("INSERT INTO tournaments (id, name, start_date, end_date) VALUES (50, 'Cup', '2026-01-01', '2026-01-02')")
    yield connection
    connection.close()


def _group(conn, *names):
    group = conn.execute("INSERT INTO bracket_groups (tournament_id, name) VALUES (50, 'A')").lastrowid
    ids = []
    for name in names:
        pid = conn.execute("INSERT INTO players (tournament_id, name, category) VALUES (50, ?, 'B2')", (name,)).lastrowid
        conn.execute("INSERT INTO bracket_group_players (group_id, player_id, player_name) VALUES (?, ?, ?)", (group, pid, name))
        ids.append(conn.execute("SELECT id FROM entrants WHERE player_id = ?", (pid,)).fetchone()[0])
    return group, ids


def _played(conn, p1, p2, winner, sets=(2, 0), **ids):
    columns = ["court_id", "tournament_id", "phase", "status", "player1_name", "player2_name", "winner_name",
               "player1_sets", "player2_sets", *ids]
    values = ["c1", 50, "Grupowa", "finished", p1, p2, winner, *sets, *ids.values()]
    return conn.execute(f"INSERT INTO matches ({', '.join(columns)}) VALUES ({', '.join('?' * len(values))})", values).lastrowid


def _table(group_id):
    from wyniki.database.brackets import get_full_bracket

    group = next(g for g in get_full_bracket(50)["groups"] if g["id"] == group_id)
    return [(row["name"], row["wins"], row["played"]) for row in group["standings"]]


def test_a_match_spelt_otherwise_counts_for_the_right_players(conn, monkeypatch):
    from wyniki.database import entrant_reads

    logged = []
    monkeypatch.setattr(entrant_reads, "mismatch", lambda area, **fields: logged.append((area, fields)))
    group, (jan, ola, adam) = _group(conn, "Jan Nowak", "Ola Nowak", "Adam Lis")
    # the surname match cannot tell the two Nowaks apart; the ids can
    _played(conn, "J. Nowak", "Adam Lis", "J. Nowak", entrant1_id=jan, entrant2_id=adam, winner_entrant_id=jan)
    _played(conn, "Ola Nowak", "Adam Lis", "Adam Lis", (0, 2))

    assert _table(group) == [("Jan Nowak", 1, 1), ("Adam Lis", 1, 2), ("Ola Nowak", 0, 1)]
    assert logged and logged[0][0] == "group_matches"
    del ola


def test_the_same_matches_either_way_log_nothing(conn, monkeypatch):
    from wyniki.database import entrant_reads

    logged = []
    monkeypatch.setattr(entrant_reads, "mismatch", lambda area, **fields: logged.append(area))
    group, _ = _group(conn, "Jan Nowak", "Adam Lis")
    _played(conn, "Adam Lis", "Jan Nowak", "Jan Nowak", (0, 2))

    assert _table(group) == [("Jan Nowak", 1, 1), ("Adam Lis", 0, 1)]
    assert logged == []


def test_a_member_without_an_id_keeps_the_names(conn):
    group, (jan, adam) = _group(conn, "Jan Nowak", "Adam Lis")
    conn.execute("UPDATE bracket_group_players SET entrant_id = NULL WHERE player_name = 'Adam Lis'")
    _played(conn, "Jan Nowak", "Adam Lis", "Adam Lis", (0, 2))

    assert _table(group) == [("Adam Lis", 1, 1), ("Jan Nowak", 0, 1)]
    del jan, adam


def test_a_match_with_a_side_the_ids_cannot_judge_still_counts(conn, monkeypatch):
    from wyniki.database import entrant_reads

    logged = []
    monkeypatch.setattr(entrant_reads, "mismatch", lambda area, **fields: logged.append(area))
    group, _ = _group(conn, "Jan Nowak", "Adam Lis")
    mid = _played(conn, "Jan Nowak", "Adam Lis", "Adam Lis", (0, 2))
    conn.execute("UPDATE matches SET entrant2_id = NULL WHERE id = ?", (mid,))

    assert _table(group) == [("Adam Lis", 1, 1), ("Jan Nowak", 0, 1)]
    assert logged == []
