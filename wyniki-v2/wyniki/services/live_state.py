"""The last live point state of a match, kept on the match row.

Tablets send every point as a match event, but the result fields only change on a
game-end PUT, and the overlay lives in memory. After a crash or restart the overlay is
rebuilt from the database, so each point also writes this small record: points, games,
set count, tiebreak flags and server. It is never used for results.
"""
from __future__ import annotations

import json
from typing import Any

from ..db_models import utc_now_iso


def _sets_played(sets_history: Any) -> int | None:
    if sets_history is None:
        return None
    if isinstance(sets_history, str):
        try:
            sets_history = json.loads(sets_history)
        except (TypeError, ValueError):
            return None
    return len(sets_history) if isinstance(sets_history, list) else None


def _regular_sets(sets_history: Any) -> int:
    if isinstance(sets_history, str):
        try:
            sets_history = json.loads(sets_history)
        except (TypeError, ValueError):
            return 0
    if not isinstance(sets_history, list):
        return 0
    return sum(1 for item in sets_history if isinstance(item, dict) and not item.get("is_super_tiebreak"))


def store_live_state(match: Any, score: dict | None, serve: Any = None) -> None:
    """Record the tablet's current point state on the match (caller commits)."""
    score = score or {}
    try:
        games_a = int(score.get("player1_games") or 0)
        games_b = int(score.get("player2_games") or 0)
        # match events carry the flags; game-end PUTs from both apps do not, so they are inferred
        in_tiebreak = bool(score["is_tiebreak"]) if "is_tiebreak" in score else set_tiebreak_due(match, games_a, games_b)
        if "is_super_tiebreak" in score:
            in_super = bool(score["is_super_tiebreak"])
        else:
            in_super = _regular_sets(score.get("sets_history")) >= 2
        state = {
            "p1": int(score.get("player1_points") or 0),
            "p2": int(score.get("player2_points") or 0),
            "g1": games_a,
            "g2": games_b,
            "sets": _sets_played(score.get("sets_history")),
            "tb": in_tiebreak and not in_super,
            "stb": in_super,
            "serve": serve if serve in ("A", "B") else None,
            "at": utc_now_iso(),
        }
    except (TypeError, ValueError):
        return
    _carry_game_times(match, state, score.get("sets_history"))
    match.live_state = json.dumps(state)


# A match has at most a few dozen games; the cap only guards against a runaway list.
_MAX_GAME_TIMES = 80


def _carry_game_times(match: Any, state: dict, sets_history: Any) -> None:
    """Keep when each game ended ("ge"), so the schedule forecast's pace within a
    match can be checked against reality after a tournament. Appended when the
    number of games played goes up; a correction that lowers it trims the list."""
    from .duration_model import games_in

    games = games_in(sets_history) + state["g1"] + state["g2"]
    previous: dict = {}
    raw = getattr(match, "live_state", None)
    if raw:
        try:
            loaded = json.loads(raw)
            previous = loaded if isinstance(loaded, dict) else {}
        except (TypeError, ValueError):
            previous = {}
    times = [t for t in previous.get("ge") or [] if isinstance(t, str)]
    before = previous.get("n")
    if isinstance(before, int) and games > before:
        times.extend([state["at"]] * (games - before))
    del times[games:]
    state["n"] = games
    state["ge"] = times[-_MAX_GAME_TIMES:]


def read_live_state(match: Any) -> dict | None:
    """The stored point state when it still describes the match's current game.

    A score changed elsewhere (office correction, director command) leaves games or the
    set count different; then the record is stale and the match fields win.
    """
    raw = getattr(match, "live_state", None)
    if not raw:
        return None
    try:
        state = json.loads(raw)
    except (TypeError, ValueError):
        return None
    if not isinstance(state, dict):
        return None
    if int(state.get("g1", -1)) != int(match.player1_games or 0) or int(state.get("g2", -1)) != int(match.player2_games or 0):
        return None
    sets_now = _sets_played(match.sets_history) or 0
    if state.get("sets") is not None and int(state["sets"]) != sets_now:
        return None
    return state


def set_tiebreak_due(match: Any, games_a: int, games_b: int) -> bool:
    """Level at the format's tiebreak games (4:4 by default, 3:3 when the format says so)."""
    from .director_commands import default_tiebreak_at_games

    config: dict[str, Any] = {}
    raw = getattr(match, "match_config", None)
    if raw:
        try:
            config = json.loads(raw) if isinstance(raw, str) else dict(raw)
        except (TypeError, ValueError):
            config = {}
    if config.get("tiebreak_only"):
        return True
    games_per_set = int(config.get("games_per_set") or 4)
    tiebreak_at = config.get("tiebreak_at_games")
    trigger = (
        max(1, min(int(tiebreak_at), games_per_set))
        if tiebreak_at is not None
        else default_tiebreak_at_games(games_per_set)
    )
    return games_a == games_b and games_a >= trigger
