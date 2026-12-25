"""Read and write published rankings. Raw SQL stays in this package."""
from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

from .connection import db_conn


def insert_published_ranking(
    series_id: int,
    as_of: str,
    payload: dict[str, Any],
    *,
    is_sample: bool = False,
    published_at: str | None = None,
) -> int:
    stamp = published_at or datetime.now(UTC).replace(microsecond=0).isoformat()
    with db_conn() as conn:
        cursor = conn.execute(
            """
            INSERT INTO published_rankings (series_id, as_of, published_at, is_sample, payload)
            VALUES (?, ?, ?, ?, ?)
            """,
            (int(series_id), as_of, stamp, 1 if is_sample else 0, json.dumps(payload, ensure_ascii=False)),
        )
        conn.commit()
        ranking_id = cursor.lastrowid
        if ranking_id is None:
            raise RuntimeError("published ranking insert returned no id")
        return int(ranking_id)


def newest_published_ranking(series_id: int) -> dict[str, Any] | None:
    with db_conn() as conn:
        row = conn.execute(
            """
            SELECT id, series_id, as_of, published_at, is_sample, payload
            FROM published_rankings
            WHERE series_id = ?
            ORDER BY published_at DESC, id DESC
            LIMIT 1
            """,
            (int(series_id),),
        ).fetchone()
    if row is None:
        return None
    return {
        "id": int(row["id"]),
        "series_id": int(row["series_id"]),
        "as_of": row["as_of"],
        "published_at": row["published_at"],
        "is_sample": bool(row["is_sample"]),
        "payload": json.loads(row["payload"]),
    }


def previous_real_ranking(series_id: int, before: str) -> dict[str, Any] | None:
    """The payload of the last publication for a day before this one. A sample is not a ranking."""
    with db_conn() as conn:
        row = conn.execute(
            """
            SELECT payload FROM published_rankings
            WHERE series_id = ? AND is_sample = 0 AND as_of < ?
            ORDER BY as_of DESC, id DESC LIMIT 1
            """,
            (int(series_id), before),
        ).fetchone()
    return None if row is None else json.loads(row["payload"])


def list_publications(series_id: int) -> list[dict[str, Any]]:
    """Every publication without its rows, in the order the page would show them."""
    with db_conn() as conn:
        rows = conn.execute(
            """
            SELECT id, as_of, published_at, is_sample FROM published_rankings
            WHERE series_id = ? ORDER BY published_at DESC, id DESC
            """,
            (int(series_id),),
        ).fetchall()
    return [{**dict(row), "is_sample": bool(row["is_sample"])} for row in rows]


def delete_publication(series_id: int, ranking_id: int) -> bool:
    with db_conn() as conn:
        cursor = conn.execute(
            "DELETE FROM published_rankings WHERE id = ? AND series_id = ?", (int(ranking_id), int(series_id)))
        conn.commit()
        return cursor.rowcount > 0


def ranking_player_rows(player_ids: list[int]) -> dict[int, dict[str, Any]]:
    """Name, country and restriction flags for every listed player, in one query."""
    wanted = [int(item) for item in player_ids if item]
    if not wanted:
        return {}
    marks = ",".join("?" for _ in wanted)
    with db_conn() as conn:
        rows = conn.execute(
            f"""
            SELECT g.id, g.first_name, g.last_name, g.country,
                   COALESCE(r.country, 0) AS country_restricted,
                   COALESCE(r.profile_hidden, 0) AS profile_hidden
            FROM global_players g
            LEFT JOIN player_data_restrictions r ON r.global_player_id = g.id
            WHERE g.id IN ({marks})
            """,
            wanted,
        ).fetchall()
    found: dict[int, dict[str, Any]] = {}
    for row in rows:
        first = str(row["first_name"] or "").strip()
        last = str(row["last_name"] or "").strip()
        country = "" if row["country_restricted"] else str(row["country"] or "").strip().upper()
        found[int(row["id"])] = {
            "name": f"{first} {last}".strip(),
            "country": country,
            "profile_hidden": bool(row["profile_hidden"]),
        }
    return found


def public_tournament_ids_of_series(series_id: int) -> set[int]:
    with db_conn() as conn:
        rows = conn.execute(
            """
            SELECT t.id
            FROM tournaments t
            JOIN series_tournaments st ON st.tournament_id = t.id
            WHERE st.series_id = ?
              AND COALESCE(t.is_public, 1) = 1
              AND COALESCE(t.is_simulation, 0) = 0
            """,
            (int(series_id),),
        ).fetchall()
    return {int(row[0]) for row in rows}


def series_exists(series_id: int) -> bool:
    with db_conn() as conn:
        row = conn.execute("SELECT 1 FROM series WHERE id = ?", (int(series_id),)).fetchone()
    return row is not None


def existing_global_player_ids(player_ids: list[int]) -> set[int]:
    wanted = [int(item) for item in player_ids if item]
    if not wanted:
        return set()
    marks = ",".join("?" for _ in wanted)
    with db_conn() as conn:
        rows = conn.execute(
            f"SELECT id FROM global_players WHERE id IN ({marks})",
            wanted,
        ).fetchall()
    return {int(row[0]) for row in rows}


def count_published_rankings(series_id: int | None = None) -> int:
    with db_conn() as conn:
        if series_id is None:
            row = conn.execute("SELECT COUNT(*) FROM published_rankings").fetchone()
        else:
            row = conn.execute(
                "SELECT COUNT(*) FROM published_rankings WHERE series_id = ?",
                (int(series_id),),
            ).fetchone()
    return int(row[0])
