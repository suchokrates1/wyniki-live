"""Admin restriction of a global player's birth date, photo, country and public profile."""
from __future__ import annotations

import json
import os
import secrets

import pytest
from werkzeug.security import generate_password_hash

BIRTH = "1987-03-19"
COUNTRY = "QZ"
PARTNER_COUNTRY = "PL"
SHARED = "pw-" + secrets.token_urlsafe(12)
OFFICE = "pw-" + secrets.token_urlsafe(12)
ORGANIZER = "pw-" + secrets.token_urlsafe(12)


def _client(app):
    return app.test_client()


def _seed(app, *, first="Iga", last="Testowa", country=COUNTRY, birth=BIRTH, partner=False):
    from wyniki import database
    from wyniki.db_models import GlobalPlayer, db

    tournament_id = database.insert_tournament(
        "Puchar Testowy", "2026-05-01", "2026-05-02", active=True, country="PL",
        office_password_hash=generate_password_hash(OFFICE),
    )
    entry_id = database.insert_player(
        tournament_id, f"{first} {last}", "B2", country, first_name=first, last_name=last, gender="K",
    )
    partner_id = None
    if partner:
        partner_id = database.insert_player(
            tournament_id, "Ewa Partnerska", "B2", PARTNER_COUNTRY,
            first_name="Ewa", last_name="Partnerska", gender="K",
        )
    entry = next(row for row in database.fetch_players(tournament_id) if row["id"] == entry_id)
    gp_id = entry["global_player_id"]
    with app.app_context():
        gp = db.session.get(GlobalPlayer, gp_id)
        gp.birth_date = birth
        gp.photo_url = f"/data/photos/{gp_id}.jpg"
        gp.country = country
        db.session.commit()
    photos = os.path.join(os.path.dirname(app.config.get("DATABASE") or ""), "photos")
    from wyniki.config import settings

    photos = os.path.join(os.path.dirname(settings.database_path), "photos")
    os.makedirs(photos, exist_ok=True)
    photo_path = os.path.join(photos, f"{gp_id}.jpg")
    with open(photo_path, "wb") as handle:
        handle.write(b"jpeg-bytes")
    return {
        "client": _client(app),
        "tournament_id": tournament_id,
        "entry_id": entry_id,
        "partner_id": partner_id,
        "gp_id": gp_id,
        "photo_path": photo_path,
        "name": f"{first} {last}",
    }


def _restrict(client, gp_id, **flags):
    return client.put(f"/admin/api/global-players/{gp_id}/restrictions", json=flags)


def _dump(payload) -> str:
    return json.dumps(payload, ensure_ascii=False)


@pytest.fixture()
def seeded(full_app_with_temp_db):
    return _seed(full_app_with_temp_db)


def test_each_flag_alone_clears_only_that_field(full_app_with_temp_db):
    from wyniki.db_models import GlobalPlayer, db

    for flag in ("birth_date", "photo", "country", "profile_hidden"):
        seeded = _seed(full_app_with_temp_db, last=f"Flaga{flag}")
        response = _restrict(seeded["client"], seeded["gp_id"], **{flag: True})
        assert response.status_code == 200, response.get_json()
        with full_app_with_temp_db.app_context():
            gp = db.session.get(GlobalPlayer, seeded["gp_id"])
            if flag == "birth_date":
                assert not gp.birth_date
                assert gp.photo_url
                assert gp.country == COUNTRY
            elif flag == "photo":
                assert not gp.photo_url
                assert gp.birth_date == BIRTH
                assert not os.path.exists(seeded["photo_path"])
            elif flag == "country":
                assert not (gp.country or "").strip()
                assert gp.birth_date == BIRTH
            else:
                assert gp.birth_date == BIRTH
                assert gp.country == COUNTRY
        if flag == "profile_hidden":
            assert seeded["client"].get(f"/api/players/{seeded['gp_id']}/profile?global=1").status_code == 404
            assert seeded["client"].get(f"/api/players/{seeded['entry_id']}/profile").status_code == 404
        else:
            profile = seeded["client"].get(f"/api/players/{seeded['gp_id']}/profile?global=1")
            assert profile.status_code == 200
            body = profile.get_json()["player"]
            assert body["full_name"] == seeded["name"]
            if flag == "birth_date":
                assert not body["birth_date"] and body["age"] is None
            if flag == "photo":
                assert not body["photo_url"]
            if flag == "country":
                assert not body["country"]


