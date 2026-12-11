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
    ("B3/B4 Men Doubles — Finał", "final"),
    ("B2 Mężczyźni o 5. miejsce", "fifth_place"),
    ("B1 — 5–8 Runda 2", None),
    ("B1 — 1/32 finału", None),
])
def test_the_kind_of_a_round_is_read_from_its_columns(conn, label, kind):
    from wyniki.database.phase_columns import refresh_phase_codes, round_kind

    conn.row_factory = sqlite3.Row
    row_id = conn.execute(
        "INSERT INTO bracket_knockout (tournament_id, phase, position) VALUES (50, ?, 1)",
        (label,),
    ).lastrowid
    cursor = conn.cursor()
    refresh_phase_codes(cursor, ("bracket_knockout",))
    row = cursor.execute(
        "SELECT stage, draw, round, category_id FROM bracket_knockout WHERE id = ?",
        (row_id,),
    ).fetchone()
    assert round_kind(row) == kind


def test_r64_is_not_the_final_and_a_slash_in_the_category_still_names_it(conn):
    from wyniki.database.phase_columns import label_partition, refresh_phase_codes, round_kind, row_is_round

    conn.row_factory = sqlite3.Row
    doubles = conn.execute(
        "INSERT INTO tournament_categories (tournament_id, label) VALUES (50, 'B3/B4 Men Doubles')"
    ).lastrowid
    conn.execute("INSERT INTO tournament_categories (tournament_id, label) VALUES (50, 'B2 Mężczyźni')")
    final = conn.execute(
        "INSERT INTO bracket_knockout (tournament_id, phase, position) VALUES (50, 'B3/B4 Men Doubles — Finał', 1)"
    ).lastrowid
    early = conn.execute(
        "INSERT INTO bracket_knockout (tournament_id, phase, position) VALUES (50, 'B3/B4 Men Doubles — 1/32 finału', 1)"
    ).lastrowid
    fifth = conn.execute(
        "INSERT INTO bracket_knockout (tournament_id, phase, position) VALUES (50, 'B2 Mężczyźni o 5. miejsce', 1)"
    ).lastrowid
    places = conn.execute(
        "INSERT INTO bracket_knockout (tournament_id, phase, position) VALUES (50, 'B1 — 5–8 Runda 2', 1)"
    ).lastrowid
    cursor = conn.cursor()
    refresh_phase_codes(cursor, ("bracket_knockout",))
    rows = {
        row["id"]: row
        for row in cursor.execute("SELECT id, phase, stage, draw, round, category_id FROM bracket_knockout")
    }
    assert rows[final]["category_id"] == doubles
    assert round_kind(rows[final]) == "final"
    assert rows[early]["round"] == "R64"
    assert round_kind(rows[early]) is None
    partition = label_partition(rows[final])
    assert row_is_round(rows[final], "final", doubles, "main", partition)
    assert not row_is_round(rows[early], "final", doubles, "main", partition)
    assert round_kind(rows[fifth]) == "fifth_place"
    assert rows[places]["draw"] == "P5_8" and rows[places]["round"] == "RD2"
    assert round_kind(rows[places]) is None


def test_a_consolation_semifinal_fills_its_own_final(conn):
    from wyniki.database.brackets import _advance_to_next_round, _coded_knockout_slot
    from wyniki.database.connection import db_conn

    conn.execute("INSERT INTO tournament_categories (tournament_id, label) VALUES (50, 'B1')")
    conn.execute(
        "INSERT INTO bracket_knockout (tournament_id, phase, position) VALUES (50, 'B1 — Finał', 1)"
    )
    conn.execute(
        "INSERT INTO bracket_knockout (tournament_id, phase, position) VALUES (50, 'B1 — Consolation Finał', 1)"
    )
    semi = conn.execute(
        "INSERT INTO bracket_knockout (tournament_id, phase, position, player1_name, player2_name) "
        "VALUES (50, 'B1 — Consolation Półfinał', 1, 'Ada Kol', 'Ewa Lis')"
    ).lastrowid
    conn.commit()
    with db_conn() as database:
        cursor = database.cursor()
        source = _coded_knockout_slot(cursor, 50, semi)
        _advance_to_next_round(cursor, 50, source, 1, "Ewa Lis", "Ada Kol")
        database.commit()
    main = conn.execute("SELECT player1_name FROM bracket_knockout WHERE phase = 'B1 — Finał'").fetchone()[0]
    own = conn.execute(
        "SELECT player1_name FROM bracket_knockout WHERE phase = 'B1 — Consolation Finał'"
    ).fetchone()[0]
    assert main is None
    assert own == "Ewa Lis"


