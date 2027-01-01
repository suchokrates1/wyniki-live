"""Points for every result of the window, before the ranking decides which of them count."""
from __future__ import annotations

from collections import defaultdict
from decimal import Decimal

from .close_up import scoring_places, unscored_by_rules
from .home_limits import counts_as_home
from .points import points_for, points_without_win
from .selection import ScoredResult
from .types import GENDERS, SIGHT_CLASSES, PlayerResult, Problem, Rules


def _too_small(group: list[PlayerResult], rules: Rules) -> bool:
    """A draw with fewer players than the tier asks for gives no points."""
    tier = rules.tiers.get(group[0].tier)
    if tier is None or tier.min_entries is None:
        return False
    size = max((item.draw_size or 0 for item in group), default=0) or len({item.global_player_id for item in group})
    return size < tier.min_entries


def score_window(
    windowed: list[PlayerResult],
    rules: Rules,
    duplicates: set[tuple[int, str, str]],
    unknown_tiers: set[str],
    problems: list[Problem],
) -> list[tuple[PlayerResult, ScoredResult]]:
    by_draw: dict[tuple[str, str], list[PlayerResult]] = defaultdict(list)
    for item in windowed:
        by_draw[(item.tournament_key, item.draw)].append(item)
    scored: list[tuple[PlayerResult, ScoredResult]] = []
    for draw_key in sorted(by_draw):
        group = by_draw[draw_key]
        places = scoring_places(group, rules)
        small = _too_small(group, rules)
        for item, scoring_place in zip(group, places):
            scored.append((item, _score_one(item, scoring_place, rules, duplicates, unknown_tiers, small, problems)))
    return scored


def _score_one(
    item: PlayerResult,
    scoring_place: int | None,
    rules: Rules,
    duplicates: set[tuple[int, str, str]],
    unknown_tiers: set[str],
    small: bool,
    problems: list[Problem],
) -> ScoredResult:
    points: Decimal | None
    eligible = False
    known_person = item.player_class in SIGHT_CLASSES and item.gender in GENDERS
    if not known_person:
        if item.player_class not in SIGHT_CLASSES:
            problems.append(Problem("unknown_class", player_id=item.global_player_id, value=item.player_class))
        if item.gender not in GENDERS:
            problems.append(Problem("unknown_gender", player_id=item.global_player_id, value=item.gender))
        points = None
    elif (item.global_player_id, item.tournament_key, item.draw) in duplicates:
        points = None
    elif item.tournament_key in unknown_tiers:
        points = None
    elif small or unscored_by_rules(item, rules):
        points = Decimal(0)
    else:
        tier = rules.tiers[item.tier]
        if tier.no_win is not None and item.record is None:
            problems.append(Problem("no_matches", item.name))
        value = points_without_win(item.record, tier)
        if value is None:
            value = points_for(item.finish, tier, rules, scoring_place=scoring_place)
        if value is None:
            problems.append(Problem("no_source", item.name, item.draw, item.global_player_id))
            points = None
        else:
            points = value
            eligible = True
    return ScoredResult(
        global_player_id=item.global_player_id,
        tournament_key=item.tournament_key,
        tournament_id=item.tournament_id,
        name=item.name,
        date=item.date,
        tier=item.tier,
        draw=item.draw,
        place=item.finish.place,
        points=points,
        eligible=eligible,
        at_home=counts_as_home(item),
    )
