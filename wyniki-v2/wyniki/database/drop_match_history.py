"""Migration 18: keep what the history copy still owned, then drop the table.

A history row is a copy of a match. Three values are not always on the match
until this runs: ``stats_mode`` when the match has no statistics row,
``category``, the class label the public profile shows on each result, and the
score when the match has no sets. The newest copy that has the value wins.
"""
from __future__ import annotations

import json
import sqlite3

_EMPTY_SETS = ("", "[]", "null")


def _blank(value: object) -> bool:
    return value is None or str(value).strip().lower() in _EMPTY_SETS


def _usable_sets(raw: object) -> str | None:
    if _blank(raw):
        return None
    text = raw if isinstance(raw, str) else json.dumps(raw)
    try:
        parsed = json.loads(text)
    except (json.JSONDecodeError, TypeError):
        return None
    if not isinstance(parsed, list) or not parsed:
        return None
    return text


def _sets_from_scores(score_a: object, score_b: object) -> str | None:
    if _blank(score_a) or _blank(score_b):
        return None
    try:
        parsed_a = json.loads(score_a) if isinstance(score_a, str) else score_a
        parsed_b = json.loads(score_b) if isinstance(score_b, str) else score_b
        if not isinstance(parsed_a, list) or not isinstance(parsed_b, list):
            return None
        if not parsed_a or not parsed_b:
            return None
        sets = [
            {
                "set_number": index + 1,
                "player1_games": int(parsed_a[index] if index < len(parsed_a) else 0),
                "player2_games": int(parsed_b[index] if index < len(parsed_b) else 0),
            }
            for index in range(max(len(parsed_a), len(parsed_b)))
        ]
    except (json.JSONDecodeError, TypeError, ValueError):
        return None
    return json.dumps(sets)


def _backfill_scores(cursor: sqlite3.Cursor) -> int:
    """Give a match with no sets the score its newest history copy still has."""
    cursor.execute("PRAGMA table_info(matches)")
    match_columns = {row[1] for row in cursor.fetchall()}
    cursor.execute("PRAGMA table_info(match_history)")
    history_columns = {row[1] for row in cursor.fetchall()}
    if "sets_history" not in match_columns or "match_id" not in history_columns:
        return 0
    sets_sql = "mh.sets_history" if "sets_history" in history_columns else "NULL"
    if "score_a" in history_columns and "score_b" in history_columns:
        score_sql = "mh.score_a, mh.score_b"
    else:
        score_sql = "NULL, NULL"
    cursor.execute(
        f"""
        SELECT mh.match_id, {sets_sql}, {score_sql}
        FROM match_history mh
        JOIN matches m ON m.id = mh.match_id
        WHERE mh.match_id IS NOT NULL
          AND (m.sets_history IS NULL OR TRIM(m.sets_history) IN ('', '[]', 'null'))
        ORDER BY mh.match_id, mh.id DESC
        """
    )
    chosen: dict[int, str] = {}
    for match_id, sets_history, score_a, score_b in cursor.fetchall():
        match_id = int(match_id)
        if match_id in chosen:
            continue
        copied = _usable_sets(sets_history) or _sets_from_scores(score_a, score_b)
        if copied:
            chosen[match_id] = copied
    for match_id, payload in chosen.items():
        cursor.execute(
            """
            UPDATE matches SET sets_history = ?
            WHERE id = ? AND (sets_history IS NULL OR TRIM(sets_history) IN ('', '[]', 'null'))
            """,
            (payload, match_id),
        )
    return len(chosen)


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
    scores = _backfill_scores(cursor)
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
    return f"stats_mode {moved}, category {categories}, scores {scores}"
