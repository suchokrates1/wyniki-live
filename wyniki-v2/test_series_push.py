"""Push on a series host stays inside that series; the main site is unchanged."""
from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, UTC

import pytest

HOST = "tour.example"
OTHER_HOST = "south.example"
PLAYER = "Ada North"
MAIN = "https://fcm.googleapis.com/fcm/send/main"
NORTH = "https://fcm.googleapis.com/fcm/send/north"
SOUTH = "https://fcm.googleapis.com/fcm/send/south"
PREFS = {
    "notify_match_start": True,
    "notify_plan": True,
    "notify_change": True,
    "notify_reminder": True,
    "notify_delay": True,
    "reminder_minutes": 30,
}


@pytest.fixture()
def world(tmp_path, monkeypatch):
    db_path = tmp_path / "series-push.sqlite3"
    monkeypatch.setenv("DATABASE_PATH", str(db_path))
    from wyniki.config import settings

    settings.database_path = str(db_path)
    settings.vapid_public_key = "test-public-key"
    settings.vapid_private_key = "test-private-key"

    from wyniki import database
    from wyniki.database import series as series_db
    from wyniki.database.series_host import set_series_host

    database.init_db()
    north = series_db.create_series("North Tour", slug="north-tour")
    south = series_db.create_series("South Tour", slug="south-tour")
    set_series_host(north, HOST)
    set_series_host(south, OTHER_HOST)

    north_tid = database.insert_tournament("North Open", "2026-06-01", "2026-06-02", active=True)
    south_tid = database.insert_tournament("South Open", "2026-06-03", "2026-06-04", active=True)
    lone_tid = database.insert_tournament("Lone Open", "2026-05-01", "2026-05-02", active=True)
    shared_tid = database.insert_tournament("Shared Open", "2026-07-01", "2026-07-02", active=True)
    series_db.attach_tournament(north, north_tid)
    series_db.attach_tournament(south, south_tid)
    series_db.attach_tournament(north, shared_tid)
    series_db.attach_tournament(south, shared_tid)

    database.create_tournament_courts(north_tid, 1)
    database.create_tournament_courts(south_tid, 1)
    database.create_tournament_courts(lone_tid, 1)
    database.create_tournament_courts(shared_tid, 1)

    from app import create_app

    app = create_app()
    app.config["TESTING"] = True
    client = app.test_client()
    yield {
        "client": client,
        "north": north,
        "south": south,
        "north_tid": north_tid,
        "south_tid": south_tid,
        "lone_tid": lone_tid,
        "shared_tid": shared_tid,
        "north_court": f"t{north_tid}-1",
        "south_court": f"t{south_tid}-1",
        "lone_court": f"t{lone_tid}-1",
        "shared_court": f"t{shared_tid}-1",
    }
    settings.vapid_public_key = ""
    settings.vapid_private_key = ""


def _subscribe(client, endpoint, host=None, **extra):
    payload = {
        "endpoint": endpoint,
        "keys": {"p256dh": "p", "auth": "a"},
        "players": [PLAYER],
        "preferences": PREFS,
        **extra,
    }
    headers = {"Host": host} if host else {}
    response = client.post("/api/push/subscribe", json=payload, headers=headers)
    assert response.status_code == 200, response.get_data(as_text=True)
    return response


def _series_of(endpoint):
    from wyniki.database.connection import db_conn

    with db_conn() as conn:
        row = conn.execute("SELECT series_id FROM push_subscriptions WHERE endpoint = ?", (endpoint,)).fetchone()
    return None if row is None else row[0]


def _told(monkeypatch):
    from wyniki.services import web_push

    reached: list[str] = []
    monkeypatch.setattr(web_push, "_send_one", lambda sub, body: reached.append(sub["endpoint"]) or 201)
    return reached


def _seed(world):
    client = world["client"]
    _subscribe(client, MAIN)
    _subscribe(client, NORTH, HOST)
    _subscribe(client, SOUTH, OTHER_HOST)


def _fixture(tournament_id, when: datetime):
    from wyniki import database
    from wyniki.services.schedule_forecast import VENUE_TZ

    local = when.astimezone(VENUE_TZ)
    database.upsert_tournament_schedule_entries(tournament_id, [{
        "day_date": local.strftime("%Y-%m-%d"),
        "scheduled_time": local.strftime("%H:%M"),
        "court_id": f"t{tournament_id}-1",
        "court_label": "1",
        "player1_name": PLAYER,
        "player2_name": "Ben South",
        "phase": "Grupowa",
        "status": "planned",
    }])
    return database.fetch_tournament_schedule(tournament_id)[0]


