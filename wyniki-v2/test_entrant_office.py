"""The office reads groups and existing results by entrant id, names only where ids are missing."""
from __future__ import annotations

import sqlite3

import pytest


@pytest.fixture()
def conn(tmp_path, monkeypatch):
    db_path = tmp_path / "entrant-office.sqlite3"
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


@pytest.fixture()
def logged(monkeypatch):
    from wyniki.database import entrant_office

    seen: list[str] = []
    monkeypatch.setattr(entrant_office, "mismatch", lambda area, **fields: seen.append(area))
    return seen


def _group(conn, name, *players):
    group = conn.execute("INSERT INTO bracket_groups (tournament_id, name) VALUES (50, ?)", (name,)).lastrowid
    ids = []
    for player in players:
        pid = conn.execute("INSERT INTO players (tournament_id, name, category) VALUES (50, ?, 'B2')", (player,)).lastrowid
        conn.execute("INSERT INTO bracket_group_players (group_id, player_id, player_name) VALUES (?, ?, ?)", (group, pid, player))
        ids.append(conn.execute("SELECT id FROM entrants WHERE player_id = ?", (pid,)).fetchone()[0])
    return group, ids


def _match(conn, p1, p2, status="finished", group=None, **ids):
    columns = ["court_id", "tournament_id", "phase", "status", "player1_name", "player2_name", "bracket_group_id", *ids]
    values = ["c1", 50, "Grupowa", status, p1, p2, group, *ids.values()]
    return conn.execute(f"INSERT INTO matches ({', '.join(columns)}) VALUES ({', '.join('?' * len(values))})", values).lastrowid


def _index():
    from wyniki.database.brackets import fetch_bracket_groups
    from wyniki.database.entrant_office import office_groups

    return office_groups(50, fetch_bracket_groups(50))


def test_a_match_spelt_otherwise_is_placed_in_its_group_by_id(conn, logged):
    group, (jan, adam) = _group(conn, "A", "Jan Nowak", "Adam Lis")
    _group(conn, "B", "Ola Mak", "Ewa Lis")
    mid = _match(conn, "J. Nowak", "A. Lis", entrant1_id=jan, entrant2_id=adam)

    assert _index().group_of("J. Nowak", "A. Lis", mid) == group
    assert logged == ["office_group"]


def test_the_same_group_either_way_logs_nothing(conn, logged):
    group, _ = _group(conn, "A", "Jan Nowak", "Adam Lis")
    mid = _match(conn, "Adam Lis", "Jan Nowak")

    assert _index().group_of("Adam Lis", "Jan Nowak", mid) == group
    assert _index().group_of("Adam Lis", "Jan Nowak") == group, "without a match id: names, as before"
    assert logged == []


def test_a_result_spelt_otherwise_still_blocks_a_second_entry(conn, logged):
    from wyniki.database.entrant_office import finished_group_pair

    group, (jan, adam) = _group(conn, "A", "Jan Nowak", "Adam Lis")
    mid = _match(conn, "J. Nowak", "A. Lis", group=group, entrant1_id=jan, entrant2_id=adam)

    assert finished_group_pair(50, "Grupowa", group, "Jan Nowak", "Adam Lis", None) == mid
    assert logged == ["office_duplicate"]


def test_a_member_without_an_id_keeps_the_name_answer(conn, logged):
    from wyniki.database.entrant_office import finished_group_pair

    group, _ = _group(conn, "A", "Jan Nowak", "Adam Lis")
    conn.execute("UPDATE bracket_group_players SET entrant_id = NULL WHERE player_name = 'Adam Lis'")

    assert finished_group_pair(50, "Grupowa", group, "Jan Nowak", "Adam Lis", 77) == 77
    assert logged == []


def test_an_unknown_member_elsewhere_does_not_pull_a_match_into_a_group(conn, logged):
    # namesakes of both players share group B, which also has a member without an id
    group_b, _ = _group(conn, "B", "Jan Nowak", "Adam Lis", "Ola Mak")
    conn.execute("UPDATE bracket_group_players SET entrant_id = NULL WHERE group_id = ? AND player_name = 'Ola Mak'",
                 (group_b,))
    _, (jan,) = _group(conn, "A", "Jan Nowak")
    _, (adam,) = _group(conn, "C", "Adam Lis")
    mid = _match(conn, "Jan Nowak", "Adam Lis", entrant1_id=jan, entrant2_id=adam)

    assert _index().group_of("Jan Nowak", "Adam Lis", mid) is None, "the ids know both sides: no shared group"
    assert logged == ["office_group"]


def test_an_archive_row_linked_to_a_reused_match_keeps_its_names(conn, logged):
    group_a, (jan, adam) = _group(conn, "A", "Jan Nowak", "Adam Lis")
    _, (ola, ewa) = _group(conn, "B", "Ola Mak", "Ewa Kot")
    # the court's match row now holds another pair; the archive row still names Jan and Adam
    reused = _match(conn, "Ola Mak", "Ewa Kot", entrant1_id=ola, entrant2_id=ewa)

    assert _index().group_of("Jan Nowak", "Adam Lis", reused) == group_a
    assert logged == []


def test_a_named_result_without_ids_still_blocks_a_second_one(conn, logged):
    from wyniki.database.entrant_office import finished_group_pair

    group, _ = _group(conn, "A", "Jan Nowak", "Adam Lis")
    earlier = _match(conn, "Jan Nowak", "Adam Lis", group=group)
    conn.execute("UPDATE matches SET entrant1_id = NULL, entrant2_id = NULL WHERE id = ?", (earlier,))

    assert finished_group_pair(50, "Grupowa", group, "Jan Nowak", "Adam Lis", earlier) == earlier
    assert logged == []


def test_a_pair_saved_with_its_partners_reversed_is_grouped_by_its_ids(conn, logged):
    from wyniki.database.entrant_office import OfficeGroups

    index = OfficeGroups(by_entrant={1: {7}, 2: {7}}, sides={9: (1, 2, "Ada Nowak / Ola Kot", "Ewa Lis / Iza Bak")})
    assert index.group_of("Ola Kot / Ada Nowak", "Iza Bak / Ewa Lis", 9) == 7
