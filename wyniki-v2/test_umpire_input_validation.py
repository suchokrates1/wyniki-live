"""Bad umpire input answers 400 and leaves the database and live courts unchanged."""
from __future__ import annotations

import json
from copy import deepcopy

import pytest

from court_auth import admin_headers, court_headers
from wyniki.services.court_manager import COURTS, STATE_LOCK

LONG = "x" * 4000
HUGE = 10**40
NAN = float("nan")
ZERO = {
    "player1_sets": 0, "player2_sets": 0, "player1_games": 0, "player2_games": 0,
    "player1_points": 0, "player2_points": 0, "sets_history": [],
}
WRONG = {
    "object": {"nested": True},
    "list": [1],
    "boolean": True,
    "long_string": LONG,
    "negative": -3,
    "nan": NAN,
    "huge": HUGE,
    "empty_string": "",
    "null": None,
}


@pytest.fixture()
def umpire_env(full_app_with_temp_db):
    from wyniki import database
    from wyniki.database.umpire_devices import remember_umpire_device

    app = full_app_with_temp_db
    with app.app_context():
        tournament_id = database.insert_tournament("Input Cup", "2026-11-11", "2026-11-12", active=True)
        court_id, _other = database.create_tournament_courts(tournament_id, 2)
        remember_umpire_device(android_id="tablet-1", model="Probe", manufacturer="Test", device="Probe")
    client = app.test_client()
    created = client.post("/api/matches", json={
        "court_id": court_id, "player1_name": "Side A", "player2_name": "Side B",
        "client_match_uuid": "input-1", "score": ZERO, "status": "in_progress",
    }, headers=court_headers(court_id))
    assert created.status_code == 201, created.get_data(as_text=True)
    return {
        "app": app,
        "client": client,
        "court_id": court_id,
        "match_id": created.get_json()["id"],
        "admin": admin_headers(),
        "token": court_headers(court_id),
    }


def _db_snapshot():
    from wyniki.database import db_conn

    with db_conn() as conn:
        tables = [row[0] for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
        )]
        dump = {}
        for table in tables:
            rows = conn.execute(f"SELECT * FROM {table}").fetchall()
            dump[table] = [tuple(row) for row in rows]
        return dump


def _courts_snapshot():
    with STATE_LOCK:
        return deepcopy(COURTS)


def _send(client, method, path, payload, headers=None, raw=False):
    fn = getattr(client, method)
    if payload is _NO_BODY:
        return fn(path, headers=headers)
    if raw:
        return fn(path, data=payload, headers={**(headers or {}), "Content-Type": "application/json"})
    return fn(path, json=payload, headers=headers)


_NO_BODY = object()


def _routes(env):
    court = env["court_id"]
    match_id = env["match_id"]
    admin = env["admin"]
    return [
        ("post", "/api/matches", None, {
            "court_id": court, "player1_name": "Side A", "player2_name": "Side B", "score": dict(ZERO),
        }, ["court_id", "player1_name", "player2_name", "score", "status", "schedule_id", "match_config"]),
        ("put", f"/api/matches/{match_id}", None, {"score": dict(ZERO)}, ["score", "status", "match_config"]),
        ("post", f"/api/matches/{match_id}/finish", None, {}, ["finish_reason", "winner_name", "ended_at"]),
        ("post", "/api/umpire/matches/reconcile", None, {"matches": []}, ["matches"]),
        ("post", "/api/match-statistics", None, {"match_id": match_id, "player1_stats": {}, "player2_stats": {}},
         ["match_id", "player1_stats", "player2_stats", "match_duration_ms", "winner", "stats_mode"]),
        ("post", "/api/match-events", None, {
            "court_id": court, "match_id": match_id, "event_type": "point", "score": dict(ZERO),
            "player1": {"name": "A"}, "player2": {"name": "B"},
        }, ["court_id", "match_id", "score", "player1", "player2"]),
        ("post", "/api/players", None, {
            "kort_id": court, "pin": "0000", "first_name": "Pat", "last_name": "Nowak",
        }, ["kort_id", "pin", "first_name", "last_name"]),
        ("post", f"/api/courts/{court}/authorize", None, {"pin": "0000"}, ["pin"]),
        ("post", "/api/umpire-heartbeat", None, {"court_id": court, "battery_level": 80},
         ["court_id", "battery_level", "is_charging", "snapshot"]),
        ("post", "/api/umpire/commands/missing/ack", None, {"court_id": court}, ["court_id"]),
        ("put", "/admin/api/devices/tablet-1", admin, {"name": "1"}, ["name", "battery_alert_percent", "is_test"]),
        ("get", "/api/courts", None, _NO_BODY, []),
        ("get", f"/api/matches/{match_id}", None, _NO_BODY, []),
        ("get", f"/api/courts/{court}/suggested-match", None, _NO_BODY, []),
        ("get", "/api/players", None, _NO_BODY, []),
        ("get", "/api/umpire/commands", None, _NO_BODY, []),
        ("get", "/admin/api/devices", admin, _NO_BODY, []),
        ("options", "/api/players", None, _NO_BODY, []),
    ]


