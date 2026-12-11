"""Migration 18: keep what the history copy still owned, then drop the table.

A history row is a copy of a match. Two values are not on the match until this
runs: ``stats_mode`` when the match has no statistics row, and ``category``,
the class label the public profile shows on each result. The newest copy wins.
"""
from __future__ import annotations

import sqlite3


def drop_match_history(cursor: sqlite3.Cursor) -> str:
    from .migrations import add_column

    add_column(cursor, "matches", "stats_mode", "TEXT")
    add_column(cursor, "matches", "category", "TEXT")
    cursor.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'match_history'")
    if cursor.fetchone() is None:
        return "table already absent"

    cursor.execute(
        """
        UPDATE matches
        SET stats_mode = (
            SELECT mh.stats_mode FROM match_history mh
            WHERE mh.match_id = matches.id
              AND mh.stats_mode IS NOT NULL AND TRIM(mh.stats_mode) != ''
            ORDER BY mh.id DESC
            LIMIT 1
        )
        WHERE NOT EXISTS (SELECT 1 FROM match_statistics s WHERE s.match_id = matches.id)
          AND EXISTS (
            SELECT 1 FROM match_history mh
            WHERE mh.match_id = matches.id
              AND mh.stats_mode IS NOT NULL AND TRIM(mh.stats_mode) != ''
          )
        """
    )
    moved = cursor.rowcount
    cursor.execute(
        """
        UPDATE matches
        SET category = (
            SELECT mh.category FROM match_history mh
            WHERE mh.match_id = matches.id
              AND mh.category IS NOT NULL AND TRIM(mh.category) != ''
            ORDER BY mh.id DESC
            LIMIT 1
        )
        WHERE category IS NULL
          AND EXISTS (
            SELECT 1 FROM match_history mh
            WHERE mh.match_id = matches.id
              AND mh.category IS NOT NULL AND TRIM(mh.category) != ''
          )
        """
    )
    categories = cursor.rowcount
    cursor.execute(
        "SELECT name FROM sqlite_master WHERE type = 'index' AND tbl_name = 'match_history' AND sql IS NOT NULL"
    )
    for (name,) in cursor.fetchall():
        cursor.execute(f'DROP INDEX IF EXISTS "{name}"')
    cursor.execute('DROP TABLE "match_history"')
    cursor.execute("PRAGMA foreign_key_check")
    problems = cursor.fetchall()
    if problems:
        raise RuntimeError(f"foreign_key_check after dropping the history table: {len(problems)} rows")
    return f"stats_mode {moved}, category {categories}"
