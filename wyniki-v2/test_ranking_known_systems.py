"""One engine, three public ranking systems. Every expected number is added up by hand from the published tables."""
from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

import pytest

from test_ranking_engine_helpers import result
from wyniki.services.ranking_engine import MatchRecord, compute_ranking, parse_rules

EXAMPLES = Path(__file__).parent / "docs" / "ranking-examples"
TODAY = date(2026, 12, 1)
WON, LOST = MatchRecord(True, True, False), MatchRecord(True, False, False)


def _rows(name, results):
    rules = parse_rules(json.loads((EXAMPLES / f"{name}.json").read_text(encoding="utf-8")))
    outcome = compute_ranking(results, rules, TODAY)
    assert outcome.problems == []
    rows = next(item for item in outcome.payload["categories"] if item["code"] == "B1K")["rows"]
    return [(row["global_player_id"], row["place"], row["points"], row["tournaments_counted"]) for row in rows]


def _season(player, finishes):
    """One tournament a fortnight, newest first: (tier, {"round": ...} or {"place": ...})."""
    return [
        result(player, key=f"t{index}", name=f"Open {index}", when=TODAY - timedelta(weeks=2 * index), tier=tier, **{"record": WON, "size": 32, **finish})
        for index, (tier, finish) in enumerate(finishes)
    ]


@pytest.mark.parametrize("path", sorted(EXAMPLES.glob("*.json")), ids=lambda path: path.stem)
def test_every_example_is_valid(path):
    assert parse_rules(json.loads(path.read_text(encoding="utf-8")))


def test_wta_counts_eighteen_and_fewer_tournaments_win_a_tie():
    slam = [("GS", {"round": "W"}), ("GS", {"round": "QF"}), ("1000", {"round": "SF"})]
    busy = _season(1, [*slam, *[("125", {"round": "W"})] * 15, *[("250", {"round": "R16"})] * 3])
    # 2000 + 430 + 390 + 15 * 125 = 4695; the three results of 30 points are the 19th to 21st
    assert _rows("wta-singles-2025", busy) == [(1, 1, 4695, 18)]
    one = _season(2, [("500", {"round": "W"})])
    two = _season(3, [("250", {"round": "W"}), ("250", {"round": "W"})])
    assert _rows("wta-singles-2025", [*two, *one]) == [(2, 1, 500, 1), (3, 2, 500, 2)]


def test_lta_counts_the_best_six_by_place():
    finishes = [("G1", {"place": 5}), ("G2", {"place": 1}), ("G3", {"place": 3}), ("G3", {"place": 20}),
                ("G4", {"round": "SF"}), ("G5", {"place": 16}), ("G5", {"round": "R64"})]
    # 2000 + 3000 + 620 + 200 + 280 + 88; the seventh, 20 points, falls out
    assert _rows("lta-open-singles", _season(1, finishes)) == [(1, 1, 6188, 6)]


def test_pzt_counts_six_and_a_played_third_place_is_the_rounded_average():
    finishes = [("1", {"round": "SF"}), ("2", {"place": 3}), ("2", {"round": "SF"}), ("3", {"round": "W"}),
                ("4A", {"place": 9}), ("5C", {"round": "R16"}), ("7", {"round": "SF"})]
    # 64 + (64 + 48) / 2 + 48 + 64 + 14 + 3; rank 7 with 1.5 falls out
    assert _rows("pzt-singles-2026", _season(1, finishes)) == [(1, 1, 249, 6)]


def test_a_first_match_lost_and_a_small_draw():
    def points(name, tier, **finish):
        return [row[2] for row in _rows(name, _season(1, [(tier, finish)]))]

    assert points("wta-singles-2025", "GS", round="R32", record=LOST) == [10]  # after a bye: first-round points
    assert points("lta-open-singles", "G3", place=8, record=LOST) == []
    assert points("lta-open-singles", "G3", place=1, size=4) == [] and points("lta-open-singles", "G3", place=1, size=5) == [1000]
    assert points("pzt-singles-2026", "4A", round="QF", record=LOST) == [1]
    assert points("pzt-singles-2026", "7", round="QF", record=LOST) == [0.5]
    assert points("pzt-singles-2026", "2", round="W", size=7) == [] and points("pzt-singles-2026", "4A", round="W", size=7) == [48]


def test_an_old_result_leaves_all_three():
    for name, tier in (("wta-singles-2025", "GS"), ("lta-open-singles", "G1"), ("pzt-singles-2026", "1")):
        old = [result(1, key="old", name="Old Open", when=TODAY - timedelta(weeks=52), tier=tier, round="W", record=WON, size=32)]
        assert _rows(name, old) == []
