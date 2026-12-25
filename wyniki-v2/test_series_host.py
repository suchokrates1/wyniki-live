"""A series host shows only that series on the public API; any other host is unchanged."""
from __future__ import annotations

import json
import re
import secrets
import sqlite3
import time

import pytest

HOST = "tour.example"
OTHER_HOST = "south.example"
PASSWORD = secrets.token_urlsafe(12)

SCOPED = {
    "/api/tournament/list",
    "/api/tournament/bracket",
    "/api/tournament/schedule",
    "/api/tournament/info",
    "/api/tournament/players",
    "/api/tournament/<int:tid>/bracket",
    "/api/tournament/<int:tid>/schedule",
    "/api/tournament/<int:tid>/info",
    "/api/tournament/<int:tid>/history",
    "/api/tournament/<int:tid>/players",
    "/api/tournament/<int:tournament_id>/placings",
    "/api/history",
    "/api/snapshot",
    "/api/stream",
    "/api/match-stats/<int:match_id>",
    "/api/players/all",
    "/api/players/<int:player_id>/profile",
    "/api/ranking",
}

NOT_SCOPED = {
    "/api/tournaments/active": "umpire API: the tablet lists every active event",
    "/api/players": "umpire API: player list for the tablet",
    "/api/players/active": "umpire API: players of every active event",
    "/api/courts": "umpire API: court list for the tablet",
    "/api/courts/<kort_id>/suggested-match": "umpire API: next match on that court",
    "/api/matches/<int:match_id>": "umpire API: the match the court is playing",
    "/api/umpire/commands": "umpire API: director commands for the tablet",
    "/api/umpire/panic/<token>": "umpire API: panic acknowledgement",
    "/api/office/tournaments": "office, not the public site",
    "/api/office/<int:slot>/meta": "office, not the public site",
    "/api/office/<int:slot>/stream": "office, not the public site",
    "/api/office/<int:slot>/dashboard": "office, not the public site",
    "/api/office/<int:slot>/planning": "office, not the public site",
    "/api/office/<int:slot>/categories": "office, not the public site",
    "/api/office/<int:slot>/teams": "office, not the public site",
    "/api/office/<int:slot>/schedule": "office, not the public site",
    "/api/office/<int:slot>/quick-info": "office, not the public site",
    "/api/office/<int:slot>/court-streams": "office, not the public site",
    "/api/office/<int:slot>/autoschedule/config": "office, not the public site",
    "/api/office/<int:slot>/knockout-formats": "office, not the public site",
    "/api/overlay/settings": "overlays, not the public site",
    "/api/overlay/stats/key": "overlays, not the public site",
    "/api/overlay/stats/<action>": "overlays, not the public site",
    "/api/push/key": "push, not the public site",
    "/api/lektor/<court_id>": "lector, not the public site",
}