def _needs_court_token(method, path):
    if path.startswith(("/api/matches", "/api/umpire")):
        return True
    if path in {"/api/match-statistics", "/api/match-events"}:
        return True
    return path == "/api/players" and method == "post"


BODY_SHAPES = [
    ("no_body", _NO_BODY, False),
    ("invalid_json", "{", True),
    ("list", [1, 2], False),
    ("string", "hello", False),
    ("number", 7, False),
]


def _cases(env):
    cases = []
    for method, path, headers, valid, fields in _routes(env):
        if headers is None and _needs_court_token(method, path):
            headers = env["token"]
        if valid is _NO_BODY:
            cases.append((method, path, headers, _NO_BODY, False, "no_body"))
            if "suggested-match" in path:
                cases.append((method, f"{path}?tournament_id={HUGE}", headers, _NO_BODY, False, "query_huge"))
            continue
        for label, payload, raw in BODY_SHAPES:
            cases.append((method, path, headers, payload, raw, label))
        for field in fields:
            missing = deepcopy(valid)
            missing.pop(field, None)
            cases.append((method, path, headers, missing, False, f"missing:{field}"))
            for kind, value in WRONG.items():
                mutated = deepcopy(valid)
                mutated[field] = value
                cases.append((method, path, headers, mutated, False, f"{field}:{kind}"))
        if isinstance(valid, dict) and isinstance(valid.get("score"), dict):
            for kind, value in WRONG.items():
                mutated = deepcopy(valid)
                mutated["score"] = dict(mutated["score"])
                mutated["score"]["player1_sets"] = value
                cases.append((method, path, headers, mutated, False, f"score.player1_sets:{kind}"))
    cases.extend([
        ("get", "/api/matches/999999", None, _NO_BODY, False, "unknown_id"),
        ("put", "/api/matches/999999", None, {"score": ZERO}, False, "unknown_id"),
        ("post", "/api/matches/999999/finish", None, {}, False, "unknown_id"),
        ("post", "/api/match-statistics", None, {"match_id": 999999}, False, "unknown_id"),
        ("post", "/api/courts/no-such-court/authorize", None, {"pin": "0000"}, False, "unknown_id"),
        ("put", "/admin/api/devices/no-such", env["admin"], {"name": "x"}, False, "unknown_id"),
    ])
    return cases


def test_bad_input_never_500_and_failed_writes_leave_state(umpire_env):
    env = umpire_env
    client = env["client"]
    failures = []
    for method, path, headers, payload, raw, label in _cases(env):
        before_db = _db_snapshot()
        before_courts = _courts_snapshot()
        response = _send(client, method, path, payload, headers, raw=raw)
        body = response.get_data(as_text=True)
        if response.status_code >= 500:
            failures.append(f"{response.status_code} {method.upper()} {path} {label} {body[:120]}")
            continue
        if "Traceback" in body or "sqlite" in body.lower() or "OperationalError" in body:
            failures.append(f"leak {method.upper()} {path} {label} {body[:120]}")
        if response.status_code >= 400:
            if _db_snapshot() != before_db:
                failures.append(f"db changed {method.upper()} {path} {label}")
            if _courts_snapshot() != before_courts:
                failures.append(f"courts changed {method.upper()} {path} {label}")
            parsed = response.get_json(silent=True)
            if parsed is None and response.status_code != 415:
                failures.append(f"non-json {response.status_code} {method.upper()} {path} {label}")
            elif isinstance(parsed, dict) and parsed.get("error") in {None, ""} and "ok" not in parsed:
                if response.status_code not in {401, 403, 404}:
                    failures.append(f"no error text {method.upper()} {path} {label} {parsed}")
    assert failures == []


