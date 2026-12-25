"""Numbered schema and data migrations, run in order at start.

Every change to the database after 2026-12 is one entry in MIGRATIONS: a new table, a new
column, an index, a rebuild or a rewrite of rows. Each entry runs once, in its own transaction,
and schema_migrations records its number, name, time and what it reported. A database that is
already up to date runs nothing.

Number 1 is the schema as init_db built it until then: the CREATE TABLE statements with the
ALTERs that brought older databases up to them. It is safe on any earlier database, so on an
existing one it only fills the gaps, then it is recorded and not run again.

Adding a migration: append Migration(next number, "short_name", function) at the end. The
function gets a cursor and returns a short detail (a count, a note) or None. Never renumber or
edit a migration that has shipped; write a new one. A new column also goes on the ORM model:
test_schema.py checks that the models and the database agree.
"""
from __future__ import annotations

import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from importlib import import_module
from typing import Any

from ..config import logger


@dataclass(frozen=True)
class Migration:
    number: int
    name: str
    apply: Callable[[sqlite3.Cursor], Any]
    #: Rebuilding a table needs foreign keys off: with them on, dropping the old copy would
    #: cascade deletes into every table that points at it. The registry switches them off
    #: around the transaction; the migration checks the keys itself before it returns.
    foreign_keys_off: bool = False


def _baseline(cursor: sqlite3.Cursor) -> None:
    from .connection import baseline_schema

    baseline_schema(cursor)


def _clear_default_schedule_notes(cursor: sqlite3.Cursor) -> Any:
    from .schedule_notes import clear_default_schedule_notes

    return clear_default_schedule_notes(cursor)


def _normalize_genders(cursor: sqlite3.Cursor) -> Any:
    from .classifications import normalize_stored_genders

    return normalize_stored_genders(cursor)


def _add_tournament_timezone(cursor: sqlite3.Cursor) -> Any:
    # The venue's zone: schedule times, stream days and "today" are its wall clock.
    return "added" if add_column(cursor, "tournaments", "timezone", "TEXT NOT NULL DEFAULT 'Europe/Warsaw'") else "present"


def _entrants(step: str) -> Callable[[sqlite3.Cursor], Any]:
    def run(cursor: sqlite3.Cursor) -> Any:
        from . import entrants

        return getattr(entrants, step)(cursor)

    return run


def _pairs(cursor: sqlite3.Cursor) -> Any:
    from .entrant_pairs import create_pair_entrants

    return create_pair_entrants(cursor)


def _manual_sides(cursor: sqlite3.Cursor) -> Any:
    from .entrant_pairs import resolve_manual_sides

    return resolve_manual_sides(cursor)


def _entrant_triggers(cursor: sqlite3.Cursor) -> Any:
    from .entrant_triggers import create_entrant_triggers

    return create_entrant_triggers(cursor)


def _match_finish_columns(cursor: sqlite3.Cursor) -> Any:
    """End time and the history duration live on the match. A correction must not move the end."""
    add_column(cursor, "matches", "finished_at", "TEXT")
    add_column(cursor, "matches", "duration_seconds", "INTEGER")
    from .match_timing import backfill_match_timing

    return backfill_match_timing(cursor)


def _drop_match_history(cursor: sqlite3.Cursor) -> Any:
    from .drop_match_history import drop_match_history

    return drop_match_history(cursor)


def _add_series_host(cursor: sqlite3.Cursor) -> Any:
    """A series may own one public hostname. Empty means the series has no host of its own."""
    added = add_column(cursor, "series", "host", "TEXT NOT NULL DEFAULT ''")
    cursor.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_series_host ON series(host) WHERE host <> ''")
    return "added" if added else "present"


