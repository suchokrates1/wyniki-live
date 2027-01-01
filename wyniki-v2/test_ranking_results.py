"""From a series in the database to ranking results, and on to a ranking file."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

from test_ranking_engine_helpers import rules_dict
from wyniki.services.ranking_engine import Finish, MatchRecord
from wyniki.services.ranking_results import group_places, results_of_series


def _played(first, second, winner, *, phase="Grupowa", reason="normal", sets=(2, 0)):
    return {"id": first * 10 + second, "tournament_id": 7, "status": "finished", "phase": phase, "finish_reason": reason,
            "entrant1_id": first, "entrant2_id": second, "winner_entrant_id": winner, "winner_name": "", "player1_name": f"P{first}",
            "player2_name": f"P{second}", "player1_sets": sets[0], "player2_sets": sets[1], "sets_history": ""}


def _script():
    spec = importlib.util.spec_from_file_location(
        "compute_ranking_script", Path(__file__).parent / "scripts" / "compute_ranking.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _group(name, *entrants):
    return {"name": name, "standings": [{"entrant_id": item} for item in entrants]}


def test_whoever_advanced_stood_ahead_in_the_group():
    bracket = {"groups": [_group("B1 — Grupa A", 1, 2, 3, 4), _group("B1 — Consolation", 4, 3), _group("B2 — Grupa A", 9)]}
    assert group_places(bracket, "B1", {1, 3}) == {1: 1, 3: 2, 2: 3, 4: 4}


def _loaded():
    """Two groups of three; the first two of each play semifinals and a final, nobody plays for third."""
    people = range(1, 7)
    slot = {"tournament_id": 7, "category_id": 70, "stage": "knockout", "draw": "main", "position": 1, "finish_reason": "normal"}

    def match(phase, winner, loser):
        return {**slot, "phase": f"B1 Women — {phase}", "entrant1_id": loser, "entrant2_id": winner,
                "player1_name": f"P{loser}", "player2_name": f"P{winner}", "winner_name": f"P{winner}", "winner_entrant_id": winner}

    return {
        "tournaments": [
            {"id": 7, "name": "Hill Open", "start_date": "2026-06-08", "end_date": "2026-06-10", "tier": "BIG", "results_external": 0, "country": "no"},
            {"id": 8, "name": "Friendly", "start_date": "2026-06-08", "end_date": "2026-06-10", "tier": "BIG", "results_external": 0},
        ],
        "categories": [{"id": 70, "tournament_id": 7, "label": "B1 Women", "is_doubles": 0}],
        "entries": [
            {"id": 100 + n, "tournament_id": 7, "global_player_id": None if n == 6 else 500 + n, "name": f"P{n}",
             "first_name": "", "last_name": f"P{n}", "country": "SE", "gender": "K", "category": "B1"} for n in people
        ] + [{"id": 199, "tournament_id": 7, "global_player_id": 599, "name": "Never Drawn", "first_name": "", "last_name": "",
              "country": "", "gender": "K", "category": "B1"}],
        "entrants": [{"id": n, "tournament_id": 7, "player_id": 100 + n, "team_id": None} for n in people],
        "groups": [{"id": 1, "tournament_id": 7, "name": "B1 Women — Grupa A", "play_format": "groups_knockout", "tournament_category_id": 70},
                   {"id": 2, "tournament_id": 7, "name": "B1 Women — Grupa B", "play_format": "groups_knockout", "tournament_category_id": 70}],
        "group_members": [{"group_id": 1 if n in (1, 2, 5) else 2, "player_name": f"P{n}", "entrant_id": n} for n in people],
        "matches": [], "teams": [], "placings": [], "restrictions": [{"global_player_id": 503}],
        "knockout": [match("Półfinał", 1, 4), match("Półfinał", 3, 2), match("Finał", 1, 3)],
    }


def test_rounds_places_and_group_places_of_a_drawn_tournament():
    results, problems = results_of_series(_loaded(), {7}, provisional={502})
    found = {item.global_player_id: item for item in results}
    assert {player: item.finish.round for player, item in found.items()} == {501: "W", 502: "SF", 503: "F", 504: "SF", 505: None}
    assert found[501].finish.place == 1 and found[503].finish.place == 2
    assert found[502].finish.place is None and found[504].finish.place is None
    assert found[505].finish == Finish(None, None, 3)
    assert not found[502].class_confirmed and found[501].class_confirmed
    assert found[501].draw_classes == ("B1",) and found[501].player_class == "B1" and found[501].gender == "K"
    # a country the player hid is not used either
    assert [(found[n].country, found[n].host_country) for n in (501, 503)] == [("SE", "NO"), ("", "NO")]
    # the sixth is not in the player database: said aloud, not dropped in silence
    assert [str(item) for item in problems] == ["P6 in Hill Open is not linked to the player database"]


def test_a_consolation_match_between_group_members_is_not_in_the_group_table():
    loaded = _loaded()
    loaded["knockout"] = []
    loaded["matches"] = [_played(1, 2, 1), _played(2, 5, 2), _played(1, 5, 1)]
    before = {item.global_player_id: item.finish.group_place for item in results_of_series(loaded, {7})[0]}
    assert before[501] == 1 and before[502] == 2 and before[505] == 3
    loaded["matches"] += [{**_played(5, 2, 5, phase=f"B1 Women — Consolation {name}"), "id": 90 + index}
                          for index, name in enumerate(("Finał", "Półfinał"))]
    assert {item.global_player_id: item.finish.group_place for item in results_of_series(loaded, {7})[0]} == before


def test_what_the_matches_say_about_each_player():
    loaded = _loaded()
    loaded["matches"] = [_played(1, 2, 1), _played(2, 5, None, sets=(0, 2)), _played(3, 4, 4, reason="walkover", sets=(0, 0))]
    found = {item.global_player_id: item for item in results_of_series(loaded, {7})[0]}
    assert found[501].record == MatchRecord(True, True, False)
    assert found[502].record == MatchRecord(True, False, False)  # lost in the group and in the semifinal
    assert found[504].record == MatchRecord(True, False, True)
    assert found[505].record == MatchRecord(True, True, False)  # no winner written, the sets say it
    assert {item.draw_size for item in found.values()} == {6}


@pytest.fixture()
def series(tmp_path, monkeypatch):
    db_path = tmp_path / "ranking.sqlite3"
    monkeypatch.setenv("DATABASE_PATH", str(db_path))
    from wyniki.config import settings

    settings.database_path = str(db_path)
    from wyniki import database
    from wyniki.database import final_placings
    from wyniki.database import series as series_db

    database.init_db()
    series_id = series_db.create_series("North Tour")
    ids = {}
    with database.db_conn() as conn:
        for name in ("Ada", "Bea"):
            ids[name] = conn.execute(
                "INSERT INTO global_players (first_name, last_name, gender, category) VALUES (?, 'North', 'K', 'B1')", (name,)).lastrowid
        conn.commit()
    for title, counts, simulation, bands in (
        ("Hill Open", True, 0, {"Ada": "W", "Bea": "F"}),
        ("Friendly", False, 0, {"Bea": "W"}),
        ("Rehearsal", True, 1, {"Bea": "W"}),
    ):
        tid = int(database.insert_tournament(title, "2026-06-08", "2026-06-10"))
        placed = []
        for name, band in bands.items():
            player = int(database.insert_player(tid, f"{name} North", "B1", "PL", first_name=name, last_name="North", gender="K"))
            placed.append({"player_id": player, "band": band})
            with database.db_conn() as conn:
                conn.execute("UPDATE players SET global_player_id = ? WHERE id = ?", (ids[name], player))
                conn.commit()
        final_placings.save(tid, placed)
        with database.db_conn() as conn:
            conn.execute("UPDATE tournaments SET results_external = 1, is_simulation = ? WHERE id = ?", (simulation, tid))
            conn.commit()
        series_db.attach_tournament(series_id, tid, "BIG", counts)
    return series_id, ids


def test_the_script_ranks_only_counting_tournaments_and_the_file_can_be_published(series, tmp_path, capsys):
    from wyniki.services.ranking_validate import validate_ranking_file

    series_id, ids = series
    rules, out = tmp_path / "rules.json", tmp_path / "ranking.json"
    rules.write_text(json.dumps(rules_dict()), encoding="utf-8")
    arguments = [str(series_id), str(rules), "--as-of", "2026-12-01", "--out", str(out), "--sample"]
    assert _script().main(arguments) == 0
    assert "2 results, 2 ranked rows" in capsys.readouterr().out
    document = json.loads(out.read_text(encoding="utf-8"))
    rows = document["categories"][0]["rows"]
    assert [(row["global_player_id"], row["place"], row["points"]) for row in rows] == [(ids["Ada"], 1, 90), (ids["Bea"], 2, 70)]
    meta, errors = validate_ranking_file(series_id, document)
    assert errors == [] and meta["is_sample"]


def test_unusable_rules_write_nothing(series, tmp_path, capsys):
    rules, out = tmp_path / "rules.json", tmp_path / "ranking.json"
    rules.write_text(json.dumps(rules_dict(best_total=0)), encoding="utf-8")
    assert _script().main([str(series[0]), str(rules), "--as-of", "2026-12-01", "--out", str(out)]) == 1
    assert "best_total" in capsys.readouterr().out
    assert not out.exists()
