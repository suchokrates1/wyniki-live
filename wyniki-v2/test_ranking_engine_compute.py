"""Ranking choices on and off, with totals written out by hand."""
from __future__ import annotations

from datetime import date

from test_ranking_engine_helpers import category, parsed, result, row_of, rules_dict
from wyniki.services.ranking_engine import compute_ranking, parse_rules

AS_OF = date(2026, 12, 1)


def test_all_eight_categories_are_present_even_when_empty():
    outcome = compute_ranking(
        [result(1, key="hill", name="Hill Open", when="2026-06-10", round="W", place=1)],
        parsed(),
        AS_OF,
    )
    codes = [item["code"] for item in outcome.payload["categories"]]
    assert codes == ["B1K", "B1M", "B2K", "B2M", "B3K", "B3M", "B4K", "B4M"]
    assert category(outcome.payload, "B4M")["rows"] == []
    assert row_of(outcome.payload, 1)["points"] == 90


def test_best_per_tier_then_best_total():
    rules = parsed(
        tiers={
            "BIG": {
                "label": "Big events",
                "points": {"round": {"W": 90, "F": 70, "SF": 40}},
                "best": 2,
            },
            "SMALL": {
                "label": "Small events",
                "points": {"round": {"W": 40, "F": 20, "SF": 10}},
                "best": 1,
            },
        },
        best_total=2,
    )
    results = [
        result(1, key="a", name="Hill Open", when="2026-06-10", round="W"),
        result(1, key="b", name="Ridge Open", when="2026-05-10", round="F"),
        result(1, key="c", name="Vale Open", when="2026-04-10", round="SF"),
        result(1, key="d", name="Lake Cup", when="2026-03-10", tier="SMALL", round="W"),
    ]
    # BIG keeps 90 and 70; SMALL keeps 40; best_total 2 keeps 90 and 70. Total 160.
    row = row_of(compute_ranking(results, rules, AS_OF).payload, 1)
    assert row["points"] == 160
    counted = {(item["name"], item["counted"]) for item in row["results"]}
    assert counted == {("Hill Open", True), ("Ridge Open", True), ("Vale Open", False), ("Lake Cup", False)}
    assert row["tournaments_counted"] == 2
    assert row["tournaments_played"] == 4


def test_equal_points_keep_the_newer_result_then_tournament_key():
    rules = parsed(
        tiers={
            "BIG": {"label": "Big events", "points": {"round": {"W": 90, "F": 70}}, "best": 1},
            "SMALL": {"label": "Small events", "points": {"round": {"W": 40}}, "best": None},
        }
    )
    results = [
        result(1, key="old", name="Old Open", when="2026-03-01", round="W"),
        result(1, key="new", name="New Open", when="2026-06-01", round="W"),
    ]
    row = row_of(compute_ranking(results, rules, AS_OF).payload, 1)
    assert row["points"] == 90
    by_name = {item["name"]: item["counted"] for item in row["results"]}
    assert by_name == {"New Open": True, "Old Open": False}


def test_require_confirmed_class_on_and_off():
    item = result(1, key="hill", name="Hill Open", when="2026-06-10", round="W", confirmed=False)
    off = compute_ranking([item], parsed(require_confirmed_class=False), AS_OF)
    assert row_of(off.payload, 1)["points"] == 90
    on = compute_ranking([item], parsed(require_confirmed_class=True), AS_OF)
    assert category(on.payload)["rows"] == []


def test_outside_class_none_and_own_category():
    item = result(
        1, key="hill", name="Hill Open", when="2026-06-10", round="W",
        player_class="B2", classes=("B1",), draw="B1",
    )
    own = compute_ranking([item], parsed(outside_class="own_category"), AS_OF)
    assert row_of(own.payload, 1, "B2K")["points"] == 90
    none = compute_ranking([item], parsed(outside_class="none"), AS_OF)
    assert category(none.payload, "B2K")["rows"] == []


