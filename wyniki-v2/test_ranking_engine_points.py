"""Each scoring source, on and off, with the expected points written by hand."""
from __future__ import annotations

from datetime import date

from test_ranking_engine_helpers import parsed, result, row_of, rules_dict
from wyniki.services.ranking_engine import compute_ranking, parse_rules


AS_OF = date(2026, 12, 1)


def _one(rules, item):
    outcome = compute_ranking([item], rules, AS_OF)
    return row_of(outcome.payload, item.global_player_id)


def test_round_source_reads_the_round_table():
    rules = parsed()
    row = _one(rules, result(1, key="hill", name="Hill Open", when="2026-06-10", round="F", place=2))
    assert row["points"] == 70
    assert row["results"][0]["points"] == 70


def test_place_source_reads_the_place_table_and_zero_past_the_end():
    data = rules_dict()
    data["sources"] = ["place"]
    data["tiers"]["BIG"]["points"] = {"place": [90, 70, 40]}
    rules = parse_rules(data)
    first = _one(rules, result(1, key="hill", name="Hill Open", when="2026-06-10", place=1, round="W"))
    fourth = compute_ranking(
        [result(2, key="hill", name="Hill Open", when="2026-06-10", place=4, round="QF")],
        rules,
        AS_OF,
    )
    assert first["points"] == 90
    # place 4 is past the table: scored with nothing, total 0, so the player is not listed
    assert fourth.payload["categories"][0]["rows"] == []


def test_place_as_round_turns_a_place_into_a_round():
    data = rules_dict()
    data["sources"] = ["place_as_round"]
    rules = parse_rules(data)
    # 3rd maps to SF, which is 40 in the BIG round table
    row = _one(rules, result(1, key="hill", name="Hill Open", when="2026-06-10", place=3, round=None))
    assert row["points"] == 40
    row = _one(rules, result(1, key="hill", name="Hill Open", when="2026-06-10", place=8, round=None))
    assert row["points"] == 20


def test_group_place_maps_then_reads_the_place_table():
    data = rules_dict()
    data["sources"] = ["group_place", "round"]
    data["group_places"] = {"3": 12, "4": 16}
    data["tiers"]["BIG"]["points"] = {
        "place": [90, 70, 40, 20, 10, 8, 6, 4, 3, 2, 1, 1, 1, 1, 1, 1],
        "round": {"W": 90, "Q": 4},
    }
    rules = parse_rules(data)
    # group place 3 maps to place 12, which is 1 in the table
    row = _one(rules, result(1, key="hill", name="Hill Open", when="2026-06-10", group_place=3, round="Q"))
    assert row["points"] == 1


def test_the_first_source_that_gives_a_value_decides():
    data = rules_dict()
    data["sources"] = ["place", "round"]
    data["tiers"]["BIG"]["points"] = {"place": [90, 70, 40], "round": {"W": 10, "F": 8, "SF": 4}}
    rules = parse_rules(data)
    # place 2 gives 70 from the place table, not 8 from the round table
    row = _one(rules, result(1, key="hill", name="Hill Open", when="2026-06-10", place=2, round="F"))
    assert row["points"] == 70
    # no place: the round table is the next source
    row = _one(rules, result(1, key="hill", name="Hill Open", when="2026-06-10", place=None, round="SF"))
    assert row["points"] == 4


def test_a_missing_round_falls_through_and_no_source_is_a_problem():
    data = rules_dict()
    data["sources"] = ["round"]
    rules = parse_rules(data)
    outcome = compute_ranking(
        [result(1, key="hill", name="Hill Open", when="2026-06-10", place=5, round="R32")],
        rules,
        AS_OF,
    )
    assert outcome.payload["categories"][0]["rows"] == []
    assert any("no scoring source" in str(item) for item in outcome.problems)


def test_a_tier_may_replace_the_general_sources():
    data = rules_dict()
    data["sources"] = ["round"]
    data["tiers"]["BIG"]["sources"] = ["place"]
    data["tiers"]["BIG"]["points"] = {"place": [90, 70, 40], "round": {"W": 10, "F": 8}}
    rules = parse_rules(data)
    row = _one(rules, result(1, key="hill", name="Hill Open", when="2026-06-10", place=1, round="F"))
    assert row["points"] == 90
