"""Turn player results and a rules document into one ranking payload."""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence
from datetime import date
from decimal import Decimal
from typing import Any

from .home_limits import counts_as_home, country_problems
from .close_up import scoring_places, unscored_by_rules
from .numbers import emit_points
from .payload import (
    assign_places,
    empty_payload,
    previous_in_category,
    result_rows,
    season_points_for,
)
from .points import points_for
from .selection import ScoredResult, choose_counted
from .types import (
    CATEGORY_CODES,
    GENDERS,
    SIGHT_CLASSES,
    PlayerResult,
    Problem,
    RankingOutcome,
    Rules,
)
from .window import in_window, seasons_touched


def compute_ranking(
    results: Sequence[PlayerResult],
    rules: Rules,
    as_of: date,
    previous: Mapping[str, Any] | None = None,
) -> RankingOutcome:
    """Rank every category from the given results. Inputs are read, never changed."""
    snapshot = tuple(sorted(results, key=repr))  # a duplicate must not depend on input order
    problems: list[Problem] = []
    windowed = [item for item in snapshot if in_window(item.date, rules.window, as_of)]
    duplicates = _duplicate_keys(windowed, problems)
    unknown_tiers = _unknown_tiers(windowed, rules, problems)
    scored = _score_window(windowed, rules, duplicates, unknown_tiers, problems)
    problems.extend(country_problems(windowed, rules))
    by_player_category = _place_in_categories(snapshot, scored, rules, as_of, problems)
    payload = empty_payload(seasons_touched(rules.window, as_of))
    seasons = payload["seasons"]
    for category in payload["categories"]:
        code = category["code"]
        rows = _category_rows(by_player_category.get(code, {}), rules, seasons, previous, code)
        category["rows"] = rows
    unique = sorted(set(problems), key=lambda item: (item.code, item.tournament, item.draw, item.player_id or 0, item.value))
    return RankingOutcome(payload=payload, problems=unique)


def _duplicate_keys(windowed: list[PlayerResult], problems: list[Problem]) -> set[tuple[int, str, str]]:
    seen: dict[tuple[int, str, str], int] = {}
    duplicates: set[tuple[int, str, str]] = set()
    for item in windowed:
        key = (item.global_player_id, item.tournament_key, item.draw)
        seen[key] = seen.get(key, 0) + 1
    for (player_id, tournament_key, draw), count in sorted(seen.items()):
        if count > 1:
            duplicates.add((player_id, tournament_key, draw))
            name = next(item.name for item in windowed if item.tournament_key == tournament_key)
            problems.append(Problem("duplicate", name, draw, player_id))
    return duplicates


def _unknown_tiers(windowed: list[PlayerResult], rules: Rules, problems: list[Problem]) -> set[str]:
    unknown: dict[str, str] = {}
    for item in windowed:
        if item.tier not in rules.tiers:
            unknown[item.tournament_key] = item.name
    for key in sorted(unknown):
        tier = next(item.tier for item in windowed if item.tournament_key == key)
        problems.append(Problem("unknown_tier", unknown[key], value=tier))
    return set(unknown)


