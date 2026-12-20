"""Which group member a match side is, by entrant id or by the exact name."""
from __future__ import annotations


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
    """The group member this match side is. Ids decide when both the side and the member have one."""
    side_id = _entrant_id(field(match, f"entrant{side}_id"))
    side_name = field(match, f"player{side}_name")
    if side_id:
        found = next((member for member in members if member[1] == side_id), None)
        if found:
            return found
    hits = [
        member for member in members
        if side_name == member[0] and not (side_id and member[1])
    ]
    return hits[0] if len(hits) == 1 else None
