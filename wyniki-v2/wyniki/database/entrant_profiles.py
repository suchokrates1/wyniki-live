"""Reads by entrant id for the public player profile (stage 3.1, area 5).

A profile is one person with entries in several tournaments. Their matches used to be found
by full name and by surname alone, so two players sharing a surname shared results. Now the
matches are the ones where a side is their own entrant. History rows the ids cannot judge are
still found by name: no match behind them, a match side without an entrant, or a match whose
names differ from the row's (an old link to a court's reused match row). A name result the
ids reject is logged. Doubles are found by the pairs' entrants alone and shown apart from singles.
"""
from __future__ import annotations

from .connection import db_conn


def _marks(values: list[int]) -> str:
    return ",".join("?" * len(values))


def own_match_sides(player_ids: list[int]) -> dict[int, str]:
    """match id -> the name their side carries in that match, for every match of their own entrants."""
    ids = sorted({int(pid) for pid in player_ids if pid})
    if not ids:
        return {}
    return _match_sides(f"SELECT e.id FROM entrants e WHERE e.player_id IN ({_marks(ids)})", ids)


def pair_match_sides(player_ids: list[int]) -> dict[int, str]:
    """The same for the pairs they played doubles in: match id -> the pair's name in that match."""
    ids = sorted({int(pid) for pid in player_ids if pid})
    if not ids:
        return {}
    return _match_sides(
        f"""SELECT e.id FROM entrants e JOIN tournament_teams t ON t.id = e.team_id
        WHERE t.player1_id IN ({_marks(ids)}) OR t.player2_id IN ({_marks(ids)})""",
        [*ids, *ids],
    )


def _match_sides(entrant_query: str, params: list[int]) -> dict[int, str]:
    with db_conn() as conn:
        cursor = conn.cursor()
        cursor.execute(entrant_query, params)
        entrants = [int(row[0]) for row in cursor.fetchall()]
        if not entrants:
            return {}
        cursor.execute(
            f"""
            SELECT id, CASE WHEN entrant1_id IN ({_marks(entrants)}) THEN player1_name ELSE player2_name END
            FROM matches WHERE entrant1_id IN ({_marks(entrants)}) OR entrant2_id IN ({_marks(entrants)})
            """,
            (*entrants, *entrants, *entrants),
        )
        return {int(row[0]): str(row[1] or "") for row in cursor.fetchall()}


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
    return {int(hid) for hid, mid, a, b in rows if mid and _same_sides(a, b, sides.get(int(mid)))}


def _same_side(saved: str | None, played: str | None) -> bool:
    """A row's name for a side: the match's own, or its surname alone (older tablets)."""
    saved, played = (saved or "").strip(), (played or "").strip()
    return bool(saved) and (saved == played or (" " not in saved and played.split()[-1:] == [saved]))


def _same_sides(a: str | None, b: str | None, match: tuple[str | None, str | None] | None) -> bool:
    if match is None:
        return False
    first, second = match
    return (_same_side(a, first) and _same_side(b, second)) or (_same_side(a, second) and _same_side(b, first))
