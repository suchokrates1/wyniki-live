"""Read a JSON object from an umpire or tablet-admin request."""
from __future__ import annotations

import math
from typing import Any

from flask import jsonify, request

# SQLite INTEGER is signed 64-bit. Larger Python ints raise on bind and used to 500.
_SQLITE_INT_MIN = -(2**63)
_SQLITE_INT_MAX = 2**63 - 1
_SCORE_COUNTERS = (
    "player1_sets", "player2_sets", "player1_games", "player2_games",
    "player1_points", "player2_points",
)
_STATISTICS_FIELDS = (
    "aces", "double_faults", "winners", "forced_errors", "unforced_errors",
    "first_serves", "first_serves_in", "first_serve_percentage",
)
_CONFIG_INTS = (
    "games_per_set", "sets_to_win", "tiebreak_points", "super_tiebreak_points", "tiebreak_at_games",
)
_FINISH_VALUE_ERRORS = frozenset({
    "Unsupported finish_reason",
    "injured_player_name must be one of match players",
    "winner_name must be one of match players for walkover",
})


def read_json_object(*, missing: Any = None, error: dict | None = None):
    """Parse the body as a JSON object.

    ``missing`` is returned when the body is absent or JSON null, matching
    ``request.get_json(silent=True) or {}`` on routes that already treat those
    as an empty object. A list, string, or number is refused: those values have
    no ``.get`` and used to become 500.
    """
    body = error or {"error": "Invalid payload"}
    if not request.data:
        if missing is not None:
            return missing, None
        return None, (jsonify(body), 400)
    data = request.get_json(silent=True)
    if data is None:
        if missing is not None and request.get_data(as_text=True).strip() in {"", "null"}:
            return missing, None
        return None, (jsonify(body), 400)
    if not isinstance(data, dict):
        # Empty list is falsy, so routes that did ``get_json() or {}`` treated it as {}.
        if missing is not None and not data:
            return missing, None
        return None, (jsonify(body), 400)
    return data, None


