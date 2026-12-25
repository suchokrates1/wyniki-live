"""Window edges to the day, including a leap year, and seasons that stop at as_of."""
from __future__ import annotations

from datetime import date

from test_ranking_engine_helpers import parsed, result, row_of, rules_dict
from wyniki.services.ranking_engine import compute_ranking, parse_rules


def test_rolling_window_edges_to_the_day():
    as_of = date(2026, 6, 15)
    rules = parsed(window={"type": "rolling", "weeks": 1})
    # as_of - 7 days = 2026-06-08, and the bound is strict: 8 June is out, 9 June is in.
    inside = result(1, key="in", name="Inside Open", when="2026-06-09", round="W")
    edge_out = result(1, key="edge", name="Edge Open", when="2026-06-08", round="F")
    on_as_of = result(2, key="today", name="Today Open", when="2026-06-15", round="F")
    after = result(2, key="later", name="Later Open", when="2026-06-16", round="W")
    payload = compute_ranking([inside, edge_out, on_as_of, after], rules, as_of).payload
    ada = row_of(payload, 1)
    assert ada["points"] == 90
    assert [item["name"] for item in ada["results"]] == ["Inside Open"]
    bea = row_of(payload, 2)
    assert bea["points"] == 70
    assert [item["name"] for item in bea["results"]] == ["Today Open"]
    assert payload["seasons"] == [2026]


def test_rolling_window_across_a_leap_day():
    as_of = date(2024, 3, 1)
    rules = parsed(window={"type": "rolling", "weeks": 1})
    # 2024-03-01 minus 7 days is 2024-02-23; 24 February and 29 February both count.
    results = [
        result(1, key="feb24", name="Leap Week", when="2024-02-24", round="W"),
        result(1, key="feb23", name="Too Early", when="2024-02-23", round="F"),
        result(2, key="feb29", name="Leap Day", when="2024-02-29", round="F"),
    ]
    payload = compute_ranking(results, rules, as_of).payload
    assert row_of(payload, 1)["points"] == 90
    assert [item["name"] for item in row_of(payload, 1)["results"]] == ["Leap Week"]
    assert row_of(payload, 2)["points"] == 70
    assert payload["seasons"] == [2024]


def test_seasons_window_uses_calendar_years_up_to_as_of():
    as_of = date(2026, 3, 1)
    data = rules_dict()
    data["window"] = {"type": "seasons", "count": 2}
    rules = parse_rules(data)
    results = [
        result(1, key="y2025", name="Last Year", when="2025-12-31", round="F"),
        result(1, key="y2024", name="Too Old", when="2024-12-31", round="W"),
        result(1, key="y2026", name="This Year", when="2026-03-01", round="SF"),
        result(1, key="later", name="After", when="2026-03-02", round="W"),
    ]
    payload = compute_ranking(results, rules, as_of).payload
    row = row_of(payload, 1)
    # 70 + 40 = 110; 2024 and the day after as_of stay out
    assert row["points"] == 110
    names = [item["name"] for item in row["results"]]
    assert names == ["This Year", "Last Year"]
    assert payload["seasons"] == [2026, 2025]
    assert row["season_points"] == {"2026": 40, "2025": 70}


def test_rolling_window_lists_every_year_it_touches():
    as_of = date(2026, 1, 3)
    rules = parsed(window={"type": "rolling", "weeks": 1})
    payload = compute_ranking(
        [result(1, key="nye", name="Year End", when="2025-12-28", round="W")],
        rules,
        as_of,
    ).payload
    # first included day is 2025-12-28
    assert payload["seasons"] == [2026, 2025]
    assert row_of(payload, 1)["points"] == 90
