"""One normalised reading of sqlite_master.

SQLite keeps the CREATE text it was given, so two builders of the same schema
disagree about whitespace, quotes, column order, and whether a key is written
on the column or after the column list. None of that changes what the database
does. The tuple below is that schema: columns, defaults, nullability, keys,
checks, indexes and triggers.
"""
from __future__ import annotations

import re
import sqlite3


def _norm_sql(sql: str) -> str:
    text = sql.replace('"', "").replace("`", "")
    text = re.sub(r"\s+", " ", text).strip().lower()
    return re.sub(r"\s*([(),])\s*", r"\1", text)


def _checks(sql: str) -> tuple[str, ...]:
    compact = re.sub(r"\s+", " ", sql)
    found = []
    for match in re.finditer(r"CHECK\s*\(", compact, flags=re.I):
        depth = 1
        end = match.end()
        while end < len(compact) and depth:
            depth += compact[end] == "("
            depth -= compact[end] == ")"
            end += 1
        found.append(re.sub(r"\s+", " ", compact[match.end():end - 1]).strip().lower())
    return tuple(sorted(found))


def _collations(sql: str) -> tuple[tuple[str, str], ...]:
    plain = sql.replace('"', "")
    found = re.findall(
        r"\b(\w+)\s+(?:TEXT|VARCHAR\(\d+\)|INTEGER|REAL)\b[^,()]*\bCOLLATE\s+(\w+)",
        plain,
        flags=re.I,
    )
    return tuple(sorted((name.lower(), collate.upper()) for name, collate in found))


def _table(connection: sqlite3.Connection, name: str, sql: str) -> tuple:
    columns = tuple(sorted(
        (row[1], str(row[2]).upper(), int(row[3]), row[4], int(row[5]))
        for row in connection.execute(f'PRAGMA table_info("{name}")')
    ))
    foreign_keys = tuple(sorted(
        (row[3], row[2], row[4], row[5], row[6])
        for row in connection.execute(f'PRAGMA foreign_key_list("{name}")')
    ))
    return (columns, foreign_keys, _checks(sql), _collations(sql), "AUTOINCREMENT" in sql.upper())


def normalised_sqlite_master(connection: sqlite3.Connection) -> tuple:
    """The schema, with quoting, whitespace and column order taken out."""
    items: list[tuple] = []
    rows = connection.execute(
        "SELECT type, name, tbl_name, sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' ORDER BY type, name"
    ).fetchall()
    for kind, name, table, sql in rows:
        if kind == "table":
            items.append(("table", name, _table(connection, name, sql or "")))
        elif sql is None:
            columns = tuple(row[2] for row in connection.execute(f'PRAGMA index_info("{name}")'))
            unique = next(
                int(row[2]) for row in connection.execute(f'PRAGMA index_list("{table}")') if row[1] == name
            )
            # The generated name follows declaration order. The columns are the constraint.
            items.append(("autoindex", table, unique, columns))
        else:
            items.append((kind, name, _norm_sql(sql)))
    return tuple(sorted(items, key=repr))


def row_counts(connection: sqlite3.Connection) -> dict[str, int]:
    tables = [row[0] for row in connection.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
    )]
    return {table: connection.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0] for table in tables}
