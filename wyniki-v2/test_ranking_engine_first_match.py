"""Smallest draw, fixed points without a win, and a tier on top of the total. Invented numbers."""
from __future__ import annotations

from datetime import date

import pytest

from test_ranking_engine_helpers import category, result, rules_dict
from wyniki.services.ranking_engine import MatchRecord, RulesError, compute_ranking, parse_rules

AS_OF = date(2026, 12, 31)
WON, LOST = MatchRecord(True, True, False), MatchRecord(True, False, False)
NEVER_PLAYED, WON_BY_WALKOVER = MatchRecord(False, False, False), MatchRecord(False, False, True)
WALKOVER_THEN_LOST = MatchRecord(True, False, True)
FIXED = {"points": 1, "without_play": 0, "walkover_wins": True}


def _rank(results, tiers, **top):
    data = rules_dict(**top)
    for code, extra in tiers.items():
        data["tiers"][code].update(extra)
    outcome = compute_ranking(results, parse_rules(data), AS_OF)
    return {row["global_player_id"]: row for row in category(outcome.payload)["rows"]}, outcome.problems


def _big(player, reached, **more):
    return result(player, key=more.pop("key", "a"), name="Hill Open", when=more.pop("when", "2026-06-01"), round=reached, **more)


@pytest.mark.parametrize(("drawn", "points"), [(4, None), (5, 90)])
def test_a_draw_below_the_smallest_gives_nothing(drawn, points):
    rows, problems = _rank([_big(1, "W", size=drawn), _big(2, "F", size=drawn)], {"BIG": {"min_entries": 5}})
    assert rows.get(1, {}).get("points") == points and problems == []


def test_without_a_known_size_the_results_are_counted():
    assert _rank([_big(1, "W"), _big(2, "F")], {"BIG": {"min_entries": 3}})[0] == {}
    assert _rank([_big(1, "W"), _big(2, "F")], {"BIG": {"min_entries": 2}})[0][2]["points"] == 70


def test_who_won_nothing_gets_the_fixed_points_whatever_the_round():
    played = [_big(1, "W", record=WON), _big(2, "QF", record=LOST), _big(3, "SF", record=WALKOVER_THEN_LOST),
              _big(4, "QF", record=NEVER_PLAYED), _big(5, None, record=LOST)]
    rows, problems = _rank(played, {"BIG": {"no_win": FIXED}})
    assert {who: row["points"] for who, row in rows.items()} == {1: 90, 2: 1, 3: 40, 5: 1}
    strict = {"points": 1, "without_play": 0.5, "walkover_wins": False}
    rows, _ = _rank([*played, _big(6, "QF", record=WON_BY_WALKOVER)], {"BIG": {"no_win": strict}})
    assert {who: row["points"] for who, row in rows.items()} == {1: 90, 2: 1, 3: 1, 4: 0.5, 5: 1, 6: 0.5}
    assert problems == []


def test_a_tournament_without_matches_keeps_its_points_and_is_named_once():
    rows, problems = _rank([_big(1, "W"), _big(2, "F")], {"BIG": {"no_win": FIXED}})
    assert [rows[1]["points"], rows[2]["points"]] == [90, 70]
    assert [(item.code, item.tournament) for item in problems] == [("no_matches", "Hill Open")]


def test_a_tier_beyond_the_total_takes_no_place_in_it():
    played = [_big(1, "SF", key="a"), _big(1, "QF", key="b", when="2026-07-01"), _big(1, "R16", key="c", when="2026-08-01"),
              _big(1, "F", key="d", tier="SMALL"), _big(1, "W", key="e", tier="SMALL")]
    rows, _ = _rank(played, {"SMALL": {"beyond_total": True, "best": 1}}, best_total=2)
    assert rows[1]["points"] == 40 + 20 + 40 and rows[1]["tournaments_counted"] == 3
    rows, _ = _rank(played, {}, best_total=2)
    assert rows[1]["points"] == 80


@pytest.mark.parametrize(("extra", "problem"), [
    ({"min_entries": 0}, "tiers.BIG.min_entries: must be an integer of at least 1"),
    ({"beyond_total": 1}, "tiers.BIG.beyond_total: must be true or false"),
    ({"no_win": {"points": 1, "walkover_wins": True}}, "tiers.BIG.no_win.without_play: is required"),
    ({"no_win": {**FIXED, "points": -1}}, "tiers.BIG.no_win.points: must be a number from 0 to 1000000 with at most two decimals"),
    ({"no_win": {**FIXED, "bonus": 1}}, "tiers.BIG.no_win.bonus: unknown key"),
    ({"no_win": None}, "tiers.BIG.no_win: must be an object"),
])
def test_faults_are_named(extra, problem):
    with pytest.raises(RulesError) as caught:
        _rank([], {"BIG": extra})
    assert caught.value.problems == [problem]
