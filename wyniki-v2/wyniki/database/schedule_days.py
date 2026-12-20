"""Default plan days from the tournament dates."""
import sqlite3
from datetime import datetime, UTC


def _schedule_day_for_tournament(cursor: sqlite3.Cursor, tournament_id: int) -> str:
    cursor.execute("SELECT start_date FROM tournaments WHERE id = ?", (tournament_id,))
    row = cursor.fetchone()
    return str(row["start_date"] if row and row["start_date"] else datetime.now(UTC).date().isoformat())

def _knockout_schedule_day_for_tournament(cursor: sqlite3.Cursor, tournament_id: int) -> str:
    """Prefer tournament end_date for knockout schedule entries when it differs from start_date."""
    cursor.execute("SELECT start_date, end_date FROM tournaments WHERE id = ?", (tournament_id,))
    row = cursor.fetchone()
    start = str(row["start_date"] or "") if row else ""
    end = str(row["end_date"] or "") if row else ""
    if end and end != start:
        return end
    return start or datetime.now(UTC).date().isoformat()
