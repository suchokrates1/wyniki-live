"""Batch reads for a series export. Every query names its columns; nothing is SELECT *."""
from __future__ import annotations

import sqlite3
from typing import Any

from .connection import db_conn

SERIES_COLUMNS = ("id", "name", "slug")
TOURNAMENT_COLUMNS = (
    "id", "name", "start_date", "end_date", "city", "country", "is_public", "is_simulation",
    "results_external", "table_order", "tier",
)
CATEGORY_COLUMNS = ("id", "tournament_id", "label", "is_doubles")
ENTRY_COLUMNS = (
    "id", "tournament_id", "global_player_id", "first_name", "last_name", "name",
    "country", "gender", "category",
)
TEAM_COLUMNS = ("id", "tournament_id", "category_id", "player1_id", "player2_id", "display_name")
MATCH_COLUMNS = (
    "id", "tournament_id", "court_id", "player1_name", "player2_name", "status",
    "bracket_group_id", "phase", "finish_reason", "winner_name", "sets_history",
    "player1_sets", "player2_sets", "started_at", "finished_at", "created_at", "updated_at",
    "entrant1_id", "entrant2_id", "winner_entrant_id", "stage", "draw", "round", "category_id",
)
GROUP_COLUMNS = ("id", "tournament_id", "name", "play_format", "tournament_category_id", "order_num")
GROUP_MEMBER_COLUMNS = ("group_id", "player_name", "entrant_id")
KNOCKOUT_COLUMNS = (
    "id", "tournament_id", "phase", "position", "player1_name", "player2_name",
    "entrant1_id", "entrant2_id", "winner_name", "winner_entrant_id", "score_summary",
    "finish_reason", "stage", "draw", "round", "category_id",
)
COURT_COLUMNS = ("kort_id", "name", "tournament_id")
PLACING_COLUMNS = ("tournament_id", "player_id", "band")
RESTRICTION_COLUMNS = ("global_player_id", "country")
ENTRANT_COLUMNS = ("id", "tournament_id", "player_id", "team_id")


def _marks(ids: list[int]) -> str:
    return ",".join("?" for _ in ids)


def _rows(cursor: sqlite3.Cursor) -> list[dict[str, Any]]:
    return [dict(row) for row in cursor.fetchall()]


def _select(cursor: sqlite3.Cursor, table: str, columns: tuple[str, ...], where: str, params: list[Any]) -> list[dict[str, Any]]:
    picked = ", ".join(columns)
    cursor.execute(f"SELECT {picked} FROM {table} WHERE {where}", params)
    return _rows(cursor)


def series_header(series_id: int) -> dict[str, Any] | None:
    with db_conn() as conn:
        rows = _select(conn.cursor(), "series", SERIES_COLUMNS, "id = ?", [int(series_id)])
    return rows[0] if rows else None


def load_series_export(series_id: int) -> dict[str, Any] | None:
    """Everything the export needs, in a fixed number of queries."""
    header = series_header(series_id)
    if header is None:
        return None
    with db_conn() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT t.id, t.name, t.start_date, t.end_date, t.city, t.country, t.is_public,
                   t.is_simulation, t.results_external, t.table_order, st.tier
            FROM series_tournaments st JOIN tournaments t ON t.id = st.tournament_id
            WHERE st.series_id = ?
            ORDER BY t.start_date, t.id
            """,
            (int(series_id),),
        )
        tournaments = _rows(cursor)
        ids = [int(row["id"]) for row in tournaments]
        empty: dict[str, list] = {
            "categories": [], "entries": [], "teams": [], "matches": [], "groups": [],
            "group_members": [], "knockout": [], "courts": [], "placings": [], "restrictions": [],
            "entrants": [],
        }
        if not ids:
            return {**header, "tournaments": [], **empty}
        marks = _marks(ids)
        categories = _select(cursor, "tournament_categories", CATEGORY_COLUMNS, f"tournament_id IN ({marks})", ids)
        entries = _select(cursor, "players", ENTRY_COLUMNS, f"tournament_id IN ({marks})", ids)
        teams = _select(cursor, "tournament_teams", TEAM_COLUMNS, f"tournament_id IN ({marks})", ids)
        entrants = _select(cursor, "entrants", ENTRANT_COLUMNS, f"tournament_id IN ({marks})", ids)
        matches = _select(
            cursor, "matches", MATCH_COLUMNS,
            f"""tournament_id IN ({marks})
                AND LOWER(COALESCE(finish_reason, 'normal')) != 'test'
                AND NOT (
                    LOWER(COALESCE(status, '')) = 'abandoned'
                    AND winner_entrant_id IS NULL
                    AND TRIM(COALESCE(winner_name, '')) = ''
                )""",
            ids,
        )
        groups = _select(cursor, "bracket_groups", GROUP_COLUMNS, f"tournament_id IN ({marks})", ids)
        group_ids = [int(row["id"]) for row in groups]
        if group_ids:
            group_members = _select(
                cursor, "bracket_group_players", GROUP_MEMBER_COLUMNS,
                f"group_id IN ({_marks(group_ids)})", group_ids,
            )
        else:
            group_members = []
        knockout = _select(cursor, "bracket_knockout", KNOCKOUT_COLUMNS, f"tournament_id IN ({marks})", ids)
        courts = _select(cursor, "courts", COURT_COLUMNS, f"tournament_id IN ({marks})", ids)
        placings = _select(cursor, "final_placings", PLACING_COLUMNS, f"tournament_id IN ({marks})", ids)
        player_ids = [int(row["global_player_id"]) for row in entries if row.get("global_player_id")]
        if player_ids:
            restrictions = _select(
                cursor, "player_data_restrictions", RESTRICTION_COLUMNS,
                f"global_player_id IN ({_marks(player_ids)}) AND country = 1",
                player_ids,
            )
        else:
            restrictions = []
    return {
        **header,
        "tournaments": tournaments,
        "categories": categories,
        "entries": entries,
        "teams": teams,
        "matches": matches,
        "groups": groups,
        "group_members": group_members,
        "knockout": knockout,
        "courts": courts,
        "placings": placings,
        "restrictions": restrictions,
        "entrants": entrants,
    }
