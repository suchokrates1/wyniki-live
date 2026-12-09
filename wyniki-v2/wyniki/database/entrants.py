"""Entrants: one id per side of a match, a person in singles or a pair in doubles (stage 3.1).

Until now a side was a name, and every reader matched names again (44 places). An entrant is
the tournament's entry for one competitor: `player_id` for a single player, `team_id` for a pair,
never both. `display_name` is a snapshot of the name at the time it was made; the name columns
on matches, the knockout, the plan and the groups stay as they are for display and for the
tablet, and get an entrant id next to them.

This module holds three migrations (registered in migrations.py) and the list of sides that
could not be given an entrant. Resolution is deliberately strict: the exact name, or a name that
differs only in case, accents or word order and still points at exactly one entry. A side that
is ambiguous or unknown keeps an empty id and is listed; nobody's result is guessed.
"""
from __future__ import annotations

import sqlite3
import unicodedata
from collections import defaultdict
from typing import Any

from .migrations import add_column

ENTRANT_REF = "INTEGER REFERENCES entrants(id) ON DELETE SET NULL"

# table -> (name column, entrant id column) for every side that names a competitor
SIDES: dict[str, tuple[tuple[str, str], ...]] = {
    "matches": (("player1_name", "entrant1_id"), ("player2_name", "entrant2_id"), ("winner_name", "winner_entrant_id")),
    "bracket_knockout": (("player1_name", "entrant1_id"), ("player2_name", "entrant2_id"), ("winner_name", "winner_entrant_id")),
    "tournament_schedule": (("player1_name", "entrant1_id"), ("player2_name", "entrant2_id")),
}


# --------------------------------------------------------------------------
# Migration 9: the table and the empty columns
# --------------------------------------------------------------------------

def create_entrants(cursor: sqlite3.Cursor) -> str:
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS entrants (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            tournament_id INTEGER NOT NULL REFERENCES tournaments(id) ON DELETE CASCADE,
            category_id INTEGER REFERENCES tournament_categories(id) ON DELETE SET NULL,
            player_id INTEGER REFERENCES players(id) ON DELETE CASCADE,
            team_id INTEGER REFERENCES tournament_teams(id) ON DELETE CASCADE,
            display_name TEXT NOT NULL,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            CHECK ((player_id IS NULL) <> (team_id IS NULL))
        )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_entrants_tournament ON entrants(tournament_id)")
    cursor.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_entrants_player ON entrants(player_id) WHERE player_id IS NOT NULL")
    cursor.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_entrants_team ON entrants(team_id) WHERE team_id IS NOT NULL")
    added = 0
    for table, sides in SIDES.items():
        for _name, column in sides:
            added += add_column(cursor, table, column, ENTRANT_REF)
    added += add_column(cursor, "bracket_group_players", "entrant_id", ENTRANT_REF)
    return f"columns added {added}"


# --------------------------------------------------------------------------
# Migration 10: three matches that are not results
# --------------------------------------------------------------------------

# Decided 2026-12-09 (Etap 3 plan, manual list): the end-to-end test match left on production
# in July, and two abandoned 0:0 warm-ups at III MP entered by surname only. Ids are local to a
# database, so each is also named by the exact moment it was created (to the microsecond) and by
# what makes it junk: on any other database the statement touches nothing.
_JUNK_MATCHES = """
    SELECT id FROM matches
    WHERE (id = 349 AND tournament_id = 2 AND created_at = '2026-07-26T14:16:24.956170+00:00'
           AND player1_name LIKE '%E2E-20260726%')
       OR (tournament_id = 25 AND court_id = 't25-1' AND status = 'abandoned' AND phase IS NULL
           AND COALESCE(player1_sets, 0) = 0 AND COALESCE(player2_sets, 0) = 0
           AND ((id = 229 AND created_at = '2026-05-23T07:33:40.028943+00:00')
             OR (id = 230 AND created_at = '2026-05-23T07:44:12.474546+00:00')))
"""


def delete_junk_matches(cursor: sqlite3.Cursor) -> str:
    ids = [row[0] for row in cursor.execute(_JUNK_MATCHES).fetchall()]
    if not ids:
        return "none"
    marks = ",".join("?" for _ in ids)
    cursor.execute(f"DELETE FROM match_statistics WHERE match_id IN ({marks})", ids)
    cursor.execute(f"DELETE FROM match_history WHERE match_id IN ({marks})", ids)
    cursor.execute(
        f"UPDATE tournament_schedule SET match_id = NULL, status = 'planned' WHERE match_id IN ({marks})", ids)
    cursor.execute(f"DELETE FROM matches WHERE id IN ({marks})", ids)
    return f"deleted {len(ids)}"


