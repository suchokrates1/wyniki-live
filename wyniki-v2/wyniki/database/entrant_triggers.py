"""Dual write in the database itself (stage 3.1, migration 14).

Some forty places in the code write a side's name: the tablet through the ORM, the office, the
planner, the knockout. Instead of each of them also writing the entrant id, SQLite triggers do it:

- a new player or a new pair gets its entrant at once;
- a name written to a match, a knockout slot, a plan row or a group row gets the entrant whose
  name it is, when exactly one entrant of that tournament has it (an ambiguous or unknown name
  stays empty and shows on the unresolved list, as in migration 11);
- a new entrant fills the empty ids of rows that already named it (a plan made before the pair).

Matching here is exact, case-insensitive for ASCII only (SQLite's lower()); a pair matches in
either order. The looser rules of migration 11 (accents, word order) are not repeated: a name
that needs them is what the list is for.
"""
from __future__ import annotations

import sqlite3

from .entrants import SIDES

TRIGGER_PREFIX = "trg_entrant_"


def _resolve(tournament: str, name: str) -> str:
    """SQL: the one entrant of `tournament` called `name`, else NULL."""
    norm = f"lower(trim({name}))"
    return f"""(SELECT CASE WHEN COUNT(DISTINCT e.id) = 1 THEN MAX(e.id) END
        FROM entrants e
        LEFT JOIN players p ON p.id = e.player_id
        LEFT JOIN tournament_teams t ON t.id = e.team_id
        LEFT JOIN players a ON a.id = t.player1_id
        LEFT JOIN players b ON b.id = t.player2_id
        WHERE e.tournament_id = {tournament} AND trim(COALESCE({name}, '')) <> '' AND (
            lower(trim(e.display_name)) = {norm}
            OR lower(trim(p.name)) = {norm}
            OR lower(trim(COALESCE(p.first_name, '') || ' ' || COALESCE(p.last_name, ''))) = {norm}
            OR lower(trim(t.display_name)) = {norm}
            OR lower(trim(a.name) || ' / ' || trim(b.name)) = {norm}
            OR lower(trim(b.name) || ' / ' || trim(a.name)) = {norm}))"""


def _statements() -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    out.append(("player_entrant", """
        AFTER INSERT ON players BEGIN
            INSERT INTO entrants (tournament_id, player_id, display_name)
            VALUES (NEW.tournament_id, NEW.id, COALESCE(NULLIF(trim(NEW.name), ''),
                    trim(COALESCE(NEW.first_name, '') || ' ' || COALESCE(NEW.last_name, ''))));
        END"""))
    out.append(("team_entrant", """
        AFTER INSERT ON tournament_teams BEGIN
            INSERT INTO entrants (tournament_id, category_id, team_id, display_name)
            VALUES (NEW.tournament_id, NEW.category_id, NEW.id, NEW.display_name);
        END"""))
    backfill = []
    for table, columns in SIDES.items():
        sets = ",\n                ".join(
            f"{col} = COALESCE(NEW.{col}, {_resolve('NEW.tournament_id', f'NEW.{name}')})" for name, col in columns)
        out.append((f"{table}_insert", f"""
        AFTER INSERT ON {table} BEGIN
            UPDATE {table} SET
                {sets}
            WHERE id = NEW.id;
        END"""))
        for name, col in columns:
            # a changed name means another competitor: the id follows it (or empties),
            # unless the same UPDATE set the id itself
            out.append((f"{table}_{name}", f"""
        AFTER UPDATE OF {name}, tournament_id ON {table}
        WHEN (NEW.{name} IS NOT OLD.{name} OR NEW.tournament_id IS NOT OLD.tournament_id)
            AND NEW.{col} IS OLD.{col} BEGIN
            UPDATE {table} SET {col} = {_resolve('NEW.tournament_id', f'NEW.{name}')} WHERE id = NEW.id;
        END"""))
            backfill.append(
                f"UPDATE {table} SET {col} = {_resolve(f'{table}.tournament_id', f'{table}.{name}')}\n"
                f"            WHERE tournament_id = NEW.tournament_id AND {col} IS NULL AND trim(COALESCE({name}, '')) <> '';")
    out.append(("group_player_insert", f"""
        AFTER INSERT ON bracket_group_players BEGIN
            UPDATE bracket_group_players SET entrant_id = COALESCE(
                NEW.entrant_id,
                (SELECT id FROM entrants WHERE team_id = NEW.team_id),
                (SELECT id FROM entrants WHERE player_id = NEW.player_id),
                {_resolve('(SELECT tournament_id FROM bracket_groups WHERE id = NEW.group_id)', 'NEW.player_name')})
            WHERE id = NEW.id;
        END"""))
    out.append(("backfill", """
        AFTER INSERT ON entrants BEGIN
            """ + "\n            ".join(backfill) + """
        END"""))
    return out


def create_entrant_triggers(cursor: sqlite3.Cursor) -> str:
    statements = _statements()
    for suffix, body in statements:
        cursor.execute(f"DROP TRIGGER IF EXISTS {TRIGGER_PREFIX}{suffix}")
        cursor.execute(f"CREATE TRIGGER {TRIGGER_PREFIX}{suffix} {body}")
    return f"triggers {len(statements)}"
