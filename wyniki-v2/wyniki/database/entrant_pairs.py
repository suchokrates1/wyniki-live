"""Pairs that played doubles without ever being entered as a team (stage 3.1, migration 12).

IBTA Wilno ran its doubles straight from the plan: the matches name "A / B", but there is no
tournament_teams row and no doubles category, so migration 11 could not give those sides an
entrant. Here a pair becomes a team when both halves are known players of the tournament and the
doubles labels it played under name exactly one category ("B3/B4 Women Doubles — Final"). The
category is created as a doubles category when the tournament lacks it. A pair whose halves or
category stay unclear keeps an empty id and remains on the unresolved list.
"""
from __future__ import annotations

import sqlite3
from collections import Counter, defaultdict
from typing import Any

from .entrants import SIDES, _Roster, is_placeholder
from ..services.phase_codes import category_signature, label_category
from .teams import assign_team_start_number

PAIR = " / "


def _roster(cursor: sqlite3.Cursor, tournament_id: int) -> _Roster:
    roster = _Roster()
    for entrant_id, display_name, name, first, last in cursor.execute("""
        SELECT e.id, e.display_name, p.name, p.first_name, p.last_name
        FROM entrants e JOIN players p ON p.id = e.player_id WHERE e.tournament_id = ?
    """, (tournament_id,)).fetchall():
        roster.add(entrant_id, [display_name, name, f"{first or ''} {last or ''}"])
    return roster


def _doubles_category(label: Any) -> tuple[tuple | None, str]:
    """(signature, category text) of a doubles label; (None, "") for anything else."""
    text = label_category(None if label is None else str(label))
    signature = category_signature(text)
    return (signature, text) if signature and signature[2] else (None, "")


def _pair_key(roster: _Roster, cursor: sqlite3.Cursor, raw: Any) -> tuple[int, int] | None:
    text = str(raw or "")
    if PAIR not in text or is_placeholder(text):
        return None
    halves = [roster.resolve(part) for part in text.split(PAIR, 1)]
    if None in halves or halves[0] == halves[1]:
        return None
    players = [cursor.execute("SELECT player_id FROM entrants WHERE id = ?", (eid,)).fetchone()[0] for eid in halves]
    return (min(players), max(players))


def create_pair_entrants(cursor: sqlite3.Cursor) -> str:
    teams = categories = sides = 0
    for (tournament_id,) in cursor.execute("SELECT id FROM tournaments ORDER BY id").fetchall():
        roster = _roster(cursor, tournament_id)
        seen: dict[tuple[int, int], Counter[tuple]] = defaultdict(Counter)
        texts: dict[tuple, Counter] = defaultdict(Counter)
        names: dict[tuple[int, int], Counter] = defaultdict(Counter)
        empty: list[tuple[str, str, int, Any, tuple[int, int]]] = []
        for table, columns in SIDES.items():
            names_sql = ", ".join(f"{name}, {col}" for name, col in columns)
            for row in cursor.execute(
                f"SELECT id, phase, {names_sql} FROM {table} WHERE tournament_id = ?", (tournament_id,)
            ).fetchall():
                signature, text = _doubles_category(row[1])
                for index, (_name, col) in enumerate(columns):
                    raw, entrant = row[2 + 2 * index], row[3 + 2 * index]
                    key = _pair_key(roster, cursor, raw) if entrant is None else None
                    if key is None:
                        continue
                    empty.append((table, col, row[0], raw, key))
                    names[key][str(raw).strip()] += 1
                    if signature:
                        seen[key][signature] += 1
                        texts[signature][text] += 1
        made: dict[tuple[int, int], int] = {}
        for key, signatures in seen.items():
            if len(signatures) != 1:
                continue  # played under two doubles categories: a person decides
            only = next(iter(signatures))
            category_id, created = _category(cursor, tournament_id, only, texts[only])
            categories += created
            made[key] = _team(cursor, tournament_id, category_id, key, names[key].most_common(1)[0][0])
            teams += 1
        for table, col, row_id, _raw, key in empty:
            if key in made:
                cursor.execute(f"UPDATE {table} SET {col} = ? WHERE id = ?", (made[key], row_id))
                sides += 1
    return f"teams {teams}, doubles categories {categories}, sides {sides}"


