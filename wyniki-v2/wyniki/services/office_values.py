"""Office workflow errors and small value helpers."""
from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from flask import jsonify

from ..database import is_knockout_stage_phase


class OfficeWorkflowError(ValueError):
    def __init__(self, message: str, status_code: int = 400, extra: dict[str, Any] | None = None):
        super().__init__(message)
        self.status_code = status_code
        self.extra = extra or {}

    def response(self):
        return jsonify({"error": str(self), **self.extra}), self.status_code


def _is_knockout_phase(phase: str | None) -> bool:
    return is_knockout_stage_phase(phase)


def _knockout_stale_fields(generation: dict[str, Any] | None) -> dict[str, Any]:
    """The rematch warning, on the office response as well as inside knockout_generation."""
    generation = generation or {}
    if not generation.get("knockout_stale"):
        return {}
    return {
        "knockout_stale": True,
        "category": generation.get("category"),
        "category_id": generation.get("category_id"),
        "stale_categories": generation.get("stale_categories") or [],
    }


def _normalize_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _normalize_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def _recorded_at(data: dict[str, Any], now: str) -> str:
    """The end time the office sent. A missing one means now; anything else is refused."""
    raw = data.get("ended_at")
    if raw in (None, ""):
        return now
    if not isinstance(raw, str):
        raise OfficeWorkflowError("ended_at must be an ISO timestamp")
    try:
        return datetime.fromisoformat(raw.strip()).isoformat()
    except ValueError:
        raise OfficeWorkflowError("ended_at must be an ISO timestamp") from None


def _json_loads(value: str | None, fallback):
    if not value:
        return fallback
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return fallback


def _bracket_category_from_group(group_name: str | None) -> str:
    label = (group_name or '').strip()
    if ' — ' in label:
        return label.split(' — ', 1)[0].strip()
    return label


def _saved_entrant_ids(
    player1_name: str, player2_name: str, entrant1_id: Any, entrant2_id: Any, winner_name: str | None,
) -> tuple[int | None, int | None, int | None]:
    """The ids the office already resolved, plus the winner's when the name picks one side."""
    def one(value: Any) -> int | None:
        try:
            number = int(value)
        except (TypeError, ValueError):
            return None
        return number or None

    first, second = one(entrant1_id), one(entrant2_id)
    winner_id = None
    if winner_name and first and second:
        on_first, on_second = winner_name == player1_name, winner_name == player2_name
        if on_first != on_second:
            winner_id = first if on_first else second
    return first, second, winner_id


def _blank(value: Any) -> bool:
    return value is None or str(value).strip() == ''


def _knockout_blocked(blocker: str) -> OfficeWorkflowError:
    return OfficeWorkflowError(
        f"The next match ({blocker}) already has a result; correct that one first",
        409,
        extra={"blocked_by": blocker},
    )
