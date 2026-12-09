"""The numbered migration registry: order, one run each, transactions, older databases."""
from __future__ import annotations

import sqlite3

import pytest

from wyniki.database.migrations import MIGRATIONS, Migration, add_column, check, migrate, pending


@pytest.fixture()
def connection(tmp_path):
    conn = sqlite3.connect(str(tmp_path / "m.sqlite3"))
    conn.execute("CREATE TABLE app_settings (key TEXT PRIMARY KEY, value TEXT)")
    conn.execute("CREATE TABLE items (id INTEGER PRIMARY KEY, label TEXT)")
    conn.commit()
    yield conn
    conn.close()


def _log(connection):
    return connection.execute("SELECT number, name FROM schema_migrations ORDER BY number").fetchall()


def test_the_shipped_registry_is_numbered_without_gaps():
    check(MIGRATIONS)
    assert MIGRATIONS[0].name == "baseline_schema"


def test_check_refuses_gaps_and_repeated_names():
    step = lambda cursor: None  # noqa: E731
    with pytest.raises(ValueError):
        check((Migration(1, "a", step), Migration(3, "b", step)))
    with pytest.raises(ValueError):
        check((Migration(1, "a", step), Migration(2, "a", step)))


def test_migrations_run_once_in_number_order(connection):
    calls = []
    registry = (
        Migration(2, "second", lambda cursor: calls.append("second")),
        Migration(1, "first", lambda cursor: calls.append("first") or 7),
    )
    assert migrate(connection, registry) == ["first", "second"]
    assert migrate(connection, registry) == []
    assert calls == ["first", "second"]
    assert _log(connection) == [(1, "first"), (2, "second")]
    assert connection.execute("SELECT detail FROM schema_migrations WHERE name = 'first'").fetchone() == ("7",)


def test_a_failing_migration_is_rolled_back_and_stops_the_rest(connection):
    def broken(cursor):
        add_column(cursor, "items", "colour", "TEXT")
        cursor.execute("INSERT INTO items (label) VALUES ('half')")
        raise RuntimeError("boom")

    registry = (
        Migration(1, "fine", lambda cursor: cursor.execute("INSERT INTO items (label) VALUES ('kept')")),
        Migration(2, "broken", broken),
        Migration(3, "after", lambda cursor: cursor.execute("INSERT INTO items (label) VALUES ('never')")),
    )
    with pytest.raises(RuntimeError):
        migrate(connection, registry)
    assert connection.execute("SELECT label FROM items").fetchall() == [("kept",)]
    assert "colour" not in {row[1] for row in connection.execute("PRAGMA table_info(items)")}
    assert _log(connection) == [(1, "fine")]
    assert [m.name for m in pending(connection.cursor(), registry)] == ["broken", "after"]


def test_rows_from_before_the_registry_get_their_number(connection):
    connection.execute("CREATE TABLE schema_migrations (name TEXT PRIMARY KEY, applied_at TEXT NOT NULL "
                       "DEFAULT CURRENT_TIMESTAMP, detail TEXT)")
    connection.execute("INSERT INTO schema_migrations (name) VALUES ('old_step')")
    connection.execute("INSERT INTO app_settings VALUES ('migration:older_step', '1')")
    connection.commit()
    calls = []
    registry = (
        Migration(1, "old_step", lambda cursor: calls.append("old")),
        Migration(2, "older_step", lambda cursor: calls.append("older")),
        Migration(3, "new_step", lambda cursor: calls.append("new")),
    )
    assert migrate(connection, registry) == ["new_step"]
    assert calls == ["new"]
    assert _log(connection) == [(1, "old_step"), (2, "older_step"), (3, "new_step")]


def test_add_column_is_idempotent_and_takes_a_reference(connection):
    cursor = connection.cursor()
    assert add_column(cursor, "items", "owner_id", "INTEGER REFERENCES items(id) ON DELETE SET NULL") is True
    assert add_column(cursor, "items", "owner_id", "INTEGER") is False
    assert cursor.execute("PRAGMA foreign_key_list(items)").fetchone()[2] == "items"


def test_init_db_records_the_registry(tmp_path, monkeypatch):
    from wyniki import database as db
    from wyniki.config import settings

    monkeypatch.setattr(settings, "database_path", str(tmp_path / "app.sqlite3"))
    db.init_db()
    db.init_db()
    conn = sqlite3.connect(str(tmp_path / "app.sqlite3"))
    try:
        assert _log(conn) == [(m.number, m.name) for m in MIGRATIONS]
    finally:
        conn.close()


