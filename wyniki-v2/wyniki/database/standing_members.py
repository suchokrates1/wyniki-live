"""Which group member a match side is, by entrant id."""
from __future__ import annotations

from .entrant_reads import missing_ids


def _entrant_id(value) -> int | None:
    if isinstance(value, bool) or value is None or (isinstance(value, str) and not value.strip()):
        return None
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number or None


def field(row, name, default=None):
    try:
        return row[name]
    except (KeyError, IndexError, TypeError):
        return default


def as_members(raw) -> list[tuple[str, int | None]]:
    members = []
    for item in raw:
        if isinstance(item, (tuple, list)):
            members.append((item[0], _entrant_id(item[1] if len(item) > 1 else None)))
        else:
            members.append((item, None))
    return members


def ident(name: str, entrant_id: int | None):
    return ("id", entrant_id) if entrant_id else ("name", name)


def standing_ident(row: dict):
    return ident(row["name"], row.get("entrant_id"))


def member_for_side(members: list[tuple[str, int | None]], match, side: int):
    """The group member this match side is. Only the entrant id joins a side to a member."""
    side_id = _entrant_id(field(match, f"entrant{side}_id"))
    if not side_id:
        missing_ids("standings_side")
        return None
    return next((member for member in members if member[1] == side_id), None)