def _category(cursor: sqlite3.Cursor, tournament_id: int, signature: tuple, texts: Counter) -> tuple[int, int]:
    # any category whose label names the same one, flagged as doubles or not: labels are unique
    # per tournament, so a new row with a label already there would stop the migration
    for category_id, label, is_doubles in cursor.execute(
        "SELECT id, label, is_doubles FROM tournament_categories WHERE tournament_id = ?", (tournament_id,)
    ).fetchall():
        if category_signature(label) == signature:
            if not is_doubles:
                cursor.execute("UPDATE tournament_categories SET is_doubles = 1 WHERE id = ?", (category_id,))
            return int(category_id), 0
    # the spelling used most often, e.g. "B3/B4 Women Doubles" over "B4 - B3 WOMEN DOUBLES"
    label = texts.most_common(1)[0][0]
    order = cursor.execute(
        "SELECT COALESCE(MAX(sort_order), 0) + 1 FROM tournament_categories WHERE tournament_id = ?", (tournament_id,)
    ).fetchone()[0]
    cursor.execute(
        "INSERT INTO tournament_categories (tournament_id, label, sort_order, is_doubles) VALUES (?, ?, ?, 1)",
        (tournament_id, label, order))
    return int(cursor.lastrowid or 0), 1


def _team(cursor: sqlite3.Cursor, tournament_id: int, category_id: int, key: tuple[int, int], display_name: str) -> int:
    """The pair's entrant: its existing team when there is one, else a new team."""
    pair_key = f"{key[0]}:{key[1]}"
    found = cursor.execute(
        "SELECT id FROM tournament_teams WHERE category_id = ? AND pair_key = ?", (category_id, pair_key)
    ).fetchone()
    if found:
        team_id = int(found[0])
    else:
        cursor.execute(
            "INSERT INTO tournament_teams (tournament_id, category_id, player1_id, player2_id, display_name, pair_key) "
            "VALUES (?, ?, ?, ?, ?, ?)", (tournament_id, category_id, key[0], key[1], display_name, pair_key))
        team_id = int(cursor.lastrowid or 0)
        assign_team_start_number(cursor, tournament_id, category_id, team_id)  # as the office does
    entrant = cursor.execute("SELECT id FROM entrants WHERE team_id = ?", (team_id,)).fetchone()
    if entrant:
        return int(entrant[0])
    cursor.execute(
        "INSERT INTO entrants (tournament_id, category_id, team_id, display_name) VALUES (?, ?, ?, ?)",
        (tournament_id, category_id, team_id, display_name))
    return int(cursor.lastrowid or 0)


# --------------------------------------------------------------------------
# Migration 13: the manual list
# --------------------------------------------------------------------------

# Sides no rule may resolve, decided by a person on 2026-12-09 (Etap 3 plan, manual list):
# IBTA Wilno, a pair with one first name misspelt (2 sides) and a plan row with a player's full
# four-part name. Each is named by row, by a hash of the exact text it holds (no personal names
# in the repository) and by the player or pair it means.
# (table, row id, name column, entrant column, sha256 prefix of the name, player ids)
MANUAL = (
    ("matches", 713, "player2_name", "entrant2_id", "c627fd247e0ac4dc", (641, 658)),
    ("tournament_schedule", 1060, "player2_name", "entrant2_id", "c627fd247e0ac4dc", (641, 658)),
    ("tournament_schedule", 1094, "player2_name", "entrant2_id", "ba304a7b10bfdb1b", (565,)),
)
MANUAL_TOURNAMENT = (31, "2026-08-25")


def _digest(value: Any) -> str:
    import hashlib

    return hashlib.sha256(str(value or "").encode("utf-8")).hexdigest()[:16]


def resolve_manual_sides(cursor: sqlite3.Cursor) -> str:
    tournament_id, start = MANUAL_TOURNAMENT
    if not cursor.execute("SELECT 1 FROM tournaments WHERE id = ? AND start_date = ?", (tournament_id, start)).fetchone():
        return "none"
    done = 0
    for table, row_id, name_col, entrant_col, digest, players in MANUAL:
        row = cursor.execute(
            f"SELECT {name_col}, {entrant_col} FROM {table} WHERE id = ? AND tournament_id = ?", (row_id, tournament_id)
        ).fetchone()
        if not row or row[1] is not None or _digest(row[0]) != digest:
            continue
        if len(players) == 1:
            entrant = cursor.execute(
                "SELECT e.id FROM entrants e JOIN players p ON p.id = e.player_id "
                "WHERE p.id = ? AND p.tournament_id = ?", (players[0], tournament_id)).fetchone()
        else:
            entrant = cursor.execute(
                "SELECT e.id FROM entrants e JOIN tournament_teams t ON t.id = e.team_id "
                "WHERE t.tournament_id = ? AND t.pair_key = ?", (tournament_id, f"{min(players)}:{max(players)}")).fetchone()
        if entrant:
            cursor.execute(f"UPDATE {table} SET {entrant_col} = ? WHERE id = ?", (entrant[0], row_id))
            done += 1
    return f"resolved {done} of {len(MANUAL)}"
