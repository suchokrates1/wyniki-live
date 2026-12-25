"""Public ranking: scoped to the series host, newest publication wins, names come from the player list."""
from __future__ import annotations

import json
import sqlite3

import pytest

HOST = "tour.example"
OTHER = "south.example"


@pytest.fixture()
def world(tmp_path, monkeypatch):
    db_path = tmp_path / "ranking.sqlite3"
    monkeypatch.setenv("DATABASE_PATH", str(db_path))
    from wyniki.config import settings

    settings.database_path = str(db_path)
    from wyniki import database
    from wyniki.database import series as series_db
    from wyniki.database.series_host import set_series_host

    database.init_db()
    north = series_db.create_series("North Tour", slug="north-tour")
    south = series_db.create_series("South Tour", slug="south-tour")
    set_series_host(north, HOST)
    set_series_host(south, OTHER)
    north_tid = database.insert_tournament("North Open", "2026-06-01", "2026-06-02", city="North")
    series_db.attach_tournament(north, north_tid)

    players = {}
    for first, last, country, gender in (
        ("Ada", "North", "PL", "K"),
        ("Bea", "North", "DE", "K"),
        ("Cora", "North", "FR", "K"),
        ("Dina", "Hidden", "PL", "K"),
        ("Ewa", "Nocountry", "", "K"),
        ("Fay", "Tie", "IT", "K"),
    ):
        entry = database.insert_player(
            north_tid, f"{first} {last}", "B1", country, first_name=first, last_name=last, gender=gender,
        )
        row = next(item for item in database.fetch_players(north_tid) if item["id"] == entry)
        players[first] = row["global_player_id"]

    from app import create_app

    app = create_app()
    app.config["TESTING"] = True
    return {
        "app": app,
        "client": app.test_client(),
        "database": database,
        "north": north,
        "south": south,
        "north_tid": north_tid,
        "players": players,
        "db_path": db_path,
    }


def _row(player_id, place, previous, points, **extra):
    body = {
        "global_player_id": player_id,
        "place": place,
        "previous_place": previous,
        "points": points,
        "season_points": {"2026": points, "2025": None},
        "tournaments_counted": 1,
        "tournaments_played": 1,
        "best_place": place,
        "results": [{
            "tournament_id": extra.get("tournament_id"),
            "name": extra.get("result_name", "North Open"),
            "date": "2026-06-02",
            "place": place,
            "points": points,
            "counted": True,
        }],
    }
    body.update({key: extra[key] for key in extra if key in body})
    return body


def _payload(players, north_tid, rows=None):
    listed = rows or [
        _row(players["Ada"], 1, 2, 40, tournament_id=north_tid),
        _row(players["Bea"], 2, None, 30, tournament_id=north_tid),
        _row(players["Fay"], 2, 2, 30, tournament_id=north_tid),
        _row(players["Cora"], 4, 3, 10, tournament_id=north_tid),
    ]
    return {
        "format_version": 1,
        "seasons": [2026, 2025],
        "categories": [{
            "code": "B1K",
            "sight_class": "B1",
            "gender": "K",
            "rows": listed,
        }],
    }


def _publish(series_id, payload, as_of="2026-12-01", sample=False):
    from wyniki.database.published_rankings import insert_published_ranking

    return insert_published_ranking(series_id, as_of, payload, is_sample=sample)


def _get(client, path, host=None):
    headers = {"Host": host} if host else {}
    return client.get(path, headers=headers)


def test_without_a_series_host_or_a_ranking_the_answer_is_null(world):
    client = world["client"]
    assert _get(client, "/api/ranking").get_json() == {"ranking": None}
    assert _get(client, "/api/ranking", HOST).get_json() == {"ranking": None}
    _publish(world["north"], _payload(world["players"], world["north_tid"]))
    assert _get(client, "/api/ranking").get_json() == {"ranking": None}
    assert _get(client, "/api/ranking", "unknown.example").get_json() == {"ranking": None}


def test_each_series_host_sees_only_its_own_ranking(world):
    client = world["client"]
    north_payload = _payload(world["players"], world["north_tid"])
    south_payload = _payload(world["players"], world["north_tid"])
    south_payload["categories"][0]["rows"] = [
        _row(world["players"]["Ada"], 1, None, 99, tournament_id=world["north_tid"]),
    ]
    _publish(world["north"], north_payload)
    _publish(world["south"], south_payload, as_of="2026-11-01")
    north = _get(client, "/api/ranking", HOST).get_json()["ranking"]
    south = _get(client, "/api/ranking", OTHER).get_json()["ranking"]
    assert north["as_of"] == "2026-12-01"
    assert north["categories"][0]["rows"][0]["points"] == 40
    assert south["as_of"] == "2026-11-01"
    assert south["categories"][0]["rows"][0]["points"] == 99


