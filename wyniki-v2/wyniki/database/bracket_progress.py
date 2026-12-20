"""Group-stage progress and whether group play is complete."""
import sqlite3
from typing import Any

from ..services.teams import PLAY_FORMAT_KNOCKOUT, normalize_play_format
from .connection import db_conn
from .entrant_reads import _as_id
from .knockout_units import _group_competitor_names
from .phase_columns import group_stage


def expected_group_matches_count(tournament_id: int, group_id: int, player_count: int) -> int:
    with db_conn() as conn:
        return _expected_group_matches_count(conn.cursor(), tournament_id, group_id, player_count)

def count_finished_group_matches(tournament_id: int, group_id: int) -> int:
    with db_conn() as conn:
        return _count_finished_group_matches(conn.cursor(), tournament_id, group_id)

def count_group_knockout_progress(tournament_id: int, group_name: str) -> tuple[int, int]:
    """Return (expected, finished) knockout slots belonging to one group label."""
    label = str(group_name or "").strip()
    if not label:
        return 0, 0
    with db_conn() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT phase, winner_name FROM bracket_knockout WHERE tournament_id = ?",
            (tournament_id,),
        )
        expected = 0
        finished = 0
        prefix = f"{label} — "
        for row in cursor.fetchall():
            phase = str(row["phase"] or "")
            if phase != label and not phase.startswith(prefix):
                continue
            expected += 1
            if row["winner_name"]:
                finished += 1
        return expected, finished

def compute_groups_progress(tournament_id: int, groups: list[dict[str, Any]]) -> dict[int, tuple[int, int]]:
    """Compute (expected, finished) match counts for all groups on a single SQLite connection."""
    if not groups:
        return {}
    with db_conn() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT phase, winner_name FROM bracket_knockout WHERE tournament_id = ?",
            (tournament_id,),
        )
        ko_rows = cursor.fetchall()

        cursor.execute(
            f"""
            SELECT bracket_group_id, COUNT(*) AS count
            FROM tournament_schedule
            WHERE tournament_id = ?
              AND bracket_group_id IS NOT NULL
              AND {group_stage(cursor, "tournament_schedule")}
            GROUP BY bracket_group_id
            """,
            (tournament_id,),
        )
        scheduled_by_group = {int(r["bracket_group_id"]): int(r["count"] or 0) for r in cursor.fetchall()}

        group_ids = [int(g["id"]) for g in groups]
        placeholders = ",".join("?" for _ in group_ids)
        cursor.execute(
            f"SELECT group_id, entrant_id FROM bracket_group_players WHERE group_id IN ({placeholders})",
            group_ids,
        )
        members_by_group: dict[int, set[int]] = {gid: set() for gid in group_ids}
        for row in cursor.fetchall():
            if row["entrant_id"]:
                members_by_group[int(row["group_id"])].add(int(row["entrant_id"]))

        cursor.execute(
            f"""
            SELECT id, entrant1_id, entrant2_id, bracket_group_id
            FROM matches
            WHERE tournament_id = ?
              AND status = 'finished'
              AND COALESCE(finish_reason, 'normal') != 'test'
              AND {group_stage(cursor, "matches")}
            """,
            (tournament_id,),
        )
        finished_matches = cursor.fetchall()

    out: dict[int, tuple[int, int]] = {}
    for group in groups:
        gid = int(group["id"])
        play_format = normalize_play_format(group.get("play_format"))
        if play_format == PLAY_FORMAT_KNOCKOUT:
            label = str(group.get("name") or "").strip()
            if not label:
                out[gid] = (0, 0)
                continue
            prefix = f"{label} — "
            exp = fin = 0
            for row in ko_rows:
                phase = str(row["phase"] or "")
                if phase == label or phase.startswith(prefix):
                    exp += 1
                    if row["winner_name"]:
                        fin += 1
            out[gid] = (exp, fin)
            continue

        player_count = len(group.get("players") or [])
        if player_count < 2:
            expected = 0
        else:
            scheduled = scheduled_by_group.get(gid, 0)
            expected_rr = player_count * (player_count - 1) // 2
            if scheduled > expected_rr > 0:
                expected = expected_rr
            elif scheduled > 0:
                expected = scheduled
            else:
                expected = expected_rr

        members = members_by_group.get(gid, set())
        counted_ids: set[int] = set()
        for row in finished_matches:
            bgid = row["bracket_group_id"]
            linked = bgid not in (None, "", 0) and int(bgid) == gid
            inferred = _match_entrants_in_group(row["entrant1_id"], row["entrant2_id"], members) if bgid in (None, "", 0) else False
            if linked or inferred:
                counted_ids.add(int(row["id"]))
        out[gid] = (expected, len(counted_ids))
    return out