@pytest.fixture()
def world(tmp_path, monkeypatch):
    db_path = tmp_path / "series-host.sqlite3"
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
    set_series_host(south, OTHER_HOST)

    north_tid = database.insert_tournament("North Open", "2026-06-01", "2026-06-02", active=True, city="North")
    south_tid = database.insert_tournament("South Open", "2026-06-03", "2026-06-04", active=True, city="South")
    lone_tid = database.insert_tournament("Lone Open", "2026-05-01", "2026-05-02", city="Lone")
    private_tid = database.insert_tournament(
        "Hidden South", "2026-06-05", "2026-06-06", is_public=False, access_key="south-key",
    )
    stage1 = database.insert_tournament(
        "North Cup — etap 1", "2026-07-01", "2026-07-02", is_simulation=True, access_key="stage-key",
    )
    stage2 = database.insert_tournament(
        "North Cup — etap 2", "2026-07-03", "2026-07-04", is_simulation=True, access_key="stage-key",
    )
    series_db.attach_tournament(north, north_tid)
    series_db.attach_tournament(south, south_tid)
    series_db.attach_tournament(south, private_tid)
    series_db.attach_tournament(north, stage1)
    series_db.attach_tournament(south, stage2)

    database.create_tournament_courts(north_tid, 1)
    database.create_tournament_courts(south_tid, 1)
    north_court = f"t{north_tid}-1"
    south_court = f"t{south_tid}-1"

    shared_north = database.insert_player(north_tid, "Ada North", first_name="Ada", last_name="North", country="PL")
    shared_south = database.insert_player(south_tid, "Ada North", first_name="Ada", last_name="North", country="PL")
    only_south = database.insert_player(south_tid, "Ben South", first_name="Ben", last_name="South", country="DE")
    database.insert_player(lone_tid, "Cara Lone", first_name="Cara", last_name="Lone", country="FR")
    database.insert_player(north_tid, "Dan North", first_name="Dan", last_name="North", country="PL")

    north_match = _finished_match(database, north_court, north_tid, "Ada North", "Dan North")
    south_match = _finished_match(database, south_court, south_tid, "Ada North", "Ben South")
    lone_match = _finished_match(database, "lone-1", lone_tid, "Cara Lone", "Other Lone")
    orphan_match = _finished_match(database, "orphan-1", None, "Ada North", "Ghost Player")

    with database.db_conn() as conn:
        gid = conn.execute("SELECT global_player_id FROM players WHERE id = ?", (shared_north,)).fetchone()[0]
        conn.execute(
            """
            INSERT INTO player_classifications
                (global_player_id, classification, previous_classification, effective_date, source, tournament_id)
            VALUES (?, 'B2', 'B3', '2026-06-01', 'tournament', ?),
                   (?, 'B1', 'B2', '2026-06-03', 'tournament', ?)
            """,
            (gid, north_tid, gid, south_tid),
        )
        conn.execute(
            "INSERT INTO bracket_groups (tournament_id, name, order_num) VALUES (?, 'North', 1), (?, 'South', 1)",
            (north_tid, south_tid),
        )
        conn.commit()

    from app import create_app
    from wyniki.services.court_manager import refresh_courts_from_db

    app = create_app()
    app.config["TESTING"] = True
    refresh_courts_from_db(database.fetch_courts(active_only=True))
    return {
        "app": app,
        "client": app.test_client(),
        "north": north,
        "south": south,
        "north_tid": north_tid,
        "south_tid": south_tid,
        "lone_tid": lone_tid,
        "private_tid": private_tid,
        "stage1": stage1,
        "stage2": stage2,
        "north_court": north_court,
        "south_court": south_court,
        "north_match": north_match,
        "south_match": south_match,
        "lone_match": lone_match,
        "orphan_match": orphan_match,
        "shared_north": shared_north,
        "shared_south": shared_south,
        "only_south": only_south,
        "global_id": gid,
        "database": database,
    }


