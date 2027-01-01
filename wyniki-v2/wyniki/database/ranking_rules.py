"""The ranking rules of a series. Every save is a new row; the newest one is in force."""
from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime
from typing import Any

from .connection import db_conn


def create_ranking_rules(cursor: sqlite3.Cursor) -> str:
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS ranking_rules (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            series_id INTEGER NOT NULL REFERENCES series(id) ON DELETE CASCADE,
            saved_at TEXT NOT NULL,
            rules TEXT NOT NULL
        )
        """
    )
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_ranking_rules_series ON ranking_rules(series_id, id)")
    return "created"


def newest_rules(series_id: int) -> dict[str, Any] | None:
    """{"saved_at", "rules"} of the rules in force, or None before the first save."""
    with db_conn() as conn:
        row = conn.execute(
            "SELECT saved_at, rules FROM ranking_rules WHERE series_id = ? ORDER BY id DESC LIMIT 1", (int(series_id),)
        ).fetchone()
    return None if row is None else {"saved_at": row["saved_at"], "rules": json.loads(row["rules"])}


def save_rules(series_id: int, rules: dict[str, Any]) -> dict[str, Any]:
    stamp = datetime.now(UTC).replace(microsecond=0).isoformat()
    with db_conn() as conn:
        conn.execute(
            "INSERT INTO ranking_rules (series_id, saved_at, rules) VALUES (?, ?, ?)",
            (int(series_id), stamp, json.dumps(rules, ensure_ascii=False)),
        )
        conn.commit()
    return {"saved_at": stamp, "rules": rules}
