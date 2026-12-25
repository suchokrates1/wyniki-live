"""Points for one finish, from the first source that actually gives a value."""
from __future__ import annotations

from decimal import Decimal

from .types import Finish, Rules, Tier

# Place bands used only by the place_as_round source, best first.
_PLACE_ROUNDS = (
    (1, 1, "W"),
    (2, 2, "F"),
    (3, 4, "SF"),
    (5, 8, "QF"),
    (9, 16, "R16"),
    (17, 32, "R32"),
    (33, 64, "R64"),
)


def place_as_round(place: int) -> str | None:
    """The round a finishing place stands for, or None past the last band."""
    for low, high, name in _PLACE_ROUNDS:
        if low <= place <= high:
            return name
    return None


def sources_for(tier: Tier, rules: Rules) -> tuple[str, ...]:
    return tier.sources if tier.sources is not None else rules.sources


def points_for(
    finish: Finish,
    tier: Tier,
    rules: Rules,
    *,
    scoring_place: int | None,
) -> Decimal | None:
    """Points from the first source that gives a value. 0 is a value; None means none did."""
    for source in sources_for(tier, rules):
        value = _from_source(source, finish, tier, rules, scoring_place)
        if value is not None:
            return value
    return None


def _from_source(
    source: str,
    finish: Finish,
    tier: Tier,
    rules: Rules,
    scoring_place: int | None,
) -> Decimal | None:
    if source == "place":
        return _from_place(scoring_place, tier)
    if source == "round":
        return _from_round(finish.round, tier)
    if source == "place_as_round":
        if scoring_place is None:
            return None
        mapped = place_as_round(scoring_place)
        return _from_round(mapped, tier)
    if source == "group_place":
        return _from_group_place(finish.group_place, tier, rules)
    return None


def _from_place(place: int | None, tier: Tier) -> Decimal | None:
    table = tier.place_points
    if table is None or place is None or place < 1:
        return None
    if place > len(table):
        return Decimal(0)
    return table[place - 1]


def _from_round(round_name: str | None, tier: Tier) -> Decimal | None:
    table = tier.round_points
    if table is None or round_name is None:
        return None
    return table.get(round_name)


def _from_group_place(group_place: int | None, tier: Tier, rules: Rules) -> Decimal | None:
    mapping = rules.group_places
    if mapping is None or group_place is None:
        return None
    mapped = mapping.get(group_place)
    if mapped is None:
        return None
    return _from_place(mapped, tier)