def test_subscribe_takes_the_series_from_the_host_and_ignores_the_body(world):
    client = world["client"]
    _subscribe(client, MAIN, series_id=world["south"])
    _subscribe(client, NORTH, HOST, series_id=world["south"])
    assert _series_of(MAIN) is None
    assert _series_of(NORTH) == world["north"]

    _subscribe(client, NORTH, HOST, court_id=world["north_court"])
    assert _series_of(NORTH) == world["north"]


def test_a_series_host_refuses_a_court_from_another_tournament(world):
    client = world["client"]
    refused = client.post(
        "/api/push/subscribe",
        json={
            "endpoint": NORTH,
            "keys": {"p256dh": "p", "auth": "a"},
            "court_id": world["south_court"],
        },
        headers={"Host": HOST},
    )
    assert refused.status_code == 400
    lone = client.post(
        "/api/push/subscribe",
        json={
            "endpoint": NORTH,
            "keys": {"p256dh": "p", "auth": "a"},
            "court_id": world["lone_court"],
        },
        headers={"Host": HOST},
    )
    assert lone.status_code == 400
    ok = client.post(
        "/api/push/subscribe",
        json={
            "endpoint": NORTH,
            "keys": {"p256dh": "p", "auth": "a"},
            "court_id": world["north_court"],
        },
        headers={"Host": HOST},
    )
    assert ok.status_code == 200


def test_unsubscribe_on_a_series_host_works_as_today(world):
    from wyniki.database import push_subscriptions

    _subscribe(world["client"], NORTH, HOST)
    body = world["client"].post(
        "/api/push/unsubscribe",
        json={"endpoint": NORTH},
        headers={"Host": HOST},
    ).get_json()
    assert body["removed"] is True
    assert push_subscriptions.count_subscriptions() == 0


def test_match_start_tells_only_the_series_of_that_court(world, monkeypatch):
    from wyniki.services import web_push

    _seed(world)
    reached = _told(monkeypatch)

    web_push.notify_match_started(world["north_court"], "1", PLAYER, "Dan North")
    assert set(reached) == {MAIN, NORTH}

    reached.clear()
    web_push.notify_match_started(world["south_court"], "1", PLAYER, "Ben South")
    assert set(reached) == {MAIN, SOUTH}

    reached.clear()
    web_push.notify_match_started(world["lone_court"], "1", PLAYER, "Cara Lone")
    assert set(reached) == {MAIN}

    reached.clear()
    web_push.notify_match_started(world["shared_court"], "1", PLAYER, "Eve Shared")
    assert set(reached) == {MAIN, NORTH, SOUTH}

    reached.clear()
    web_push.notify_match_started("no-such-court", "1", PLAYER, "Ghost")
    assert set(reached) == {MAIN}


def _plan_entry(tournament_id):
    return {
        "tournament_id": tournament_id,
        "player1_name": PLAYER,
        "player2_name": "Ben South",
        "court_label": "1",
        "day_date": "2026-06-01",
        "scheduled_time": "09:00",
        "status": "planned",
    }


def test_plan_and_fixture_change_follow_the_same_series_rule(world, monkeypatch):
    from wyniki.services import schedule_notifications

    _seed(world)
    reached = _told(monkeypatch)

    schedule_notifications.notify_plan_published([_plan_entry(world["north_tid"])])
    assert set(reached) == {MAIN, NORTH}

    reached.clear()
    before = _plan_entry(world["south_tid"])
    after = dict(before, court_label="2")
    schedule_notifications.notify_fixture_changed(before, after)
    assert set(reached) == {MAIN, SOUTH}

    reached.clear()
    schedule_notifications.notify_plan_published([_plan_entry(world["lone_tid"])])
    assert set(reached) == {MAIN}

    reached.clear()
    schedule_notifications.notify_plan_published([_plan_entry(world["shared_tid"])])
    assert set(reached) == {MAIN, NORTH, SOUTH}

    reached.clear()
    unknown = dict(_plan_entry(world["north_tid"]))
    unknown.pop("tournament_id")
    schedule_notifications.notify_plan_published([unknown])
    assert set(reached) == {MAIN}


def test_attach_and_detach_between_two_sends(world, monkeypatch):
    from wyniki.database import series as series_db
    from wyniki.services import schedule_notifications

    _seed(world)
    reached = _told(monkeypatch)
    entry = _plan_entry(world["lone_tid"])

    schedule_notifications.notify_plan_published([entry])
    assert set(reached) == {MAIN}

    series_db.attach_tournament(world["north"], world["lone_tid"])
    reached.clear()
    schedule_notifications.notify_plan_published([entry])
    assert set(reached) == {MAIN, NORTH}

    series_db.detach_tournament(world["north"], world["lone_tid"])
    reached.clear()
    schedule_notifications.notify_plan_published([entry])
    assert set(reached) == {MAIN}


