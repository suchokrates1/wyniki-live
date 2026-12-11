"""How long a scheduled match is likely to take - for the office only.

Never shown to players. A short prediction tells a weak player that we expect them
to be beaten quickly, so this feeds the office schedule view and the planner's slot
suggestions, and the public forecast uses it only as the opening guess of the pace
of a match that is already being played.

The model, chosen by a chronological backtest on 318 measured matches (Dec 2026):

    predicted = median duration of the category (B1..B4, singles or doubles)
                x ratio(player 1) x ratio(player 2)

where a player's ratio is how much longer or shorter than their category's median
their past matches ran (geometric mean of duration / category median), shrunk
towards 1 with a prior of `PLAYER_PRIOR_MATCHES` matches, so a newcomer counts as
average. Mean absolute error 14.8 min against 15.4 for the category median alone;
the worst tenth improves from 34.5 to about 30 min. Most of what is left is the
number of games, which nobody knows before the match - once it is under way the
live score answers that, which is why the public forecast is far more accurate.

Only `match_statistics.match_duration_ms` (timed by the referee app) is used, and
per-game pace outside 0.8..12 minutes is dropped: those are timers left running or
matches entered after the fact.
"""

from __future__ import annotations

import json
import math
import re
import statistics
import time
from typing import Any

import structlog

from ..database import schedule_forecast as forecast_db
from ..database.entrant_reads import mismatch
from .teams import split_team_display_name

logger = structlog.get_logger()

PLAYER_PRIOR_MATCHES = 4
MIN_CATEGORY_SAMPLES = 5
FALLBACK_MINUTES = 45.0
MIN_PACE, MAX_PACE = 0.8, 12.0
# The planner works in quarter hours and a match is followed by a changeover.
CHANGEOVER_MINUTES = 5

_CACHE: dict[str, Any] = {"model": None, "at": 0.0}
_TTL_SECONDS = 3600


def category_key(category: str | None) -> str:
    """'B2 Kobiety' -> 'B2', 'B1 Men Doubles' -> 'B1 dbl', anything else -> ''."""
    text = str(category or "")
    band = re.search(r"B\s*([1-4])", text.upper())
    if not band:
        return ""
    doubles = re.search(r"doubl|debel|debl|mixed|mikst", text, re.IGNORECASE)
    return f"B{band.group(1)}" + (" dbl" if doubles else "")


def games_in(sets_history: Any) -> int:
    """Games played, a super tiebreak counting as one."""
    if isinstance(sets_history, str):
        try:
            sets_history = json.loads(sets_history)
        except (TypeError, ValueError):
            return 0
    if not isinstance(sets_history, list):
        return 0
    total = 0
    for item in sets_history:
        if not isinstance(item, dict):
            continue
        if item.get("is_super_tiebreak"):
            total += 1
        else:
            total += int(item.get("player1_games") or 0) + int(item.get("player2_games") or 0)
    return total


