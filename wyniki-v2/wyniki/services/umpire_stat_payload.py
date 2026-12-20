"""Whether a reconcile statistics object can be stored as sent."""
from __future__ import annotations

from typing import Any

_SIDE_KEYS = frozenset({"player1_stats", "player2_stats"})


def statistics_are_invalid(raw: Any) -> bool:
    """True when save_umpire_statistics cannot bind this value.

    Missing and null mean the item has no statistics. A payload is a dict.
    The two side maps are dicts. Every other leaf is a number, a string, or null.
    """
    if raw is None:
        return False
    if not isinstance(raw, dict):
        return True
    for key, value in raw.items():
        if key in _SIDE_KEYS:
            if not isinstance(value, dict) or any(not _bindable(item) for item in value.values()):
                return True
        elif not _bindable(value):
            return True
    return False


def _bindable(value: Any) -> bool:
    if value is None or isinstance(value, str):
        return True
    if isinstance(value, bool):
        return False
    return isinstance(value, (int, float))