def _add_series_brand(cursor: sqlite3.Cursor) -> Any:
    """Public-site brand of a series. Empty means that part keeps the site's normal look."""
    added = [
        add_column(cursor, "series", "short_name", "TEXT NOT NULL DEFAULT ''"),
        add_column(cursor, "series", "tagline", "TEXT NOT NULL DEFAULT ''"),
        add_column(cursor, "series", "color_light", "TEXT NOT NULL DEFAULT ''"),
        add_column(cursor, "series", "color_dark", "TEXT NOT NULL DEFAULT ''"),
        add_column(cursor, "series", "color_header", "TEXT NOT NULL DEFAULT ''"),
        add_column(cursor, "series", "icon_path", "TEXT NOT NULL DEFAULT ''"),
    ]
    return "added" if any(added) else "present"


def _add_push_subscription_series(cursor: sqlite3.Cursor) -> Any:
    """NULL is the main site. Existing rows stay NULL and keep hearing every tournament."""
    added = add_column(
        cursor,
        "push_subscriptions",
        "series_id",
        "INTEGER REFERENCES series(id) ON DELETE CASCADE",
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_push_subscriptions_series ON push_subscriptions(series_id)"
    )
    return "added" if added else "present"


def _create(module: str, function: str) -> Callable[[sqlite3.Cursor], Any]:
    def run(cursor: sqlite3.Cursor) -> Any:
        return getattr(import_module(f".{module}", __package__), function)(cursor)

    return run


def _phase_columns(step: str) -> Callable[[sqlite3.Cursor], Any]:
    def run(cursor: sqlite3.Cursor) -> Any:
        from . import phase_columns

        return getattr(phase_columns, step)(cursor)

    return run


def _align(step: str) -> Callable[[sqlite3.Cursor], Any]:
    def run(cursor: sqlite3.Cursor) -> Any:
        from . import migrations_align

        return getattr(migrations_align, step)(cursor)

    return run


MIGRATIONS: tuple[Migration, ...] = (
    Migration(1, "baseline_schema", _baseline),
    Migration(2, "clear_default_schedule_notes", _clear_default_schedule_notes),
    Migration(3, "normalize_genders", _normalize_genders),
    Migration(4, "drop_v1_tables", _align("drop_v1_tables")),
    Migration(5, "create_tournament_titles", _align("create_tournament_titles")),
    Migration(6, "delete_rows_of_deleted_tournaments", _align("delete_rows_of_deleted_tournaments")),
    Migration(7, "rebuild_tables_to_baseline", _align("rebuild_tables_to_baseline"), foreign_keys_off=True),
    Migration(8, "add_tournament_timezone", _add_tournament_timezone),
    Migration(9, "create_entrants", _entrants("create_entrants")),
    Migration(10, "delete_junk_matches", _entrants("delete_junk_matches")),
    Migration(11, "fill_entrants", _entrants("fill_entrants")),
    Migration(12, "create_pair_entrants", _pairs),
    Migration(13, "resolve_manual_sides", _manual_sides),
    Migration(14, "create_entrant_triggers", _entrant_triggers),
    Migration(15, "add_phase_columns", _phase_columns("add_phase_columns")),
    Migration(16, "fill_phase_columns", _phase_columns("fill_phase_columns")),
    Migration(17, "match_finish_columns", _match_finish_columns),
    Migration(18, "drop_match_history", _drop_match_history),
    Migration(19, "add_series_host", _add_series_host),
    Migration(20, "add_series_brand", _add_series_brand),
    Migration(21, "player_data_restrictions", _create("player_restriction_schema", "create_player_data_restrictions")),
    Migration(22, "add_push_subscription_series", _add_push_subscription_series),
    Migration(23, "published_rankings", _create("published_rankings_schema", "create_published_rankings")),
    Migration(24, "ranking_rules", _create("ranking_rules", "create_ranking_rules")),
)


