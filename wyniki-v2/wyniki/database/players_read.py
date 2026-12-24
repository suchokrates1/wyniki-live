"""Read tournament entries. Writes stay in players.py."""
from __future__ import annotations

from ..config import logger
from .connection import db_conn, website_visible_sql


def fetch_players(tournament_id: int | None = None) -> list[dict]:
    """Fetch players, optionally filtered by tournament."""
    try:
        with db_conn() as conn:
            cursor = conn.cursor()
            if tournament_id:
                cursor.execute("""
                    SELECT id, tournament_id, name, first_name, last_name, category, country, gender, global_player_id, created_at
                    FROM players
                    WHERE tournament_id = ?
                    ORDER BY last_name, first_name
                """, (tournament_id,))
            else:
                cursor.execute("""
                    SELECT id, tournament_id, name, first_name, last_name, category, country, gender, global_player_id, created_at
                    FROM players
                    ORDER BY tournament_id DESC, last_name, first_name
                """)
            rows = cursor.fetchall()
            return [dict(row) for row in rows]
    except Exception as e:
        logger.error("fetch_players_error", error=str(e))
        return []


def fetch_players_for_active_tournaments(public_only: bool = False, include_simulations: bool = False) -> list[dict]:
    """Fetch players belonging to any active tournament."""
    try:
        with db_conn() as conn:
            cursor = conn.cursor()
            if public_only and include_simulations:
                public_clause = "AND (COALESCE(t.is_public, 1) = 1 OR COALESCE(t.is_simulation, 0) = 1)"
            elif public_only:
                public_clause = f"AND {website_visible_sql('t')}"
            else:
                public_clause = ""
            cursor.execute(f"""
                SELECT p.id, p.tournament_id, p.name, p.first_name, p.last_name,
                       p.category, p.country, p.gender, p.global_player_id, p.created_at
                FROM players p
                INNER JOIN tournaments t ON p.tournament_id = t.id
                WHERE t.active = 1
                {public_clause}
                ORDER BY t.start_date DESC, p.last_name, p.first_name
            """)
            rows = cursor.fetchall()
            return [dict(row) for row in rows]
    except Exception as e:
        logger.error("fetch_players_for_active_tournaments_error", error=str(e))
        return []
