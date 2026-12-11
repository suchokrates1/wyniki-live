"""Phase codes in their own columns (stage 3.2, step 1): stage, draw, round and category_id.

matches, bracket_knockout and tournament_schedule keep their phase label; next to it they now
have the label's codes (see services/phase_codes.py) and the category it names, as an id.
Migration 15 adds the columns, migration 16 fills them from the labels already stored. A label
that cannot be read is left with empty codes and named in the migration's report, for a person
to decide.

Keeping them current: ``phase_coded`` holds the label the codes were read from. Dozens of writes
(SQL and ORM, the tablet, the office, the draw) set a phase; none of them has to know about the
codes. A reader calls ``refresh_phase_codes`` first, which recodes only the rows whose label
changed since (``phase IS NOT phase_coded``). A trigger cannot do it: SQLite has no way to run
the parser without a function every connection, scripts and tests included, would have to register.
"""
from __future__ import annotations

import re
import sqlite3
from typing import Any

from ..services.phase_codes import is_group_play, parse_phase

TABLES = ("matches", "bracket_knockout", "tournament_schedule")

COLUMNS = (
    ("stage", "TEXT"),
    ("draw", "TEXT"),
    ("round", "TEXT"),
    ("category_id", "INTEGER REFERENCES tournament_categories(id) ON DELETE SET NULL"),
    ("phase_coded", "TEXT"),
)


def add_phase_columns(cursor: sqlite3.Cursor) -> str:
    from .migrations import add_column

    added = sum(add_column(cursor, table, column, ddl) for table in TABLES for column, ddl in COLUMNS)
    return f"{added} columns added"


def _categories(cursor: sqlite3.Cursor) -> dict[int, dict[str, int]]:
    cursor.execute("SELECT id, tournament_id, label FROM tournament_categories")
    found: dict[int, dict[str, int]] = {}
    for category_id, tournament_id, label in cursor.fetchall():
        found.setdefault(int(tournament_id), {})[" ".join(str(label or "").lower().split())] = int(category_id)
    return found


def category_of(labels: dict[str, int], category: str) -> int | None:
    """The tournament's category a label's prefix names: "B1 Men", or "B1 Men — Grupa A" → B1 Men."""
    text = " ".join(category.lower().split())
    while text:
        if text in labels:
            return labels[text]
        if " — " not in text:
            return None
        text = text.rsplit(" — ", 1)[0]
    return None


def _recode(cursor: sqlite3.Cursor, table: str, *, stale_only: bool) -> tuple[int, int, set[str]]:
    """Code the table's rows (all, or those whose label changed); (coded, looked at, unread labels)."""
    categories = _categories(cursor)
    cursor.execute("SELECT id, tournament_category_id FROM bracket_groups")
    group_category = {int(row[0]): row[1] for row in cursor.fetchall()}
    cursor.execute(f'PRAGMA table_info("{table}")')
    has_group = "bracket_group_id" in {row[1] for row in cursor.fetchall()}
    group_column = "bracket_group_id" if has_group else "NULL"
    where = " WHERE phase IS NOT phase_coded" if stale_only else ""
    cursor.execute(f"SELECT id, tournament_id, phase, {group_column} FROM {table}{where}")
    rows: list[Any] = cursor.fetchall()
    updates: list[tuple[Any, ...]] = []
    unread: set[str] = set()
    coded = 0
    for row_id, tournament_id, phase, group_id in rows:
        code = parse_phase(phase)
        if code is None:
            if (phase or "").strip():
                unread.add(str(phase).strip())
            updates.append((None, None, None, None, phase, row_id))
            continue
        category = category_of(categories.get(int(tournament_id or 0), {}), code.category) if code.category else None
        if not code.category and group_id:  # a label without a category: the group's
            category = group_category.get(int(group_id))
        updates.append((code.stage, code.draw, code.round, category, phase, row_id))
        coded += 1
    cursor.executemany(
        f"UPDATE {table} SET stage = ?, draw = ?, round = ?, category_id = ?, phase_coded = ? WHERE id = ?", updates,
    )
    return coded, len(rows), unread


def fill_phase_columns(cursor: sqlite3.Cursor) -> str:
    report: list[str] = []
    unread: set[str] = set()
    for table in TABLES:
        coded, total, missed = _recode(cursor, table, stale_only=False)
        unread |= missed
        report.append(f"{table} {coded}/{total}")
    if unread:
        report.append("unread: " + "; ".join(sorted(unread)))
    return ", ".join(report)


def refresh_phase_codes(cursor: sqlite3.Cursor, tables: tuple[str, ...] = TABLES) -> int:
    """Recode the rows whose phase label changed since they were coded; how many there were."""
    return sum(_recode(cursor, table, stale_only=True)[1] for table in tables)


def code_written_matches(conn: sqlite3.Connection | None = None) -> None:
    """Store stage, draw and round for match rows written in this transaction.

    The phase string stays as it was written. Pass ``conn`` to stay on the
    caller's transaction. Without it, this opens a connection and commits.
    """
    if conn is not None:
        refresh_phase_codes(conn.cursor(), ("matches",))
        return
    from .connection import db_conn

    with db_conn() as owned:
        refresh_phase_codes(owned.cursor(), ("matches",))
        owned.commit()


