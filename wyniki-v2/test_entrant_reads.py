"""Reads by entrant id: the knockout finds its slot and winner by id, names only as a fallback."""
from __future__ import annotations

import sqlite3

import pytest


@pytest.fixture()
def conn(tmp_path, monkeypatch):
    db_path = tmp_path / "entrant-reads.sqlite3"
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


def _semifinal(conn):
    conn.execute("INSERT INTO bracket_knockout (tournament_id, phase, position, player1_name, player2_name) "
                 "VALUES (50, 'B2 — Finał', 1, NULL, NULL)")
    return conn.execute("INSERT INTO bracket_knockout (tournament_id, phase, position, player1_name, player2_name, winner_to) "
                        "VALUES (50, 'B2 — Półfinał', 1, 'Jan Nowak', 'Adam Lis', 'B2 — Finał|1|1')").lastrowid


def _finish(conn, p1, p2, winner, **ids):
    columns = ", ".join(["court_id", "tournament_id", "phase", "status", "player1_name", "player2_name", "winner_name", *ids])
    values = ["c1", 50, "B2 — Półfinał", "finished", p1, p2, winner, *ids.values()]
    return conn.execute(f"INSERT INTO matches ({columns}) VALUES ({', '.join('?' * len(values))})", values).lastrowid


def _final(conn):
    return conn.execute("SELECT player1_name, entrant1_id FROM bracket_knockout WHERE phase = 'B2 — Finał'").fetchone()


def test_the_slot_and_the_winner_are_found_by_id_when_the_names_differ(conn, monkeypatch):
    from wyniki.database import entrant_reads
    from wyniki.database.brackets import advance_knockout

    logged = []
    monkeypatch.setattr(entrant_reads, "mismatch", lambda area, **fields: logged.append(area))

    jan, adam = _entrant(conn, "Jan Nowak"), _entrant(conn, "Adam Lis")
    semi = _semifinal(conn)
    # the tablet sent other spellings, but the ids say who played
    mid = _finish(conn, "J. Nowak", "A. Lis", "A. Lis", entrant1_id=jan, entrant2_id=adam, winner_entrant_id=adam)

    assert advance_knockout(mid, 50) is True
    assert conn.execute("SELECT winner_name FROM bracket_knockout WHERE id = ?", (semi,)).fetchone()[0] == "Adam Lis"
    assert _final(conn) == ("Adam Lis", adam), "the bracket's own spelling moves on, with its entrant"
    assert logged == ["knockout_slot", "knockout_winner"], "both disagreements are logged"


def test_without_ids_the_names_still_find_the_slot(conn):
    from wyniki.database.brackets import advance_knockout

    _entrant(conn, "Jan Nowak")
    _entrant(conn, "Adam Lis")
    _semifinal(conn)
    mid = _finish(conn, "Adam Lis", "Jan Nowak", "Jan Nowak")
    conn.execute("UPDATE matches SET entrant1_id = NULL, entrant2_id = NULL, winner_entrant_id = NULL, "
                 "player1_name = player1_name WHERE id = ?", (mid,))

    assert advance_knockout(mid, 50) is True
    assert _final(conn)[0] == "Jan Nowak"


def test_ids_pointing_at_no_open_slot_do_not_move_anyone(conn):
    from wyniki.database.brackets import advance_knockout

    jan, adam = _entrant(conn, "Jan Nowak"), _entrant(conn, "Adam Lis")
    other = _entrant(conn, "Ola Mak")
    _semifinal(conn)
    mid = _finish(conn, "Jan Nowak", "Ola Mak", "Jan Nowak", entrant1_id=jan, entrant2_id=other, winner_entrant_id=jan)

    assert advance_knockout(mid, 50) is False
    assert _final(conn)[0] is None
    del adam


def test_ids_of_another_pair_keep_the_names_from_picking_a_slot(conn):
    from wyniki.database.brackets import advance_knockout

    jan, adam = _entrant(conn, "Jan Nowak"), _entrant(conn, "Adam Lis")
    other = _entrant(conn, "Ola Mak")
    _semifinal(conn)
    # names point at the semifinal, ids say the match was Jan against Ola
    mid = _finish(conn, "Jan Nowak", "Adam Lis", "Jan Nowak", entrant1_id=jan, entrant2_id=other, winner_entrant_id=jan)

    assert advance_knockout(mid, 50) is False
    assert _final(conn)[0] is None
    del adam