def test_all_flags_together_are_idempotent_and_unset_does_not_restore(seeded):
    client, gp_id = seeded["client"], seeded["gp_id"]
    first = _restrict(client, gp_id, birth_date=True, photo=True, country=True, profile_hidden=True)
    assert first.status_code == 200
    second = _restrict(client, gp_id, birth_date=True, photo=True, country=True, profile_hidden=True)
    assert second.status_code == 200
    cleared = _restrict(client, gp_id, birth_date=False, photo=False, country=False, profile_hidden=False)
    assert cleared.status_code == 200
    state = client.get(f"/admin/api/global-players/{gp_id}/restrictions").get_json()
    assert state["flags"] == {"birth_date": False, "photo": False, "country": False, "profile_hidden": False}
    assert state["has_birth_date"] is False
    assert state["has_photo"] is False
    assert state["country_set"] is False
    admin = client.get(f"/admin/api/global-players/{gp_id}").get_json()
    assert admin["full_name"] == seeded["name"]
    assert not admin["birth_date"]
    assert not admin["photo_url"]
    assert not admin["country"]
    shown = client.get(f"/api/players/{gp_id}/profile?global=1")
    assert shown.status_code == 200
    assert shown.get_json()["player"]["full_name"] == seeded["name"]


def test_validation_and_missing_player(seeded):
    client, gp_id = seeded["client"], seeded["gp_id"]
    assert client.get("/admin/api/global-players/99999/restrictions").status_code == 404
    assert _restrict(client, 99999, birth_date=True).status_code == 404
    assert client.put(f"/admin/api/global-players/{gp_id}/restrictions", json={"birth_date": "yes"}).status_code == 400
    assert client.put(f"/admin/api/global-players/{gp_id}/restrictions", json={"birth_date": 1}).status_code == 400
    assert client.put(f"/admin/api/global-players/{gp_id}/restrictions", json={"unknown": True}).status_code == 400
    omitted = client.put(f"/admin/api/global-players/{gp_id}/restrictions", json={"photo": True})
    assert omitted.status_code == 200
    flags = omitted.get_json()["flags"]
    assert flags["photo"] is True
    assert flags["birth_date"] is False


def _organizer(client):
    """Admin headers, the headers of a new series owner, and the series id."""
    admin = client.post("/admin/api/auth", json={"password": SHARED}).get_json()["token"]
    admin_headers = {"Authorization": f"Bearer {admin}"}
    series_id = client.post("/admin/api/series", json={"name": "Seria Test", "slug": "seria-test"}, headers=admin_headers).get_json()["id"]
    invited = client.post(
        f"/admin/api/series/{series_id}/members", json={"email": "org@example.org", "role": "owner"}, headers=admin_headers,
    ).get_json()
    token = invited["invite_url"].split("token=")[1]
    organizer = client.post(f"/organizer/api/invite/{token}", json={"password": ORGANIZER}).get_json()["token"]
    org_headers = {"Authorization": f"Bearer {organizer}"}
    return admin_headers, org_headers, series_id


def test_auth_refuses_anonymous_office_and_organizer(full_app_with_temp_db, monkeypatch):
    from wyniki.config import settings
    from wyniki.services import admin_mails

    seeded = _seed(full_app_with_temp_db)
    monkeypatch.setattr(settings, "admin_password", SHARED)
    monkeypatch.setattr(admin_mails, "_send_email", lambda *args, **kwargs: True)
    full_app_with_temp_db.config["TESTING"] = False
    client = full_app_with_temp_db.test_client()
    path = f"/admin/api/global-players/{seeded['gp_id']}/restrictions"
    assert client.get(path).status_code == 401
    assert client.put(path, json={"photo": True}).status_code == 401

    office = client.post("/api/office/1/auth", json={"password": OFFICE}).get_json()["token"]
    office_headers = {"Authorization": f"Bearer {office}"}
    assert client.get(path, headers=office_headers).status_code == 401
    assert client.put(path, json={"photo": True}, headers=office_headers).status_code == 401

    admin_headers, org_headers, _ = _organizer(client)
    assert client.get(path, headers=org_headers).status_code == 401
    assert client.put(path, json={"photo": True}, headers=org_headers).status_code == 401
    assert client.get(path, headers=admin_headers).status_code == 200


