"""Limits that depend on where a tournament was played and where a player is from."""
from __future__ import annotations

from collections import Counter

from .types import GENDERS, SIGHT_CLASSES, PlayerResult, Problem, Rules


def counts_as_home(item: PlayerResult) -> bool:
    """An unknown country counts as home: the stricter reading, until someone fills it in."""
    return not item.country or not item.host_country or item.country == item.host_country


def country_problems(windowed: list[PlayerResult], rules: Rules) -> list[Problem]:
    """Tournaments one country has too many of, and countries whose absence changes a result."""
    return [*_too_many_events(windowed, rules), *_missing_countries(windowed, rules)]


def _too_many_events(windowed: list[PlayerResult], rules: Rules) -> list[Problem]:
    events: dict[tuple[str, str, int], dict[str, str]] = {}
    for item in windowed:
        tier = rules.tiers.get(item.tier)
        if tier is not None and tier.events_per_country_year is not None and item.host_country:
            events.setdefault((item.tier, item.host_country, item.date.year), {})[item.tournament_key] = item.name
    problems = []
    for (code, country, year), names in sorted(events.items()):
        limit = rules.tiers[code].events_per_country_year
        if limit is not None and len(names) > limit:
            text = ", ".join(names[key] for key in sorted(names))
            problems.append(Problem("too_many_events", text, value=f"{country} {year}: {len(names)} > {limit}"))
    return problems


def _missing_countries(windowed: list[PlayerResult], rules: Rules) -> list[Problem]:
    """Only where the limit bites; nobody has to look for a country that changes nothing."""
    limited = []
    for item in windowed:
        tier = rules.tiers.get(item.tier)
        if tier is None or tier.home_best_per_year is None:
            continue
        if item.player_class in SIGHT_CLASSES and item.gender in GENDERS and counts_as_home(item):
            limited.append(item)
    held = Counter((item.global_player_id, item.tier, item.date.year) for item in limited)
    problems = []
    for item in limited:
        if item.country and item.host_country:
            continue
        limit = rules.tiers[item.tier].home_best_per_year
        if limit is None or held[(item.global_player_id, item.tier, item.date.year)] <= limit:
            continue
        if not item.host_country:
            problems.append(Problem("no_host_country", item.name))
        if not item.country:
            problems.append(Problem("no_player_country", item.name, item.draw, item.global_player_id))
    return problems