def test_a_winner_on_neither_side_moves_nobody(conn):
    from wyniki.database.brackets import advance_knockout

    jan, adam = _entrant(conn, "Jan Nowak"), _entrant(conn, "Adam Lis")
    other = _entrant(conn, "Ola Mak")
    semi = _semifinal(conn)
    mid = _finish(conn, "J. Nowak", "A. Lis", "Ola Mak", entrant1_id=jan, entrant2_id=adam, winner_entrant_id=other)

    assert advance_knockout(mid, 50) is False
    assert conn.execute("SELECT winner_name FROM bracket_knockout WHERE id = ?", (semi,)).fetchone()[0] is None
    assert _final(conn)[0] is None


def _decided_semifinal(conn):
    """Adam beat Jan in the semifinal, the tablet spelling both differently; Adam is in the final."""
    from wyniki.database.brackets import advance_knockout

    jan, adam = _entrant(conn, "Jan Nowak"), _entrant(conn, "Adam Lis")
    semi = _semifinal(conn)
    mid = _finish(conn, "J. Nowak", "A. Lis", "A. Lis", entrant1_id=jan, entrant2_id=adam, winner_entrant_id=adam)
    assert advance_knockout(mid, 50) is True
    return jan, adam, semi, mid


def test_a_correction_finds_its_slot_by_id_and_swaps_the_finalist(conn):
    from wyniki.database.brackets import correct_knockout_result, knockout_correction_blocker

    jan, _, semi, mid = _decided_semifinal(conn)
    assert knockout_correction_blocker(50, "J. Nowak", "A. Lis", "B2 — Półfinał", "J. Nowak", mid) is None
    conn.execute("UPDATE matches SET winner_name = 'J. Nowak', winner_entrant_id = ? WHERE id = ?", (jan, mid))

    assert correct_knockout_result(mid, 50, "A. Lis") is True
    assert conn.execute("SELECT winner_name FROM bracket_knockout WHERE id = ?", (semi,)).fetchone()[0] == "Jan Nowak"
    assert _final(conn) == ("Jan Nowak", jan), "the finalist is swapped, in the bracket's spelling"


def test_a_played_final_blocks_the_correction_whatever_the_spelling(conn):
    from wyniki.database.brackets import knockout_correction_blocker

    _, _, _, mid = _decided_semifinal(conn)
    conn.execute("UPDATE bracket_knockout SET player2_name = 'Ola Mak', winner_name = 'Adam Lis' WHERE phase = 'B2 — Finał'")

    assert knockout_correction_blocker(50, "J. Nowak", "A. Lis", "B2 — Półfinał", "J. Nowak", mid) == "B2 — Finał"
    assert knockout_correction_blocker(50, "J. Nowak", "A. Lis", "B2 — Półfinał", "A. Lis", mid) is None, "same winner"


def test_a_correction_decided_by_sets_alone_still_swaps_the_finalist(conn):
    from wyniki.database.brackets import correct_knockout_result

    jan, _, semi, mid = _decided_semifinal(conn)
    # the office saves the sets and no winner name: the trigger clears the winner's id
    conn.execute("UPDATE matches SET winner_name = NULL, player1_sets = 2, player2_sets = 0 WHERE id = ?", (mid,))
    assert conn.execute("SELECT winner_entrant_id FROM matches WHERE id = ?", (mid,)).fetchone()[0] is None

    assert correct_knockout_result(mid, 50, "A. Lis") is True
    assert conn.execute("SELECT winner_name FROM bracket_knockout WHERE id = ?", (semi,)).fetchone()[0] == "Jan Nowak"
    assert _final(conn) == ("Jan Nowak", jan)


def test_a_surname_names_a_single_player_but_never_a_pair():
    from wyniki.database.entrant_reads import same_side, same_sides

    assert same_side("Nowak", "Ada Nowak")
    assert not same_side("Nowak", "Ada Nowak", surname=False)
    assert same_side("ada  nowak", "Ada Nowak")
    assert not same_side("Nowak", "Ola Kot / Ada Nowak")
    assert same_side("Ada Nowak / Ola Kot", "ola kot / Ada  Nowak"), "partners in either order"
    assert same_sides("Kot", "Nowak", "Ada Nowak", "Ola Kot")
    assert not same_sides("Kot", "Nowak", "Ada Nowak", "Ewa Lis")
