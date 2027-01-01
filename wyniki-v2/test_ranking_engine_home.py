"""One best result a year, and tournaments in the player's own country. Invented players and numbers."""
from __future__ import annotations

from datetime import date

import pytest

from test_ranking_engine_helpers import category, result, rules_dict
from wyniki.services.ranking_engine import RulesError, compute_ranking, parse_rules

AS_OF = date(2026, 12, 31)


def _rank(results, *, window=None, **limits):
    data = rules_dict(**({"window": window} if window else {}))
    data["tiers"]["SMALL"].update(limits)
    outcome = compute_ranking(results, parse_rules(data), AS_OF)
    return category(outcome.payload)["rows"], outcome.problems


def _small(key, when, reached, *, player=1, country="NO", host="NO", name=None):
    return result(player, key=key, name=name or f"Open {key}", when=when, tier="SMALL", round=reached, country=country, host=host)


def test_the_best_result_of_each_year_counts():
    played = [_small("a", "2025-03-01", "SF"), _small("b", "2025-06-01", "F"), _small("c", "2026-03-01", "W"), _small("d", "2026-06-01", "F")]
    rows, problems = _rank(played, window={"type": "seasons", "count": 2}, best_per_year=1)
    assert rows[0]["points"] == 60 and rows[0]["season_points"] == {"2026": 40, "2025": 20}
    assert problems == []


def test_one_home_result_and_every_one_abroad():
    played = [_small("a", "2026-02-01", "W"), _small("b", "2026-03-01", "F"),
              _small("c", "2026-04-01", "F", host="SE"), _small("d", "2026-05-01", "SF", host="DK")]
    rows, problems = _rank(played, home_best_per_year=1)
    assert rows[0]["points"] == 40 + 20 + 10 and rows[0]["tournaments_counted"] == 3
    assert [item["counted"] for item in sorted(rows[0]["results"], key=lambda item: item["date"])] == [True, False, True, True]
    assert problems == []


def test_both_yearly_limits_together_keep_the_best():
    played = [_small("a", "2026-02-01", "W"), _small("b", "2026-03-01", "W"), _small("c", "2026-04-01", "F", host="SE"), _small("d", "2026-05-01", "SF", host="DK")]
    rows, _problems = _rank(played, home_best_per_year=1, best_per_year=2)
    assert rows[0]["points"] == 60


def test_an_unknown_country_counts_as_home_and_is_named_only_when_it_costs():
    one = [_small("a", "2026-02-01", "W", country="")]
    assert _rank(one, home_best_per_year=1)[1] == []
    rows, problems = _rank([*one, _small("b", "2026-03-01", "F", host="")], home_best_per_year=1)
    assert rows[0]["points"] == 40
    assert [(item.code, item.tournament) for item in problems] == [("no_host_country", "Open b"), ("no_player_country", "Open a")]


def test_too_many_tournaments_of_one_country_are_reported_and_still_scored():
    played = [_small("a", "2026-02-01", "W", host="SE"), _small("b", "2026-03-01", "F", player=2, host="SE"),
              _small("c", "2025-12-31", "W", host="SE"), _small("d", "2026-04-01", "W", host="DK")]
    rows, problems = _rank(played, window={"type": "seasons", "count": 2}, events_per_country_year=1)
    assert [(item.code, item.tournament, item.value) for item in problems] == [("too_many_events", "Open a, Open b", "SE 2026: 2 > 1")]
    assert [row["points"] for row in rows] == [120, 20]


@pytest.mark.parametrize("key", ["best_per_year", "home_best_per_year", "events_per_country_year"])
@pytest.mark.parametrize("value", [0, None, "1", True, 1.5])
def test_a_yearly_limit_is_a_whole_number(key, value):
    with pytest.raises(RulesError) as caught:
        _rank([], **{key: value})
    assert caught.value.problems == [f"tiers.SMALL.{key}: must be an integer of at least 1"]