def _finished_match(database, court_id, tournament_id, player_a, player_b) -> int:
    with database.db_conn() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO matches (court_id, player1_name, player2_name, status, tournament_id,
                                 winner_name, sets_history, finished_at)
            VALUES (?, ?, ?, 'finished', ?, ?, ?, '2026-06-01T12:00:00')
            """,
            (court_id, player_a, player_b, tournament_id, player_a,
             json.dumps([{"player1_games": 6, "player2_games": 2}])),
        )
        match_id = int(cursor.lastrowid)
        cursor.execute(
            "INSERT INTO match_statistics (match_id, winner, match_duration_ms, stats_mode) VALUES (?, ?, 120000, 'basic')",
            (match_id, player_a),
        )
        conn.commit()
        return match_id


def _get(client, path, host=None, **kwargs):
    headers = dict(kwargs.pop("headers", {}))
    if host:
        headers["Host"] = host
    return client.get(path, headers=headers, **kwargs)


def _ids(rows):
    return {int(row["id"]) for row in rows}


def test_public_get_routes_are_listed_as_scoped_or_not(world):
    public_gets = set()
    for rule in world["app"].url_map.iter_rules():
        methods = set(rule.methods or ()) - {"HEAD", "OPTIONS"}
        if "GET" in methods and str(rule.rule).startswith("/api/"):
            public_gets.add(str(rule.rule))
    missing = sorted(public_gets - SCOPED - set(NOT_SCOPED))
    extra = sorted((SCOPED | set(NOT_SCOPED)) - public_gets)
    assert missing == [], f"public GET /api/ routes with no scope decision: {missing}"
    assert extra == [], f"listed routes that the app no longer has: {extra}"
    assert all(NOT_SCOPED[path] for path in NOT_SCOPED)


def test_tournament_list_on_a_series_host_and_on_an_unknown_host(world):
    client = world["client"]
    scoped = _get(client, "/api/tournament/list", HOST).get_json()
    unknown = _get(client, "/api/tournament/list", "unknown.example").get_json()
    today = client.get("/api/tournament/list").get_json()
    assert _ids(scoped) == {world["north_tid"]}
    assert unknown == today
    assert {world["north_tid"], world["south_tid"], world["lone_tid"]} <= _ids(today)


def test_named_tournament_outside_the_series_is_missing_even_with_a_key(world):
    client = world["client"]
    south = world["south_tid"]
    private = world["private_tid"]
    for path in (
        f"/api/tournament/{south}/bracket",
        f"/api/tournament/{south}/schedule",
        f"/api/tournament/{south}/info",
        f"/api/tournament/{south}/history",
        f"/api/tournament/{south}/players",
        f"/api/tournament/{south}/placings",
    ):
        assert _get(client, path, HOST).status_code == 404
        assert _get(client, path, "unknown.example").status_code == client.get(path).status_code
    keyed = f"/api/tournament/{private}/bracket?access_key=south-key"
    assert _get(client, keyed, HOST).status_code == 404
    assert _get(client, keyed, "unknown.example").status_code == 200
    stage = f"/api/tournament/{world['stage1']}/bracket?etap=2&access_key=stage-key"
    assert _get(client, stage, HOST).status_code == 404
    assert _get(client, stage, "unknown.example").status_code == 200


def test_active_tournament_endpoints_use_the_series_even_when_another_is_active(world):
    client = world["client"]
    north = world["north_tid"]
    for path in ("/api/tournament/bracket", "/api/tournament/schedule", "/api/tournament/info", "/api/tournament/players"):
        scoped = _get(client, path, HOST)
        unknown = _get(client, path, "unknown.example")
        today = client.get(path)
        assert unknown.get_json() == today.get_json()
        assert scoped.status_code == 200
        named = _get(client, f"{path}?tournament_id={north}", HOST)
        assert named.status_code == 200
        assert scoped.get_json() == named.get_json() or path.endswith("/info")

    history_scoped = _get(client, "/api/history", HOST).get_json()
    history_today = client.get("/api/history").get_json()
    history_unknown = _get(client, "/api/history", "unknown.example").get_json()
    assert history_unknown == history_today
    assert {row["match_id"] for row in history_scoped} == {world["north_match"]}
    assert _get(client, f"/api/history?tournament_id={world['south_tid']}", HOST).get_json() == []
    assert _get(client, f"/api/history?tournament_id={world['lone_tid']}", HOST).get_json() == []


def test_history_is_empty_when_the_series_has_no_active_tournament(world):
    world["database"].set_tournament_active_state(world["north_tid"], False)
    client = world["client"]
    assert _get(client, "/api/history", HOST).get_json() == []
    assert _get(client, "/api/tournament/bracket", HOST).status_code == 404
    today = client.get("/api/history").get_json()
    assert _get(client, "/api/history", "unknown.example").get_json() == today


def test_snapshot_keeps_only_the_series_courts_and_names(world):
    client = world["client"]
    scoped = _get(client, "/api/snapshot", HOST).get_json()
    unknown = _get(client, "/api/snapshot", "unknown.example").get_json()
    today = client.get("/api/snapshot").get_json()
    assert unknown == today
    assert set(scoped["courts"]) == {world["north_court"]}
    assert scoped["tournament_names"] == ["North Open"]
    assert scoped["tournament_name"] == "North Open"
    assert [item["id"] for item in scoped["tournament_series"]] == [world["north"]]
    assert world["south_court"] in today["courts"]


def test_stream_sends_only_series_courts_at_start_and_later(world):
    client = world["client"]
    started = _stream_courts(client, HOST, want=1)
    assert started == {world["north_court"]}
    unknown = _stream_courts(client, "unknown.example", want=2)
    today = _stream_courts(client, None, want=2)
    assert unknown == today
    assert {world["north_court"], world["south_court"]} <= today

    from wyniki.services.event_broker import event_broker

    later = _stream_after_events(
        client, HOST,
        [
            {"kort_id": world["south_court"], "data": {"marker": "south"}},
            {"kort_id": world["north_court"], "data": {"marker": "north"}},
        ],
        event_broker,
    )
    assert "south" not in later
    assert "north" in later


def test_stream_sees_a_court_attached_after_the_connection_opens(world):
    from wyniki.api.request_series import SeriesCourtGate
    from wyniki.database.series_host import court_ids_of_series

    gate = SeriesCourtGate(world["north"], ttl=0.05)
    assert world["north_court"] in court_ids_of_series(world["north"])
    assert gate.allows(world["south_court"]) is False
    world["database"].upsert_court("late-1", pin="0000", tournament_id=world["north_tid"], name="late")
    time.sleep(0.06)
    assert gate.allows("late-1") is True


def test_match_stats_outside_the_series_or_without_a_tournament_are_missing(world):
    client = world["client"]
    assert _get(client, f"/api/match-stats/{world['north_match']}", HOST).status_code == 200
    assert _get(client, f"/api/match-stats/{world['south_match']}", HOST).status_code == 404
    assert _get(client, f"/api/match-stats/{world['orphan_match']}", HOST).status_code == 404
    for match_id in (world["south_match"], world["orphan_match"], world["north_match"]):
        path = f"/api/match-stats/{match_id}"
        assert _get(client, path, "unknown.example").get_json() == client.get(path).get_json()


def test_players_and_profiles_stay_inside_the_series(world):
    client = world["client"]
    scoped = _get(client, "/api/players/all", HOST).get_json()
    unknown = _get(client, "/api/players/all", "unknown.example").get_json()
    today = client.get("/api/players/all").get_json()
    assert unknown == today
    names = {row["name"] for row in scoped}
    assert "Ada North" in names
    assert "Ben South" not in names
    assert "Cara Lone" not in names
    ada = next(row for row in scoped if row["name"] == "Ada North")
    assert ada["tournament_id"] == world["north_tid"]
    assert ada["matches_played"] == 1
    today_ada = next(row for row in today if row["name"] == "Ada North")
    assert today_ada["matches_played"] >= 2

    profile = _get(client, f"/api/players/{world['global_id']}/profile?global=1", HOST).get_json()
    assert {row["tournament_id"] for row in profile["tournaments"]} == {world["north_tid"]}
    assert profile["career"]["tournaments"] == 1
    assert profile["career"]["matches"] == 1
    names_in_history = {row.get("tournament_name") for row in profile["classification_history"]}
    assert "South Open" not in names_in_history
    assert "North Open" in names_in_history

    today_profile = client.get(f"/api/players/{world['global_id']}/profile?global=1").get_json()
    unknown_profile = _get(client, f"/api/players/{world['global_id']}/profile?global=1", "unknown.example").get_json()
    assert unknown_profile == today_profile
    assert {row["tournament_id"] for row in today_profile["tournaments"]} >= {world["north_tid"], world["south_tid"]}

    assert _get(client, f"/api/players/{world['only_south']}/profile", HOST).status_code == 404
    assert _get(client, f"/api/players/{world['shared_south']}/profile", HOST).status_code == 404
    assert client.get(f"/api/players/{world['only_south']}/profile").status_code == 200
    assert _get(client, f"/api/players/{world['shared_north']}/profile", HOST).status_code == 200


def test_the_main_site_and_a_name_without_a_dot_are_rejected(world, monkeypatch):
    from wyniki.config import settings

    monkeypatch.setattr(settings, "mail_base_url", "https://main.example")
    client = world["client"]
    north = world["north"]
    for host in ("main.example", "www.main.example", "https://main.example", "localhost"):
        refused = client.put(f"/admin/api/series/{north}", json={"host": host})
        assert refused.status_code == 400, host
    listed = next(item for item in client.get("/admin/api/series").get_json() if item["id"] == north)
    assert listed["host"] == HOST


def test_a_www_host_is_stored_without_www(world):
    client = world["client"]
    north, south = world["north"], world["south"]
    stored = client.put(f"/admin/api/series/{north}", json={"host": f"www.{HOST}"})
    assert stored.status_code == 200
    assert stored.get_json()["host"] == HOST
    taken = client.patch(f"/admin/api/series/{south}", json={"host": f"www.{HOST}"})
    assert taken.status_code == 409
    taken_bare = client.patch(f"/admin/api/series/{south}", json={"host": HOST})
    assert taken_bare.status_code == 409
    assert _ids(_get(client, "/api/tournament/list", HOST).get_json()) == {world["north_tid"]}
    assert _ids(_get(client, "/api/tournament/list", f"www.{HOST}").get_json()) == {world["north_tid"]}


def test_a_tournament_in_two_series_shows_only_this_host_series(world):
    database = world["database"]
    from wyniki.database import series as series_db

    both_tid = database.insert_tournament("Shared Open", "2026-06-07", "2026-06-08", active=True, city="Shared")
    series_db.attach_tournament(world["north"], both_tid)
    series_db.attach_tournament(world["south"], both_tid)
    with database.db_conn() as conn:
        conn.execute("UPDATE series SET logo_path = 'north.png' WHERE id = ?", (world["north"],))
        conn.execute("UPDATE series SET logo_path = 'south.png' WHERE id = ?", (world["south"],))
        conn.commit()
    database.set_tournament_active_state(world["north_tid"], False)
    database.set_tournament_active_state(world["south_tid"], False)
    database.create_tournament_courts(both_tid, 1)

    client = world["client"]
    listed = next(row for row in _get(client, "/api/tournament/list", HOST).get_json() if int(row["id"]) == both_tid)
    assert [item["id"] for item in listed["series"]] == [world["north"]]
    assert [item["name"] for item in listed["series"]] == ["North Tour"]
    assert [item["logo_path"] for item in listed["series"]] == ["north.png"]
    assert "South Tour" not in {item["name"] for item in listed["series"]}
    assert "south.png" not in {item["logo_path"] for item in listed["series"]}

    open_list = next(row for row in client.get("/api/tournament/list").get_json() if int(row["id"]) == both_tid)
    unknown = next(
        row for row in _get(client, "/api/tournament/list", "unknown.example").get_json() if int(row["id"]) == both_tid
    )
    assert {item["id"] for item in open_list["series"]} == {world["north"], world["south"]}
    assert unknown["series"] == open_list["series"]
    assert {item["name"] for item in open_list["series"]} == {"North Tour", "South Tour"}
    assert {item["logo_path"] for item in open_list["series"]} == {"north.png", "south.png"}

    scoped = _get(client, "/api/snapshot", HOST).get_json()
    today = client.get("/api/snapshot").get_json()
    unknown_snap = _get(client, "/api/snapshot", "unknown.example").get_json()
    assert [item["id"] for item in scoped["tournament_series"]] == [world["north"]]
    assert [item["name"] for item in scoped["tournament_series"]] == ["North Tour"]
    assert [item["logo_path"] for item in scoped["tournament_series"]] == ["north.png"]
    assert unknown_snap == today
    assert {item["id"] for item in today["tournament_series"]} == {world["north"], world["south"]}


def test_host_validation_duplicate_clear_www_and_port(world):
    client = world["client"]
    north, south = world["north"], world["south"]
    bad = client.put(f"/admin/api/series/{north}", json={"host": "not a host"})
    assert bad.status_code == 400
    stored = client.put(
        f"/admin/api/series/{north}",
        json={"host": "https://Tour.Example:443/path"},
    )
    assert stored.status_code == 200
    assert stored.get_json()["host"] == HOST
    taken = client.patch(f"/admin/api/series/{south}", json={"host": HOST})
    assert taken.status_code == 409
    listed = _get(client, "/api/tournament/list", f"www.{HOST}").get_json()
    assert _ids(listed) == {world["north_tid"]}
    listed_port = _get(client, "/api/tournament/list", f"{HOST}:8087").get_json()
    assert _ids(listed_port) == {world["north_tid"]}
    cleared = client.put(f"/admin/api/series/{north}", json={"host": ""})
    assert cleared.status_code == 200
    assert cleared.get_json()["host"] == ""
    assert _ids(_get(client, "/api/tournament/list", HOST).get_json()) >= {
        world["north_tid"], world["south_tid"], world["lone_tid"],
    }


def test_the_organizer_api_cannot_set_the_host(world):
    client = world["client"]
    north = world["north"]
    invited = client.post(
        f"/admin/api/series/{north}/members",
        json={"email": "north-org@example.org", "name": "Ola", "role": "owner"},
    )
    token = re.search(r"token=([^&]+)", invited.get_json()["invite_url"]).group(1)
    assert client.post(f"/organizer/api/invite/{token}", json={"password": PASSWORD}).status_code == 200
    session = client.post(
        "/organizer/api/auth", json={"email": "north-org@example.org", "password": PASSWORD},
    ).get_json()["token"]
    headers = {"Authorization": f"Bearer {session}"}
    client.put(f"/organizer/api/series/{north}", json={"host": "stolen.example"}, headers=headers)
    client.patch(f"/organizer/api/series/{north}", json={"host": "stolen.example"}, headers=headers)
    client.put(
        f"/organizer/api/tournaments/{world['north_tid']}",
        json={"host": "stolen.example", "name": "North Open"},
        headers=headers,
    )
    listed = next(item for item in client.get("/admin/api/series").get_json() if item["id"] == north)
    assert listed["host"] == HOST
    assert _ids(_get(client, "/api/tournament/list", HOST).get_json()) == {world["north_tid"]}


def test_a_failed_host_lookup_does_not_fall_back_to_every_tournament(world, monkeypatch):
    def boom(_host):
        raise RuntimeError("lookup failed")

    monkeypatch.setattr("wyniki.api.request_series.series_id_for_host", boom)
    response = _get(world["client"], "/api/tournament/list", HOST)
    assert response.status_code == 500
    body = response.get_json()
    assert not isinstance(body, list)


def test_migration_adds_host_on_an_existing_database(tmp_path):
    from wyniki.database.migrations import MIGRATIONS, migrate

    path = tmp_path / "old.sqlite3"
    connection = sqlite3.connect(str(path))
    try:
        migrate(connection, MIGRATIONS[:18])
        connection.execute("INSERT INTO series (name, slug) VALUES ('Old Tour', 'old-tour')")
        connection.commit()
        assert "host" not in {row[1] for row in connection.execute("PRAGMA table_info(series)")}
        ran = migrate(connection)
        assert ran == [
            "add_series_host", "add_series_brand", "player_data_restrictions",
            "add_push_subscription_series", "published_rankings", "ranking_rules",
        ]
        row = connection.execute("SELECT host FROM series WHERE slug = 'old-tour'").fetchone()
        assert row == ("",)
        indexes = {row[1] for row in connection.execute("PRAGMA index_list(series)")}
        assert "idx_series_host" in indexes
    finally:
        connection.close()


def _stream_courts(client, host, want: int) -> set[str]:
    headers = {"Host": host} if host else {}
    response = client.get("/api/stream", headers=headers, buffered=False)
    found: set[str] = set()
    try:
        buf = ""
        for chunk in response.response:
            buf += chunk.decode() if isinstance(chunk, bytes) else str(chunk)
            while "\n\n" in buf:
                event, buf = buf.split("\n\n", 1)
                court = _court_from_event(event)
                if court:
                    found.add(court)
            if len(found) >= want:
                break
    finally:
        response.close()
    return found


def _stream_after_events(client, host, events, broker) -> set[str]:
    response = client.get("/api/stream", headers={"Host": host}, buffered=False)
    markers: set[str] = set()
    try:
        buf = ""
        primed = False
        seen_initial = False
        for chunk in response.response:
            buf += chunk.decode() if isinstance(chunk, bytes) else str(chunk)
            while "\n\n" in buf:
                event, buf = buf.split("\n\n", 1)
                payload = _payload_from_event(event)
                if payload:
                    seen_initial = True
                    marker = payload.get("marker")
                    if marker:
                        markers.add(str(marker))
            if not primed and seen_initial:
                primed = True
                for payload in events:
                    broker.broadcast(payload)
            if "north" in markers:
                break
    finally:
        response.close()
    return markers


def _court_from_event(event: str) -> str | None:
    payload = _payload_from_event(event)
    if not payload:
        return None
    return str(payload.get("court_id") or "") or None


def _payload_from_event(event: str) -> dict | None:
    for line in event.splitlines():
        if line.startswith("data: "):
            return json.loads(line[6:])
    return None