def test_close_up_moves_the_place_points_are_read_from():
    data = rules_dict()
    data["sources"] = ["place"]
    data["require_confirmed_class"] = True
    data["unscored_finishers"] = "close_up"
    data["tiers"]["BIG"]["points"] = {"place": [90, 70, 40]}
    rules = parse_rules(data)
    results = [
        result(1, key="hill", name="Hill Open", when="2026-06-10", place=1, confirmed=False),
        result(2, key="hill", name="Hill Open", when="2026-06-10", place=2, confirmed=True),
        result(3, key="hill", name="Hill Open", when="2026-06-10", place=3, confirmed=True),
    ]
    payload = compute_ranking(results, rules, AS_OF).payload
    # player 2 moves from 2nd to 1st for points (90) but the shown place stays 2
    assert row_of(payload, 2)["points"] == 90
    assert row_of(payload, 2)["results"][0]["place"] == 2
    assert row_of(payload, 3)["points"] == 70
    keep = parse_rules({**data, "unscored_finishers": "keep_places"})
    kept = compute_ranking(results, keep, AS_OF).payload
    assert row_of(kept, 2)["points"] == 70
    assert row_of(kept, 3)["points"] == 40


def test_a_player_without_a_place_does_not_move_anyone():
    data = rules_dict()
    data["sources"] = ["place"]
    data["require_confirmed_class"] = True
    data["unscored_finishers"] = "close_up"
    data["tiers"]["BIG"]["points"] = {"place": [90, 70, 40]}
    rules = parse_rules(data)
    results = [
        result(1, key="hill", name="Hill Open", when="2026-06-10", place=None, round="Q", confirmed=False),
        result(2, key="hill", name="Hill Open", when="2026-06-10", place=1, confirmed=True),
    ]
    assert row_of(compute_ranking(results, rules, AS_OF).payload, 2)["points"] == 90


def test_class_change_separate_and_carry():
    results = [
        result(1, key="old", name="Old Open", when="2026-03-01", round="W", player_class="B2"),
        result(1, key="new", name="New Open", when="2026-06-01", round="F", player_class="B1"),
    ]
    separate = compute_ranking(results, parsed(class_change="separate"), AS_OF).payload
    assert row_of(separate, 1, "B2K")["points"] == 90
    assert row_of(separate, 1, "B1K")["points"] == 70
    carry = compute_ranking(results, parsed(class_change="carry"), AS_OF).payload
    # newest class is B1, so 90 + 70 = 160 in B1K
    assert row_of(carry, 1, "B1K")["points"] == 160
    assert category(carry, "B2K")["rows"] == []


def test_tie_breaks_and_shared_places():
    rules = parsed(tie_break=["best_result"])
    results = [
        result(1, key="a", name="Hill Open", when="2026-06-10", round="W"),
        result(2, key="b", name="Ridge Open", when="2026-06-11", round="F"),
        result(2, key="c", name="Vale Open", when="2026-05-11", round="SF"),
        result(3, key="d", name="Lake Cup", when="2026-04-01", round="F"),
        result(3, key="e", name="Pond Cup", when="2026-03-01", round="SF"),
    ]
    # Ada 90; Bea 70+40=110; Cora 70+40=110. Bea and Cora tie on points.
    # best_result: Bea 70, Cora 70, still tied, share place 1; Ada is 3rd? Wait 110 > 90 so Ada is 3rd.
    payload = compute_ranking(results, rules, AS_OF).payload
    places = {row["global_player_id"]: row["place"] for row in category(payload)["rows"]}
    assert places[2] == 1
    assert places[3] == 1
    assert places[1] == 3

    three = [
        result(1, key="a", name="Hill Open", when="2026-06-10", round="F"),
        result(2, key="b", name="Ridge Open", when="2026-06-11", round="F"),
        result(3, key="c", name="Vale Open", when="2026-06-12", round="F"),
        result(4, key="d", name="Lake Cup", when="2026-06-13", round="SF"),
    ]
    payload = compute_ranking(three, parsed(tie_break=[]), AS_OF).payload
    places = {row["global_player_id"]: row["place"] for row in category(payload)["rows"]}
    assert places[1] == places[2] == places[3] == 1
    assert places[4] == 4