# --------------------------------------------------------------------------
# Migration 11: an entrant for every entry, ids on every side that names one
# --------------------------------------------------------------------------

def _key(value: Any) -> str:
    return " ".join(str(value or "").lower().split())


def _fold(value: Any) -> str:
    text = unicodedata.normalize("NFKD", _key(value).replace("ł", "l"))
    return "".join(ch for ch in text if not unicodedata.combining(ch))


class _Roster:
    """Name -> entrant ids of one tournament, with the strict fallbacks."""

    def __init__(self) -> None:
        self.exact: dict[str, set[int]] = defaultdict(set)
        self.loose: dict[str, set[int]] = defaultdict(set)
        self.player_entrant: dict[int, int] = {}

    def add(self, entrant_id: int, names: list[str]) -> None:
        for name in names:
            if _key(name):
                self.exact[_key(name)].add(entrant_id)
                folded = _fold(name)
                self.loose[folded].add(entrant_id)
                self.loose[" ".join(reversed(folded.split()))].add(entrant_id)

    def resolve(self, raw: Any) -> int | None:
        for table, key in ((self.exact, _key(raw)), (self.loose, _fold(raw))):
            found = table.get(key)
            if found:
                return next(iter(found)) if len(found) == 1 else None
        return None


def _person(row: Any) -> str:
    """The same person however the name was typed: case, accents and word order ignored."""
    name = _key(row[1]) or _key(f"{row[2] or ''} {row[3] or ''}")
    return " ".join(sorted(_fold(name).split()))


def _buckets(rows: list) -> list[list]:
    """Rows of one person split into entries. Rows in the same category are one entry (an
    import done twice). A row without a category joins only when the person has exactly one
    category; otherwise it stays an entry of its own, and its name then resolves to nothing."""
    by_category: dict[str, list] = defaultdict(list)
    blank: list = []
    for row in rows:
        (by_category[row[4]] if row[4] else blank).append(row)
    if len(by_category) == 1:
        next(iter(by_category.values())).extend(blank)
        blank = []
    elif not by_category and blank:
        return [blank]
    return list(by_category.values()) + [[row] for row in blank]


def _player_entrants(cursor: sqlite3.Cursor, tournament_id: int, roster: _Roster) -> int:
    """One entrant per entry. Of duplicate rows the one a group points at is kept, else the oldest."""
    rows = cursor.execute("""
        SELECT p.id, p.name, p.first_name, p.last_name, COALESCE(p.category, '') AS category,
               (SELECT MIN(g.tournament_category_id) FROM bracket_group_players gp
                  JOIN bracket_groups g ON g.id = gp.group_id WHERE gp.player_id = p.id) AS category_id,
               EXISTS (SELECT 1 FROM bracket_group_players gp WHERE gp.player_id = p.id) AS in_group
        FROM players p WHERE p.tournament_id = ? ORDER BY in_group DESC, p.id
    """, (tournament_id,)).fetchall()
    people: dict[str, list] = defaultdict(list)
    for row in rows:
        people[_person(row)].append(row)
    made = 0
    for same_person in people.values():
        for bucket in _buckets(same_person):
            bucket.sort(key=lambda row: (-int(row[6] or 0), row[0]))  # the row a group points at, else the oldest
            kept = bucket[0]
            category_id = next((row[5] for row in bucket if row[5] is not None), None)
            cursor.execute(
                "INSERT INTO entrants (tournament_id, category_id, player_id, display_name) VALUES (?, ?, ?, ?)",
                (tournament_id, category_id, kept[0], str(kept[1] or f"{kept[2] or ''} {kept[3] or ''}").strip()))
            entrant_id = int(cursor.lastrowid or 0)
            made += 1
            for row in bucket:
                roster.player_entrant[row[0]] = entrant_id
                roster.add(entrant_id, [row[1], f"{row[2] or ''} {row[3] or ''}"])
    return made


