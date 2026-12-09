"""Migrations 4-7: bring a database that grew over the years to the schema a new one gets.

Production was started before init_db created every table: some tables were made by the ORM
(VARCHAR columns, no defaults, matches and players without a key to tournaments), some kept
columns nobody writes any more, and a few v1 tables stayed behind. test_schema.py lists what
still differs from a database built from nothing; after these migrations that list is empty.
"""
from __future__ import annotations

import re
import sqlite3
from typing import Any

from .schema_snapshot import describe

V1_TABLES = ("snapshots", "snapshot_meta", "state_cache")

#: Tables whose production copy differs from the one baseline_schema creates.
REBUILT_TABLES = (
    "tournaments", "courts", "players", "global_players", "matches", "match_statistics",
    "match_history", "tournament_schedule", "profile_reports",
)


def drop_v1_tables(cursor: sqlite3.Cursor) -> str:
    """The v1 snapshot store. Nothing reads or writes it since v2."""
    dropped = []
    for table in V1_TABLES:
        cursor.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (table,))
        if cursor.fetchone():
            cursor.execute(f'DROP TABLE "{table}"')
            dropped.append(table)
    return ", ".join(dropped) or "none"


def create_tournament_titles(cursor: sqlite3.Cursor) -> None:
    """Made only on the first read until now, so a new database lacked it."""
    from .tournament_titles import _ensure_table

    _ensure_table(cursor)


def _count(cursor: sqlite3.Cursor, sql: str) -> int:
    cursor.execute(sql)
    return cursor.rowcount


def delete_rows_of_deleted_tournaments(cursor: sqlite3.Cursor) -> str:
    """Rows left behind by parents deleted before foreign keys were on.

    Groups and knockout slots of a deleted tournament go with their group rows. Then every
    foreign key the rebuilt tables get from baseline_schema is made true: a row whose parent is
    gone is deleted when the column may not be empty, otherwise the column is cleared (a match
    keeps its result and only loses the dangling tournament number). Migration 7 checks the keys
    after the rebuild and would refuse to start on any row left pointing nowhere.
    """
    gone = "NOT IN (SELECT id FROM tournaments)"
    counts = {
        "bracket_group_players": _count(cursor, "DELETE FROM bracket_group_players WHERE group_id IN "
                                                f"(SELECT id FROM bracket_groups WHERE tournament_id {gone})"),
        "bracket_groups": _count(cursor, f"DELETE FROM bracket_groups WHERE tournament_id {gone}"),
        "bracket_knockout": _count(cursor, f"DELETE FROM bracket_knockout WHERE tournament_id {gone}"),
    }
    wanted, _, _ = _baseline_definitions()
    cursor.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    present = {row[0] for row in cursor.fetchall()}
    for table in REBUILT_TABLES:
        if table not in present:
            continue
        cursor.execute(f'PRAGMA table_info("{table}")')
        columns = {row[1] for row in cursor.fetchall()}
        for column, parent, parent_column, _ in wanted[table]["foreign_keys"]:
            if column not in columns or parent not in present:
                continue
            orphan = (f'"{column}" IS NOT NULL AND "{column}" NOT IN '
                      f'(SELECT "{parent_column}" FROM "{parent}" WHERE "{parent_column}" IS NOT NULL)')
            if wanted[table]["columns"][column][1]:
                count = _count(cursor, f'DELETE FROM "{table}" WHERE {orphan}')
            else:
                count = _count(cursor, f'UPDATE "{table}" SET "{column}" = NULL WHERE {orphan}')
            key = f"{table}.{column}"
            counts[key] = counts.get(key, 0) + count
    return ", ".join(f"{table} {count}" for table, count in counts.items() if count) or "none"


def _backfill_match_history_scores(cursor: sqlite3.Cursor) -> int:
    """Rows still scored only in the per-set columns get score_a/score_b, as history.py reads them."""
    cursor.execute("PRAGMA table_info(match_history)")
    columns = {row[1] for row in cursor.fetchall()}
    legacy = ("set1_a", "set2_a", "tie_a", "set1_b", "set2_b", "tie_b")
    if not set(legacy) <= columns:
        return 0
    return _count(cursor, """
        UPDATE match_history
        SET score_a = json_array(COALESCE(set1_a, 0), COALESCE(set2_a, 0), COALESCE(tie_a, 0)),
            score_b = json_array(COALESCE(set1_b, 0), COALESCE(set2_b, 0), COALESCE(tie_b, 0))
        WHERE score_a IS NULL
    """)