def test_create_list_body_is_400(umpire_env):
    response = umpire_env["client"].post("/api/matches", json=[1, 2])
    assert response.status_code == 400
    assert response.get_json()["error"] == "Invalid payload"


def test_finish_keeps_user_facing_value_error(umpire_env):
    response = umpire_env["client"].post(
        f"/api/matches/{umpire_env['match_id']}/finish",
        json={"finish_reason": "retired-please"},
        headers=umpire_env["token"],
    )
    assert response.status_code == 400
    assert response.get_json()["error"] == "Unsupported finish_reason"


def test_unauthenticated_bad_body_does_not_succeed(full_app_with_temp_db):
    from wyniki import database

    app = full_app_with_temp_db
    with app.app_context():
        tournament_id = database.insert_tournament("Auth Cup", "2026-11-11", "2026-11-12", active=True)
        court_id = database.create_tournament_courts(tournament_id, 1)[0]
    client = app.test_client()
    token = court_headers(court_id)
    created = client.post("/api/matches", headers=token, json={
        "court_id": court_id, "player1_name": "A", "player2_name": "B", "score": ZERO,
    })
    match_id = created.get_json()["id"]
    before = _db_snapshot()
    refused = client.put(f"/api/matches/{match_id}", json=[1, 2])
    assert refused.status_code in {400, 401}
    assert refused.status_code != 200
    assert _db_snapshot() == before
    missing = client.put(f"/api/matches/{match_id}", json={"score": ZERO})
    assert missing.status_code == 401


PWA_CREATE = {
    "court_id": None,
    "player1_name": "Side A",
    "player2_name": "Side B",
    "match_start_time_ms": None,
    "score": {
        "player1_sets": 0, "player2_sets": 0, "player1_games": 0, "player2_games": 0,
        "player1_points": 0, "player2_points": 0, "sets_history": [],
    },
    "serve": "A",
    "player1": {"is_serving": True},
    "player2": {"is_serving": False},
    "status": "not_started",
    "schedule_id": None,
    "client_match_uuid": "pwa-1",
    "finish_reason": "normal",
    "winner_name": None,
    "injured_player_name": None,
    "result_note": None,
    "match_config": {
        "games_per_set": 4, "sets_to_win": 2, "tiebreak_points": 7,
        "super_tiebreak_points": 10, "tiebreak_at_games": 4,
        "no_advantage": False, "tiebreak_only": False, "stats_mode": "ADVANCED",
    },
}


