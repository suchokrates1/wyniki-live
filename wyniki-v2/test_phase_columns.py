"""Stage 3.2, step 1: the phase label's codes and category in columns of their own."""
from __future__ import annotations

import sqlite3

import pytest


@pytest.fixture()
def conn(tmp_path, monkeypatch):
    db_path = tmp_path / "phase-columns.sqlite3"
    monkeypatch.setenv("DATABASE_PATH", str(db_path))
    from wyniki.config import settings

    settings.database_path = str(db_path)
    from wyniki import database

    database.init_db()
    connection = sqlite3.connect(str(db_path))
    connection.execute("INSERT INTO tournaments (id, name, start_date, end_date) VALUES (50, 'Cup', '2026-01-01', '2026-01-02')")
    yield connection
    connection.close()


def _codes(conn, table, row_id):
    return conn.execute(f"SELECT stage, draw, round, category_id FROM {table} WHERE id = ?", (row_id,)).fetchone()


def test_the_columns_are_filled_from_the_labels_and_unread_ones_are_reported(conn):
    from wyniki.database.phase_columns import fill_phase_columns

    men = conn.execute("INSERT INTO tournament_categories (tournament_id, label) VALUES (50, 'B1 Men')").lastrowid
    women = conn.execute("INSERT INTO tournament_categories (tournament_id, label) VALUES (50, 'B1 Women')").lastrowid
    group = conn.execute("INSERT INTO bracket_groups (tournament_id, name, tournament_category_id) VALUES (50, 'B1 Women', ?)",
                         (women,)).lastrowid
    final = conn.execute("INSERT INTO matches (court_id, player1_name, player2_name, tournament_id, phase) VALUES ('c1', 'A', 'B', 50, 'B1 Men — Finał')").lastrowid
    grouped = conn.execute("INSERT INTO matches (court_id, player1_name, player2_name, tournament_id, phase, bracket_group_id) VALUES ('c1', 'A', 'B', 50, 'Grupowa', ?)",
                           (group,)).lastrowid
    odd = conn.execute("INSERT INTO matches (court_id, player1_name, player2_name, tournament_id, phase) VALUES ('c1', 'A', 'B', 50, 'Mecz pokazowy')").lastrowid
    slot = conn.execute("INSERT INTO bracket_knockout (tournament_id, phase, position) "
                        "VALUES (50, 'b1 men — 06 Consolation Ćwierćfinał', 1)").lastrowid
    elsewhere = conn.execute("INSERT INTO tournament_schedule (tournament_id, day_date, phase, bracket_group_id) "
                             "VALUES (50, '2026-01-01', 'B9 Unknown — Finał', ?)", (group,)).lastrowid
    plan = conn.execute("INSERT INTO tournament_schedule (tournament_id, day_date, phase) "
                        "VALUES (50, '2026-01-01', 'B1 Men — Grupa A — o 3. miejsce')").lastrowid

    report = fill_phase_columns(conn.cursor())

    assert _codes(conn, "matches", final) == ("knockout", "main", "F", men)
    assert _codes(conn, "matches", grouped) == ("group", "main", None, women), "the category comes from the group"
    assert _codes(conn, "matches", odd) == (None, None, None, None)
    assert _codes(conn, "bracket_knockout", slot) == ("knockout", "consolation", "QF", men)
    assert _codes(conn, "tournament_schedule", plan) == ("knockout", "main", "P3", men)
    assert _codes(conn, "tournament_schedule", elsewhere) == ("knockout", "main", "F", None), "not the group's category"
    assert "matches 2/3" in report and "unread: Mecz pokazowy" in report


def test_the_migrations_are_recorded(conn):
    names = {row[0] for row in conn.execute("SELECT name FROM schema_migrations")}
    assert {"add_phase_columns", "fill_phase_columns"} <= names


def test_a_label_written_later_is_coded_on_the_next_refresh(conn):
    from wyniki.database.phase_columns import refresh_phase_codes

    men = conn.execute("INSERT INTO tournament_categories (tournament_id, label) VALUES (50, 'B1 Men')").lastrowid
    slot = conn.execute("INSERT INTO bracket_knockout (tournament_id, phase, position) VALUES (50, 'B1 Men — Półfinał', 1)").lastrowid
    assert refresh_phase_codes(conn.cursor()) == 1
    assert _codes(conn, "bracket_knockout", slot) == ("knockout", "main", "SF", men)
    assert refresh_phase_codes(conn.cursor()) == 0, "nothing changed: nothing to recode"

    conn.execute("UPDATE bracket_knockout SET phase = 'B1 Men — Finał' WHERE id = ?", (slot,))
    assert refresh_phase_codes(conn.cursor()) == 1
    assert _codes(conn, "bracket_knockout", slot) == ("knockout", "main", "F", men)

    conn.execute("UPDATE bracket_knockout SET phase = 'Mecz pokazowy' WHERE id = ?", (slot,))
    refresh_phase_codes(conn.cursor())
    assert _codes(conn, "bracket_knockout", slot) == (None, None, None, None), "unreadable: the old codes go"
    assert refresh_phase_codes(conn.cursor()) == 0, "an unreadable label is not read again and again"


def test_group_play_is_read_by_codes_including_a_match_written_after_the_migration(conn):
    from wyniki.database.phase_columns import group_stage

    rows = [
        conn.execute("INSERT INTO matches (court_id, player1_name, player2_name, tournament_id, phase) "
                     "VALUES ('c1', 'A', 'B', 50, ?)", (phase,)).lastrowid
        for phase in ("Grupowa", "Grupowa — Rewanż", "B1 — Grupa 1. miejsc", "B1 Men — Finał")
    ]
    cursor = conn.cursor()
    found = {row[0] for row in cursor.execute(f"SELECT id FROM matches WHERE {group_stage(cursor, 'matches')}")}
    assert found == set(rows[:2]), "group play and its rematches; not the place groups or the knockout"


@pytest.mark.parametrize("label,kind", [
    ("B1 Men — Półfinał", "semifinal"),
    ("B1 Men — 06 Consolation Ćwierćfinał", "quarterfinal"),
    ("B2 Men — o 3. miejsce", "third_place"),
    ("Pucharowa", "knockout"),
    ("B1 — Grupa 1. miejsc", "placement"),
    ("Grupowa", None),
    # read wrong before the parser: "B3 " looked like "3.", "Semi-Final" like a final
    ("B3 Mężczyźni Finał", "final"),
    ("B4 - B3 WOMEN DOUBLES — Semi-Final", "semifinal"),
    ("B1 — Grupa 3. miejsc", "placement"),
    ("1/8 finału", None),
])
def test_the_kind_of_a_phase_comes_from_the_parser(label, kind):
    from wyniki.database.brackets import _phase_kind

    assert _phase_kind(label) == kind
