"""Two invented rule sets on the same results give two hand-checked rankings."""
from __future__ import annotations

from datetime import date

from test_ranking_engine_helpers import category, result, row_of
from wyniki.services.ranking_engine import compute_ranking, parse_rules

AS_OF = date(2026, 12, 1)

# Same finishes for both rule sets.
RESULTS = [
    result(1, key="hill-2026", name="Hill Open", when="2026-06-10", tier="BIG",
           place=1, round="W", confirmed=True),
    result(2, key="hill-2026", name="Hill Open", when="2026-06-10", tier="BIG",
           place=2, round="F", confirmed=True),
    result(3, key="hill-2026", name="Hill Open", when="2026-06-10", tier="BIG",
           place=3, round="SF", confirmed=False),
    result(1, key="lake-2026", name="Lake Cup", when="2026-05-01", tier="SMALL",
           place=2, round="F", confirmed=True),
    result(2, key="lake-2026", name="Lake Cup", when="2026-05-01", tier="SMALL",
           place=1, round="W", confirmed=True),
    result(3, key="lake-2026", name="Lake Cup", when="2026-05-01", tier="SMALL",
           place=None, round="Q", group_place=3, confirmed=True),
    result(1, key="meadow-2025", name="Meadow Open", when="2025-08-01", tier="BIG",
           place=1, round="W", confirmed=True),
    result(2, key="meadow-2025", name="Meadow Open", when="2025-08-01", tier="BIG",
           place=None, round="SF", confirmed=True),
    result(3, key="meadow-2025", name="Meadow Open", when="2025-08-01", tier="BIG",
           place=4, round="QF", confirmed=True),
    result(1, key="old-2024", name="Old Cup", when="2024-07-01", tier="SMALL",
           place=1, round="W", confirmed=True),
]


def rolling_by_round():
    return parse_rules({
        "format_version": 1,
        "window": {"type": "rolling", "weeks": 52},
        "tiers": {
            "BIG": {"label": "Big events", "points": {"round": {"W": 90, "F": 70, "SF": 40, "QF": 20, "Q": 4}}, "best": 2},
            "SMALL": {"label": "Small events", "points": {"round": {"W": 40, "F": 20, "SF": 10, "Q": 2}}, "best": 2},
        },
        "sources": ["round"],
        "best_total": 2,
        "require_confirmed_class": True,
        "outside_class": "own_category",
        "unscored_finishers": "keep_places",
        "class_change": "separate",
        "tie_break": ["best_result"],
    })


def seasons_by_place():
    return parse_rules({
        "format_version": 1,
        "window": {"type": "seasons", "count": 2},
        "tiers": {
            "BIG": {
                "label": "Big events",
                "points": {
                    "place": [90, 70, 40, 20],
                    "round": {"W": 90, "F": 70, "SF": 40, "QF": 20, "Q": 4},
                },
                "best": 2,
            },
            "SMALL": {
                "label": "Small events",
                "points": {
                    "place": [40, 20, 10],
                    "round": {"W": 40, "F": 20, "Q": 2},
                },
                "best": 1,
            },
        },
        "sources": ["place", "group_place", "round"],
        "group_places": {"3": 3, "4": 4},
        "best_total": None,
        "require_confirmed_class": False,
        "outside_class": "own_category",
        "unscored_finishers": "close_up",
        "class_change": "separate",
        "tie_break": [],
    })


def test_rolling_round_best_two_confirmed_only():
    payload = compute_ranking(RESULTS, rolling_by_round(), AS_OF).payload
    # Window: after 2025-12-02 and on or before 2026-12-01. Meadow 2025-08-01 and Old Cup are out.
    # Ada: Hill W 90 + Lake F 20 = 110, both count (best_total 2).
    # Bea: Hill F 70 + Lake W 40 = 110.
    # Cora: Hill SF unconfirmed → 0; Lake Q 2. Total 2.
    # Tie 110: best_result Ada 90, Bea 70, so Ada 1, Bea 2, Cora 3.
    rows = category(payload)["rows"]
    assert [(row["global_player_id"], row["place"], row["points"]) for row in rows] == [
        (1, 1, 110),
        (2, 2, 110),
        (3, 3, 2),
    ]
    assert payload["seasons"] == [2026, 2025]
    ada = row_of(payload, 1)
    assert {item["name"] for item in ada["results"]} == {"Hill Open", "Lake Cup"}
    cora_hill = next(item for item in row_of(payload, 3)["results"] if item["name"] == "Hill Open")
    assert cora_hill["points"] == 0
    assert cora_hill["counted"] is False


def test_seasons_place_group_close_up_and_tier_limit():
    payload = compute_ranking(RESULTS, seasons_by_place(), AS_OF).payload
    # Window: calendar 2025 and 2026, date <= 2026-12-01. Old Cup 2024 is out.
    # Hill: Cora unconfirmed still scores here (require_confirmed_class false). Places stay 1,2,3.
    # Ada: Hill 1st 90, Lake 2nd 20, Meadow 1st 90.
    #   BIG best 2: Hill 90 and Meadow 90. SMALL best 1: Lake 20. Total 200.
    # Bea: Hill 2nd 70, Lake 1st 40, Meadow no place → SF 40.
    #   BIG best 2: 70 and 40. SMALL: 40. Total 150.
    # Cora: Hill 3rd 40, Lake no place, group 3 → place 3 → 10, Meadow 4th 20.
    #   BIG: 40 and 20. SMALL: 10. Total 70.
    rows = category(payload)["rows"]
    assert [(row["global_player_id"], row["place"], row["points"]) for row in rows] == [
        (1, 1, 200),
        (2, 2, 150),
        (3, 3, 70),
    ]
    assert payload["seasons"] == [2026, 2025]
    cora_lake = next(item for item in row_of(payload, 3)["results"] if item["name"] == "Lake Cup")
    assert cora_lake["points"] == 10
    assert cora_lake["place"] is None


def test_close_up_changes_the_second_rule_set_when_a_place_is_unscored():
    rules = seasons_by_place()
    results = [
        result(1, key="hill-2026", name="Hill Open", when="2026-06-10", place=1, round="W",
               player_class="B2", classes=("B1",)),
        result(2, key="hill-2026", name="Hill Open", when="2026-06-10", place=2, round="F"),
    ]
    # player 1 is B2 in a B1 draw, still scores under own_category, so close_up does nothing.
    payload = compute_ranking(results, rules, AS_OF).payload
    assert row_of(payload, 2)["points"] == 70

    blocked = parse_rules({
        "format_version": 1,
        "window": {"type": "seasons", "count": 2},
        "tiers": {
            "BIG": {"label": "Big events", "points": {"place": [90, 70, 40, 20], "round": {"F": 70}}, "best": 2},
            "SMALL": {"label": "Small events", "points": {"place": [40, 20, 10]}, "best": 1},
        },
        "sources": ["place", "round"],
        "best_total": None,
        "require_confirmed_class": False,
        "outside_class": "none",
        "unscored_finishers": "close_up",
        "class_change": "separate",
        "tie_break": [],
    })
    payload = compute_ranking(results, blocked, AS_OF).payload
    # player 1 gets no points and has a place, so player 2 is scored as 1st: 90, shown place still 2.
    assert row_of(payload, 2)["points"] == 90
    assert row_of(payload, 2)["results"][0]["place"] == 2
    assert category(payload, "B2K")["rows"] == []
