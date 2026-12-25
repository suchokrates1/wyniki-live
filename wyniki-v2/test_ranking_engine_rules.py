"""parse_rules refuses a guessed choice and reports every fault with its path."""
from __future__ import annotations

import math

import pytest

from test_ranking_engine_helpers import rules_dict
from wyniki.services.ranking_engine import RulesError, parse_rules


def test_a_complete_document_parses():
    rules = parse_rules(rules_dict())
    assert rules.format_version == 1
    assert rules.window.type == "rolling"
    assert rules.window.weeks == 52
    assert set(rules.tiers) == {"BIG", "SMALL"}
    assert rules.best_total is None
    assert rules.tie_break == ()


def test_several_problems_are_reported_together_with_paths():
    data = rules_dict()
    data["format_version"] = 2
    data["window"] = {"type": "rolling", "weeks": 200, "extra": 1}
    data["tiers"]["BIG"]["points"]["place"] = [90, 70, 80]
    data["tiers"]["BIG"]["points"]["round"]["W"] = True
    data["sources"] = ["round", "round"]
    data["best_total"] = 1.5
    data["require_confirmed_class"] = "yes"
    data["tie_break"] = ["more_tournaments", "fewer_tournaments"]
    data["mystery"] = 1
    with pytest.raises(RulesError) as caught:
        parse_rules(data)
    text = " ".join(caught.value.problems)
    assert "format_version" in text
    assert "window.weeks" in text
    assert "window.extra" in text
    assert "tiers.BIG.points.place[2]" in text
    assert "tiers.BIG.points.round.W" in text
    assert "sources[1]" in text
    assert "best_total" in text
    assert "require_confirmed_class" in text
    assert "tie_break" in text
    assert "mystery" in text
    assert len(caught.value.problems) >= 8


def test_missing_required_choices_are_refused():
    data = rules_dict()
    del data["best_total"]
    del data["class_change"]
    del data["tiers"]["SMALL"]["best"]
    with pytest.raises(RulesError) as caught:
        parse_rules(data)
    joined = " ".join(caught.value.problems)
    assert "best_total" in joined
    assert "class_change" in joined
    assert "tiers.SMALL.best" in joined


def test_booleans_nan_and_infinity_are_not_points():
    data = rules_dict()
    data["tiers"]["BIG"]["points"]["round"]["F"] = False
    with pytest.raises(RulesError) as caught:
        parse_rules(data)
    assert any("tiers.BIG.points.round.F" in item for item in caught.value.problems)

    data = rules_dict()
    data["tiers"]["BIG"]["points"]["round"]["F"] = math.nan
    with pytest.raises(RulesError):
        parse_rules(data)

    data = rules_dict()
    data["tiers"]["BIG"]["points"]["round"]["F"] = math.inf
    with pytest.raises(RulesError):
        parse_rules(data)


def test_group_places_are_required_exactly_when_used():
    data = rules_dict()
    data["sources"] = ["group_place", "round"]
    with pytest.raises(RulesError) as caught:
        parse_rules(data)
    assert any(item.startswith("group_places") for item in caught.value.problems)

    data = rules_dict()
    data["group_places"] = {"3": 12}
    with pytest.raises(RulesError) as caught:
        parse_rules(data)
    assert any("group_places" in item for item in caught.value.problems)

    data = rules_dict()
    data["sources"] = ["group_place", "place"]
    data["group_places"] = {"3": 12, "4": 16}
    data["tiers"]["BIG"]["points"]["place"] = [90, 70, 40, 20, 10, 8, 6, 4, 2, 1, 1, 1]
    parse_rules(data)


def test_points_must_not_rise_and_need_two_decimals_at_most():
    data = rules_dict()
    data["tiers"]["BIG"]["points"]["round"] = {"W": 40, "F": 70}
    with pytest.raises(RulesError) as caught:
        parse_rules(data)
    assert any("tiers.BIG.points.round.F" in item for item in caught.value.problems)

    data = rules_dict()
    data["tiers"]["BIG"]["points"]["round"]["W"] = 90.123
    with pytest.raises(RulesError) as caught:
        parse_rules(data)
    assert any("tiers.BIG.points.round.W" in item for item in caught.value.problems)


def test_window_limits_keep_the_file_inside_four_years():
    data = rules_dict()
    data["window"] = {"type": "rolling", "weeks": 157}
    with pytest.raises(RulesError):
        parse_rules(data)
    data = rules_dict()
    data["window"] = {"type": "seasons", "count": 5}
    with pytest.raises(RulesError):
        parse_rules(data)
    data = rules_dict()
    data["window"] = {"type": "seasons", "count": 4}
    assert parse_rules(data).window.count == 4
