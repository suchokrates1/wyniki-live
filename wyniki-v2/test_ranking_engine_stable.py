"""Shuffled input, untouched arguments, and a payload the ranking validator accepts."""
from __future__ import annotations

import random
from copy import deepcopy
from datetime import date

import pytest

from test_ranking_engine_helpers import frozen_copy, result, rules_dict
from wyniki.services.ranking_engine import compute_ranking, parse_rules

AS_OF = date(2026, 12, 1)


def _sample_results():
    return [
        result(1, key="hill", name="Hill Open", when="2026-06-10", round="W", place=1),
        result(2, key="hill", name="Hill Open", when="2026-06-10", round="F", place=2),
        result(3, key="hill", name="Hill Open", when="2026-06-10", round="SF", place=3),
        result(1, key="lake", name="Lake Cup", when="2026-05-01", tier="SMALL", round="F", place=2),
        result(2, key="lake", name="Lake Cup", when="2026-05-01", tier="SMALL", round="W", place=1),
        result(4, key="ridge", name="Ridge Open", when="2026-04-01", round="QF", place=5, gender="M"),
    ]


def test_shuffled_input_gives_the_same_payload():
    rules = parse_rules(rules_dict(best_total=2, tie_break=["latest_result"]))
    original = _sample_results()
    baseline = compute_ranking(original, rules, AS_OF).payload
    rng = random.Random(7)
    for _ in range(25):
        shuffled = list(original)
        rng.shuffle(shuffled)
        assert compute_ranking(shuffled, rules, AS_OF).payload == baseline


def test_inputs_rules_and_previous_are_never_changed():
    raw_rules = rules_dict()
    rules_before = frozen_copy(raw_rules)
    rules = parse_rules(raw_rules)
    results = _sample_results()
    results_before = frozen_copy(results)
    previous = compute_ranking(results, rules, AS_OF).payload
    previous_before = frozen_copy(previous)
    compute_ranking(results, rules, AS_OF, previous=previous)
    assert raw_rules == rules_before
    assert results == results_before
    assert previous == previous_before
    # frozen rules object: mapping contents stay as parsed
    assert dict(rules.tiers) == dict(parse_rules(raw_rules).tiers)


@pytest.fixture()
def ranking_db(tmp_path, monkeypatch):
    db_path = tmp_path / "engine.sqlite3"
    monkeypatch.setenv("DATABASE_PATH", str(db_path))
    from wyniki.config import settings

    settings.database_path = str(db_path)
    from wyniki import database
    from wyniki.database import series as series_db

    database.init_db()
    series_id = series_db.create_series("Hill Circuit", slug="hill-circuit")
    tid = database.insert_tournament("Hill Open", "2026-06-09", "2026-06-10")
    ids = {}
    for first, gender in (("Ada", "K"), ("Bea", "K"), ("Cora", "K"), ("Dan", "M")):
        entry = database.insert_player(
            tid, f"{first} Hill", "B1", "PL", first_name=first, last_name="Hill", gender=gender,
        )
        row = next(item for item in database.fetch_players(tid) if item["id"] == entry)
        ids[first] = row["global_player_id"]
    return {"series_id": series_id, "ids": ids, "tid": tid}


def test_payload_passes_validate_ranking_file(ranking_db):
    from wyniki.services.ranking_validate import validate_ranking_file

    ids = ranking_db["ids"]
    results = [
        result(ids["Ada"], key="hill", name="Hill Open", when="2026-06-10", round="W",
               tournament_id=ranking_db["tid"]),
        result(ids["Bea"], key="hill", name="Hill Open", when="2026-06-10", round="F",
               tournament_id=ranking_db["tid"]),
        result(ids["Cora"], key="hill", name="Hill Open", when="2026-06-10", round="SF",
               tournament_id=ranking_db["tid"]),
        result(ids["Dan"], key="hill", name="Hill Open", when="2026-06-10", round="W",
               gender="M", tournament_id=ranking_db["tid"]),
    ]
    outcome = compute_ranking(results, parse_rules(rules_dict()), AS_OF)
    wrapped = {"as_of": AS_OF.isoformat(), "payload": deepcopy(outcome.payload)}
    _meta, errors = validate_ranking_file(ranking_db["series_id"], wrapped)
    assert errors == []
