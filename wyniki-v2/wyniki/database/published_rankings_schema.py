"""The published ranking of a series, stored as the JSON the publisher sent.

One row is one publication. The newest row of a series is the ranking the public
site shows; older rows stay as history. Names and countries are not in the payload:
they are read from global_players when the ranking is answered.
"""
from __future__ import annotations

import sqlite3


def create_published_rankings(cursor: sqlite3.Cursor) -> str:
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS published_rankings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            series_id INTEGER NOT NULL REFERENCES series(id) ON DELETE CASCADE,
            as_of TEXT NOT NULL,
            published_at TEXT NOT NULL,
            is_sample INTEGER NOT NULL DEFAULT 0,
            payload TEXT NOT NULL
        )
        """
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_published_rankings_series ON published_rankings(series_id, id)"
    )
    return "created"