def test_pwa_and_android_payloads_still_store(umpire_env):
    client = umpire_env["client"]
    court = umpire_env["court_id"]
    create = dict(PWA_CREATE)
    create["court_id"] = court
    created = client.post("/api/matches", json=create, headers=umpire_env["token"])
    assert created.status_code == 201
    match_id = created.get_json()["id"]
    updated = client.put(f"/api/matches/{match_id}", json={
        **create, "id": match_id, "status": "in_progress",
        "score": {**ZERO, "player1_points": 1},
    }, headers=umpire_env["token"])
    assert updated.status_code == 200
    event = client.post("/api/match-events", json={
        "court_id": court, "match_id": match_id, "client_match_uuid": "pwa-1",
        "event_type": "point",
        "player1": {"name": "Side A", "full_name": "Side A", "flag": None, "is_serving": True},
        "player2": {"name": "Side B", "full_name": "Side B", "flag": None, "is_serving": False},
        "score": {**ZERO, "player1_points": 1, "is_tiebreak": False, "is_super_tiebreak": False,
                  "match_finished": False, "stats_mode": "ADVANCED"},
        "stats": {
            "player1_aces": 0, "player1_double_faults": 0, "player1_winners": 0,
            "player1_unforced_errors": 0, "player1_first_serve_pct": 0,
            "player2_aces": 0, "player2_double_faults": 0, "player2_winners": 0,
            "player2_unforced_errors": 0, "player2_first_serve_pct": 0,
        },
        "timestamp": 1,
    }, headers=umpire_env["token"])
    assert event.status_code == 200
    finished = client.post(f"/api/matches/{match_id}/finish", json={
        "finish_reason": "normal", "winner_name": None, "injured_player_name": None,
        "result_note": None, "ended_at": None, "duration_seconds": None,
    }, headers=umpire_env["token"])
    assert finished.status_code == 200
    stats = client.post("/api/match-statistics", json={
        "match_id": match_id, "player1_name": "Side A", "player2_name": "Side B",
        "player1_stats": {
            "aces": 0, "double_faults": 0, "winners": 0, "forced_errors": 0,
            "unforced_errors": 0, "first_serves": 0, "first_serves_in": 0,
            "first_serve_percentage": 0.0,
        },
        "player2_stats": {
            "aces": 0, "double_faults": 0, "winners": 0, "forced_errors": 0,
            "unforced_errors": 0, "first_serves": 0, "first_serves_in": 0,
            "first_serve_percentage": 0.0,
        },
        "match_duration_ms": 0, "winner": None, "stats_mode": "ADVANCED",
    }, headers=umpire_env["token"])
    assert stats.status_code == 200
    # Unusual but previously accepted shapes: numbers as strings, extra keys, missing optional.
    loose = client.post("/api/matches", json={
        "court_id": court, "player1_name": "Side C", "player2_name": "Side D",
        "score": {"player1_sets": "0", "sets_history": []},
        "extra_from_old_app": True, "schedule_id": None,
    }, headers=umpire_env["token"])
    assert loose.status_code == 201
    row = client.get(f"/api/matches/{loose.get_json()['id']}", headers=umpire_env["token"]).get_json()
    assert row["player1_name"] == "Side C"
    heartbeat = client.post("/api/umpire-heartbeat", json={"court_id": court, "battery_level": "80"},
                            headers=umpire_env["token"])
    assert heartbeat.status_code == 200
    reconcile = client.post("/api/umpire/matches/reconcile", json={"matches": []}, headers=umpire_env["token"])
    assert reconcile.status_code == 200
    missing_court = client.post("/api/players", json={
        "kort_id": float("inf"), "pin": "0000", "surname": "Nowak", "name": "Pat",
    })
    assert missing_court.status_code == 404
    assert missing_court.get_json()["error"] == "court-not-found"


def _other_court(env):
    from wyniki.database import fetch_courts_for_tournament, get_tournament_id_for_court

    with env["app"].app_context():
        tournament_id = get_tournament_id_for_court(env["court_id"])
        courts = [row["kort_id"] for row in fetch_courts_for_tournament(tournament_id)]
    return next(court for court in courts if court != env["court_id"])


def _match_count():
    from wyniki.database import db_conn

    with db_conn() as conn:
        return conn.execute("SELECT count(*) FROM matches").fetchone()[0]


def test_stale_or_finished_event_ignores_bad_score(umpire_env):
    client = umpire_env["client"]
    home = umpire_env["court_id"]
    other = _other_court(umpire_env)
    other_token = court_headers(other)
    created = client.post("/api/matches", headers=other_token, json={
        "court_id": other, "player1_name": "Side C", "player2_name": "Side D",
        "client_match_uuid": "other-1", "score": ZERO, "status": "in_progress",
    })
    assert created.status_code == 201
    other_match = created.get_json()["id"]
    stale = client.post("/api/match-events", headers=umpire_env["token"], json={
        "court_id": home, "match_id": other_match, "event_type": "point",
        "player1": {"name": "Side C"}, "player2": {"name": "Side D"},
        "score": {**ZERO, "player1_sets": None},
    })
    assert stale.status_code == 200
    assert stale.get_json()["stale_court"] is True

    finished = client.post(f"/api/matches/{umpire_env['match_id']}/finish", json={
        "finish_reason": "normal",
    }, headers=umpire_env["token"])
    assert finished.status_code == 200
    ignored = client.post("/api/match-events", json={
        "court_id": home, "match_id": umpire_env["match_id"], "event_type": "point",
        "player1": {"name": "Side A"}, "player2": {"name": "Side B"},
        "score": {**ZERO, "player1_games": "abc"},
    }, headers=umpire_env["token"])
    assert ignored.status_code == 200
    assert ignored.get_json()["match_finished"] is True

    unnamed = client.post("/api/match-events", json={
        "court_id": home, "match_id": {}, "event_type": "point",
        "player1": {"name": "Side A"}, "player2": {"name": "Side B"},
        "score": dict(ZERO),
    }, headers=umpire_env["token"])
    assert unnamed.status_code == 200
    nested = client.post("/api/match-events", json={
        "court_id": home, "match_id": {"nested": True}, "event_type": "point",
        "player1": {"name": "Side A"}, "player2": {"name": "Side B"},
        "score": dict(ZERO),
    }, headers=umpire_env["token"])
    assert nested.status_code == 400


