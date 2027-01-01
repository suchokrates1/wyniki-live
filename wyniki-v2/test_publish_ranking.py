"""publish_ranking.py: dry run writes nothing; each validation error is reported."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

_SPEC = importlib.util.spec_from_file_location(
    "publish_ranking", Path(__file__).parent / "scripts" / "publish_ranking.py"
)
_MODULE = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_MODULE)
main = _MODULE.main


@pytest.fixture()
def world(tmp_path, monkeypatch):
    db_path = tmp_path / "publish.sqlite3"
    monkeypatch.setenv("DATABASE_PATH", str(db_path))
    from wyniki.config import settings

    settings.database_path = str(db_path)
    from wyniki import database
    from wyniki.database import series as series_db

    database.init_db()
    series_id = series_db.create_series("North Tour", slug="north-tour")
    tid = database.insert_tournament("North Open", "2026-06-01", "2026-06-02")
    entry = database.insert_player(tid, "Ada North", "B1", "PL", first_name="Ada", last_name="North", gender="K")
    player_id = next(item["global_player_id"] for item in database.fetch_players(tid) if item["id"] == entry)
    return {"series_id": series_id, "player_id": player_id, "tid": tid, "tmp": tmp_path}


def _file(world, payload, name="ranking.json"):
    path = world["tmp"] / name
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def _good(world):
    return {
        "as_of": "2026-12-01",
        "is_sample": False,
        "format_version": 1,
        "seasons": [2026],
        "categories": [{
            "code": "B1K",
            "sight_class": "B1",
            "gender": "K",
            "rows": [{
                "global_player_id": world["player_id"],
                "place": 1,
                "previous_place": None,
                "points": 10,
                "season_points": {"2026": 10},
                "tournaments_counted": 1,
                "tournaments_played": 1,
                "best_place": 1,
                "results": [{
                    "tournament_id": world["tid"],
                    "name": "North Open",
                    "date": "2026-06-02",
                    "place": 1,
                    "points": 10,
                    "counted": True,
                }],
            }],
        }],
    }


def _count():
    from wyniki.database.published_rankings import count_published_rankings

    return count_published_rankings()


def test_dry_run_writes_nothing(world, capsys):
    path = _file(world, _good(world))
    assert main([str(world["series_id"]), str(path)]) == 0
    assert _count() == 0
    assert "dry run" in capsys.readouterr().out
    assert main([str(world["series_id"]), str(path), "--apply"]) == 0
    assert _count() == 1


def _report(world, payload, capsys) -> str:
    path = _file(world, payload, "bad.json")
    assert main([str(world["series_id"]), str(path)]) == 1
    assert _count() == 0
    return capsys.readouterr().out


def test_unknown_category_is_reported(world, capsys):
    payload = _good(world)
    payload["categories"][0]["code"] = "OPEN"
    assert "unknown category" in _report(world, payload, capsys)


def test_duplicate_player_in_a_category_is_reported(world, capsys):
    payload = _good(world)
    payload["categories"][0]["rows"].append(dict(payload["categories"][0]["rows"][0], place=2))
    assert "listed twice" in _report(world, payload, capsys)


def test_missing_player_is_reported(world, capsys):
    payload = _good(world)
    payload["categories"][0]["rows"][0]["global_player_id"] = 99999
    assert "does not exist" in _report(world, payload, capsys)


def test_insane_numbers_are_reported(world, capsys):
    payload = _good(world)
    payload["categories"][0]["rows"][0]["points"] = -1
    payload["categories"][0]["rows"][0]["tournaments_counted"] = 4
    payload["categories"][0]["rows"][0]["tournaments_played"] = 1
    text = _report(world, payload, capsys)
    assert "points must be a number" in text
    assert "tournaments_counted cannot be above" in text


def test_decreasing_places_are_reported_and_ties_are_allowed(world, capsys):
    payload = _good(world)
    first = payload["categories"][0]["rows"][0]
    payload["categories"][0]["rows"] = [
        dict(first, place=2),
        dict(first, global_player_id=world["player_id"], place=1),
    ]
    # same player twice is also an error; use a second player for the place check
    from wyniki import database

    entry = database.insert_player(
        world["tid"], "Bea North", "B1", "DE", first_name="Bea", last_name="North", gender="K",
    )
    other = next(item["global_player_id"] for item in database.fetch_players(world["tid"]) if item["id"] == entry)
    payload["categories"][0]["rows"][1]["global_player_id"] = other
    assert "places must not decrease" in _report(world, payload, capsys)

    payload["categories"][0]["rows"][0]["place"] = 1
    payload["categories"][0]["rows"][1]["place"] = 1
    path = _file(world, payload, "tie.json")
    assert main([str(world["series_id"]), str(path)]) == 0
    assert _count() == 0


def test_missing_series_and_bad_json_are_reported(world, capsys, tmp_path):
    path = _file(world, _good(world))
    assert main(["999", str(path)]) == 1
    assert "does not exist" in capsys.readouterr().out
    bad = tmp_path / "nope.json"
    bad.write_text("{", encoding="utf-8")
    assert main([str(world["series_id"]), str(bad)]) == 1
    assert "cannot read" in capsys.readouterr().out