def split_bracket_label(value: str | None) -> tuple[str, str]:
    """Category prefix and the rest of a bracket label, split on the last em dash.

    ``B1 Men — Grupa A — Finał`` keeps the group name in the prefix. The bracket's
    group partition still uses this. The plan and the overlay read the columns.
    """
    label = (value or "").strip()
    if not label:
        return "", ""
    if " — " not in label:
        return "", label
    prefix, suffix = label.rsplit(" — ", 1)
    return prefix.strip(), suffix.strip()


_KIND_OF_ROUND = {
    "F": "final",
    "SF": "semifinal",
    "QF": "quarterfinal",
    "P3": "third_place",
    "P5": "fifth_place",
    "P7": "seventh_place",
}


def _column(row: Any, name: str) -> Any:
    try:
        return row[name]
    except (KeyError, IndexError, TypeError):
        return None


def round_kind(row: Any) -> str | None:
    """What kind of round a stored row is, from its ``stage``, ``draw`` and ``round`` columns.

    A knockout row whose round column is empty is only "some knockout match". ``R64`` and
    ``RD2`` are not a final; a place match (``P3``, ``P5_8``) is a placement.
    """
    stage = _column(row, "stage")
    if stage == "group":
        return "placement" if _column(row, "draw") == "place_group" else None
    if stage != "knockout":
        return None
    rnd = _column(row, "round")
    if not rnd:
        return "knockout"
    if rnd in _KIND_OF_ROUND:
        return _KIND_OF_ROUND[rnd]
    if str(rnd).startswith("P"):
        return "placement"
    return None


def label_partition(row: Any) -> str:
    """The part of the label before the round name.

    ``category_id`` is the whole category, so ``B1 Men — Grupa A`` and ``B1 Men — Grupa B``
    share it. The partition keeps a group's final with that group's semifinal.
    """
    phase = _column(row, "phase")
    prefix, _suffix = split_bracket_label(None if phase is None else str(phase))
    return prefix


def row_is_round(row: Any, kind: str, category_id: int | None, draw: str | None, partition: str) -> bool:
    """The row is that kind of round, in that category, draw and group partition.

    A consolation semifinal fills the consolation final, not the main one, and a
    Grupa A semifinal fills the Grupa A final, not Grupa B. A row the columns could
    not tie to a category matches nothing.
    """
    if category_id is None or _column(row, "category_id") != category_id:
        return False
    if _column(row, "draw") != draw:
        return False
    if label_partition(row) != partition:
        return False
    return round_kind(row) == kind


_DRAW_SIZE = {"QF": 8, "SF": 4}


def _order_of(stage: str | None, draw: str | None, round_code: str | None) -> int:
    """Group play, then knockout rounds from the widest draw down to the final."""
    if stage == "group":
        return 5 if draw == "place_group" else 0
    code = str(round_code or "")
    size = _DRAW_SIZE.get(code)
    opening = re.fullmatch(r"R(\d+)", code)
    if opening:
        size = int(opening.group(1))
    places = re.fullmatch(r"P(\d+)_(\d+)", code)
    if places:
        size = int(places.group(2)) - int(places.group(1)) + 1
    if size is not None and size > 2:
        return max(1, 6 - (size.bit_length() - 1))  # 64 and 32→1, 16→2, 8→3, 4→4
    if code == "P3":
        return 7
    if code == "F":
        return 8
    if code.startswith("P"):
        return 6
    return 9


def playing_order(row: Any) -> int:
    """When a round is played. The columns decide; a row not coded yet uses its label.

    An empty label is group play (0). A label the parser cannot read waits until the end (9).
    """
    stage = _column(row, "stage")
    if stage:
        return _order_of(str(stage), _column(row, "draw"), _column(row, "round"))
    phase = _column(row, "phase")
    if not str(phase or "").strip():
        return 0
    code = parse_phase(str(phase))
    if code is None:
        return 9
    return _order_of(code.stage, code.draw, code.round)


def category_label(cursor: sqlite3.Cursor, category_id: Any) -> str:
    """The category's own name, or empty when this row has no category."""
    if category_id in (None, "", 0):
        return ""
    cursor.execute("SELECT label FROM tournament_categories WHERE id = ?", (int(category_id),))
    found = cursor.fetchone()
    if not found:
        return ""
    try:
        label = found["label"]
    except (TypeError, KeyError, IndexError):
        label = found[0]
    return str(label or "").strip()


def row_is_group_stage(entry: Any) -> bool:
    """Round-robin group play, from the source and then the stage column.

    A knockout row whose label still says "Grupa A" is not group play. A row with no
    stage yet is read by the phase parser.
    """
    source = str(_column(entry, "source_type") or "").lower()
    if source == "knockout":
        return False
    if source in {"group", "group_rematch"}:
        return True
    stage = _column(entry, "stage")
    if stage:
        return stage == "group"
    phase = _column(entry, "phase")
    return is_group_play(None if phase is None else str(phase))


def group_stage(cursor: sqlite3.Cursor, *tables: str) -> str:
    """The SQL condition for round-robin group play (with rematches, without the place groups),
    after bringing the tables' codes up to date.

    The refresh runs on the caller's cursor, inside its transaction: a second connection could
    wait for a lock the caller itself holds."""
    refresh_phase_codes(cursor, tables or TABLES)
    return "stage = 'group' AND draw = 'main'"
