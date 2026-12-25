"""Which scored results count: the best of each year and tier, then the best of those."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from .types import Rules, Tier


@dataclass(frozen=True)
class ScoredResult:
    """One window result after scoring, before the ranking decides what counts."""

    global_player_id: int
    tournament_key: str
    tournament_id: int | None
    name: str
    date: date
    tier: str
    draw: str
    place: int | None
    points: Decimal | None
    eligible: bool
    at_home: bool = True


def result_sort_key(item: ScoredResult) -> tuple:
    """Best points first; equal points keep the newer result, then tournament_key, then draw."""
    points = item.points if item.points is not None else Decimal(-1)
    return (-points, -item.date.toordinal(), item.tournament_key, item.draw)


def _best_of_years(ordered: list[ScoredResult], tier: Tier) -> list[ScoredResult]:
    """Drops what a calendar year has too much of; ``ordered`` is best first."""
    home: Counter[int] = Counter()
    every: Counter[int] = Counter()
    kept = []
    for item in ordered:
        year = item.date.year
        if item.at_home and tier.home_best_per_year is not None and home[year] >= tier.home_best_per_year:
            continue
        if tier.best_per_year is not None and every[year] >= tier.best_per_year:
            continue
        home[year] += item.at_home
        every[year] += 1
        kept.append(item)
    return kept


def choose_counted(results: list[ScoredResult], rules: Rules) -> set[tuple[str, str]]:
    """Return (tournament_key, draw) pairs that count for one player in one category."""
    eligible = [item for item in results if item.eligible and item.points is not None]
    by_tier: dict[str, list[ScoredResult]] = {}
    for item in eligible:
        by_tier.setdefault(item.tier, []).append(item)
    kept: list[ScoredResult] = []
    beyond: list[ScoredResult] = []
    for tier_code, items in by_tier.items():
        tier = rules.tiers[tier_code]
        (beyond if tier.beyond_total else kept).extend(_best_of_years(sorted(items, key=result_sort_key), tier)[:tier.best])
    kept.sort(key=result_sort_key)
    if rules.best_total is not None:
        kept = kept[: rules.best_total]
    return {(item.tournament_key, item.draw) for item in [*kept, *beyond]}