def test_reminders_delay_and_earlier_stay_inside_the_series(world, monkeypatch):
    from wyniki.services import match_reminders

    _seed(world)
    reached = _told(monkeypatch)

    now = datetime(2026, 10, 3, 9, 0, tzinfo=UTC)
    north_fixture = _fixture(world["north_tid"], now + timedelta(minutes=20))
    first = match_reminders.run_pass(now=now)
    second = match_reminders.run_pass(now=now)
    assert first["reminders"] == 2
    assert set(reached) == {MAIN, NORTH}
    assert second["reminders"] == 0, "the delivery log still fires once for main and series together"
    assert north_fixture["tournament_id"] == world["north_tid"]

    # Far enough that the north fixture has left the overdue window.
    south_now = datetime(2026, 10, 3, 12, 0, tzinfo=UTC)
    _fixture(world["south_tid"], south_now + timedelta(minutes=20))
    reached.clear()
    south_pass = match_reminders.run_pass(now=south_now)
    assert south_pass["reminders"] == 2
    assert set(reached) == {MAIN, SOUTH}

    monkeypatch.setattr(match_reminders, "fixture_shift", lambda fixture, now, cache=None: 30)
    delay_now = datetime(2026, 10, 3, 15, 0, tzinfo=UTC)
    delay_fixture = _fixture(world["lone_tid"], delay_now + timedelta(minutes=20))
    reached.clear()
    delayed = match_reminders.run_pass(now=delay_now)
    assert delayed["delays"] == 1
    assert MAIN in reached
    assert NORTH not in reached and SOUTH not in reached
    assert delay_fixture["tournament_id"] == world["lone_tid"]

    monkeypatch.setattr(match_reminders, "fixture_shift", lambda fixture, now, cache=None: -30)
    earlier_now = datetime(2026, 10, 3, 18, 0, tzinfo=UTC)
    _fixture(world["shared_tid"], earlier_now + timedelta(minutes=50))
    reached.clear()
    earlier = match_reminders.run_pass(now=earlier_now)
    assert earlier["earlier"] == 3
    assert set(reached) == {MAIN, NORTH, SOUTH}


def test_deleting_a_series_drops_its_subscriptions_and_tells_them_nothing(world, monkeypatch):
    from wyniki.database import push_subscriptions
    from wyniki.services import web_push

    _seed(world)
    deleted = world["client"].delete(f"/admin/api/series/{world['north']}")
    assert deleted.status_code == 200
    assert _series_of(NORTH) is None
    assert push_subscriptions.count_subscriptions() == 2

    reached = _told(monkeypatch)
    web_push.notify_match_started(world["north_court"], "1", PLAYER, "Dan North")
    assert set(reached) == {MAIN}


def test_every_payload_carries_a_title(world, monkeypatch):
    import json

    from wyniki.services import schedule_notifications, web_push

    _subscribe(world["client"], MAIN)
    titles = []

    def capture(sub, body):
        titles.append(json.loads(body).get("title"))
        return 201

    monkeypatch.setattr(web_push, "_send_one", capture)
    web_push.notify_match_started(world["north_court"], "1", PLAYER, "Dan North")
    schedule_notifications.notify_plan_published([_plan_entry(world["north_tid"])])
    assert titles and all(titles)


def test_existing_rows_after_the_migration_still_hear_every_tournament(tmp_path, monkeypatch):
    from wyniki.database.migrations import MIGRATIONS, migrate

    path = tmp_path / "before-series-push.sqlite3"
    connection = sqlite3.connect(str(path))
    try:
        migrate(connection, tuple(step for step in MIGRATIONS if step.number < 22))
        connection.execute(
            """
            INSERT INTO push_subscriptions (endpoint, p256dh, auth, lang, notify_match_start)
            VALUES (?, 'p', 'a', 'pl', 1)
            """,
            (MAIN,),
        )
        connection.commit()
        assert "series_id" not in {row[1] for row in connection.execute("PRAGMA table_info(push_subscriptions)")}
        ran = migrate(connection)
        assert ran == ["add_push_subscription_series", "published_rankings", "ranking_rules"]
        row = connection.execute("SELECT series_id FROM push_subscriptions WHERE endpoint = ?", (MAIN,)).fetchone()
        assert row == (None,)
    finally:
        connection.close()

    monkeypatch.setenv("DATABASE_PATH", str(path))
    from wyniki.config import settings

    settings.database_path = str(path)
    settings.vapid_public_key = "test-public-key"
    settings.vapid_private_key = "test-private-key"
    from wyniki import database
    from wyniki.services import web_push

    database.init_db()
    north_tid = database.insert_tournament("North Open", "2026-06-01", "2026-06-02", active=True)
    database.create_tournament_courts(north_tid, 1)
    reached = _told(monkeypatch)
    web_push.notify_match_started(f"t{north_tid}-1", "1", PLAYER, "Dan North")
    assert reached == [MAIN]
    settings.vapid_public_key = ""
    settings.vapid_private_key = ""
