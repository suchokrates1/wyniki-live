"""Who waits for a draw: the public page lists them until their category has groups."""
from __future__ import annotations

import sqlite3
from typing import Any

from ..services.tournament_categories import category_row_payload, infer_mixed_player_bands


def categories_awaiting_draw(cursor: sqlite3.Cursor, tournament_id: int) -> dict[str, Any]:
    """Singles categories of an active tournament and the players not yet in any group.

    A category is drawn once one of its groups has somebody in it; empty groups do not
    count. Which player belongs to which category is decided by the page, with the same
    rules the office uses. Past tournaments never show a list.
    """
    nothing: dict[str, Any] = {"categories": [], "players": [], "mixed_bands": []}
    cursor.execute("SELECT active FROM tournaments WHERE id = ?", (tournament_id,))
    tournament = cursor.fetchone()
    if not tournament or int(tournament["active"] or 0) != 1:
        return nothing

    cursor.execute(
        "SELECT * FROM tournament_categories WHERE tournament_id = ? AND is_active = 1 ORDER BY sort_order, id",
        (tournament_id,),
    )
    categories = [category_row_payload(row) for row in cursor.fetchall()]
    cursor.execute(
        """
        SELECT g.name, g.tournament_category_id, gp.player_id, gp.player_name
        FROM bracket_groups g JOIN bracket_group_players gp ON gp.group_id = g.id
        WHERE g.tournament_id = ?
        """,
        (tournament_id,),
    )
    members = cursor.fetchall()
    drawn_ids = {int(row["tournament_category_id"]) for row in members if row["tournament_category_id"]}
    drawn_labels = {str(row["name"]).split(" — ")[0] for row in members}

    singles = [
        {
            **{key: category[key] for key in ("id", "label", "preset_key", "hint_bands")},
            "drawn": category["id"] in drawn_ids or category["label"] in drawn_labels,
        }
        for category in categories
        if not category["is_doubles"]
    ]
    if all(category["drawn"] for category in singles):
        return nothing

    placed_ids = {int(row["player_id"]) for row in members if row["player_id"]}
    placed_names = {row["player_name"] for row in members}
    cursor.execute(
        "SELECT id, name, last_name, category, gender FROM players WHERE tournament_id = ?",
        (tournament_id,),
    )
    players = [
        {key: row[key] or "" for key in ("name", "last_name", "category", "gender")}
        for row in cursor.fetchall()
        if row["name"] and row["id"] not in placed_ids and row["name"] not in placed_names
    ]
    # Alphabetical from the start: the order people were entered in may follow a draft draw.
    players.sort(key=lambda player: (player["last_name"].lower(), player["name"].lower()))
    return {"categories": singles, "players": players, "mixed_bands": infer_mixed_player_bands(categories)}
