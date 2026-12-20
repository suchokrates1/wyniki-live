from werkzeug.security import generate_password_hash


def test_office_slot_auth_returns_token_and_dashboard(full_app_with_temp_db):
    from wyniki import database

    newer_id = database.insert_tournament(
        "Office New",
        "2026-06-10",
        "2026-06-12",
        active=True,
        office_password_hash=generate_password_hash("sekret"),
    )
    database.insert_tournament(
        "Office Old",
        "2026-05-10",
        "2026-05-12",
        active=True,
        office_password_hash=generate_password_hash("inne"),
    )

    client = full_app_with_temp_db.test_client()
    auth_response = client.post("/api/office/1/auth", json={"password": "sekret"})

    assert auth_response.status_code == 200
    auth_payload = auth_response.get_json()
    assert auth_payload["slot"] == 1
    assert auth_payload["tournament"]["id"] == newer_id
    assert auth_payload["token"]

    dashboard_response = client.get(
        "/api/office/1/dashboard",
        headers={"Authorization": f"Bearer {auth_payload['token']}"},
    )
    assert dashboard_response.status_code == 200
    dashboard_payload = dashboard_response.get_json()
    assert dashboard_payload["tournament"]["id"] == newer_id


def test_office_slot_meta_includes_simulation_after_active_tournaments(full_app_with_temp_db):
    from wyniki import database

    with database.db_conn() as conn:
        conn.execute("UPDATE tournaments SET active = 0, is_simulation = 0")
        conn.commit()

    active_id = database.insert_tournament(
        "Office Active",
        "2026-06-10",
        "2026-06-12",
        active=True,
        office_password_hash=generate_password_hash("aktywny"),
    )
    simulation_id = database.insert_tournament(
        "Symulacja 3 MP — etap 2",
        "2026-06-10",
        "2026-06-12",
        active=False,
        is_simulation=True,
        office_password_hash=generate_password_hash("test"),
    )

    client = full_app_with_temp_db.test_client()
    active_meta = client.get("/api/office/1/meta")
    simulation_meta = client.get("/api/office/2/meta")

    assert active_meta.status_code == 200
    assert active_meta.get_json()["tournament"]["id"] == active_id
    assert active_meta.get_json()["tournament"]["active"] is True
    assert active_meta.get_json()["tournament"]["is_simulation"] is False

    assert simulation_meta.status_code == 200
    simulation_payload = simulation_meta.get_json()
    assert simulation_payload["tournament"]["id"] == simulation_id
    assert simulation_payload["tournament"]["active"] is False
    assert simulation_payload["tournament"]["is_simulation"] is True

    auth_response = client.post("/api/office/2/auth", json={"password": "test"})
    assert auth_response.status_code == 200
    assert auth_response.get_json()["tournament"]["id"] == simulation_id


def test_office_lists_tournaments_and_a_session_survives_a_slot_shift(full_app_with_temp_db):
    from wyniki import database

    later = database.insert_tournament("Later Cup", "2026-08-10", "2026-08-11", active=True,
                                       office_password_hash=generate_password_hash("later"))
    client = full_app_with_temp_db.test_client()
    listed = client.get("/api/office/tournaments").get_json()["tournaments"]
    slot = next(item["slot"] for item in listed if item["id"] == later)
    token = client.post(f"/api/office/{slot}/auth", json={"password": "later"}).get_json()["token"]
    headers = {"Authorization": f"Bearer {token}"}

    # a newer tournament takes the slot; the session follows its tournament to the new slot
    database.insert_tournament("Newer Cup", "2026-09-01", "2026-09-02", active=True,
                               office_password_hash=generate_password_hash("newer"))
    listed = client.get("/api/office/tournaments").get_json()["tournaments"]
    new_slot = next(item["slot"] for item in listed if item["id"] == later)
    assert new_slot != slot
    assert client.get(f"/api/office/{new_slot}/dashboard", headers=headers).status_code == 200
    assert client.get(f"/api/office/{slot}/dashboard", headers=headers).status_code == 403
    session = client.post(f"/api/office/{new_slot}/session", headers=headers)
    assert session.status_code == 200
    assert f"office_stream_{new_slot}" in session.headers.get("Set-Cookie", "")