def clean_samples(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Measured matches that are plausible: enough games and a sane pace."""
    out = []
    for row in rows:
        minutes = int(row.get("match_duration_ms") or 0) / 60000
        games = games_in(row.get("sets_history"))
        if games < 2 or minutes <= 0:
            continue
        pace = minutes / games
        if not (MIN_PACE <= pace <= MAX_PACE):
            continue
        out.append({**row, "minutes": minutes, "games": games, "pace": pace,
                    "cat": category_key(row.get("category"))})
    return out


def build_model(samples: list[dict[str, Any]]) -> dict[str, Any]:
    durations = [s["minutes"] for s in samples]
    paces = [s["pace"] for s in samples]
    overall = statistics.median(durations) if durations else FALLBACK_MINUTES
    overall_pace = statistics.median(paces) if paces else None

    by_cat: dict[str, list[dict[str, Any]]] = {}
    for s in samples:
        by_cat.setdefault(s["cat"], []).append(s)
    cat_minutes = {
        cat: statistics.median(x["minutes"] for x in rows)
        for cat, rows in by_cat.items() if len(rows) >= MIN_CATEGORY_SAMPLES
    }
    cat_pace = {
        cat: statistics.median(x["pace"] for x in rows)
        for cat, rows in by_cat.items() if len(rows) >= MIN_CATEGORY_SAMPLES
    }
    cat_p75 = {
        cat: _quantile([x["minutes"] for x in rows], 0.75)
        for cat, rows in by_cat.items() if len(rows) >= MIN_CATEGORY_SAMPLES
    }

    log_ratios: dict[int, list[float]] = {}
    for s in samples:
        base = cat_minutes.get(s["cat"], overall)
        if base <= 0:
            continue
        lr = math.log(s["minutes"] / base)
        for gid in (s.get("gid1"), s.get("gid2")):
            if gid:
                log_ratios.setdefault(int(gid), []).append(lr)

    return {
        "overall_minutes": overall,
        "overall_pace": overall_pace,
        "category_minutes": cat_minutes,
        "category_pace": cat_pace,
        "category_p75": cat_p75,
        "player_log_ratio": {gid: (sum(v), len(v)) for gid, v in log_ratios.items()},
        "samples": len(samples),
    }


def _quantile(values: list[float], q: float) -> float:
    ordered = sorted(values)
    if not ordered:
        return 0.0
    return ordered[min(len(ordered) - 1, int(len(ordered) * q))]


def player_ratio(model: dict[str, Any], gid: int | None) -> float:
    if not gid:
        return 1.0
    total, count = model["player_log_ratio"].get(int(gid), (0.0, 0))
    return math.exp(total / (count + PLAYER_PRIOR_MATCHES))


def model() -> dict[str, Any]:
    """Cached model; rebuilt at most once an hour."""
    now = time.time()
    if _CACHE["model"] is None or now - _CACHE["at"] > _TTL_SECONDS:
        try:
            rows = forecast_db.measured_matches_for_model()
        except Exception as exc:  # noqa: BLE001 - a prediction is never worth an error
            logger.warning("duration_model_query_failed", error=str(exc))
            rows = []
        _CACHE["model"] = build_model(clean_samples(rows))
        _CACHE["at"] = now
    return _CACHE["model"]


def reset_cache() -> None:
    _CACHE["model"] = None
    _CACHE["at"] = 0.0


def predict_minutes(category: str | None, gid1: int | None, gid2: int | None,
                    trained: dict[str, Any] | None = None) -> float:
    m = trained or model()
    base = m["category_minutes"].get(category_key(category), m["overall_minutes"])
    return base * player_ratio(m, gid1) * player_ratio(m, gid2)


def _fixture_gid(name: str, entrant_id: Any, by_name: dict[str, int], by_entrant: dict[int, int]) -> int | None:
    """The global player of one side.

    A plan row that names an entrant uses only that entrant. No global player on it
    means no history, not the history of someone else who shares the display name.
    The name is used only when the row has no entrant id at all.
    """
    if split_team_display_name(name):
        return None
    named = by_name.get(str(name or "").strip())
    if entrant_id:
        gid = by_entrant.get(int(entrant_id))
        if named and named != gid:
            mismatch("forecast_gid", entrant_id=int(entrant_id), by_ids=gid, by_names=named)
        return gid
    return named


def predict_fixtures(tournament_id: int, fixtures: list[dict[str, Any]]) -> dict[int, int]:
    """schedule id -> predicted whole minutes, for the office."""
    names = [str(f.get(side) or "") for f in fixtures for side in ("player1_name", "player2_name")]
    entrants = [f.get(side) for f in fixtures for side in ("entrant1_id", "entrant2_id")]
    try:
        gids = forecast_db.global_player_ids(tournament_id, names)
        by_entrant = forecast_db.globals_by_entrant(tournament_id, [int(item) for item in entrants if item])
    except Exception as exc:  # noqa: BLE001
        logger.warning("duration_model_gid_lookup_failed", error=str(exc))
        gids, by_entrant = {}, {}
    m = model()
    out = {}
    for fixture in fixtures:
        category = fixture.get("category_name") or fixture.get("group_name")
        minutes = predict_minutes(
            category,
            _fixture_gid(str(fixture.get("player1_name") or ""), fixture.get("entrant1_id"), gids, by_entrant),
            _fixture_gid(str(fixture.get("player2_name") or ""), fixture.get("entrant2_id"), gids, by_entrant),
            m,
        )
        out[int(fixture["id"])] = int(round(minutes))
    return out


def prior_pace(category: str | None, trained: dict[str, Any] | None = None) -> float | None:
    """Typical minutes per game in the category, the opening guess for a live match."""
    m = trained or model()
    return m["category_pace"].get(category_key(category)) or m.get("overall_pace")


def suggested_slot_minutes(trained: dict[str, Any] | None = None) -> dict[str, int]:
    """Per band, a slot that three matches in four fit into, with the changeover,
    rounded up to the planner's quarter hour."""
    m = trained or model()
    out = {}
    for cat, p75 in m["category_p75"].items():
        if not cat or " dbl" in cat:
            continue
        out[cat] = int(math.ceil((p75 + CHANGEOVER_MINUTES) / 15.0) * 15)
    return out
