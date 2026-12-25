"""The tiers of a rules document: points, limits, and what a player without a win gets."""
from __future__ import annotations

from types import MappingProxyType
from typing import Any

from .rules_read import (
    add,
    as_object,
    is_bad,
    read_bool,
    read_limit,
    read_place_table,
    read_points_number,
    read_positive_int,
    read_round_table,
    read_sources,
    read_text,
    require_keys,
    unknown_keys,
)
from .types import NoWin, Tier

_MISSING = object()
_LIMITS = ("best_per_year", "home_best_per_year", "events_per_country_year", "min_entries")
_NO_WIN = ("points", "without_play", "walkover_wins")
_TIER = ("label", "points", "best", "sources", "no_win", "beyond_total", *_LIMITS)
_POINTS = ("round", "place")


def read_tiers(value: Any, problems: list[str]) -> dict[str, Tier] | None:
    data = as_object(value, "tiers", problems)
    if data is None:
        return None
    if not data:
        add(problems, "tiers", "must name at least one tier")
        return None
    tiers: dict[str, Tier] = {}
    ok = True
    for code, raw in data.items():
        path = f"tiers.{code}"
        if not isinstance(code, str) or not code:
            add(problems, "tiers", "tier codes must be non-empty text")
            ok = False
            continue
        if len(code) > 20 or code != code.strip():
            add(problems, path, "a tier code has at most 20 characters and no spaces around it")
            ok = False
            continue
        tier = _read_tier(str(code), raw, path, problems)
        if tier is None:
            ok = False
        else:
            tiers[str(code)] = tier
    return tiers if ok else None


def _read_tier(code: str, raw: Any, path: str, problems: list[str]) -> Tier | None:
    data = as_object(raw, path, problems)
    if data is None:
        return None
    unknown_keys(data, _TIER, path, problems)
    require_keys(data, ("label", "points", "best"), path, problems)
    label = read_text(data.get("label"), f"{path}.label", problems) if "label" in data else None
    best = read_limit(data.get("best"), f"{path}.best", problems) if "best" in data else _MISSING
    sources = read_sources(data.get("sources"), f"{path}.sources", problems) if "sources" in data else None
    round_points, place_points = _read_points(data.get("points"), f"{path}.points", problems) if "points" in data else (None, None)
    limits = {key: read_positive_int(data[key], f"{path}.{key}", problems) for key in _LIMITS if key in data}
    beyond = read_bool(data["beyond_total"], f"{path}.beyond_total", problems) if "beyond_total" in data else False
    no_win = _read_no_win(data["no_win"], f"{path}.no_win", problems) if "no_win" in data else None
    if beyond is None or ("no_win" in data and no_win is None):
        return None
    if label is None or None in limits.values() or is_bad(best) or "best" not in data or ("sources" in data and sources is None):
        return None
    if "points" not in data or (round_points is None and place_points is None):
        return None
    return Tier(
        code=code,
        label=label,
        round_points=MappingProxyType(round_points) if round_points is not None else None,
        place_points=place_points,
        best=best if isinstance(best, int) or best is None else None,
        sources=sources,
        no_win=no_win,
        beyond_total=beyond,
        **limits,
    )


def _read_no_win(value: Any, path: str, problems: list[str]) -> NoWin | None:
    data = as_object(value, path, problems)
    if data is None:
        return None
    unknown_keys(data, _NO_WIN, path, problems)
    require_keys(data, _NO_WIN, path, problems)
    points = read_points_number(data["points"], f"{path}.points", problems) if "points" in data else None
    without = read_points_number(data["without_play"], f"{path}.without_play", problems) if "without_play" in data else None
    walkover = read_bool(data["walkover_wins"], f"{path}.walkover_wins", problems) if "walkover_wins" in data else None
    if points is None or without is None or walkover is None:
        return None
    return NoWin(points, without, walkover)


def _read_points(value: Any, path: str, problems: list[str]) -> tuple[dict[str, Any] | None, tuple[Any, ...] | None]:
    data = as_object(value, path, problems)
    if data is None:
        return None, None
    unknown_keys(data, _POINTS, path, problems)
    if "round" not in data and "place" not in data:
        add(problems, path, "must name round or place")
        return None, None
    round_points = read_round_table(data["round"], f"{path}.round", problems) if "round" in data else None
    place_points = read_place_table(data["place"], f"{path}.place", problems) if "place" in data else None
    if "round" in data and round_points is None:
        return None, None
    if "place" in data and place_points is None:
        return None, None
    return round_points, place_points
