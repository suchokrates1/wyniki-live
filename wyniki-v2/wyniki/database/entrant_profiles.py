"""Reads by entrant id for the public player profile (stage 3.1, area 5).

A profile is one person with entries in several tournaments. Their matches are the finished
ones where a side is their own entrant. Doubles are the matches of the pairs they played in,
shown apart from singles.
"""
from __future__ import annotations

from .connection import db_conn
from .entrant_reads import same_sides


def _marks(values: list[int]) -> str:
    return ",".join("?" * len(values))


def entrant_ids_on_match(match_id: int) -> tuple[int | None, int | None]:
    """The entrant ids the insert trigger wrote on this match."""
    with db_conn() as conn:
        row = conn.execute(
            "SELECT entrant1_id, entrant2_id FROM matches WHERE id = ?", (match_id,),
        ).fetchone()
    if not row:
        return None, None
    return row[0], row[1]


def entrant_ids_of(player_ids: list[int]) -> set[int]:
    """The entrants of these tournament entries. A profile is these people, not their names."""
    ids = sorted({int(pid) for pid in player_ids if pid})
    if not ids:
        return set()
    with db_conn() as conn:
        cursor = conn.cursor()
        cursor.execute(f"SELECT id FROM entrants WHERE player_id IN ({_marks(ids)})", ids)
        return {int(row[0]) for row in cursor.fetchall()}


def own_match_sides(player_ids: list[int]) -> dict[int, int]:
    """match id -> the entrant of their side, for every match of their own entrants."""
    ids = sorted({int(pid) for pid in player_ids if pid})
    if not ids:
        return {}
    return _match_sides(f"SELECT e.id FROM entrants e WHERE e.player_id IN ({_marks(ids)})", ids)


def pair_match_sides(player_ids: list[int]) -> dict[int, int]:
    """The same for the pairs they played doubles in: match id -> the pair's entrant."""
    ids = sorted({int(pid) for pid in player_ids if pid})
    if not ids:
        return {}
    return _match_sides(
        f"""SELECT e.id FROM entrants e JOIN tournament_teams t ON t.id = e.team_id
        WHERE t.player1_id IN ({_marks(ids)}) OR t.player2_id IN ({_marks(ids)})""",
        [*ids, *ids],
    )


def _match_sides(entrant_query: str, params: list[int]) -> dict[int, int]:
    with db_conn() as conn:
        cursor = conn.cursor()
        cursor.execute(entrant_query, params)
        entrants = [int(row[0]) for row in cursor.fetchall()]
        if not entrants:
            return {}
        cursor.execute(
            f"""
            SELECT id, CASE WHEN entrant1_id IN ({_marks(entrants)}) THEN entrant1_id ELSE entrant2_id END
            FROM matches WHERE entrant1_id IN ({_marks(entrants)}) OR entrant2_id IN ({_marks(entrants)})
            """,
            (*entrants, *entrants, *entrants),
        )
        return {int(row[0]): int(row[1]) for row in cursor.fetchall() if row[1]}


def judged_by_ids(rows: list[tuple[int, int | None, str | None, str | None]]) -> set[int]:
    """Of these history rows (id, match id, player a, player b), those the ids can judge: their
    match has an entrant on both sides and names the same two sides as the row."""
    ids = sorted({int(mid) for _, mid, _, _ in rows if mid})
    if not ids:
        return set()
    with db_conn() as conn:
        cursor = conn.cursor()
        cursor.execute(
            f"""SELECT id, player1_name, player2_name FROM matches
            WHERE id IN ({_marks(ids)}) AND entrant1_id IS NOT NULL AND entrant2_id IS NOT NULL""",
            ids,
        )
        sides = {int(row[0]): (row[1], row[2]) for row in cursor.fetchall()}
    return {int(hid) for hid, mid, a, b in rows if mid and same_sides(a, b, *sides.get(int(mid), (None, None)))}