def test_the_newest_publication_is_the_ranking(world):
    _publish(world["north"], _payload(world["players"], world["north_tid"]), as_of="2026-10-01")
    newer = _payload(world["players"], world["north_tid"])
    newer["categories"][0]["rows"][0]["points"] = 55
    _publish(world["north"], newer, as_of="2026-12-15")
    ranking = _get(world["client"], "/api/ranking", HOST).get_json()["ranking"]
    assert ranking["as_of"] == "2026-12-15"
    assert ranking["categories"][0]["rows"][0]["points"] == 55


def test_category_and_limit_keep_a_tie_at_the_end(world):
    _publish(world["north"], _payload(world["players"], world["north_tid"]))
    client = world["client"]
    one = _get(client, "/api/ranking?category=B1K", HOST).get_json()["ranking"]
    assert [item["code"] for item in one["categories"]] == ["B1K"]
    missing = _get(client, "/api/ranking?category=B4M", HOST).get_json()["ranking"]
    assert missing["categories"] == []
    limited = _get(client, "/api/ranking?limit=2", HOST).get_json()["ranking"]
    places = [row["place"] for row in limited["categories"][0]["rows"]]
    names = [row["name"] for row in limited["categories"][0]["rows"]]
    assert places == [1, 2, 2]
    assert names == ["Ada North", "Bea North", "Fay Tie"]


def test_restricted_country_hidden_profile_and_renamed_player(world):
    from wyniki.database.player_restrictions import store_flags

    players = world["players"]
    _publish(world["north"], _payload(players, world["north_tid"], rows=[
        _row(players["Ada"], 1, 1, 40, tournament_id=world["north_tid"]),
        _row(players["Dina"], 2, None, 20, tournament_id=world["north_tid"]),
        _row(players["Ewa"], 3, 3, 10, tournament_id=world["north_tid"]),
    ]))
    empty = {"birth_date": False, "photo": False, "country": False, "profile_hidden": False}
    with world["database"].db_conn() as conn:
        store_flags(conn.cursor(), players["Ada"], {**empty, "country": True})
        store_flags(conn.cursor(), players["Dina"], {**empty, "profile_hidden": True})
        conn.commit()
    with world["database"].db_conn() as conn:
        conn.execute(
            "UPDATE global_players SET first_name = ?, last_name = ? WHERE id = ?",
            ("Ada", "Renamed", players["Ada"]),
        )
        conn.commit()
    rows = _get(world["client"], "/api/ranking", HOST).get_json()["ranking"]["categories"][0]["rows"]
    by_id = {row["global_player_id"]: row for row in rows}
    assert by_id[players["Ada"]]["name"] == "Ada Renamed"
    assert by_id[players["Ada"]]["country"] == ""
    assert by_id[players["Dina"]]["profile_hidden"] is True
    assert by_id[players["Dina"]]["name"] == "Dina Hidden"
    assert by_id[players["Ewa"]]["country"] == ""
    assert "Ada North" not in json.dumps(rows)


def test_public_headers_match_other_public_json(world):
    _publish(world["north"], _payload(world["players"], world["north_tid"]))
    ranking = _get(world["client"], "/api/ranking", HOST)
    players = _get(world["client"], "/api/players/all", HOST)
    assert ranking.headers["Cache-Control"] == players.headers["Cache-Control"]
    body = ranking.get_json()["ranking"]
    assert body["categories"][0]["rows"][0]["results"][0]["public"] is True
    assert "first_name" not in body["categories"][0]["rows"][0]


def test_query_count_does_not_grow_with_rows(world, monkeypatch):
    payload = _payload(world["players"], world["north_tid"])
    _publish(world["north"], payload)

    def count_for():
        seen = {"n": 0}
        real = sqlite3.connect

        def wrapped(*args, **kwargs):
            conn = real(*args, **kwargs)
            conn.set_trace_callback(lambda _sql: seen.__setitem__("n", seen["n"] + 1))
            return conn

        monkeypatch.setattr(sqlite3, "connect", wrapped)
        _get(world["client"], "/api/ranking", HOST)
        monkeypatch.setattr(sqlite3, "connect", real)
        return seen["n"]

    small = count_for()
    extra = []
    north_tid = world["north_tid"]
    for index in range(12):
        entry = world["database"].insert_player(
            north_tid, f"Pat Extra{index}", "B1", "PL",
            first_name="Pat", last_name=f"Extra{index}", gender="K",
        )
        row = next(item for item in world["database"].fetch_players(north_tid) if item["id"] == entry)
        extra.append(_row(row["global_player_id"], 5 + index, None, 1, tournament_id=north_tid))
    payload["categories"][0]["rows"].extend(extra)
    _publish(world["north"], payload, as_of="2026-12-20")
    large = count_for()
    assert large == small
