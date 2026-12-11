"""The schema is built by the numbered migrations and read through the ORM; they must agree.

init_db() runs the migrations. SQLAlchemy models describe the same tables. A column added
on one side only is invisible until a request touches it during a tournament.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest


@pytest.fixture()
def database(tmp_path, monkeypatch):
    from wyniki.config import settings

    db_path = tmp_path / "schema.sqlite3"
    monkeypatch.setattr(settings, "database_path", str(db_path))
    from wyniki import database as db

    db.init_db()
    return db_path


def _schema(db_path) -> dict[str, set[str]]:
    connection = sqlite3.connect(str(db_path))
    try:
        tables = [
            row[0] for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
            )
        ]
        return {
            table: {row[1] for row in connection.execute(f"PRAGMA table_info({table})")}
            for table in tables
        }
    finally:
        connection.close()


def test_init_db_can_run_again_without_changing_the_schema(database):
    from wyniki import database as db

    before = _schema(database)
    db.init_db()
    assert _schema(database) == before


def test_one_shot_migrations_are_recorded_and_not_repeated(database):
    from wyniki import database as db

    connection = sqlite3.connect(str(database))
    try:
        applied = {row[0] for row in connection.execute("SELECT name FROM schema_migrations")}
    finally:
        connection.close()
    assert {"clear_default_schedule_notes", "normalize_genders"} <= applied

    db.init_db()
    connection = sqlite3.connect(str(database))
    try:
        rows = connection.execute(
            "SELECT name, COUNT(*) FROM schema_migrations GROUP BY name HAVING COUNT(*) > 1"
        ).fetchall()
    finally:
        connection.close()
    assert rows == []


TEST_DATA = Path(__file__).parent / "test_data"


def test_production_schema_migrates_to_the_fresh_one_except_the_listed_drift(database, tmp_path, monkeypatch):
    from wyniki import database as db
    from wyniki.config import settings
    from wyniki.database.schema_snapshot import describe, diff, load_schema_sql

    legacy = tmp_path / "prod.sqlite3"
    connection = sqlite3.connect(str(legacy))
    load_schema_sql(connection, (TEST_DATA / "prod_schema_20261209.sql").read_text(encoding="utf-8"))
    connection.close()
    monkeypatch.setattr(settings, "database_path", str(legacy))
    db.init_db()

    fresh, migrated = sqlite3.connect(str(database)), sqlite3.connect(str(legacy))
    try:
        found = diff(describe(fresh), describe(migrated))
    finally:
        fresh.close()
        migrated.close()
    listed = [line for line in (TEST_DATA / "schema_drift_prod_20261209.txt").read_text(encoding="utf-8").splitlines()
              if line and not line.startswith("#")]
    assert sorted(found) == sorted(listed), (
        "The migrated production schema no longer matches the listed drift. "
        f"New: {sorted(set(found) - set(listed))}; fixed (remove from the list): {sorted(set(listed) - set(found))}"
    )


def test_create_all_matches_the_schema_the_migrations_build(tmp_path):
    """An empty file built by the models and one built by the migrations are the same schema."""
    import sqlite3

    from sqlalchemy import create_engine

    from wyniki.database.schema_master import normalised_sqlite_master
    from wyniki.db_models import db

    created = tmp_path / "models.sqlite3"
    migrated = tmp_path / "migrations.sqlite3"
    engine = create_engine(f"sqlite:///{created}")
    db.metadata.create_all(engine)
    engine.dispose()

    from wyniki.database.migrations import migrate

    connection = sqlite3.connect(migrated)
    try:
        migrate(connection)
    finally:
        connection.close()

    models, migrations = sqlite3.connect(created), sqlite3.connect(migrated)
    try:
        assert normalised_sqlite_master(models) == normalised_sqlite_master(migrations)
    finally:
        models.close()
        migrations.close()


def test_init_db_twice_keeps_the_schema_and_the_row_counts(database):
    """A second start on an up-to-date file leaves the schema and the row counts unchanged."""
    import sqlite3

    from wyniki import database as db
    from wyniki.database.schema_master import normalised_sqlite_master, row_counts

    connection = sqlite3.connect(database)
    try:
        schema, counts = normalised_sqlite_master(connection), row_counts(connection)
    finally:
        connection.close()

    db.init_db()

    connection = sqlite3.connect(database)
    try:
        assert normalised_sqlite_master(connection) == schema
        assert row_counts(connection) == counts
    finally:
        connection.close()


def test_orm_models_match_the_tables_init_db_creates(database):
    from wyniki.db_models import db as sqlalchemy_db

    schema = _schema(database)
    missing = []
    for table in sqlalchemy_db.Model.metadata.sorted_tables:
        if table.name not in schema:
            missing.append(f"table {table.name}")
            continue
        for column in table.columns:
            if column.name not in schema[table.name]:
                missing.append(f"{table.name}.{column.name}")
    assert missing == [], (
        "SQLAlchemy models describe columns the hand-written schema does not create: "
        f"{missing}"
    )