def test_a_production_shaped_database_keeps_its_rows_through_the_rebuild(tmp_path, monkeypatch):
    from pathlib import Path

    from wyniki import database as db
    from wyniki.config import settings
    from wyniki.database.schema_snapshot import load_schema_sql

    path = tmp_path / "prod.sqlite3"
    conn = sqlite3.connect(str(path))
    load_schema_sql(conn, (Path(__file__).parent / "test_data" / "prod_schema_20261209.sql").read_text(encoding="utf-8"))
    conn.executescript("""
        INSERT INTO tournaments (id, name, start_date, end_date) VALUES (5, 'Cup', '2026-12-05', '2026-12-06');
        INSERT INTO players (id, tournament_id, name, list_name) VALUES (40, 5, 'Anna Nowak', 'default');
        INSERT INTO players (id, tournament_id, name, list_name) VALUES (41, 99, 'Gone Player', 'default');
        INSERT INTO matches (id, court_id, player1_name, player2_name, status, tournament_id)
            VALUES (7, 'k1', 'Anna Nowak', 'Ewa Lis', 'finished', 5), (8, 'k1', 'A', 'B', 'finished', 99);
        INSERT INTO match_statistics (match_id, player1_aces) VALUES (7, 3), (555, 1);
        INSERT INTO tournament_schedule (id, tournament_id, day_date, player1_name, player2_name, sort_order,
            status, source_type) VALUES (12, 99, '2026-01-01', 'X', 'Y', 0, 'draft', 'manual');
        INSERT INTO match_history (id, kort_id, ended_ts, duration_seconds, set1_a, set1_b, set2_a, set2_b)
            VALUES (3, 'k1', '2026-01-01', 60, 6, 2, 4, 6);
        INSERT INTO match_history (id, kort_id, ended_ts, duration_seconds, score_a, set1_a)
            VALUES (4, 'k1', '2026-01-01', 60, '["6"]', 1);
        INSERT INTO tournament_schedule (id, tournament_id, day_date, player1_name, player2_name, sort_order,
            status, source_type, match_id) VALUES (11, 5, '2026-12-05', 'Anna Nowak', 'Ewa Lis', 0, 'done', 'manual', 7);
        INSERT INTO bracket_groups (id, tournament_id, name) VALUES (1, 5, 'A'), (2, 99, 'Old');
        INSERT INTO bracket_group_players (group_id, player_name) VALUES (1, 'Anna Nowak'), (2, 'Gone');
        INSERT INTO bracket_knockout (tournament_id, phase) VALUES (99, 'final');
        UPDATE sqlite_sequence SET seq = 900 WHERE name = 'players';
    """)
    conn.commit()
    conn.close()
    monkeypatch.setattr(settings, "database_path", str(path))
    db.init_db()

    conn = sqlite3.connect(str(path))
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        q = lambda sql: conn.execute(sql).fetchall()  # noqa: E731
        assert q("SELECT id, tournament_id FROM matches ORDER BY id") == [(7, 5), (8, None)]
        assert q("SELECT match_id, player1_aces FROM match_statistics") == [(7, 3)]
        assert q("SELECT id, match_id FROM tournament_schedule") == [(11, 7)]
        assert q("SELECT id FROM players") == [(40,)]
        assert q("SELECT id FROM bracket_groups") == [(1,)]
        assert q("SELECT group_id FROM bracket_group_players") == [(1,)]
        assert q("SELECT COUNT(*) FROM bracket_knockout") == [(0,)]
        assert q("SELECT seq FROM sqlite_sequence WHERE name = 'players'") == [(900,)]
        assert not q("SELECT name FROM sqlite_master WHERE name IN ('snapshots', 'snapshot_meta', 'state_cache')")
        assert q("PRAGMA foreign_key_check") == []
        assert "list_name" not in {row[1] for row in q("PRAGMA table_info(players)")}
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("INSERT INTO players (tournament_id, name) VALUES (12345, 'Nobody')")
        conn.execute("DELETE FROM tournaments WHERE id = 5")
        assert q("SELECT COUNT(*) FROM matches WHERE tournament_id = 5") == [(0,)]
        detail = dict(q("SELECT name, detail FROM schema_migrations"))
        assert detail["delete_rows_of_deleted_tournaments"] == (
            "bracket_group_players 1, bracket_groups 1, bracket_knockout 1, players.tournament_id 1, "
            "matches.tournament_id 1, match_statistics.match_id 1, tournament_schedule.tournament_id 1")
        assert q("SELECT score_a, score_b FROM match_history WHERE id = 3") == [("[6,4,0]", "[2,6,0]")]
        assert q("SELECT score_a FROM match_history WHERE id = 4") == [('["6"]',)]
    finally:
        conn.close()


def test_the_scratch_baseline_does_not_log_column_additions(monkeypatch):
    from wyniki.database import connection, migrations_align

    lines = []

    class Recorder:
        def info(self, event, **fields):
            lines.append(fields.get("action"))

        def __getattr__(self, name):
            return lambda *args, **kwargs: None

    monkeypatch.setattr(connection, "logger", Recorder())
    migrations_align._baseline_definitions()
    assert lines == []
    assert isinstance(connection.logger, Recorder)