def test_more_and_fewer_tournaments_and_latest_result():
    results = [
        result(1, key="a", name="Hill Open", when="2026-06-01", round="W"),
        result(2, key="b", name="Ridge Open", when="2026-05-01", round="F"),
        result(2, key="c", name="Vale Open", when="2026-04-01", round="QF"),
    ]
    # both 90. more_tournaments: Bea 2, Ada 1, so Bea first; fewer_tournaments reverses that.
    payload = compute_ranking(results, parsed(tie_break=["more_tournaments"]), AS_OF).payload
    places = {row["global_player_id"]: row["place"] for row in category(payload)["rows"]}
    assert places[2] == 1
    assert places[1] == 2
    payload = compute_ranking(results, parsed(tie_break=["fewer_tournaments"]), AS_OF).payload
    places = {row["global_player_id"]: row["place"] for row in category(payload)["rows"]}
    assert places[1] == 1
    assert places[2] == 2
    latest = [
        result(1, key="a", name="Hill Open", when="2026-06-01", round="W"),
        result(2, key="b", name="Ridge Open", when="2026-03-01", round="W"),
    ]
    payload = compute_ranking(latest, parsed(tie_break=["latest_result"]), AS_OF).payload
    places = {row["global_player_id"]: row["place"] for row in category(payload)["rows"]}
    assert places[1] == 1
    assert places[2] == 2


def test_previous_place_and_best_place():
    first = compute_ranking(
        [
            result(1, key="a", name="Hill Open", when="2026-06-01", round="W"),
            result(2, key="b", name="Ridge Open", when="2026-06-02", round="F"),
        ],
        parsed(),
        AS_OF,
    ).payload
    second = compute_ranking(
        [
            result(1, key="a", name="Hill Open", when="2026-06-01", round="F"),
            result(2, key="b", name="Ridge Open", when="2026-06-02", round="W"),
        ],
        parsed(),
        date(2026, 12, 8),
        previous=first,
    ).payload
    ada = row_of(second, 1)
    bea = row_of(second, 2)
    assert ada["previous_place"] == 1
    assert ada["place"] == 2
    assert ada["best_place"] == 1
    assert bea["previous_place"] == 2
    assert bea["place"] == 1
    assert bea["best_place"] == 1


def test_points_add_without_float_noise():
    data = rules_dict()
    data["tiers"]["BIG"]["points"]["round"] = {"W": 20.2, "F": 10.1}
    rules = parse_rules(data)
    results = [
        result(1, key="a", name="Hill Open", when="2026-06-01", round="W"),
        result(1, key="b", name="Ridge Open", when="2026-05-01", round="F"),
    ]
    assert row_of(compute_ranking(results, rules, AS_OF).payload, 1)["points"] == 30.3


def test_season_points_are_null_when_the_player_has_no_result_that_year():
    data = rules_dict()
    data["window"] = {"type": "seasons", "count": 2}
    rules = parse_rules(data)
    row = row_of(
        compute_ranking(
            [result(1, key="a", name="Hill Open", when="2026-06-01", round="W")],
            rules,
            AS_OF,
        ).payload,
        1,
    )
    assert row["season_points"] == {"2026": 90, "2025": None}


def test_unknown_tier_class_gender_and_duplicate_are_problems():
    results = [
        result(1, key="hill", name="Hill Open", when="2026-06-01", round="W", tier="HUGE"),
        result(2, key="hill", name="Hill Open", when="2026-06-01", round="F", tier="HUGE"),
        result(3, key="ridge", name="Ridge Open", when="2026-06-02", round="W", player_class="B9"),
        result(4, key="vale", name="Vale Open", when="2026-06-03", round="W", gender="X"),
        result(5, key="lake", name="Lake Cup", when="2026-06-04", round="W"),
        result(5, key="lake", name="Lake Cup", when="2026-06-04", round="F"),
    ]
    outcome = compute_ranking(results, parsed(), AS_OF)
    text = " ".join(outcome.problems)
    assert text.count("unknown tier") == 1
    assert "unknown class" in text
    assert "unknown gender" in text
    assert "listed twice" in text
    assert category(outcome.payload)["rows"] == []