def test_write_paths_cannot_restore_restricted_fields(full_app_with_temp_db):
    from wyniki import database

    seeded = _seed(full_app_with_temp_db, partner=True)
    client, gp_id, tid = seeded["client"], seeded["gp_id"], seeded["tournament_id"]
    assert _restrict(client, gp_id, birth_date=True, photo=True, country=True).status_code == 200

    edit = client.put(f"/admin/api/global-players/{gp_id}", json={"birth_date": BIRTH, "country": COUNTRY, "last_name": "Testowa"})
    assert edit.status_code == 409
    assert "ogranicz" in edit.get_json()["error"].lower()

    from io import BytesIO

    photo = client.post(
        f"/admin/api/global-players/{gp_id}/photo",
        data={"photo": (BytesIO(b"not-an-image"), "x.jpg")},
        content_type="multipart/form-data",
    )
    assert photo.status_code == 409

    office = client.post("/api/office/1/auth", json={"password": OFFICE}).get_json()["token"]
    headers = {"Authorization": f"Bearer {office}"}
    client.post(
        "/api/office/1/players",
        json={"first_name": "Iga", "last_name": "Testowa", "country": COUNTRY, "category": "B2"},
        headers=headers,
    )
    client.put(
        f"/admin/api/tournaments/{tid}/players/{seeded['entry_id']}",
        json={"first_name": "Iga", "last_name": "Testowa", "country": COUNTRY, "category": "B2"},
    )
    client.post(
        f"/admin/api/tournaments/{tid}/players/bulk",
        json={"players": [{"first_name": "Iga", "last_name": "Testowa", "country": COUNTRY, "category": "B2"}]},
    )
    parsed = client.post(
        f"/admin/api/tournaments/{tid}/players/parse-import",
        json={"text": f"Iga Testowa B2 {COUNTRY}"},
    )
    assert parsed.status_code == 200
    imported = parsed.get_json()["players"]
    client.post(f"/admin/api/tournaments/{tid}/players/bulk", json={"players": imported})
    other = database.insert_tournament("Drugi Puchar", "2026-06-01", "2026-06-02", active=True)
    client.post(f"/admin/api/global-players/tournaments/{other}/add-global", json={"global_player_id": gp_id})
    client.post("/admin/api/global-players/migrate")
    database.update_player(
        seeded["entry_id"], "Iga Testowa", "B2", COUNTRY,
        first_name="Iga", last_name="Testowa", tournament_id=tid,
    )
    from wyniki.db_models import db
    from wyniki.services.player_registry import create_tournament_player
    from wyniki.services.tournament_entries import update_global_player

    with full_app_with_temp_db.app_context():
        create_tournament_player(
            db.session, other, first_name="Iga", last_name="Testowa", country=COUNTRY, category="B2",
        )
        db.session.commit()
        body, status = update_global_player(gp_id, {"country": COUNTRY, "birth_date": BIRTH})
        assert status == 409
        assert "ogranicz" in body["error"].lower()

    from wyniki.database.series_records import queue_player_review

    queue_player_review(gp_id, {"id": 1, "email": "org@example.org"}, {"birth_date": BIRTH, "country": COUNTRY}, {"category": "B2"})
    reviews = client.get("/admin/api/player-reviews").get_json()
    if reviews:
        client.post(f"/admin/api/player-reviews/{reviews[0]['id']}/revert")
        client.post(f"/admin/api/player-reviews/{reviews[0]['id']}/accept")

    from wyniki.db_models import GlobalPlayer, Player, db

    with full_app_with_temp_db.app_context():
        gp = db.session.get(GlobalPlayer, gp_id)
        assert not gp.birth_date
        assert not gp.photo_url
        assert not (gp.country or "").strip()
        for row in db.session.query(Player).filter_by(global_player_id=gp_id):
            assert not (row.country or "").strip()
        partner = db.session.get(Player, seeded["partner_id"])
        assert partner.country == PARTNER_COUNTRY


