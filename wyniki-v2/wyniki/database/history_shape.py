"""Turn match_history rows into the public history payload.

Shared by the legacy history read and by the archive read. A row that has a
match still takes names, phase codes and the umpire clock from that match.
"""
import json
from datetime import UTC, datetime
from typing import Any

from ..services.match_result import plausible_duration
from ..services.phase_codes import GROUP_PHASE, phase_fields


def _seconds_between(start: Any, end: Any) -> int | None:
    try:
        started = datetime.fromisoformat(str(start).replace("Z", "+00:00"))
        ended = datetime.fromisoformat(str(end).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if started.tzinfo is None:
        started = started.replace(tzinfo=UTC)
    if ended.tzinfo is None:
        ended = ended.replace(tzinfo=UTC)
    return int((ended - started).total_seconds())


def _history_timing(stored_seconds: Any, tablet_seconds: Any, started_at: Any,
                    created_at: Any, ended_ts: Any) -> tuple[int, str | None]:
    """Duration and start of a finished match, from the most trustworthy source.

    The umpire's own clock (match statistics) wins. The stored value came from the
    overlay clock, which before September 2026 kept running between matches, so it is
    only used when plausible. The start is the tablet's start time; without it, the end
    minus the umpire's duration beats the row's creation time, which lags the first ball.
    """
    tablet = plausible_duration(tablet_seconds)
    duration = tablet or plausible_duration(stored_seconds)
    if duration is None and started_at:
        duration = plausible_duration(_seconds_between(started_at, ended_ts))
    start = started_at
    if not start and tablet and ended_ts:
        try:
            ended = datetime.fromisoformat(str(ended_ts).replace("Z", "+00:00"))
            if ended.tzinfo is None:
                ended = ended.replace(tzinfo=UTC)
            derived = datetime.fromtimestamp(ended.timestamp() - tablet, tz=UTC).isoformat()
            # A backfilled end time moves the derived start past the row's creation: distrust it.
            lead = _seconds_between(derived, created_at) if created_at else None
            if lead is not None and 0 <= lead <= 1800:
                start = derived
        except (TypeError, ValueError):
            start = None
    return duration or 0, start or created_at


def _resolve_name(raw: str | None, lookup: dict[str, str]) -> str:
    """Try to resolve a surname or 'X / Y' doubles pair to full names."""
    if not raw or raw == "-":
        return raw or "-"
    # Doubles format: "Surname1 / Surname2"
    if " / " in raw:
        parts = [lookup.get(p.strip(), p.strip()) for p in raw.split(" / ")]
        return " / ".join(parts)
    return lookup.get(raw.strip(), raw)


def shape_match_history_rows(cursor, rows) -> list[dict]:
    """The public fields of these match_history rows, in the order they were given."""
    col_names = [desc[0] for desc in cursor.description] if cursor.description else []

    match_ids = [r["match_id"] for r in rows if "match_id" in col_names and r["match_id"]]
    match_lookup: dict[int, dict] = {}
    duration_lookup: dict[int, int] = {}
    if match_ids:
        placeholders = ",".join("?" for _ in match_ids)
        cursor.execute(
            f"SELECT id, player1_name, player2_name, created_at, started_at, stage, draw, round, category_id FROM matches WHERE id IN ({placeholders})",
            match_ids,
        )
        for mr in cursor.fetchall():
            match_lookup[mr["id"]] = {
                "p1": mr["player1_name"], "p2": mr["player2_name"],
                "started_at": mr["started_at"], "created_at": mr["created_at"],
                "stage": mr["stage"], "draw": mr["draw"], "round": mr["round"], "category_id": mr["category_id"],
            }
        cursor.execute(
            f"SELECT match_id, match_duration_ms FROM match_statistics WHERE match_id IN ({placeholders})",
            match_ids,
        )
        for sr in cursor.fetchall():
            if sr["match_duration_ms"]:
                duration_lookup[sr["match_id"]] = sr["match_duration_ms"] // 1000

    cursor.execute("SELECT first_name, last_name, name FROM players")
    player_name_map: dict[str, str] = {}
    for pr in cursor.fetchall():
        fn = (pr["first_name"] or "").strip()
        ln = (pr["last_name"] or "").strip()
        full = f"{fn} {ln}".strip() if fn else (pr["name"] or ln)
        if ln:
            player_name_map[ln] = full

    cursor.execute("""
        SELECT c.kort_id, c.name, t.name AS tournament_name
        FROM courts c
        LEFT JOIN tournaments t ON t.id = c.tournament_id
    """)
    court_lookup = {
        row["kort_id"]: {
            "court_name": row["name"] or row["kort_id"],
            "tournament_name": row["tournament_name"],
        }
        for row in cursor.fetchall()
    }

    result = []
    for row in rows:
        entry = {
            "id": row["id"],
            "kort_id": row["kort_id"],
            "ended_ts": row["ended_ts"],
            "duration_seconds": row["duration_seconds"],
            "player_a": row["player_a"],
            "player_b": row["player_b"],
            "category": row["category"] if "category" in col_names else None,
            "phase": row["phase"] if "phase" in col_names else GROUP_PHASE,
            "finish_reason": row["finish_reason"] if "finish_reason" in col_names else "normal",
            "winner_name": row["winner_name"] if "winner_name" in col_names else None,
            "injured_player_name": row["injured_player_name"] if "injured_player_name" in col_names else None,
            "result_note": row["result_note"] if "result_note" in col_names else None,
        }

        if "score_a" in col_names and row["score_a"]:
            entry["score_a"] = json.loads(row["score_a"])
            entry["score_b"] = json.loads(row["score_b"]) if row["score_b"] else []
        elif "set1_a" in col_names:
            entry["score_a"] = [row["set1_a"] or 0, row["set2_a"] or 0, row["tie_a"] or 0]
            entry["score_b"] = [row["set1_b"] or 0, row["set2_b"] or 0, row["tie_b"] or 0]
        else:
            entry["score_a"] = []
            entry["score_b"] = []

        mid = row["match_id"] if "match_id" in col_names else None
        entry["match_id"] = mid
        entry["stats_mode"] = row["stats_mode"] if "stats_mode" in col_names else None

        if "sets_history" in col_names and row["sets_history"]:
            entry["sets_history"] = json.loads(row["sets_history"])
        else:
            entry["sets_history"] = None

        ml = match_lookup.get(mid) if mid else None
        entry.update(phase_fields(entry["phase"], ml))
        raw_a = entry["player_a"]
        raw_b = entry["player_b"]
        if ml:
            raw_a = ml["p1"] or raw_a
            raw_b = ml["p2"] or raw_b
        entry["player_a"] = _resolve_name(raw_a, player_name_map)
        entry["player_b"] = _resolve_name(raw_b, player_name_map)
        entry["duration_seconds"], entry["started_at"] = _history_timing(
            entry["duration_seconds"],
            duration_lookup.get(mid) if mid else None,
            ml["started_at"] if ml else None,
            ml["created_at"] if ml else None,
            entry["ended_ts"],
        )

        court_meta = court_lookup.get(entry["kort_id"], {})
        entry["court_name"] = court_meta.get("court_name")
        entry["tournament_name"] = court_meta.get("tournament_name")
        result.append(entry)
    return result
