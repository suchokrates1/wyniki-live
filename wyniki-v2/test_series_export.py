"""A series download: own tournaments only, allowed columns, public scores, access walls."""
from __future__ import annotations

import csv
import io
import json
import re
import secrets
import sqlite3
import zipfile

import pytest

PASSWORD = secrets.token_urlsafe(12)
LEAKS = {
    "birth": "1877-03-19",
    "photo": "LEAKPHOTOURL",
    "email": "leak-account@example.org",
    "phone": "LEAKPHONE000",
    "account": "LEAKACCOUNTHASH",
    "pin": "LEAKPIN99",
    "umpire": "LEAKUMPIRENAME",
    "device": "LEAKDEVICEID",
    "ip": "203.0.113.77",
    "client": "LEAKCLIENTINFO",
    "country_ip": "LEAKCLIENTCOUNTRY",
    "push": "https://push.example/LEAKPUSH",
    "note": "LEAKINTERNALNOTE",
    "notes": "LEAKPLAYERNOTE",
    "class": "LEAKCLASSHISTORY",
    "review": "LEAKREVIEWTEXT",
    "audit": "LEAKAUDITDETAIL",
    "report": "leak-report@example.org",
}


@pytest.fixture()
def app(tmp_path, monkeypatch):
    db_path = tmp_path / "export.sqlite3"
    monkeypatch.setenv("DATABASE_PATH", str(db_path))
    from wyniki.config import settings

    settings.database_path = str(db_path)
    from wyniki import database

    database.init_db()
    from wyniki.services import organizer_auth

    organizer_auth.reset_throttle()
    from app import create_app

    application = create_app()
    application.config["TESTING"] = True
    return application


@pytest.fixture()
def client(app):
    return app.test_client()


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


def _token_from(invite_url):
    return re.search(r"token=([^&]+)", invite_url).group(1)


def _series(client, name, slug, email):
    created = client.post("/admin/api/series", json={"name": name, "slug": slug})
    assert created.status_code == 201
    series_id = created.get_json()["id"]
    invited = client.post(
        f"/admin/api/series/{series_id}/members",
        json={"email": email, "name": "Org", "role": "owner"},
    )
    assert invited.status_code == 201
    client.post(f"/organizer/api/invite/{_token_from(invited.get_json()['invite_url'])}", json={"password": PASSWORD})
    session = client.post("/organizer/api/auth", json={"email": email, "password": PASSWORD}).get_json()["token"]
    return series_id, invited.get_json()["account"]["id"], session


def _tournament(name, **extra):
    from wyniki import database

    return int(database.insert_tournament(name, extra.pop("start", "2026-07-01"), extra.pop("end", "2026-07-02"), **extra))


def _player(tournament_id, first, last, **extra):
    from wyniki import database

    return int(database.insert_player(
        tournament_id, f"{first} {last}", extra.get("category", "B1"), extra.get("country", "PL"),
        first_name=first, last_name=last, gender=extra.get("gender", "K"),
    ))


def _unpack(response):
    assert response.status_code == 200, response.get_data(as_text=True)
    assert response.headers["Cache-Control"] == "no-store"
    assert "zip" in (response.mimetype or "")
    archive = zipfile.ZipFile(io.BytesIO(response.data))
    names = set(archive.namelist())
    assert names == {"series.json", "tournaments.csv", "players.csv", "matches.csv", "placings.csv", "README.txt"}
    files = {name: archive.read(name) for name in names}
    payload = json.loads(files["series.json"].decode("utf-8"))
    tables = {}
    for name in ("tournaments.csv", "players.csv", "matches.csv", "placings.csv"):
        raw = files[name]
        assert raw.startswith(b"\xef\xbb\xbf")
        text = raw.decode("utf-8-sig")
        assert "\r\n" in text
        tables[name] = list(csv.DictReader(io.StringIO(text)))
    return payload, tables, files


