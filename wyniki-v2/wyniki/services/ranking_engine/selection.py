"""Which scored results count: the best of each tier, then the best of those."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from .types import Rules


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


def result_sort_key(item: ScoredResult) -> tuple:
    """Best points first; equal points keep the newer result, then tournament_key, then draw."""
    points = item.points if item.points is not None else Decimal(-1)
    return (-points, -item.date.toordinal(), item.tournament_key, item.draw)


def choose_counted(results: list[ScoredResult], rules: Rules) -> set[tuple[str, str]]:
    """Return (tournament_key, draw) pairs that count for one player in one category."""
    eligible = [item for item in results if item.eligible and item.points is not None]
    by_tier: dict[str, list[ScoredResult]] = {}
    for item in eligible:
        by_tier.setdefault(item.tier, []).append(item)
    kept: list[ScoredResult] = []
    for tier_code, items in by_tier.items():
        ordered = sorted(items, key=result_sort_key)
        limit = rules.tiers[tier_code].best if tier_code in rules.tiers else None
        kept.extend(ordered if limit is None else ordered[:limit])
    kept.sort(key=result_sort_key)
    if rules.best_total is not None:
        kept = kept[: rules.best_total]
    return {(item.tournament_key, item.draw) for item in kept}