def _score_window(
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
        for item, scoring_place in zip(group, places):
            scored.append((item, _score_one(item, scoring_place, rules, duplicates, unknown_tiers, problems)))
    return scored


def _score_one(
    item: PlayerResult,
    scoring_place: int | None,
    rules: Rules,
    duplicates: set[tuple[int, str, str]],
    unknown_tiers: set[str],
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
    elif unscored_by_rules(item, rules):
        points = Decimal(0)
    else:
        tier = rules.tiers[item.tier]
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


def _place_in_categories(
    snapshot: tuple[PlayerResult, ...],
    scored: list[tuple[PlayerResult, ScoredResult]],
    rules: Rules,
    as_of: date,
    problems: list[Problem],
) -> dict[str, dict[int, list[ScoredResult]]]:
    newest = _newest_categories(snapshot, as_of, rules, problems)
    placed: dict[str, dict[int, list[ScoredResult]]] = {code: defaultdict(list) for code in CATEGORY_CODES}
    for item, scored_item in scored:
        code = _category_for(item, rules, newest)
        if code is None:
            continue
        placed[code][item.global_player_id].append(scored_item)
    return placed


def _newest_categories(
    snapshot: tuple[PlayerResult, ...],
    as_of: date,
    rules: Rules,
    problems: list[Problem],
) -> dict[int, str | None]:
    if rules.class_change != "carry":
        return {}
    by_player: dict[int, list[PlayerResult]] = defaultdict(list)
    for item in snapshot:
        if item.date <= as_of:
            by_player[item.global_player_id].append(item)
    newest: dict[int, str | None] = {}
    for player_id, items in by_player.items():
        latest = max(item.date for item in items)
        codes = {
            f"{item.player_class}{item.gender}"
            for item in items
            if item.date == latest and item.player_class in SIGHT_CLASSES and item.gender in GENDERS
        }
        if len(codes) != 1:
            problems.append(Problem("no_newest_category", player_id=player_id))
            newest[player_id] = None
        else:
            newest[player_id] = next(iter(codes))
    return newest


def _category_for(item: PlayerResult, rules: Rules, newest: dict[int, str | None]) -> str | None:
    if item.player_class not in SIGHT_CLASSES or item.gender not in GENDERS:
        if rules.class_change != "carry":
            return None
    if rules.class_change == "carry":
        return newest.get(item.global_player_id)
    if item.player_class not in SIGHT_CLASSES or item.gender not in GENDERS:
        return None
    return f"{item.player_class}{item.gender}"


def _category_rows(
    players: dict[int, list[ScoredResult]],
    rules: Rules,
    seasons: list[int],
    previous: Mapping[str, Any] | None,
    code: str,
) -> list[dict[str, Any]]:
    prior = previous_in_category(previous, code)
    built: list[tuple[tuple, int, dict[str, Any]]] = []
    for player_id, results in players.items():
        counted = choose_counted(results, rules)
        total = Decimal(0)
        for item in results:
            if (item.tournament_key, item.draw) in counted and item.points is not None:
                total += item.points
        if total == 0 or not counted:
            continue
        played = {item.tournament_key for item in results}
        counted_tournaments = {item.tournament_key for item in results if (item.tournament_key, item.draw) in counted}
        row = {
            "global_player_id": player_id,
            "place": 0,
            "previous_place": _previous_place(prior.get(player_id)),
            "points": emit_points(total),
            "season_points": season_points_for(results, counted, seasons),
            "tournaments_counted": len(counted_tournaments),
            "tournaments_played": len(played),
            "best_place": 0,
            "results": result_rows(results, counted),
        }
        built.append((_tie_key(row, results, counted, rules), player_id, row))
    built.sort(key=lambda item: (item[0], item[1]))
    rows = [item[2] for item in built]
    assign_places(rows, [item[0] for item in built])
    for entry, row in zip(built, rows):
        place = row["place"]
        today = place if isinstance(place, int) else 1
        row["best_place"] = _best_place(prior.get(entry[1]), today)
    return rows


def _previous_place(prior: dict[str, Any] | None) -> int | None:
    if not prior:
        return None
    place = prior.get("place")
    return place if isinstance(place, int) and not isinstance(place, bool) and place >= 1 else None


def _best_place(prior: dict[str, Any] | None, today: int) -> int:
    previous_best = None if not prior else prior.get("best_place")
    if isinstance(previous_best, int) and not isinstance(previous_best, bool) and previous_best >= 1:
        return min(previous_best, today)
    return today


def _tie_key(
    row: dict[str, Any],
    results: list[ScoredResult],
    counted: set[tuple[str, str]],
    rules: Rules,
) -> tuple:
    points = row["points"]
    keys: list[Any] = [-points]
    counted_results = [item for item in results if (item.tournament_key, item.draw) in counted]
    for name in rules.tie_break:
        if name == "best_result":
            best = max((item.points or Decimal(0) for item in counted_results), default=Decimal(0))
            keys.append(-best)
        elif name == "more_tournaments":
            keys.append(-row["tournaments_counted"])
        elif name == "fewer_tournaments":
            keys.append(row["tournaments_counted"])
        elif name == "latest_result":
            newest = max((item.date.toordinal() for item in counted_results), default=0)
            keys.append(-newest)
    return tuple(keys)
