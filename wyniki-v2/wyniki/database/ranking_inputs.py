"""What the ranking needs besides the results: which tournaments count, whose class is provisional."""
from __future__ import annotations

from .connection import db_conn


def counting_tournament_ids(series_id: int) -> set[int]:
    """Tournaments the series counts for its ranking. A simulation never counts."""
    with db_conn() as conn:
        rows = conn.execute(
            """
            SELECT st.tournament_id
            FROM series_tournaments st JOIN tournaments t ON t.id = st.tournament_id
            WHERE st.series_id = ? AND st.counts_for_ranking = 1 AND COALESCE(t.is_simulation, 0) = 0
            """,
            (int(series_id),),
        ).fetchall()
    return {int(row[0]) for row in rows}


def provisional_player_ids() -> set[int]:
    """Players whose newest classification is still provisional."""
    with db_conn() as conn:
        rows = conn.execute(
            "SELECT global_player_id, status FROM player_classifications ORDER BY effective_date, id"
        ).fetchall()
    newest = {int(row[0]): str(row[1]) for row in rows}
    return {player for player, status in newest.items() if status == "provisional"}