def ensure_registry(cursor: sqlite3.Cursor) -> None:
    """schema_migrations with a number column (rows from before the registry have none)."""
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS schema_migrations (
            name TEXT PRIMARY KEY,
            applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            detail TEXT,
            number INTEGER
        )
        """
    )
    add_column(cursor, "schema_migrations", "number", "INTEGER")


def add_column(cursor: sqlite3.Cursor, table: str, column: str, ddl: str) -> bool:
    """ALTER TABLE ... ADD COLUMN when the column is missing. True when it was added.

    A column that refers to another table is written with its REFERENCES clause in ddl,
    for example "INTEGER REFERENCES players(id) ON DELETE SET NULL"; SQLite accepts that on
    ADD COLUMN as long as the default is NULL.
    """
    cursor.execute(f'PRAGMA table_info("{table}")')
    if column in {row[1] for row in cursor.fetchall()}:
        return False
    cursor.execute(f'ALTER TABLE "{table}" ADD COLUMN "{column}" {ddl}')
    return True


def _recorded(cursor: sqlite3.Cursor) -> dict[str, int | None]:
    cursor.execute("SELECT name, number FROM schema_migrations")
    return {row[0]: row[1] for row in cursor.fetchall()}


def _legacy_flag(cursor: sqlite3.Cursor, name: str) -> bool:
    """Databases from before schema_migrations kept the same flag in app_settings."""
    cursor.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'app_settings'")
    if cursor.fetchone() is None:
        return False
    cursor.execute("SELECT 1 FROM app_settings WHERE key = ?", (f"migration:{name}",))
    return cursor.fetchone() is not None


def pending(cursor: sqlite3.Cursor, migrations: tuple[Migration, ...] = MIGRATIONS) -> list[Migration]:
    recorded = _recorded(cursor)
    return [m for m in migrations if m.name not in recorded]


def migrate(connection: sqlite3.Connection, migrations: tuple[Migration, ...] = MIGRATIONS) -> list[str]:
    """Run what is pending, in number order, each in its own transaction. Returns the names run.

    A migration that raises is rolled back with everything it changed, nothing after it runs,
    and the error goes up: the app does not start on a half-migrated database.
    """
    check(migrations)
    if connection.in_transaction:
        connection.commit()
    cursor = connection.cursor()
    ensure_registry(cursor)
    connection.commit()
    recorded = _recorded(cursor)
    ran = []
    for migration in sorted(migrations, key=lambda m: m.number):
        if migration.name in recorded:
            if recorded[migration.name] is None:
                cursor.execute("UPDATE schema_migrations SET number = ? WHERE name = ?",
                               (migration.number, migration.name))
                connection.commit()
            continue
        if _legacy_flag(cursor, migration.name):
            cursor.execute(
                "INSERT INTO schema_migrations (name, number, detail) VALUES (?, ?, 'adopted from app_settings')",
                (migration.name, migration.number),
            )
            connection.commit()
            continue
        if migration.foreign_keys_off:
            cursor.execute("PRAGMA foreign_keys = OFF")
        cursor.execute("BEGIN")
        try:
            detail = migration.apply(cursor)
            cursor.execute(
                "INSERT INTO schema_migrations (name, number, applied_at, detail) VALUES (?, ?, ?, ?)",
                (migration.name, migration.number, datetime.now(UTC).isoformat(),
                 None if detail is None else str(detail)),
            )
            connection.commit()
        except Exception:
            connection.rollback()
            logger.error("database_migration_failed", number=migration.number, action=migration.name)
            raise
        finally:
            if migration.foreign_keys_off:
                cursor.execute("PRAGMA foreign_keys = ON")
        logger.info("database_migration", number=migration.number, action=migration.name, detail=detail)
        ran.append(migration.name)
    return ran


def check(migrations: tuple[Migration, ...] = MIGRATIONS) -> None:
    """Numbers and names are unique and the numbers run 1, 2, 3 ... without gaps."""
    numbers = [m.number for m in migrations]
    names = [m.name for m in migrations]
    if sorted(numbers) != list(range(1, len(numbers) + 1)):
        raise ValueError(f"migration numbers must run 1..{len(numbers)} without gaps: {sorted(numbers)}")
    if len(set(names)) != len(names):
        raise ValueError(f"migration names repeat: {names}")