def sqlite_int_overflow(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and not (
        _SQLITE_INT_MIN <= value <= _SQLITE_INT_MAX
    )


def sqlite_bind_fails(value: Any) -> bool:
    """True when SQLite cannot bind this value as a scalar column."""
    if value is None or isinstance(value, (str, bytes, bool)):
        return False
    if isinstance(value, int):
        return sqlite_int_overflow(value)
    if isinstance(value, float):
        return math.isnan(value) or math.isinf(value)
    return True


def user_facing_value_error(exc: BaseException) -> str:
    """Keep finish/update messages the tablets already read; hide other ValueError text."""
    text = str(exc)
    if text in _FINISH_VALUE_ERRORS:
        return text
    return "Invalid payload"


def create_payload_error(data: dict) -> str | None:
    """Refuse create bodies that currently raise before a match can be stored."""
    if "court_id" not in data or data.get("court_id") is None or sqlite_bind_fails(data.get("court_id")):
        return "Invalid payload"
    for key in ("player1_name", "player2_name"):
        value = data.get(key)
        # SQLite stores ±inf in a TEXT name as 'Inf' / '-Inf' and answers 201.
        if key not in data or value is None or (
            sqlite_bind_fails(value) and not (isinstance(value, float) and math.isinf(value))
        ):
            return "Invalid payload"
    score = data.get("score", {})
    if not isinstance(score, dict):
        return "Invalid payload"
    for key in _SCORE_COUNTERS:
        if key in score and (isinstance(score[key], (dict, list)) or sqlite_int_overflow(score[key])):
            return "Invalid payload"
    # sets_history is written with json.dumps and only read after the row is committed.
    # A string, number, or list of non-objects is stored today and then answers 500.
    status = data.get("status")
    if status and sqlite_bind_fails(status):  # an empty value means no status, as the service reads it
        if not (isinstance(status, float) and math.isnan(status)):
            return "Invalid payload"
    if sqlite_int_overflow(data.get("schedule_id")):
        return "Invalid payload"
    return _match_config_error(data.get("match_config"))


def update_payload_error(data: dict) -> str | None:
    score = data.get("score", {})
    if not isinstance(score, dict):
        return "Invalid payload"
    for key in _SCORE_COUNTERS:
        if key in score and (isinstance(score[key], (dict, list)) or sqlite_int_overflow(score[key])):
            return "Invalid payload"
    if data.get("match_config") is not None:
        return _match_config_error(data.get("match_config"))
    return None


def statistics_payload_error(data: dict) -> str | None:
    bad_id = statistics_match_id_error(data)
    if bad_id:
        return bad_id
    for side in ("player1_stats", "player2_stats"):
        stats = data.get(side, {})
        if not isinstance(stats, dict):
            return "Invalid payload"
        # Only the stored fields: any other key is ignored, whatever it holds.
        for key in _STATISTICS_FIELDS:
            value = stats.get(key)
            if isinstance(value, (dict, list)):
                return "Invalid payload"
            # The percentage is a REAL column: a huge whole number is stored as a float.
            if key != "first_serve_percentage" and sqlite_int_overflow(value):
                return "Invalid payload"
    duration = data.get("match_duration_ms")
    if "match_duration_ms" in data and duration is not None:
        if isinstance(duration, (dict, list)) or sqlite_int_overflow(duration):
            return "Invalid payload"
    for key in ("winner", "stats_mode"):
        value = data.get(key)
        if key in data and value is not None and (
            isinstance(value, (dict, list)) or sqlite_int_overflow(value)
        ):
            return "Invalid payload"
    return None


def event_match_id_error(data: dict) -> str | None:
    match_id = data.get("match_id")
    # Empty dict is falsy, so the old handler skipped the lookup and used the court match.
    # A non-empty dict made session.get raise and answered 500.
    if sqlite_int_overflow(match_id) or (isinstance(match_id, dict) and match_id):
        return "Invalid payload"
    return None


def statistics_match_id_error(data: dict) -> str | None:
    match_id = data.get("match_id")
    if isinstance(match_id, dict) or sqlite_int_overflow(match_id):
        return "Invalid payload"
    return None


def event_payload_error(data: dict) -> str | None:
    bad_id = event_match_id_error(data)
    if bad_id:
        return bad_id
    score = data.get("score") or {}
    if not isinstance(score, dict):
        return None
    for key in ("player1_games", "player2_games", "player1_sets", "player2_sets"):
        if key not in score:
            continue
        value = score[key]
        if isinstance(value, (dict, list)) or value is None or value == "":
            return "Invalid payload"
        if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
            return "Invalid payload"
        if isinstance(value, str):
            try:
                int(value)
            except ValueError:
                return "Invalid payload"
    history = score.get("sets_history")
    if not history or history == "":
        return None
    if not isinstance(history, list) or any(not isinstance(item, dict) for item in history):
        return "Invalid payload"
    for item in history:
        for key in ("set_number", "player1_games", "player2_games"):
            if key not in item:
                continue
            try:
                int(item.get(key, 0))
            except (TypeError, ValueError):
                return "Invalid payload"
    return None


def court_lookup_error(kort_id: Any) -> bool:
    # A list, NaN, or ±inf used to miss the court row and answer 404. Keep that.
    return isinstance(kort_id, dict) or sqlite_int_overflow(kort_id)


def query_int(raw: str | None) -> int | None:
    """Same as Flask ``type=int``, but a value SQLite cannot bind is treated as absent."""
    if raw is None or raw == "":
        return None
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return None
    if sqlite_int_overflow(value):
        return None
    return value


def _match_config_error(config: Any) -> str | None:
    if not isinstance(config, dict):
        return None
    for key in _CONFIG_INTS:
        if key in config and config[key] is not None:
            try:
                int(config[key])
            except (TypeError, ValueError):
                return "Invalid payload"
    return None
