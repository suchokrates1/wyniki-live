"""Read and write the per-player restriction flags, and clear the stored copies they cover.

The flags live in player_data_restrictions. Clearing never writes the removed values
anywhere, including logs: callers pass ids and flag names only.
"""
from __future__ import annotations

import json
import sqlite3
from typing import Any

from .connection import db_conn

FLAGS = ("birth_date", "photo", "country", "profile_hidden")
EMPTY = {name: False for name in FLAGS}


def _row_flags(row: sqlite3.Row | None) -> dict[str, bool]:
    if row is None:
        return dict(EMPTY)
    return {name: bool(row[name]) for name in FLAGS}


def flags_of(global_player_id: int) -> dict[str, bool]:
    with db_conn() as conn:
        return flags_on(conn.cursor(), global_player_id)


def flags_on(cursor: sqlite3.Cursor, global_player_id: int | None) -> dict[str, bool]:
    if not global_player_id:
        return dict(EMPTY)
    row = cursor.execute(
        "SELECT birth_date, photo, country, profile_hidden FROM player_data_restrictions WHERE global_player_id = ?",
        (int(global_player_id),),
    ).fetchone()
    return _row_flags(row)


def flags_for(ids: list[int]) -> dict[int, dict[str, bool]]:
    wanted = [int(item) for item in ids if item]
    if not wanted:
        return {}
    marks = ",".join("?" for _ in wanted)
    with db_conn() as conn:
        rows = conn.execute(
            f"SELECT global_player_id, birth_date, photo, country, profile_hidden "
            f"FROM player_data_restrictions WHERE global_player_id IN ({marks})",
            wanted,
        ).fetchall()
    found = {int(row["global_player_id"]): _row_flags(row) for row in rows}
    return {item: found.get(item, dict(EMPTY)) for item in wanted}


def hidden_ids() -> set[int]:
    with db_conn() as conn:
        rows = conn.execute(
            "SELECT global_player_id FROM player_data_restrictions WHERE profile_hidden = 1"
        ).fetchall()
    return {int(row[0]) for row in rows}


def restricted_player_ids() -> list[int]:
    with db_conn() as conn:
        rows = conn.execute(
            """
            SELECT global_player_id FROM player_data_restrictions
            WHERE birth_date = 1 OR photo = 1 OR country = 1 OR profile_hidden = 1
            ORDER BY global_player_id
            """
        ).fetchall()
    return [int(row[0]) for row in rows]


def player_exists(global_player_id: int) -> bool:
    with db_conn() as conn:
        row = conn.execute("SELECT 1 FROM global_players WHERE id = ?", (int(global_player_id),)).fetchone()
    return row is not None


def snapshot_of(global_player_id: int) -> dict[str, Any] | None:
    """What a restriction would touch. Values themselves are not returned."""
    with db_conn() as conn:
        player = conn.execute(
            "SELECT birth_date, photo_url, country FROM global_players WHERE id = ?",
            (int(global_player_id),),
        ).fetchone()
        if player is None:
            return None
        tournaments = conn.execute(
            "SELECT COUNT(DISTINCT tournament_id) FROM players WHERE global_player_id = ?",
            (int(global_player_id),),
        ).fetchone()[0]
        flags = flags_on(conn.cursor(), global_player_id)
    country = str(player["country"] or "").strip()
    return {
        "flags": flags,
        "has_birth_date": bool(str(player["birth_date"] or "").strip()),
        "has_photo": bool(str(player["photo_url"] or "").strip()),
        "country_set": bool(country),
        "tournaments": int(tournaments or 0),
    }


def store_flags(cursor: sqlite3.Cursor, global_player_id: int, flags: dict[str, bool]) -> None:
    cursor.execute(
        """
        INSERT INTO player_data_restrictions (global_player_id, birth_date, photo, country, profile_hidden)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(global_player_id) DO UPDATE SET
            birth_date = excluded.birth_date,
            photo = excluded.photo,
            country = excluded.country,
            profile_hidden = excluded.profile_hidden
        """,
        (
            int(global_player_id),
            1 if flags["birth_date"] else 0,
            1 if flags["photo"] else 0,
            1 if flags["country"] else 0,
            1 if flags["profile_hidden"] else 0,
        ),
    )


def apply_stored_flags(cursor: sqlite3.Cursor, global_player_id: int, flags: dict[str, bool]) -> None:
    """Clear every stored copy the set flags cover. Unset flags leave the data as it is."""
    gp_id = int(global_player_id)
    if flags["birth_date"]:
        cursor.execute("UPDATE global_players SET birth_date = NULL WHERE id = ?", (gp_id,))
        _scrub_reviews(cursor, gp_id, ("birth_date",))
    if flags["photo"]:
        cursor.execute("UPDATE global_players SET photo_url = NULL WHERE id = ?", (gp_id,))
    if flags["country"]:
        cursor.execute("UPDATE global_players SET country = '' WHERE id = ?", (gp_id,))
        cursor.execute("UPDATE players SET country = '' WHERE global_player_id = ?", (gp_id,))
        _scrub_reviews(cursor, gp_id, ("country",))


def _scrub_reviews(cursor: sqlite3.Cursor, global_player_id: int, keys: tuple[str, ...]) -> None:
    rows = cursor.execute(
        "SELECT id, before, after FROM player_reviews WHERE global_player_id = ?",
        (global_player_id,),
    ).fetchall()
    for row in rows:
        before = _drop_keys(row["before"], keys)
        after = _drop_keys(row["after"], keys)
        cursor.execute(
            "UPDATE player_reviews SET before = ?, after = ? WHERE id = ?",
            (before, after, row["id"]),
        )


def _drop_keys(raw: str, keys: tuple[str, ...]) -> str:
    try:
        payload = json.loads(raw or "{}")
    except json.JSONDecodeError:
        payload = {}
    if not isinstance(payload, dict):
        payload = {}
    for key in keys:
        payload.pop(key, None)
    return json.dumps(payload, ensure_ascii=False)


def country_for_entry(cursor: sqlite3.Cursor, global_player_id: int | None, country: str) -> str:
    """The country a tournament entry may keep. A restricted player stores none."""
    if flags_on(cursor, global_player_id)["country"]:
        return ""
    return country


def country_for_global(cursor: sqlite3.Cursor, global_player_id: int | None, country: str) -> str:
    if flags_on(cursor, global_player_id)["country"]:
        return ""
    return country


def commit_restriction_change(global_player_id: int, flags: dict[str, bool]) -> None:
    """Store the flags and clear the covered copies in one transaction."""
    with db_conn() as conn:
        cursor = conn.cursor()
        store_flags(cursor, global_player_id, flags)
        apply_stored_flags(cursor, global_player_id, flags)
        conn.commit()


def reapply_one(global_player_id: int, flags: dict[str, bool]) -> None:
    with db_conn() as conn:
        apply_stored_flags(conn.cursor(), global_player_id, flags)
        conn.commit()
