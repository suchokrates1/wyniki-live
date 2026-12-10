"""Linking a match to its plan row by entrant id, names only where a row has no ids."""
from __future__ import annotations

import sqlite3

import pytest


@pytest.fixture()
def conn(tmp_path, monkeypatch):
    db_path = tmp_path / "entrant-schedule.sqlite3"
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


def _entrant(conn, name):
    pid = conn.execute("INSERT INTO players (tournament_id, name, category) VALUES (50, ?, 'B2')", (name,)).lastrowid
    return conn.execute("SELECT id FROM entrants WHERE player_id = ?", (pid,)).fetchone()[0]


def _plan(conn, p1, p2):
    return conn.execute("INSERT INTO tournament_schedule (tournament_id, day_date, phase, player1_name, player2_name) "
                        "VALUES (50, '2026-01-01', 'B2 — Finał', ?, ?)", (p1, p2)).lastrowid


def _match(conn, p1, p2, **ids):
    columns = ["court_id", "tournament_id", "phase", "status", "player1_name", "player2_name", *ids]
    values = ["c1", 50, "B2 — Finał", "in_progress", p1, p2, *ids.values()]
    return conn.execute(f"INSERT INTO matches ({', '.join(columns)}) VALUES ({', '.join('?' * len(values))})", values).lastrowid


def _link(mid, p1, p2):
    from wyniki.database.schedule import link_schedule_to_match

    return link_schedule_to_match(50, mid, player1_name=p1, player2_name=p2, phase="B2 — Finał", status="in_progress")


def test_a_match_spelt_otherwise_finds_its_plan_row_by_id(conn, monkeypatch):
    from wyniki.database import entrant_reads

    logged = []
    monkeypatch.setattr(entrant_reads, "mismatch", lambda area, **fields: logged.append(area))
    jan, adam = _entrant(conn, "Jan Nowak"), _entrant(conn, "Adam Lis")
    plan = _plan(conn, "Jan Nowak", "Adam Lis")
    mid = _match(conn, "A. Lis", "J. Nowak", entrant1_id=adam, entrant2_id=jan)

    assert _link(mid, "A. Lis", "J. Nowak")["id"] == plan
    assert conn.execute("SELECT match_id FROM tournament_schedule WHERE id = ?", (plan,)).fetchone()[0] == mid
    assert logged == ["schedule_link"]


def test_the_plan_row_of_another_pair_with_the_same_names_is_not_taken(conn):
    jan, adam = _entrant(conn, "Jan Nowak"), _entrant(conn, "Adam Lis")
    other = _entrant(conn, "Ola Mak")
    plan = _plan(conn, "Jan Nowak", "Adam Lis")
    # names say Jan against Adam, the ids say the match is Jan against Ola
    mid = _match(conn, "Jan Nowak", "Adam Lis", entrant1_id=jan, entrant2_id=other)

    assert _link(mid, "Jan Nowak", "Adam Lis") is None
    assert conn.execute("SELECT match_id FROM tournament_schedule WHERE id = ?", (plan,)).fetchone()[0] is None
    del adam


def test_a_plan_row_without_ids_is_still_found_by_name(conn):
    _entrant(conn, "Jan Nowak")
    plan = _plan(conn, "Jan Nowak", "Gość Spoza Listy")
    mid = _match(conn, "Jan Nowak", "Gość Spoza Listy")

    assert _link(mid, "Jan Nowak", "Gość Spoza Listy")["id"] == plan


def test_the_row_whose_ids_match_wins_over_a_row_matched_by_name(conn, monkeypatch):
    from wyniki.database import entrant_reads

    logged = []
    monkeypatch.setattr(entrant_reads, "mismatch", lambda area, **fields: logged.append(area))
    jan, adam = _entrant(conn, "Jan Nowak"), _entrant(conn, "Adam Lis")
    # an older row placed on a court, its ids missing; the pair's own row is unplaced
    stale = _plan(conn, "Jan Nowak", "Adam Lis")
    conn.execute("UPDATE tournament_schedule SET entrant1_id = NULL, court_id = 'c1', scheduled_time = '10:00' WHERE id = ?", (stale,))
    own = _plan(conn, "Jan Nowak", "Adam Lis")
    mid = _match(conn, "Jan Nowak", "Adam Lis", entrant1_id=jan, entrant2_id=adam)

    assert _link(mid, "Jan Nowak", "Adam Lis")["id"] == own
    assert logged == ["schedule_link"], "the names alone would have taken the placed row"
