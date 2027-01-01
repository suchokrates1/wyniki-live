"""Cases where the engine must refuse or stay stable instead of guessing."""
from __future__ import annotations

from datetime import date

import pytest

from test_ranking_engine_helpers import parsed, result, rules_dict
from wyniki.services.ranking_engine import RulesError, compute_ranking, parse_rules

AS_OF = date(2026, 12, 1)


def _problems(data) -> str:
    with pytest.raises(RulesError) as caught:
        parse_rules(data)
    return "\n".join(caught.value.problems)


def test_a_duplicate_gives_the_same_payload_in_any_order():
    results = [
        result(1, key="hill", name="Hill Open", when="2026-06-01", round="W", place=1),
        result(2, key="lake", name="Lake Cup", when="2026-06-04", round="W", place=1),
        result(2, key="lake", name="Lake Cup", when="2026-06-04", round="F", place=2),
        result(2, key="hill", name="Hill Open", when="2026-06-01", round="F", place=2),
    ]
    forward = compute_ranking(results, parsed(), AS_OF)
    assert compute_ranking(results[::-1], parsed(), AS_OF) == forward


@pytest.mark.parametrize("points", [{"round": {}}, {"place": []}])
def test_an_empty_points_table_is_refused(points):
    data = rules_dict()
    data["tiers"]["BIG"]["points"] = points
    assert f"tiers.BIG.points.{next(iter(points))}: must not be empty" in _problems(data)


def test_a_limit_of_zero_is_refused():
    data = rules_dict(best_total=0)
    data["tiers"]["BIG"]["best"] = 0
    text = _problems(data)
    assert "best_total: " in text
    assert "tiers.BIG.best: " in text


@pytest.mark.parametrize("number", [10**40, 1e40])
def test_a_number_too_large_to_be_points_is_a_problem_not_a_crash(number):
    data = rules_dict()
    data["tiers"]["BIG"]["points"]["round"]["W"] = number
    assert "tiers.BIG.points.round.W: " in _problems(data)


def test_a_group_place_key_that_only_looks_like_a_digit_is_a_problem():
    data = rules_dict(sources=["group_place"], group_places={"\u00b2": 3})
    assert "key must be a place" in _problems(data)


def test_broken_tiers_do_not_blame_group_places():
    data = rules_dict(group_places={"3": 3})
    data["tiers"]["BIG"] = {"label": "Big events", "best": None, "sources": ["group_place"]}
    assert "group_places" not in _problems(data)