def _unit_group_play_complete(
    cursor: sqlite3.Cursor,
    tournament_id: int,
    unit: dict[str, Any],
    group_id_by_name: dict[str, int],
    player_count_by_name: dict[str, int],
) -> bool:
    if unit.get("type") == "direct_pool":
        return len(_group_competitor_names((unit.get("groups") or [{}])[0])) >= 2
    return _bucket_groups_play_complete(
        cursor,
        tournament_id,
        unit.get("groups") or [],
        group_id_by_name,
        player_count_by_name,
    )

def _is_group_play_complete(
    cursor: sqlite3.Cursor,
    tournament_id: int,
    group_id: int,
    player_count: int,
) -> bool:
    if player_count < 2:
        return True
    expected = _expected_group_matches_count(cursor, tournament_id, group_id, player_count)
    return _count_finished_group_matches(cursor, tournament_id, group_id) >= expected

def _bucket_groups_play_complete(
    cursor: sqlite3.Cursor,
    tournament_id: int,
    ordered_groups: list[dict[str, Any]],
    group_id_by_name: dict[str, int],
    player_count_by_name: dict[str, int],
) -> bool:
    for group in ordered_groups:
        name = str(group.get("name") or "").strip()
        group_id = group_id_by_name.get(name)
        if not group_id:
            return False
        player_count = player_count_by_name.get(name) or len(group.get("standings") or [])
        if not _is_group_play_complete(cursor, tournament_id, group_id, player_count):
            return False
    return True

def _expected_group_matches_count(
    cursor: sqlite3.Cursor,
    tournament_id: int,
    group_id: int,
    player_count: int,
) -> int:
    """Count scheduled group-stage matches for one bracket group."""
    cursor.execute("SELECT play_format FROM bracket_groups WHERE id = ?", (group_id,))
    row = cursor.fetchone()
    if row and normalize_play_format(row["play_format"] if "play_format" in row.keys() else None) == PLAY_FORMAT_KNOCKOUT:
        return 0
    if player_count < 2:
        return 0
    cursor.execute(
        f"""
        SELECT COALESCE(round, '') AS leg, COUNT(*) AS count
        FROM tournament_schedule
        WHERE tournament_id = ?
          AND bracket_group_id = ?
          AND {group_stage(cursor, "tournament_schedule")}
        GROUP BY leg
        """,
        (tournament_id, group_id),
    )
    scheduled = {row["leg"]: int(row["count"] or 0) for row in cursor.fetchall()}
    expected_rr = player_count * (player_count - 1) // 2
    # Each round-robin (the first and a rematch) counts at most once over: duplicated plan
    # rows must not hold the group open. A rematch round counts too, so the knockout waits for it.
    first = min(scheduled.get("", 0), expected_rr) or expected_rr
    return first + min(scheduled.get("RM", 0), expected_rr)

def _match_entrants_in_group(first: Any, second: Any, members: set[int]) -> bool:
    """Both sides of a match are members of the group. Names are not consulted."""
    left, right = _as_id(first), _as_id(second)
    return bool(left and right and left != right and left in members and right in members)

def _count_finished_group_matches(
    cursor: sqlite3.Cursor,
    tournament_id: int,
    group_id: int,
) -> int:
    """Count finished group-stage matches for a group.

    A match with no group id still counts when both entrants are in the group.
    A test match does not. The match row is the result.
    """
    cursor.execute(
        "SELECT entrant_id FROM bracket_group_players WHERE group_id = ? AND entrant_id IS NOT NULL",
        (group_id,),
    )
    members = {int(row[0]) for row in cursor.fetchall()}
    counted_match_ids: set[int] = set()
    cursor.execute(
        f"""
        SELECT id, entrant1_id, entrant2_id, bracket_group_id
        FROM matches
        WHERE tournament_id = ?
          AND status = 'finished'
          AND COALESCE(finish_reason, 'normal') != 'test'
          AND {group_stage(cursor, "matches")}
        """,
        (tournament_id,),
    )
    for row in cursor.fetchall():
        bracket_group_id = row["bracket_group_id"]
        linked = bracket_group_id not in (None, "", 0) and int(bracket_group_id) == int(group_id)
        inferred = bracket_group_id in (None, "", 0) and _match_entrants_in_group(
            row["entrant1_id"], row["entrant2_id"], members,
        )
        if linked or inferred:
            counted_match_ids.add(int(row["id"]))
    return len(counted_match_ids)
