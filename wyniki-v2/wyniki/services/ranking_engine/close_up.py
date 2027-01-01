"""Move scored places up when an unscored finisher with a place sits ahead of them."""
from __future__ import annotations

from .types import PlayerResult, Rules


def unscored_by_rules(result: PlayerResult, rules: Rules) -> bool:
    """True when the two ranking rules withhold points, regardless of the finish itself."""
    if rules.require_confirmed_class and not result.class_confirmed:
        return True
    if result.player_class not in result.draw_classes and rules.outside_class == "none":
        return True
    return False


def scoring_places(draw_results: list[PlayerResult], rules: Rules) -> list[int | None]:
    """The place each result is scored from. close_up never invents a missing place."""
    if rules.unscored_finishers != "close_up":
        return [result.finish.place for result in draw_results]
    blockers = [
        result.finish.place
        for result in draw_results
        if unscored_by_rules(result, rules) and result.finish.place is not None
    ]
    scored: list[int | None] = []
    for result in draw_results:
        place = result.finish.place
        if place is None:
            scored.append(None)
            continue
        shift = sum(1 for blocker in blockers if blocker is not None and blocker < place)
        scored.append(place - shift)
    return scored