def test_same_name_and_doubles_partner_stay_untouched(full_app_with_temp_db):
    from wyniki.db_models import GlobalPlayer, db

    first = _seed(full_app_with_temp_db, first="Jan", last="Jednakowy", country="QZ", birth="1981-01-01")
    with full_app_with_temp_db.app_context():
        twin = GlobalPlayer(first_name="Jan", last_name="Jednakowy", country="XY", birth_date="1992-02-02")
        db.session.add(twin)
        db.session.commit()
        twin_id = twin.id
    partnered = _seed(full_app_with_temp_db, first="Ola", last="Debel", partner=True)
    assert _restrict(first["client"], first["gp_id"], birth_date=True, country=True, photo=True).status_code == 200
    with full_app_with_temp_db.app_context():
        other = db.session.get(GlobalPlayer, twin_id)
        assert other.birth_date == "1992-02-02"
        assert other.country == "XY"
        partner = db.session.get(GlobalPlayer, next(
            row["global_player_id"] for row in __import__("wyniki.database", fromlist=["fetch_players"]).fetch_players(partnered["tournament_id"])
            if row["id"] == partnered["partner_id"]
        ))
        assert partner.country == PARTNER_COUNTRY


def test_public_office_and_umpire_reads_hide_unique_values_but_keep_the_name(full_app_with_temp_db):
    seeded = _seed(full_app_with_temp_db, partner=True)
    client, tid = seeded["client"], seeded["tournament_id"]
    assert _restrict(client, seeded["gp_id"], birth_date=True, photo=True, country=True).status_code == 200
    office = client.post("/api/office/1/auth", json={"password": OFFICE}).get_json()["token"]
    headers = {"Authorization": f"Bearer {office}"}
    paths = [
        client.get("/api/players/all").get_json(),
        client.get("/api/players/active").get_json(),
        client.get(f"/api/tournament/{tid}/players").get_json(),
        client.get(f"/api/tournament/{tid}/bracket").get_json(),
        client.get(f"/api/tournament/{tid}/schedule").get_json(),
        client.get("/api/snapshot").get_json(),
        client.get("/api/office/1/planning", headers=headers).get_json(),
        client.get("/api/office/1/teams", headers=headers).get_json(),
        client.get(f"/api/tournament/{tid}/placings").get_json(),
        client.get("/api/players", query_string={"court_id": "x"}).get_json(),
        client.get(f"/admin/api/tournaments/{tid}/players").get_json(),
    ]
    blob = _dump(paths)
    assert BIRTH not in blob
    assert f"/data/photos/{seeded['gp_id']}.jpg" not in blob
    assert COUNTRY not in blob
    assert "Testowa" in blob
    assert PARTNER_COUNTRY in blob


def test_db_failure_rolls_back_and_keeps_the_photo(seeded, monkeypatch):
    def boom(*_args, **_kwargs):
        raise RuntimeError("simulated failure")

    from wyniki.database import player_restrictions as store

    monkeypatch.setattr(store, "apply_stored_flags", boom)
    response = _restrict(seeded["client"], seeded["gp_id"], photo=True, birth_date=True)
    assert response.status_code == 500
    assert os.path.exists(seeded["photo_path"])
    state = seeded["client"].get(f"/admin/api/global-players/{seeded['gp_id']}/restrictions").get_json()
    assert state["flags"]["photo"] is False
    admin = seeded["client"].get(f"/admin/api/global-players/{seeded['gp_id']}").get_json()
    assert admin["birth_date"] == BIRTH
    assert admin["photo_url"]


def test_hidden_profile_is_404_for_every_id_and_admin_still_sees_the_player(seeded):
    client = seeded["client"]
    assert _restrict(client, seeded["gp_id"], profile_hidden=True).status_code == 200
    assert client.get(f"/api/players/{seeded['gp_id']}/profile?global=1").status_code == 404
    assert client.get(f"/api/players/{seeded['entry_id']}/profile").status_code == 404
    admin = client.get(f"/admin/api/global-players/{seeded['gp_id']}").get_json()
    assert admin["full_name"] == seeded["name"]
    assert admin["birth_date"] == BIRTH
    listed = client.get("/api/players/all").get_json()
    row = next(item for item in listed if item["global_player_id"] == seeded["gp_id"])
    assert row["name"] == seeded["name"]
    assert row["profile_hidden"] is True
    directory = client.get(f"/api/tournament/{seeded['tournament_id']}/players").get_json()["players"]
    assert directory[seeded["name"]]["profile_hidden"] is True


