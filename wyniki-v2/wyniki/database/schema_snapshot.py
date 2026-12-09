"""Describe a database's schema and list how two schemas differ.

Used by test_schema.py (a database built from nothing against one migrated from the production
schema) and by scripts/schema_diff.py on real copies.
"""
from __future__ import annotations

import sqlite3
from typing import Any

#: Tables that only hold the migration record or SQLite's own bookkeeping.
IGNORED_TABLES = {"sqlite_sequence"}


def describe(connection: sqlite3.Connection) -> dict[str, dict[str, Any]]:
    """Per table: columns (type, not null, default, primary key), foreign keys, indexes."""
    tables = [row[0] for row in connection.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
    result = {}
    for table in tables:
        columns = {row[1]: (str(row[2]).upper(), bool(row[3]), row[4], int(row[5]))
                   for row in connection.execute(f'PRAGMA table_info("{table}")')}
        foreign_keys = sorted((row[3], row[2], row[4], row[6]) for row in connection.execute(
            f'PRAGMA foreign_key_list("{table}")'))
        indexes = {}
        for row in connection.execute(f'PRAGMA index_list("{table}")'):
            if row[3] == "pk":
                continue
            names = tuple(r[2] for r in connection.execute(f'PRAGMA index_info("{row[1]}")'))
            indexes[row[1] if row[3] == "c" else f"<{row[3]}> {','.join(names)}"] = (names, bool(row[2]))
        result[table] = {"columns": columns, "foreign_keys": foreign_keys, "indexes": indexes}
    return result


def diff(expected: dict[str, dict[str, Any]], actual: dict[str, dict[str, Any]]) -> list[str]:
    """Lines like "matches.status: type TEXT != VARCHAR(20)"; empty when the schemas agree.

    Column order is not compared: SQLite cannot reorder columns without a rebuild, and nothing
    in the app depends on it.
    """
    lines = []
    for table in sorted(set(expected) | set(actual)):
        if table in IGNORED_TABLES:
            continue
        if table not in actual:
            lines.append(f"{table}: missing")
            continue
        if table not in expected:
            lines.append(f"{table}: extra table")
            continue
        want, have = expected[table], actual[table]
        for column in sorted(set(want["columns"]) | set(have["columns"])):
            a, b = want["columns"].get(column), have["columns"].get(column)
            if a is None:
                lines.append(f"{table}.{column}: extra column")
            elif b is None:
                lines.append(f"{table}.{column}: missing")
            else:
                for label, x, y in zip(("type", "not null", "default", "primary key"), a, b):
                    if x != y:
                        lines.append(f"{table}.{column}: {label} {x!r} != {y!r}")
        for fk in sorted(set(want["foreign_keys"]) - set(have["foreign_keys"])):
            lines.append(f"{table}: missing foreign key {fk[0]} -> {fk[1]}({fk[2]}) on delete {fk[3]}")
        for fk in sorted(set(have["foreign_keys"]) - set(want["foreign_keys"])):
            lines.append(f"{table}: extra foreign key {fk[0]} -> {fk[1]}({fk[2]}) on delete {fk[3]}")
        for index in sorted(set(want["indexes"]) | set(have["indexes"])):
            a, b = want["indexes"].get(index), have["indexes"].get(index)
            if a != b:
                lines.append(f"{table}: index {index} {'missing' if b is None else 'extra' if a is None else 'differs'}")
    return lines


def load_schema_sql(connection: sqlite3.Connection, sql: str) -> None:
    """Build an empty database from a schema dump: tables first, then indexes and the rest."""
    sql = "\n".join(line for line in sql.splitlines() if not line.startswith("--"))
    statements = [part.strip() for part in sql.split(";\n") if part.strip()]
    statements.sort(key=lambda text: 0 if text.upper().startswith("CREATE TABLE") else 1)
    for statement in statements:
        if "sqlite_sequence" in statement:
            continue
        connection.execute(statement.rstrip(";"))
    connection.commit()