def _team_entrants(cursor: sqlite3.Cursor, tournament_id: int, roster: _Roster) -> dict[int, int]:
    by_team = {}
    for team_id, category_id, display_name, p1, p2 in cursor.execute(
        "SELECT id, category_id, display_name, player1_id, player2_id FROM tournament_teams WHERE tournament_id = ?",
        (tournament_id,),
    ).fetchall():
        cursor.execute(
            "INSERT INTO entrants (tournament_id, category_id, team_id, display_name) VALUES (?, ?, ?, ?)",
            (tournament_id, category_id, team_id, display_name))
        entrant_id = int(cursor.lastrowid or 0)
        by_team[team_id] = entrant_id
        names = [display_name]
        halves = [cursor.execute("SELECT name FROM players WHERE id = ?", (pid,)).fetchone() for pid in (p1, p2)]
        if all(halves):
            names += [f"{halves[0][0]} / {halves[1][0]}", f"{halves[1][0]} / {halves[0][0]}"]
        roster.add(entrant_id, names)
    return by_team


def is_placeholder(value: Any) -> bool:
    """No competitor yet: empty, or a slot label such as "Zwycięzca: Półfinał 1"."""
    from .brackets import _is_knockout_placeholder_name

    text = str(value or "").strip()
    return not text or bool(_is_knockout_placeholder_name(text))


def fill_entrants(cursor: sqlite3.Cursor) -> str:
    made = sides = unresolved = 0
    for (tournament_id,) in cursor.execute("SELECT id FROM tournaments ORDER BY id").fetchall():
        if cursor.execute("SELECT 1 FROM entrants WHERE tournament_id = ? LIMIT 1", (tournament_id,)).fetchone():
            continue
        roster = _Roster()
        made += _player_entrants(cursor, tournament_id, roster)
        teams = _team_entrants(cursor, tournament_id, roster)
        made += len(teams)
        for gp_id, player_id, team_id, name in cursor.execute("""
            SELECT gp.id, gp.player_id, gp.team_id, gp.player_name FROM bracket_group_players gp
            JOIN bracket_groups g ON g.id = gp.group_id WHERE g.tournament_id = ?
        """, (tournament_id,)).fetchall():
            entrant = teams.get(team_id) or roster.player_entrant.get(player_id) or roster.resolve(name)
            sides += 1
            unresolved += entrant is None
            cursor.execute("UPDATE bracket_group_players SET entrant_id = ? WHERE id = ?", (entrant, gp_id))
        for table, columns in SIDES.items():
            names = ", ".join(name for name, _ in columns)
            for row in cursor.execute(f"SELECT id, {names} FROM {table} WHERE tournament_id = ?", (tournament_id,)).fetchall():
                values = []
                for (_name, _col), raw in zip(columns, row[1:]):
                    entrant = None if is_placeholder(raw) else roster.resolve(raw)
                    if not is_placeholder(raw):
                        sides += 1
                        unresolved += entrant is None
                    values.append(entrant)
                sets = ", ".join(f"{col} = ?" for _, col in columns)
                cursor.execute(f"UPDATE {table} SET {sets} WHERE id = ?", (*values, row[0]))
    return f"entrants {made}, sides {sides}, unresolved {unresolved}"


def unresolved_sides(cursor: sqlite3.Cursor, tournament_id: int | None = None) -> list[dict[str, Any]]:
    """Sides that name a competitor but have no entrant: the list a person has to go through.
    It holds personal names, so it is shown in the panel or kept in private notes only."""
    out = []
    where = " AND g.tournament_id = ?" if tournament_id else ""
    args: tuple = (tournament_id,) if tournament_id else ()
    for gp_id, tid, name in cursor.execute(f"""
        SELECT gp.id, g.tournament_id, gp.player_name FROM bracket_group_players gp
        JOIN bracket_groups g ON g.id = gp.group_id WHERE gp.entrant_id IS NULL{where}
    """, args).fetchall():
        out.append({"table": "bracket_group_players", "id": gp_id, "tournament_id": tid, "column": "player_name", "name": name})
    for table, columns in SIDES.items():
        names = ", ".join(f"{name}, {col}" for name, col in columns)
        for row in cursor.execute(
            # a match without a tournament (a friendly) has no entrants to point at yet
            f"SELECT id, tournament_id, {names} FROM {table} WHERE "
            + ("tournament_id = ?" if tournament_id else "tournament_id IS NOT NULL"), args,
        ).fetchall():
            for index, (name, _col) in enumerate(columns):
                raw, entrant = row[2 + 2 * index], row[3 + 2 * index]
                if entrant is None and not is_placeholder(raw):
                    out.append({"table": table, "id": row[0], "tournament_id": row[1], "column": name, "name": raw})
    return out
