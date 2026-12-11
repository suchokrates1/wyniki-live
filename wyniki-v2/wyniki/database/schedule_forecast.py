"""Reads behind the schedule forecast and the match duration model.

Raw SQL stays in the database layer (`test_database_layering`), so the services
that forecast start times and predict durations get plain dicts from here.
"""

from __future__ import annotations

from typing import Any

from .connection import db_conn
from .entrant_reads import mismatch


def fixtures_for_day(tournament_id: int, day_date: str) -> list[dict[str, Any]]:
    """Published fixtures of one day with the state of the match each one became."""
    with db_conn() as conn:
        rows = conn.execute("""
            SELECT ts.id, ts.day_date, ts.scheduled_time, ts.court_id, ts.sort_order, ts.status,
                   ts.player1_name, ts.player2_name, ts.category_name, ts.group_name, ts.match_id,
                   COALESCE(c.display_order, 9999) AS court_display_order,
                   m.status AS match_status, m.started_at, m.created_at AS match_created_at,
                   m.updated_at AS match_updated_at, m.finished_at, m.live_state, m.match_config,
                   m.player1_sets, m.player2_sets, m.player1_games, m.player2_games,
                   m.sets_history, m.finish_reason,
                   s.match_duration_ms
            FROM tournament_schedule ts
            LEFT JOIN courts c ON c.kort_id = ts.court_id
            LEFT JOIN matches m ON m.id = ts.match_id
            LEFT JOIN match_statistics s ON s.match_id = ts.match_id
            WHERE ts.tournament_id = ? AND ts.day_date = ? AND ts.status != 'draft'
        """, (tournament_id, day_date)).fetchall()
    return [dict(r) for r in rows]


def live_matches_on_courts(court_ids: list[str]) -> dict[str, dict[str, Any]]:
    """The in-progress match on each court, whether or not it is linked to a fixture.

    A match started without picking it from the schedule still occupies the court.
    """
    ids = [c for c in court_ids if c]
    if not ids:
        return {}
    marks = ",".join("?" for _ in ids)
    with db_conn() as conn:
        rows = conn.execute(f"""
            SELECT id, court_id, player1_name, player2_name, started_at, created_at, live_state,
                   match_config, player1_sets, player2_sets, player1_games, player2_games,
                   sets_history, schedule_id
            FROM matches
            WHERE status = 'in_progress' AND court_id IN ({marks})
            ORDER BY id DESC
        """, ids).fetchall()
    out: dict[str, dict[str, Any]] = {}
    for r in rows:
        out.setdefault(r["court_id"], dict(r))
    return out


def measured_matches_for_model() -> list[dict[str, Any]]:
    """Every match the referee app timed, with what the duration model needs.

    The sample stays `match_statistics.match_duration_ms`. `matches.duration_seconds`
    was copied from `match_history`, whose timers were left running, so folding it
    in would move every category median. `match_history` itself is not read.
    """
    with db_conn() as conn:
        rows = conn.execute("""
            SELECT m.id, m.tournament_id, m.player1_name, m.player2_name, m.sets_history,
                   m.match_config, m.finish_reason, m.started_at, m.created_at,
                   m.entrant1_id, m.entrant2_id,
                   s.match_duration_ms,
                   COALESCE(ts.category_name, ts.group_name, p1.category,
                            CASE WHEN m.entrant1_id IS NULL THEN n1.category END) AS category,
                   p1.global_player_id AS gid1, p2.global_player_id AS gid2,
                   n1.global_player_id AS name_gid1, n2.global_player_id AS name_gid2
            FROM matches m
            JOIN match_statistics s ON s.match_id = m.id
            LEFT JOIN tournament_schedule ts ON ts.match_id = m.id
            LEFT JOIN entrants e1 ON e1.id = m.entrant1_id
            LEFT JOIN players p1 ON p1.id = e1.player_id
            LEFT JOIN entrants e2 ON e2.id = m.entrant2_id
            LEFT JOIN players p2 ON p2.id = e2.player_id
            LEFT JOIN players n1 ON n1.id = (
                SELECT id FROM players
                WHERE tournament_id = m.tournament_id AND name = m.player1_name
                  AND (SELECT COUNT(DISTINCT global_player_id) FROM players
                       WHERE tournament_id = m.tournament_id AND name = m.player1_name
                         AND global_player_id IS NOT NULL) <= 1
                ORDER BY id LIMIT 1)
            LEFT JOIN players n2 ON n2.id = (
                SELECT id FROM players
                WHERE tournament_id = m.tournament_id AND name = m.player2_name
                  AND (SELECT COUNT(DISTINCT global_player_id) FROM players
                       WHERE tournament_id = m.tournament_id AND name = m.player2_name
                         AND global_player_id IS NOT NULL) <= 1
                ORDER BY id LIMIT 1)
            WHERE m.status = 'finished'
              AND IFNULL(m.finish_reason, 'normal') = 'normal'
              AND IFNULL(s.match_duration_ms, 0) > 0
              AND m.tournament_id IS NOT NULL
        """).fetchall()
    out = []
    for row in rows:
        sample = dict(row)
        for side in (1, 2):
            by_id, by_name = sample.pop(f"gid{side}"), sample.pop(f"name_gid{side}")
            if sample.get(f"entrant{side}_id"):
                if by_name and by_id != by_name:
                    mismatch("forecast_player", match_id=sample["id"], side=side, by_ids=by_id, by_names=by_name)
                sample[f"gid{side}"] = by_id
            else:
                sample[f"gid{side}"] = by_name
        sample.pop("entrant1_id", None)
        sample.pop("entrant2_id", None)
        out.append(sample)
    return out


def global_player_ids(tournament_id: int, names: list[str]) -> dict[str, int]:
    """Tournament entry name -> global player id, when every entry of that name has it.

    An entry with no global player counts. One unlinked namesake makes the name
    ambiguous, and it is left out.
    """
    wanted = [n for n in {str(n or "").strip() for n in names} if n]
    if not wanted:
        return {}
    marks = ",".join("?" for _ in wanted)
    with db_conn() as conn:
        rows = conn.execute(f"""
            SELECT name, MIN(global_player_id) AS global_player_id FROM players
            WHERE tournament_id = ? AND name IN ({marks})
            GROUP BY name
            HAVING COUNT(*) = COUNT(global_player_id) AND COUNT(DISTINCT global_player_id) = 1
        """, [tournament_id, *wanted]).fetchall()
    return {r["name"]: int(r["global_player_id"]) for r in rows}


def globals_by_entrant(tournament_id: int, entrant_ids: list[int]) -> dict[int, int]:
    """Entrant id -> global player id, for the entrants that have one.

    A display name shared by two entries cannot say which person a fixture is; the entrant can.
    """
    ids = sorted({int(item) for item in entrant_ids if item})
    if not ids:
        return {}
    marks = ",".join("?" for _ in ids)
    with db_conn() as conn:
        rows = conn.execute(f"""
            SELECT e.id AS entrant_id, p.global_player_id
            FROM entrants e JOIN players p ON p.id = e.player_id
            WHERE e.tournament_id = ? AND p.global_player_id IS NOT NULL AND e.id IN ({marks})
        """, [tournament_id, *ids]).fetchall()
    return {int(row["entrant_id"]): int(row["global_player_id"]) for row in rows}
