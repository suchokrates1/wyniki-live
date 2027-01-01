"""Which dates sit inside a ranking window, and which calendar years that window touches."""
from __future__ import annotations

from datetime import date, timedelta

from .types import Window


def in_window(when: date, window: Window, as_of: date) -> bool:
    """True when the tournament's last day belongs to the ranking on as_of."""
    if when > as_of:
        return False
    if window.type == "rolling":
        weeks = window.weeks
        if weeks is None:
            return False
        return as_of - timedelta(days=weeks * 7) < when
    count = window.count
    if count is None:
        return False
    first_year = as_of.year - count + 1
    return first_year <= when.year <= as_of.year


def seasons_touched(window: Window, as_of: date) -> list[int]:
    """Calendar years the window touches, newest first, as the ranking file lists them."""
    if window.type == "seasons":
        count = window.count or 0
        return [as_of.year - offset for offset in range(count)]
    weeks = window.weeks or 0
    first = as_of - timedelta(days=weeks * 7) + timedelta(days=1)
    if first > as_of:
        first = as_of
    return list(range(as_of.year, first.year - 1, -1))