def test_statistics_lookup_and_stale_run_before_validation(umpire_env):
    client = umpire_env["client"]
    unknown = client.post("/api/match-statistics", json={
        "match_id": 999999, "player1_stats": None, "player2_stats": {},
    })
    assert unknown.status_code == 404
    assert unknown.get_json()["error"] == "Match not found"

    other = _other_court(umpire_env)
    other_token = court_headers(other)
    created = client.post("/api/matches", headers=other_token, json={
        "court_id": other, "player1_name": "Side C", "player2_name": "Side D",
        "client_match_uuid": "other-stats", "score": ZERO, "status": "in_progress",
    })
    match_id = created.get_json()["id"]
    finished = client.post(f"/api/matches/{match_id}/finish", headers=other_token, json={
        "finish_reason": "normal",
    })
    assert finished.status_code == 200
    stale = client.post("/api/match-statistics", headers=umpire_env["token"], json={
        "match_id": match_id, "player1_stats": None, "player2_stats": {},
    })
    assert stale.status_code == 200
    assert stale.get_json()["message"] == "Statistics ignored (stale outbox)"


def test_ack_with_bearer_keeps_200_for_non_object_body(umpire_env):
    client = umpire_env["client"]
    token = umpire_env["token"]
    for body in ([1, 2], "hello", 7):
        response = client.post(
            "/api/umpire/commands/none/ack",
            headers={**token, "Content-Type": "application/json"},
            data=json.dumps(body),
        )
        assert response.status_code == 200, response.get_data(as_text=True)
        assert response.get_json()["ok"] is True


def test_create_keeps_numeric_and_boolean_names_and_stored_history_rows(umpire_env):
    client = umpire_env["client"]
    court = umpire_env["court_id"]
    numbered = client.post("/api/matches", json={
        "court_id": court, "player1_name": 7, "player2_name": True,
        "client_match_uuid": "loose-names", "score": dict(ZERO), "status": "in_progress",
    }, headers=umpire_env["token"])
    assert numbered.status_code == 201
    row = client.get(f"/api/matches/{numbered.get_json()['id']}", headers=umpire_env["token"]).get_json()
    assert row["player1_name"] == "7"
    assert row["player2_name"] == "1"
    infinite = client.post("/api/matches", json={
        "court_id": court, "player1_name": float("inf"), "player2_name": "Side G",
        "client_match_uuid": "inf-name", "score": dict(ZERO), "status": "in_progress",
    }, headers=umpire_env["token"])
    assert infinite.status_code == 201
    assert infinite.get_json()["player1_name"] == "Inf"

    before = _match_count()
    broken = client.post("/api/matches", json={
        "court_id": court, "player1_name": "Side E", "player2_name": "Side F",
        "client_match_uuid": "loose-history",
        "score": {**ZERO, "sets_history": "abc"},
        "status": "in_progress",
    }, headers=umpire_env["token"])
    assert broken.status_code == 500
    assert _match_count() == before + 1
    from wyniki.database import db_conn
    with db_conn() as conn:
        history = conn.execute(
            "SELECT player1_name, player2_name, sets_history FROM matches WHERE client_match_uuid=?",
            ("loose-history",),
        ).fetchone()
    assert history is not None
    assert tuple(history) == ("Side E", "Side F", '"abc"')
