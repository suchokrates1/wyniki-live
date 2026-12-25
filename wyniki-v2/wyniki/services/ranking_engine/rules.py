"""Parse and check a ranking rules document. A missing choice is refused, never filled in."""
from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType
from typing import Any

from .numbers import is_int
from .rules_read import (
    add,
    as_object,
    is_bad,
    read_bool,
    read_choice,
    read_limit,
    read_place_table,
    read_positive_int,
    read_round_table,
    read_sources,
    read_text,
    require_keys,
    unknown_keys,
)
from .types import (
    TIE_BREAK_NAMES,
    Rules,
    RulesError,
    Tier,
    Window,
)

_TOP = (
    "format_version",
    "window",
    "tiers",
    "sources",
    "group_places",
    "best_total",
    "require_confirmed_class",
    "outside_class",
    "unscored_finishers",
    "class_change",
    "tie_break",
)
_YEARLY = ("best_per_year", "home_best_per_year", "events_per_country_year")
_TIER = ("label", "points", "best", "sources", *_YEARLY)
_POINTS = ("round", "place")


def parse_rules(data: Any) -> Rules:
    """Return a frozen rules object, or raise RulesError with every problem found."""
    problems: list[str] = []
    document = as_object(data, "", problems)
    if document is None:
        raise RulesError(problems)
    unknown_keys(document, _TOP, "", problems)
    require_keys(
        document,
        [key for key in _TOP if key != "group_places"],
        "",
        problems,
    )
    version = document.get("format_version")
    if "format_version" in document and (not is_int(version) or version != 1):
        add(problems, "format_version", "must be 1")
    window = _read_window(document.get("window"), problems) if "window" in document else None
    sources = read_sources(document.get("sources"), "sources", problems) if "sources" in document else None
    tiers = _read_tiers(document.get("tiers"), problems) if "tiers" in document else None
    used_group = _uses_group_place(sources, tiers)
    group_places = _read_group_places(document, used_group, problems)
    best_total = read_limit(document.get("best_total"), "best_total", problems) if "best_total" in document else _missing()
    confirmed = (
        read_bool(document.get("require_confirmed_class"), "require_confirmed_class", problems)
        if "require_confirmed_class" in document
        else None
    )
    outside = (
        read_choice(document.get("outside_class"), ("none", "own_category"), "outside_class", problems)
        if "outside_class" in document
        else None
    )
    unscored = (
        read_choice(document.get("unscored_finishers"), ("keep_places", "close_up"), "unscored_finishers", problems)
        if "unscored_finishers" in document
        else None
    )
    change = (
        read_choice(document.get("class_change"), ("separate", "carry"), "class_change", problems)
        if "class_change" in document
        else None
    )
    tie_break = _read_tie_break(document.get("tie_break"), problems) if "tie_break" in document else None
    if problems:
        raise RulesError(problems)
    assert window is not None and sources is not None and tiers is not None
    assert confirmed is not None and outside is not None and unscored is not None and change is not None
    assert tie_break is not None and not is_bad(best_total)
    return Rules(
        format_version=1,
        window=window,
        tiers=MappingProxyType(tiers),
        sources=sources,
        group_places=MappingProxyType(group_places) if group_places is not None else None,
        best_total=best_total if isinstance(best_total, int) or best_total is None else None,
        require_confirmed_class=confirmed,
        outside_class=outside,  # type: ignore[arg-type]
        unscored_finishers=unscored,  # type: ignore[arg-type]
        class_change=change,  # type: ignore[arg-type]
        tie_break=tie_break,
    )


def _missing() -> object:
    return object()


def _read_window(value: Any, problems: list[str]) -> Window | None:
    data = as_object(value, "window", problems)
    if data is None:
        return None
    kind = data.get("type")
    if kind == "rolling":
        unknown_keys(data, ("type", "weeks"), "window", problems)
        require_keys(data, ("weeks",), "window", problems)
        weeks = read_positive_int(data.get("weeks"), "window.weeks", problems, maximum=156) if "weeks" in data else None
        return Window("rolling", weeks, None) if weeks is not None else None
    if kind == "seasons":
        unknown_keys(data, ("type", "count"), "window", problems)
        require_keys(data, ("count",), "window", problems)
        count = read_positive_int(data.get("count"), "window.count", problems, maximum=4) if "count" in data else None
        return Window("seasons", None, count) if count is not None else None
    add(problems, "window.type", 'must be "rolling" or "seasons"')
    unknown_keys(data, ("type", "weeks", "count"), "window", problems)
    return None


def _read_tiers(value: Any, problems: list[str]) -> dict[str, Tier] | None:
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
    best = read_limit(data.get("best"), f"{path}.best", problems) if "best" in data else _missing()
    sources = read_sources(data.get("sources"), f"{path}.sources", problems) if "sources" in data else None
    round_points, place_points = _read_points(data.get("points"), f"{path}.points", problems) if "points" in data else (None, None)
    yearly = {key: read_positive_int(data[key], f"{path}.{key}", problems) for key in _YEARLY if key in data}
    if label is None or None in yearly.values() or is_bad(best) or "best" not in data or ("sources" in data and sources is None):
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
        **yearly,
    )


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


def _uses_group_place(sources: tuple[str, ...] | None, tiers: Mapping[str, Tier] | None) -> bool | None:
    """None when unreadable sources or tiers leave it unknown; those have their own problem."""
    if sources and "group_place" in sources:
        return True
    if tiers is not None and any(tier.sources is not None and "group_place" in tier.sources for tier in tiers.values()):
        return True
    return None if sources is None or tiers is None else False


def _read_group_places(document: Mapping[str, Any], used: bool | None, problems: list[str]) -> dict[int, int] | None:
    if used and "group_places" not in document:
        add(problems, "group_places", "is required when group_place is a source")
        return None
    if used is False and "group_places" in document:
        add(problems, "group_places", "is only allowed when group_place is a source")
        return None
    if "group_places" not in document:
        return None
    data = as_object(document.get("group_places"), "group_places", problems)
    if data is None:
        return None
    mapping: dict[int, int] = {}
    ok = True
    for key, value in data.items():
        path = f"group_places.{key}"
        if not isinstance(key, str) or not (key.isascii() and key.isdigit()) or int(key) < 1:
            add(problems, path, "key must be a place of at least 1")
            ok = False
            continue
        place = read_positive_int(value, path, problems)
        if place is None:
            ok = False
            continue
        mapping[int(key)] = place
    return mapping if ok else None


def _read_tie_break(value: Any, problems: list[str]) -> tuple[str, ...] | None:
    if not isinstance(value, list):
        add(problems, "tie_break", "must be a list")
        return None
    seen: set[str] = set()
    names: list[str] = []
    ok = True
    for index, item in enumerate(value):
        path = f"tie_break[{index}]"
        if not isinstance(item, str) or item not in TIE_BREAK_NAMES:
            add(problems, path, "must be one of " + ", ".join(TIE_BREAK_NAMES))
            ok = False
            continue
        if item in seen:
            add(problems, path, "is listed twice")
            ok = False
            continue
        seen.add(item)
        names.append(item)
    if "more_tournaments" in seen and "fewer_tournaments" in seen:
        add(problems, "tie_break", "more_tournaments and fewer_tournaments exclude each other")
        ok = False
    return tuple(names) if ok else None