def _baseline_definitions() -> tuple[dict[str, Any], dict[str, str], dict[str, list[str]]]:
    """What baseline_schema creates: described tables, CREATE TABLE text and indexes per table.

    Built in memory with connection's logger muted: its "added_<column>" lines describe the
    scratch copy, and in the server log they read as if the live database had just changed.
    """
    from . import connection

    memory = sqlite3.connect(":memory:")
    live_logger = connection.logger
    connection.logger = _Silent()
    try:
        connection.baseline_schema(memory.cursor())
        tables = {name: sql for name, sql in memory.execute(
            "SELECT name, sql FROM sqlite_master WHERE type = 'table'")}
        indexes: dict[str, list[str]] = {}
        for table, sql in memory.execute(
                "SELECT tbl_name, sql FROM sqlite_master WHERE type = 'index' AND sql IS NOT NULL"):
            indexes.setdefault(table, []).append(sql)
        return describe(memory), tables, indexes
    finally:
        connection.logger = live_logger
        memory.close()


class _Silent:
    def __getattr__(self, name: str) -> Any:
        return lambda *args, **kwargs: None


def _create_as(sql: str, table: str, new_name: str) -> str:
    pattern = rf'^CREATE TABLE\s+(IF NOT EXISTS\s+)?"?{re.escape(table)}"?\s*\('
    rewritten, count = re.subn(pattern, f'CREATE TABLE "{new_name}" (', sql.strip(), count=1)
    if count != 1:
        raise ValueError(f"cannot read the definition of {table}")
    return rewritten


def rebuild_table(cursor: sqlite3.Cursor, table: str, create_sql: str, index_sql: list[str]) -> int:
    """SQLite's rebuild: new table, copy the shared columns, drop the old, rename, indexes.

    Runs with foreign keys off (see Migration.foreign_keys_off). Ids stay as they are and the
    AUTOINCREMENT counter does not go back, so no id of a deleted row is handed out again.
    """
    temporary = f"{table}__rebuild"
    cursor.execute(f'PRAGMA table_info("{table}")')
    old_columns = [row[1] for row in cursor.fetchall()]
    cursor.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'sqlite_sequence'")
    sequence = None
    if cursor.fetchone():
        cursor.execute("SELECT seq FROM sqlite_sequence WHERE name = ?", (table,))
        row = cursor.fetchone()
        sequence = row[0] if row else None
    cursor.execute(_create_as(create_sql, table, temporary))
    cursor.execute(f'PRAGMA table_info("{temporary}")')
    shared = [row[1] for row in cursor.fetchall() if row[1] in old_columns]
    columns = ", ".join(f'"{name}"' for name in shared)
    cursor.execute(f'INSERT INTO "{temporary}" ({columns}) SELECT {columns} FROM "{table}"')
    copied = cursor.rowcount
    cursor.execute(f'DROP TABLE "{table}"')
    cursor.execute(f'ALTER TABLE "{temporary}" RENAME TO "{table}"')
    for sql in index_sql:
        cursor.execute(sql.replace("CREATE INDEX ", "CREATE INDEX IF NOT EXISTS ", 1)
                       .replace("CREATE UNIQUE INDEX ", "CREATE UNIQUE INDEX IF NOT EXISTS ", 1))
    if sequence is not None:
        cursor.execute("UPDATE sqlite_sequence SET seq = MAX(seq, ?) WHERE name = ?", (sequence, table))
    cursor.execute(f'PRAGMA foreign_key_check("{table}")')
    problems = cursor.fetchall()
    if problems:
        raise RuntimeError(f"{table}: {len(problems)} rows point at missing rows after the rebuild")
    return copied


def rebuild_tables_to_baseline(cursor: sqlite3.Cursor) -> str:
    """Rebuild the tables that differ from baseline_schema; the others are left alone."""
    wanted, create, indexes = _baseline_definitions()
    cursor.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    present = {row[0] for row in cursor.fetchall()}
    have = describe(cursor.connection)
    done = []
    if "match_history" in present and (backfilled := _backfill_match_history_scores(cursor)):
        done.append(f"match_history scores backfilled {backfilled}")
    for table in REBUILT_TABLES:
        if table not in present or have.get(table) == wanted.get(table):
            continue
        rows = rebuild_table(cursor, table, create[table], indexes.get(table, []))
        done.append(f"{table} {rows}")
    return ", ".join(done) or "none"
