"""Phase codes in their own columns (stage 3.2, step 1): stage, draw, round and category_id.

matches, bracket_knockout and tournament_schedule keep their phase label; next to it they now
have the label's codes (see services/phase_codes.py) and the category it names, as an id.
Migration 15 adds the columns, migration 16 fills them from the labels already stored. A label
that cannot be read is left with empty codes and named in the migration's report, for a person
to decide. Nothing reads the columns yet; writes keep them current from the next step on.
"""
from __future__ import annotations

import sqlite3
from typing import Any

from ..services.phase_codes import parse_phase

TABLES = ("matches", "bracket_knockout", "tournament_schedule")

COLUMNS = (
    ("stage", "TEXT"),
    ("draw", "TEXT"),
    ("round", "TEXT"),
    ("category_id", "INTEGER REFERENCES tournament_categories(id) ON DELETE SET NULL"),
)


def add_phase_columns(cursor: sqlite3.Cursor) -> str:
    from .migrations import add_column

    added = sum(add_column(cursor, table, column, ddl) for table in TABLES for column, ddl in COLUMNS)
    return f"{added} columns added"


def _categories(cursor: sqlite3.Cursor) -> dict[int, dict[str, int]]:
    cursor.execute("SELECT id, tournament_id, label FROM tournament_categories")
    found: dict[int, dict[str, int]] = {}
    for category_id, tournament_id, label in cursor.fetchall():
        found.setdefault(int(tournament_id), {})[" ".join(str(label or "").lower().split())] = int(category_id)
    return found


def category_of(labels: dict[str, int], category: str) -> int | None:
    """The tournament's category a label's prefix names: "B1 Men", or "B1 Men — Grupa A" → B1 Men."""
    text = " ".join(category.lower().split())
    while text:
        if text in labels:
            return labels[text]
        if " — " not in text:
            return None
        text = text.rsplit(" — ", 1)[0]
    return None


def fill_phase_columns(cursor: sqlite3.Cursor) -> str:
    categories = _categories(cursor)
    cursor.execute("SELECT id, tournament_category_id FROM bracket_groups")
    group_category = {int(row[0]): row[1] for row in cursor.fetchall()}
    report: list[str] = []
    unread: set[str] = set()
    for table in TABLES:
        cursor.execute(f'PRAGMA table_info("{table}")')
        has_group = "bracket_group_id" in {row[1] for row in cursor.fetchall()}
        group_column = "bracket_group_id" if has_group else "NULL"
        cursor.execute(f"SELECT id, tournament_id, phase, {group_column} FROM {table}")
        rows: list[Any] = cursor.fetchall()
        updates = []
        for row_id, tournament_id, phase, group_id in rows:
            code = parse_phase(phase)
            if code is None:
                if (phase or "").strip():
                    unread.add(str(phase).strip())
                continue
            category = category_of(categories.get(int(tournament_id or 0), {}), code.category) if code.category else None
            if category is None and group_id:
                category = group_category.get(int(group_id))
            updates.append((code.stage, code.draw, code.round, category, row_id))
        cursor.executemany(f"UPDATE {table} SET stage = ?, draw = ?, round = ?, category_id = ? WHERE id = ?", updates)
        report.append(f"{table} {len(updates)}/{len(rows)}")
    if unread:
        report.append("unread: " + "; ".join(sorted(unread)))
    return ", ".join(report)
