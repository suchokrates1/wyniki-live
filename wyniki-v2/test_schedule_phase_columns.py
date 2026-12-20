"""The plan tells two rows apart by category, draw and round, not by how the label is spelled."""
from __future__ import annotations

import sqlite3

import pytest


@pytest.fixture()
def conn(tmp_path, monkeypatch):
    db_path = tmp_path / "schedule-columns.sqlite3"
    monkeypatch.setenv("DATABASE_PATH", str(db_path))
    from wyniki.config import settings

    settings.database_path = str(db_path)
    from wyniki import database

    database.init_db()
    connection = sqlite3.connect(str(db_path))
    connection.execute(
        "INSERT INTO tournaments (id, name, start_date, end_date) VALUES (50, 'Cup', '2026-01-01', '2026-01-02')"
    )
    connection.execute("INSERT INTO tournament_categories (tournament_id, label) VALUES (50, 'B1 Men')")
    connection.commit()
    yield connection
    connection.close()


def _rows(conn) -> list[tuple]:
    return conn.execute(
        "SELECT phase, stage, round, draw FROM tournament_schedule ORDER BY id"
    ).fetchall()


def test_two_spellings_of_the_same_final_are_one_row(conn):
    for phase in ("B1 Men — Finał", "B1 Men — Final"):
        conn.execute(
            "INSERT INTO tournament_schedule (tournament_id, day_date, phase, player1_name, player2_name) "
            "VALUES (50, '2026-01-01', ?, 'Ada One', 'Bea Two')",
            (phase,),
        )
    conn.commit()
    from wyniki.database.connection import db_conn
    from wyniki.database.schedule_prune import _prune_duplicate_schedule_entries

    with db_conn() as writing:
        deleted = _prune_duplicate_schedule_entries(writing.cursor(), 50)
        writing.commit()
    assert deleted == 1
    assert len(_rows(conn)) == 1


def test_two_groups_finals_stay_two_matches(conn):
    for phase in ("B1 Men — Grupa A — Finał", "B1 Men — Grupa B — Finał"):
        conn.execute(
            "INSERT INTO tournament_schedule (tournament_id, day_date, phase, player1_name, player2_name) "
            "VALUES (50, '2026-01-01', ?, 'Ada One', 'Bea Two')",
            (phase,),
        )
    conn.commit()
    from wyniki.database.connection import db_conn
    from wyniki.database.schedule_prune import _prune_duplicate_schedule_entries

    with db_conn() as writing:
        deleted = _prune_duplicate_schedule_entries(writing.cursor(), 50)
        writing.commit()
    assert deleted == 0
    assert len(_rows(conn)) == 2


def test_two_spellings_of_one_groups_final_are_one_row(conn):
    for phase in ("B1 Men — Grupa A — Finał", "B1 Men — Grupa A — Final"):
        conn.execute(
            "INSERT INTO tournament_schedule (tournament_id, day_date, phase, player1_name, player2_name) "
            "VALUES (50, '2026-01-01', ?, 'Ada One', 'Bea Two')",
            (phase,),
        )
    conn.commit()
    from wyniki.database.connection import db_conn
    from wyniki.database.schedule_prune import _prune_duplicate_schedule_entries

    with db_conn() as writing:
        deleted = _prune_duplicate_schedule_entries(writing.cursor(), 50)
        writing.commit()
    assert deleted == 1
    assert len(_rows(conn)) == 1


def test_a_consolation_final_is_not_the_main_final(conn):
    for phase in ("B1 Men — Finał", "B1 Men — Consolation Finał"):
        conn.execute(
            "INSERT INTO tournament_schedule (tournament_id, day_date, phase, player1_name, player2_name) "
            "VALUES (50, '2026-01-01', ?, 'Ada One', 'Bea Two')",
            (phase,),
        )
    conn.commit()
    from wyniki.database.connection import db_conn
    from wyniki.database.schedule_prune import _prune_duplicate_schedule_entries

    with db_conn() as writing:
        deleted = _prune_duplicate_schedule_entries(writing.cursor(), 50)
        writing.commit()
    assert deleted == 0
    assert len(_rows(conn)) == 2


def test_a_coded_draft_repeats_an_unlabeled_completed_row(conn):
    category_id = conn.execute(
        "INSERT INTO tournament_categories (tournament_id, label) VALUES (50, 'B2 Women')"
    ).lastrowid
    group_id = conn.execute(
        "INSERT INTO bracket_groups (tournament_id, name, tournament_category_id) VALUES (50, 'B2 Women', ?)",
        (category_id,),
    ).lastrowid
    conn.execute(
        "INSERT INTO tournament_schedule (tournament_id, day_date, phase, player1_name, player2_name, "
        "court_id, scheduled_time, status) VALUES (50, '2026-01-01', 'Grupowa', 'Ada One', 'Bea Two', 'c1', '09:30', 'completed')"
    )
    conn.execute(
        "INSERT INTO tournament_schedule (tournament_id, day_date, phase, player1_name, player2_name, bracket_group_id) "
        "VALUES (50, '2026-01-01', 'Grupowa', 'Ada One', 'Bea Two', ?)",
        (group_id,),
    )
    conn.commit()
    from wyniki.database.connection import db_conn
    from wyniki.database.schedule_prune import _prune_duplicate_schedule_entries

    with db_conn() as writing:
        deleted = _prune_duplicate_schedule_entries(writing.cursor(), 50)
        writing.commit()
    assert deleted == 1
    assert len(_rows(conn)) == 1


def test_the_same_word_in_two_categories_is_two_matches(conn):
    for label in ("B3 Men", "B4 Men"):
        category_id = conn.execute(
            "INSERT INTO tournament_categories (tournament_id, label) VALUES (50, ?)", (label,)
        ).lastrowid
        group_id = conn.execute(
            "INSERT INTO bracket_groups (tournament_id, name, tournament_category_id) VALUES (50, ?, ?)",
            (label, category_id),
        ).lastrowid
        conn.execute(
            "INSERT INTO tournament_schedule (tournament_id, day_date, phase, player1_name, player2_name, bracket_group_id) "
            "VALUES (50, '2026-01-01', 'Grupowa', 'Ada One', 'Bea Two', ?)",
            (group_id,),
        )
    conn.commit()
    from wyniki.database.connection import db_conn
    from wyniki.database.schedule_prune import _prune_duplicate_schedule_entries

    with db_conn() as writing:
        deleted = _prune_duplicate_schedule_entries(writing.cursor(), 50)
        writing.commit()
    assert deleted == 0
    assert len(_rows(conn)) == 2