def test_a_group_semifinal_fills_its_own_groups_final(conn):
    from wyniki.database.brackets import _advance_to_next_round, _coded_knockout_slot
    from wyniki.database.connection import db_conn

    conn.execute("INSERT INTO tournament_categories (tournament_id, label) VALUES (50, 'B1 Men')")
    conn.execute(
        "INSERT INTO bracket_knockout (tournament_id, phase, position) VALUES (50, 'B1 Men — Grupa A — Finał', 1)"
    )
    conn.execute(
        "INSERT INTO bracket_knockout (tournament_id, phase, position) VALUES (50, 'B1 Men — Grupa B — Finał', 1)"
    )
    semi = conn.execute(
        "INSERT INTO bracket_knockout (tournament_id, phase, position, player1_name, player2_name) "
        "VALUES (50, 'B1 Men — Grupa A — Półfinał', 1, 'Ada Kol', 'Ewa Lis')"
    ).lastrowid
    conn.commit()
    with db_conn() as database:
        cursor = database.cursor()
        source = _coded_knockout_slot(cursor, 50, semi)
        _advance_to_next_round(cursor, 50, source, 1, "Ewa Lis", "Ada Kol")
        database.commit()
    own = conn.execute(
        "SELECT player1_name FROM bracket_knockout WHERE phase = 'B1 Men — Grupa A — Finał'"
    ).fetchone()[0]
    other = conn.execute(
        "SELECT player1_name FROM bracket_knockout WHERE phase = 'B1 Men — Grupa B — Finał'"
    ).fetchone()[0]
    assert own == "Ewa Lis"
    assert other is None


def test_public_reads_carry_the_phase_codes(conn):
    from wyniki.database.brackets import get_full_bracket
    from wyniki.database.court_history import fetch_court_history
    from wyniki.database.phase_columns import fill_phase_columns
    from wyniki.services.phase_codes import phase_fields

    conn.execute(
        "INSERT INTO matches (court_id, player1_name, player2_name, tournament_id, phase, status) "
        "VALUES ('c1', 'Ada Kol', 'Ewa Lis', 50, 'B1 Men — Runda 2', 'finished')"
    )
    match_id = conn.execute("SELECT id FROM matches").fetchone()[0]
    conn.execute(
        "INSERT INTO bracket_knockout (tournament_id, phase, position, player1_name, player2_name) "
        "VALUES (50, 'B1 Men — Finał', 1, 'Ada Kol', 'Ewa Lis')"
    )
    conn.execute(
        "INSERT INTO match_history (kort_id, ended_ts, duration_seconds, player_a, player_b, phase, match_id, tournament_id) "
        "VALUES ('c1', '2026-01-01T12:00:00', 0, 'Ada Kol', 'Ewa Lis', 'Runda 2', ?, 50)",
        (match_id,),
    )
    fill_phase_columns(conn.cursor())
    conn.commit()

    slot = get_full_bracket(50)["knockout"]["B1 Men — Finał"][0]
    assert (slot["stage"], slot["draw"], slot["round"]) == ("knockout", "main", "F")
    history = fetch_court_history(tournament_id=50)
    assert (history[0]["stage"], history[0]["round"]) == ("knockout", "RD2")
    assert phase_fields("Game in 3rd") == {"stage": "knockout", "draw": "main", "round": "P3", "category_id": None}
