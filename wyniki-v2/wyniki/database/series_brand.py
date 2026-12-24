"""Brand fields of a series for its own public host. Empty means the site's normal look."""
from __future__ import annotations

from typing import Any

from .connection import db_conn

BRAND_FIELDS = ("short_name", "tagline", "color_light", "color_dark", "color_header", "icon_path")
TEXT_FIELDS = ("short_name", "tagline")
COLOUR_FIELDS = ("color_light", "color_dark", "color_header")


def brand_of(series_id: int) -> dict[str, Any] | None:
    """The series row fields the public host needs, or None when the series is gone."""
    with db_conn() as conn:
        row = conn.execute(
            """
            SELECT id, name, host, logo_path, logo_dark_path,
                   short_name, tagline, color_light, color_dark, color_header, icon_path
            FROM series WHERE id = ?
            """,
            (int(series_id),),
        ).fetchone()
    return dict(row) if row else None


def set_brand_text(series_id: int, fields: dict[str, Any]) -> None:
    """Store short_name, tagline and the three colours. Unknown keys are ignored."""
    values = {key: str(fields[key] or "").strip() for key in (*TEXT_FIELDS, *COLOUR_FIELDS) if key in fields}
    if not values:
        return
    assignments = ", ".join(f"{key} = ?" for key in values)
    with db_conn() as conn:
        cursor = conn.execute(
            f"UPDATE series SET {assignments} WHERE id = ?",
            (*values.values(), int(series_id)),
        )
        conn.commit()
        if cursor.rowcount == 0:
            raise LookupError(series_id)


def set_icon_path(series_id: int, icon_path: str) -> str:
    """Stores the square icon path ('' takes it away) and returns the one it replaced."""
    with db_conn() as conn:
        row = conn.execute("SELECT icon_path FROM series WHERE id = ?", (int(series_id),)).fetchone()
        if row is None:
            raise LookupError(series_id)
        conn.execute("UPDATE series SET icon_path = ? WHERE id = ?", (icon_path, int(series_id)))
        conn.commit()
        return str(row[0] or "")