def test_audit_log_records_flags_and_not_removed_values(seeded):
    from wyniki.database.series_records import recent_changes

    assert _restrict(seeded["client"], seeded["gp_id"], birth_date=True, country=True).status_code == 200
    rows = [row for row in recent_changes() if row["action"] == "admin.player_restrictions"]
    assert len(rows) == 1
    detail = rows[0]["detail"]
    assert detail["player_id"] == seeded["gp_id"]
    assert detail["flags"]["birth_date"] is True
    blob = json.dumps(detail)
    assert BIRTH not in blob
    assert COUNTRY not in blob


def test_review_snapshots_lose_restricted_values(seeded):
    from wyniki.database.series_records import get_player_review, queue_player_review

    queue_player_review(
        seeded["gp_id"], {"id": 1, "email": "org@example.org"},
        {"birth_date": BIRTH, "country": COUNTRY}, {"birth_date": "1999-01-01", "country": "ZZ"},
    )
    assert _restrict(seeded["client"], seeded["gp_id"], birth_date=True, country=True).status_code == 200
    review = get_player_review(1)
    assert "birth_date" not in review["before"]
    assert "country" not in review["after"]


def test_reapply_script_is_idempotent(seeded):
    from wyniki.services.player_restrictions import reapply_all

    assert _restrict(seeded["client"], seeded["gp_id"], country=True).status_code == 200
    first = reapply_all(dry_run=True)
    assert first["ids"] == [seeded["gp_id"]]
    second = reapply_all(dry_run=False)
    assert second["count"] == 1
    assert COUNTRY not in json.dumps(second)


def test_organizer_can_still_edit_a_restricted_player(full_app_with_temp_db, monkeypatch):
    """The organizer form always sends the country. The rest of the edit is saved, the country is not."""
    from wyniki.config import settings
    from wyniki.services import admin_mails

    seeded = _seed(full_app_with_temp_db)
    monkeypatch.setattr(settings, "admin_password", SHARED)
    monkeypatch.setattr(admin_mails, "_send_email", lambda *args, **kwargs: True)
    full_app_with_temp_db.config["TESTING"] = False
    client = full_app_with_temp_db.test_client()
    admin_headers, org_headers, _ = _organizer(client)
    gp_id = seeded["gp_id"]
    done = client.put(
        f"/admin/api/global-players/{gp_id}/restrictions", json={"birth_date": True, "country": True}, headers=admin_headers,
    )
    assert done.status_code == 200
    for country in ("", COUNTRY):
        body = {"first_name": "Iga", "last_name": f"Nowa{len(country)}", "country": country, "gender": "K", "category": "B2"}
        saved = client.put(f"/organizer/api/players/{gp_id}", json=body, headers=org_headers)
        assert saved.status_code == 200, saved.get_json()
        assert saved.get_json()["last_name"] == body["last_name"]
        assert saved.get_json()["country"] == ""
    only = client.put(f"/organizer/api/players/{gp_id}", json={"country": COUNTRY}, headers=org_headers)
    assert only.status_code == 200
    assert only.get_json()["country"] == ""


def test_a_refused_admin_edit_changes_nothing_and_an_empty_field_is_accepted(seeded):
    client, gp_id = seeded["client"], seeded["gp_id"]
    _restrict(client, gp_id, birth_date=True, country=True)
    path = f"/admin/api/global-players/{gp_id}"
    refused = client.put(path, json={"last_name": "Zmieniona", "country": COUNTRY})
    assert refused.status_code == 409
    assert client.get(path).get_json()["last_name"] == "Testowa"
    saved = client.put(path, json={"last_name": "Zmieniona", "country": "", "birth_date": ""})
    assert saved.status_code == 200
    assert client.get(path).get_json()["last_name"] == "Zmieniona"