def _match(conn, tournament_id, left, right, **extra):
    sets = extra.get("sets", [
        {"set_number": 1, "player1_games": 6, "player2_games": 4},
        {"set_number": 2, "player1_games": 6, "player2_games": 3},
    ])
    cursor = conn.execute(
        """
        INSERT INTO matches (
            court_id, player1_name, player2_name, status, tournament_id, bracket_group_id, phase,
            finish_reason, winner_name, sets_history, player1_sets, player2_sets,
            created_at, updated_at, started_at, finished_at,
            entrant1_id, entrant2_id, winner_entrant_id, client_ip, client_info
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            extra.get("court", "1"), left["name"], right["name"], extra.get("status", "finished"),
            tournament_id, extra.get("group_id"), extra.get("phase", "Grupowa"),
            extra.get("reason", "normal"), extra.get("winner", left["name"]),
            json.dumps(sets) if sets is not None else None,
            extra.get("sets_a", 2), extra.get("sets_b", 0),
            extra.get("when", "2026-07-01T10:00:00+00:00"), extra.get("when", "2026-07-01T11:00:00+00:00"),
            extra.get("when", "2026-07-01T10:00:00+00:00"), extra.get("ended", "2026-07-01T11:00:00+00:00"),
            left["id"], right["id"], extra.get("winner_id", left["id"]),
            extra.get("ip"), extra.get("client"),
        ),
    )
    return int(cursor.lastrowid)


def test_each_export_holds_exactly_the_tournaments_of_that_series(client):
    from wyniki import database

    north, _, north_token = _series(client, "North Tour", "north-tour", "north@example.org")
    south, _, _ = _series(client, "South Tour", "south-tour", "south@example.org")
    shared = _tournament("Shared Open", city="Riga", country="LV", is_public=True)
    only_north = _tournament("North Only", city="Tallinn", country="EE", is_public=False)
    only_south = _tournament("South Only", city="Vilnius", country="LT")
    neither = _tournament("Loose Cup", city="Oslo", country="NO")
    demo = _tournament("North Demo", city="Riga", country="LV", is_simulation=True)
    client.put(f"/admin/api/series/{north}/tournaments/{shared}", json={"tier": "100"})
    client.put(f"/admin/api/series/{north}/tournaments/{only_north}", json={"tier": "50"})
    client.put(f"/admin/api/series/{north}/tournaments/{demo}", json={"tier": ""})
    client.put(f"/admin/api/series/{south}/tournaments/{shared}", json={"tier": "200"})
    client.put(f"/admin/api/series/{south}/tournaments/{only_south}", json={"tier": "25"})
    _player(shared, "Ada", "North")
    _player(only_north, "Hidden", "Player")
    _player(neither, "Loose", "One")
    _player(demo, "Demo", "Player")

    north_zip = _unpack(client.get(f"/admin/api/series/{north}/export"))
    south_zip = _unpack(client.get(f"/organizer/api/series/{south}/export", headers=_auth(
        client.post("/organizer/api/auth", json={"email": "south@example.org", "password": PASSWORD}).get_json()["token"]
    )))
    north_ids = {int(row["tournament_id"]) for row in north_zip[1]["tournaments.csv"]}
    south_ids = {int(row["tournament_id"]) for row in south_zip[1]["tournaments.csv"]}
    assert north_ids == {shared, only_north, demo}
    assert south_ids == {shared, only_south}
    assert neither not in north_ids | south_ids
    hidden = next(row for row in north_zip[1]["tournaments.csv"] if int(row["tournament_id"]) == only_north)
    assert hidden["is_public"] == "0"
    demo_row = next(row for row in north_zip[1]["tournaments.csv"] if int(row["tournament_id"]) == demo)
    assert demo_row["is_public"] == "0"
    assert north_zip[0]["series"]["slug"] == "north-tour"
    assert north_zip[0]["format_version"] == 1
    assert north_zip[0]["exported_at"].endswith("Z")
    org = _unpack(client.get(f"/organizer/api/series/{north}/export", headers=_auth(north_token)))
    assert {int(row["tournament_id"]) for row in org[1]["tournaments.csv"]} == {shared, only_north, demo}
    del database


def test_the_access_matrix(client, app, monkeypatch):
    from wyniki.config import settings

    north, north_account, north_token = _series(client, "North Tour", "north-tour", "north@example.org")
    south, _, south_token = _series(client, "South Tour", "south-tour", "south@example.org")
    cup = _tournament("North Cup")
    client.put(f"/admin/api/series/{north}/tournaments/{cup}", json={"tier": ""})
    local = client.post(
        f"/admin/api/series/{north}/members",
        json={"email": "local@example.org", "role": "local", "tournament_ids": [cup]},
    ).get_json()
    client.post(f"/organizer/api/invite/{_token_from(local['invite_url'])}", json={"password": PASSWORD})
    local_token = client.post("/organizer/api/auth", json={"email": "local@example.org", "password": PASSWORD}).get_json()["token"]

    assert client.get(f"/organizer/api/series/{north}/export").status_code == 401
    assert client.get(f"/organizer/api/series/{north}/export", headers=_auth(north_token)).status_code == 200
    local_denied = client.get(f"/organizer/api/series/{north}/export", headers=_auth(local_token))
    assert local_denied.status_code == 403
    other = client.get(f"/organizer/api/series/{south}/export", headers=_auth(north_token))
    other_list = client.get(f"/organizer/api/series/{south}/tournaments", headers=_auth(north_token))
    assert other.status_code == other_list.status_code == 403
    assert other.get_json() == other_list.get_json()

    client.patch(f"/admin/api/series/{north}", json={"valid_until": "2020-01-01"})
    expired = client.get(f"/organizer/api/series/{north}/export", headers=_auth(north_token))
    assert expired.status_code == 200

    monkeypatch.setattr(settings, "admin_password", "pw-" + secrets.token_urlsafe(8))
    app.config["TESTING"] = False
    assert client.get(f"/admin/api/series/{north}/export").status_code == 401
    admin = client.post("/admin/api/auth", json={"email": "", "password": settings.admin_password}).get_json()["token"]
    assert client.get(f"/admin/api/series/{north}/export", headers=_auth(admin)).status_code == 200
    del north_account, south_token


def test_left_out_fields_never_appear_in_the_zip(client):
    from wyniki import database
    from wyniki.database.player_restrictions import commit_restriction_change

    series_id, account_id, _ = _series(client, "North Tour", "north-tour", LEAKS["email"])
    tid = _tournament("Leak Cup", city="Riga", country="LV")
    client.put(f"/admin/api/series/{series_id}/tournaments/{tid}", json={"tier": "50"})
    entry = _player(tid, "Iga", "Secret", country="QZ")
    row = next(item for item in database.fetch_players(tid) if item["id"] == entry)
    gp_id = row["global_player_id"]
    with database.db_conn() as conn:
        conn.execute(
            "UPDATE global_players SET birth_date = ?, photo_url = ?, country = ?, notes = ? WHERE id = ?",
            (LEAKS["birth"], LEAKS["photo"], "QZ", LEAKS["notes"], gp_id),
        )
        conn.execute(
            "UPDATE accounts SET email = ?, password_hash = ? WHERE id = ?",
            (LEAKS["email"], LEAKS["account"], account_id),
        )
        conn.execute("UPDATE tournaments SET report_email = ? WHERE id = ?", (LEAKS["report"], tid))
        conn.execute("INSERT INTO courts (kort_id, name, pin, tournament_id, active) VALUES ('c-leak', '1', ?, ?, 1)",
                     (LEAKS["pin"], tid))
        conn.execute(
            """INSERT INTO matches (court_id, player1_name, player2_name, status, tournament_id, phase,
               finish_reason, winner_name, sets_history, created_at, updated_at, client_ip, client_info,
               client_user_agent, client_country)
               VALUES ('c-leak', 'Iga Secret', 'Ewa Other', 'finished', ?, 'Grupowa', 'normal', 'Iga Secret', '[]',
                       '2026-07-01T10:00:00', '2026-07-01T11:00:00', ?, ?, ?, ?)""",
            (tid, LEAKS["ip"], LEAKS["client"], LEAKS["device"], LEAKS["country_ip"]),
        )
        conn.execute(
            """INSERT INTO tournament_schedule (tournament_id, day_date, player1_name, player2_name, notes_internal)
               VALUES (?, '2026-07-01', 'Iga Secret', 'Ewa Other', ?)""",
            (tid, LEAKS["note"]),
        )
        conn.execute(
            "INSERT INTO umpire_devices (android_id, sticker, model) VALUES (?, ?, 'Tablet')",
            (LEAKS["device"], LEAKS["umpire"]),
        )
        conn.execute(
            "INSERT INTO push_subscriptions (endpoint, p256dh, auth) VALUES (?, 'p256', 'auth')",
            (LEAKS["push"],),
        )
        conn.execute(
            "INSERT INTO panic_recipients (name, chat_id, enabled) VALUES ('Desk', ?, 1)",
            (LEAKS["phone"],),
        )
        conn.execute(
            """INSERT INTO player_classifications
               (global_player_id, classification, source, note) VALUES (?, 'B1', 'manual', ?)""",
            (gp_id, LEAKS["class"]),
        )
        conn.execute(
            """INSERT INTO classification_reviews
               (tournament_id, global_player_id, decision, classification) VALUES (?, ?, 'skip', ?)""",
            (tid, gp_id, LEAKS["class"]),
        )
        conn.execute(
            """INSERT INTO player_reviews
               (global_player_id, account_id, account_email, before, after, status, created_at)
               VALUES (?, ?, ?, '{}', ?, 'pending', '2026-07-01T10:00:00')""",
            (gp_id, account_id, LEAKS["email"], LEAKS["review"]),
        )
        conn.execute(
            """INSERT INTO audit_log (account_id, account_email, tournament_id, action, detail, created_at)
               VALUES (?, ?, ?, 'note', ?, '2026-07-01T10:00:00')""",
            (account_id, LEAKS["email"], tid, LEAKS["audit"]),
        )
        conn.commit()
    commit_restriction_change(gp_id, {"birth_date": True, "photo": True, "country": True, "profile_hidden": False})
    payload, tables, files = _unpack(client.get(f"/admin/api/series/{series_id}/export"))
    blob = b"".join(files.values())
    for value in LEAKS.values():
        assert value.encode("utf-8") not in blob
        assert value not in json.dumps(payload)
    player = tables["players.csv"][0]
    assert player["first_name"] == "Iga" and player["last_name"] == "Secret"
    assert player["country"] == ""
    assert "birth" not in player and "email" not in "".join(player.keys())


def test_each_kind_of_match_appears_once_and_csv_agrees_with_json(client):
    from wyniki import database

    series_id, _, _ = _series(client, "North Tour", "north-tour", "north@example.org")
    tid = _tournament("Match Cup")
    client.put(f"/admin/api/series/{series_id}/tournaments/{tid}", json={"tier": ""})
    ada = {"id": _player(tid, "Ada", "Nowak"), "name": "Ada Nowak"}
    ewa = {"id": _player(tid, "Ewa", "Lis"), "name": "Ewa Lis"}
    ola = {"id": _player(tid, "Ola", "Kot"), "name": "Ola Kot"}
    iza = {"id": _player(tid, "Iza", "Bak"), "name": "Iza Bak"}
    database.save_bracket_groups(tid, [{"name": "B1 — Grupa A", "players": [ada["id"], ewa["id"], ola["id"]]}])
    group_id = database.fetch_bracket_groups(tid)[0]["id"]
    doubles = database.insert_tournament_category(tid, label="B1 Double", is_doubles=True)
    team = database.insert_tournament_team(tid, doubles["id"], ada["id"], ewa["id"])
    other_team = database.insert_tournament_team(tid, doubles["id"], ola["id"], iza["id"])
    database.save_bracket_knockout(tid, [
        {"phase": "B1 — Finał", "position": 1, "player1_name": "Ada Nowak", "player2_name": "",
         "entrant1_id": ada["id"], "winner_name": "Ada Nowak", "winner_entrant_id": ada["id"]},
        {"phase": "B1 — Ćwierćfinał", "position": 1, "player1_name": "Ada Nowak", "player2_name": "Ola Kot",
         "entrant1_id": ada["id"], "entrant2_id": ola["id"], "winner_name": "Ada Nowak",
         "winner_entrant_id": ada["id"], "score_summary": "6:3  6:2"},
    ])
    with database.db_conn() as conn:
        court = _match(conn, tid, ada, ewa, group_id=group_id, court="court-1")
        typed = _match(conn, tid, ewa, ola, group_id=group_id, court="", phase="Grupowa")
        walk = _match(conn, tid, ada, ola, group_id=group_id, reason="walkover", sets=[], sets_a=0, sets_b=0, winner=ada["name"], winner_id=ada["id"])
        retired = _match(conn, tid, ola, iza, reason="retirement", winner=ola["name"], winner_id=ola["id"], phase="B1 — Półfinał",
                         sets=[{"set_number": 1, "player1_games": 4, "player2_games": 2}])
        tie = _match(conn, tid, ada, iza, phase="B1 — Finał",
                     sets=[{"set_number": 1, "player1_games": 7, "player2_games": 6, "tiebreak_loser_points": 5}])
        doubles_match = _match(
            conn, tid,
            {"id": team["id"], "name": team["display_name"]},
            {"id": other_team["id"], "name": other_team["display_name"]},
            phase="B1 Double — Finał",
        )
        conn.commit()

    payload, tables, _ = _unpack(client.get(f"/admin/api/series/{series_id}/export"))
    json_matches = payload["tournaments"][0]["matches"]
    csv_matches = tables["matches.csv"]
    ids = [row["match_id"] for row in json_matches if row["match_id"] != ""]
    assert len(ids) == len(set(ids))
    by_id = {int(row["match_id"]): row for row in json_matches if row["match_id"] != ""}
    assert by_id[court]["winner_name"] == "Ada Nowak" and "6:4" in by_id[court]["sets_text"]
    assert by_id[typed]["winner_name"] == "Ewa Lis"
    assert by_id[walk]["ended"] == "walkover" and by_id[walk]["winner_name"] == "Ada Nowak"
    assert by_id[retired]["ended"] == "retirement"
    assert "(5)" in by_id[tie]["sets_text"]
    assert by_id[doubles_match]["side_a_name"] == team["display_name"]
    byes = [row for row in json_matches if row["ended"] == "bye"]
    assert len(byes) == 1 and byes[0]["winner_name"] == "Ada Nowak"
    typed_ko = [row for row in json_matches if row["phase"] == "B1 — Ćwierćfinał" and row["match_id"] == ""]
    assert len(typed_ko) == 1 and typed_ko[0]["winner_name"] == "Ada Nowak"
    csv_ids = [row["match_id"] for row in csv_matches]
    json_ids = [str(row["match_id"]) for row in json_matches]
    assert csv_ids == json_ids
    for csv_row, json_row in zip(csv_matches, json_matches, strict=True):
        assert csv_row["winner_name"] == json_row["winner_name"]
        assert csv_row["ended"] == json_row["ended"]
        assert csv_row["sets"] == (json_row.get("sets_text") or "")
    players = tables["players.csv"]
    ada_row = next(row for row in players if row["first_name"] == "Ada")
    assert ada_row["team_id"] == str(team["id"])
    assert ada_row["partner_entry_id"] == str(ewa["id"])


def test_formula_protection_and_awkward_names(client):
    series_id, _, _ = _series(client, "North Tour", "north-tour", "north@example.org")
    tid = _tournament('Cup, "North"')
    client.put(f"/admin/api/series/{series_id}/tournaments/{tid}", json={"tier": ""})
    _player(tid, "=HACK", 'Nowak, "Jr"')
    _player(tid, "Živilė", "Šarapova")
    _player(tid, "Line\nBreak", "Name")
    payload, tables, files = _unpack(client.get(f"/admin/api/series/{series_id}/export"))
    names = [row["first_name"] for row in tables["players.csv"]]
    assert "'=HACK" in names
    assert any(row["first_name"] == "=HACK" for row in payload["tournaments"][0]["players"])
    assert any("Živilė" == row["first_name"] for row in payload["tournaments"][0]["players"])
    csv_text = files["players.csv"].decode("utf-8-sig")
    assert '"Nowak, ""Jr"""' in csv_text or "Nowak, \"Jr\"" in csv_text
    tour = tables["tournaments.csv"][0]
    assert tour["name"] == 'Cup, "North"'


def test_an_empty_series_gives_headers_only(client):
    series_id, _, token = _series(client, "North Tour", "north-tour", "north@example.org")
    payload, tables, files = _unpack(client.get(f"/organizer/api/series/{series_id}/export", headers=_auth(token)))
    assert payload["tournaments"] == []
    assert tables["tournaments.csv"] == []
    assert tables["players.csv"] == []
    assert tables["matches.csv"] == []
    assert tables["placings.csv"] == []
    assert files["tournaments.csv"].decode("utf-8-sig").startswith("tournament_id,")
    assert "Left out" in files["README.txt"].decode("utf-8")


def test_query_count_does_not_grow_with_matches(client, monkeypatch):
    from wyniki import database

    series_id, _, _ = _series(client, "North Tour", "north-tour", "north@example.org")
    tid = _tournament("Count Cup")
    client.put(f"/admin/api/series/{series_id}/tournaments/{tid}", json={"tier": ""})
    left = {"id": _player(tid, "Ada", "Nowak"), "name": "Ada Nowak"}
    right = {"id": _player(tid, "Ewa", "Lis"), "name": "Ewa Lis"}

    def count_for(n):
        with database.db_conn() as conn:
            conn.execute("DELETE FROM matches WHERE tournament_id = ?", (tid,))
            for index in range(n):
                _match(conn, tid, left, right, when=f"2026-07-01T10:{index:02d}:00+00:00")
            conn.commit()
        seen = {"n": 0}
        real = sqlite3.connect

        def wrapped(*args, **kwargs):
            conn = real(*args, **kwargs)
            conn.set_trace_callback(lambda _sql: seen.__setitem__("n", seen["n"] + 1))
            return conn

        monkeypatch.setattr(sqlite3, "connect", wrapped)
        from wyniki.services.series_export import build_export

        build_export(series_id)
        monkeypatch.setattr(sqlite3, "connect", real)
        return seen["n"]

    few, many = count_for(2), count_for(12)
    assert few == many
    assert few > 0


def test_placings_follow_the_public_resolver(client):
    from wyniki.database import final_placings as bands

    series_id, _, _ = _series(client, "North Tour", "north-tour", "north@example.org")
    internal = _tournament("Place Cup")
    external = _tournament("Band Cup")
    client.put(f"/admin/api/series/{series_id}/tournaments/{internal}", json={"tier": ""})
    client.put(f"/admin/api/series/{series_id}/tournaments/{external}", json={"tier": ""})
    ada = {"id": _player(internal, "Ada", "Nowak"), "name": "Ada Nowak"}
    ewa = {"id": _player(internal, "Ewa", "Lis"), "name": "Ewa Lis"}
    from wyniki import database

    database.save_bracket_knockout(internal, [
        {"phase": "B1 — Finał", "position": 1, "player1_name": ada["name"], "player2_name": ewa["name"],
         "winner_name": ada["name"], "score_summary": "6:3  6:2"},
    ])
    iga = _player(external, "Iga", "Secret")
    bands.set_external(external, True)
    bands.save(external, [{"player_id": iga, "band": "W"}])
    payload, tables, _ = _unpack(client.get(f"/admin/api/series/{series_id}/export"))
    by_tour = {int(row["tournament_id"]): row for row in tables["placings.csv"]}
    internal_rows = [row for row in tables["placings.csv"] if int(row["tournament_id"]) == internal]
    places = {row["name"]: row["place"] for row in internal_rows}
    assert places["Ada Nowak"] == "1"
    assert places["Ewa Lis"] == "2"
    assert by_tour[external]["place"] == "W"
    json_places = {
        item["name"]: str(item["place"])
        for tournament in payload["tournaments"]
        for item in tournament["placings"]
    }
    assert json_places["Ada Nowak"] == "1"
    assert json_places["Iga Secret"] == "W"
