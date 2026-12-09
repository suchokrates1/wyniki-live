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
