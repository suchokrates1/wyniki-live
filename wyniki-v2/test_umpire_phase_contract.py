"""A tablet match stores its phase as columns, and the reply still carries the phase string."""
import pytest

from court_auth import court_headers


@pytest.fixture()
def umpire_app(tmp_path, monkeypatch):
    db_path = tmp_path / "wyniki-umpire.sqlite3"
    monkeypatch.setenv("DATABASE_PATH", str(db_path))
    from wyniki.config import settings

    settings.database_path = str(db_path)
    from flask import Flask
    from wyniki import database
    from wyniki.db_models import db
    from wyniki.api.umpire_api import blueprint as umpire_blueprint

    database.init_db()
    app = Flask(__name__)
    app.config["TESTING"] = True
    app.config["SQLALCHEMY_DATABASE_URI"] = f"sqlite:///{db_path}"
    app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
    db.init_app(app)
    app.register_blueprint(umpire_blueprint)
    return app


@pytest.mark.parametrize(
    ("phase", "stage", "draw", "round_code"),
    [
        ("Grupowa", "group", "main", None),
        ("B1 — Półfinał", "knockout", "main", "SF"),
        ("Pucharowa", "knockout", "main", None),
    ],
)
def test_tablet_accept_codes_the_phase_and_returns_the_string(umpire_app, phase, stage, draw, round_code):
    from wyniki import database

    tournament_id = database.insert_tournament("Phase Cup", "2026-05-25", "2026-05-26", active=True)
    database.create_tournament_courts(tournament_id, 1)
    with database.db_conn() as conn:
        cursor = conn.execute(
            "INSERT INTO tournament_schedule (tournament_id, day_date, phase, player1_name, player2_name) "
            "VALUES (?, '2026-05-25', ?, 'Ada Test', 'Bea Test')",
            (tournament_id, phase),
        )
        schedule_id = cursor.lastrowid
        conn.commit()

    response = umpire_app.test_client().post("/api/matches", json={
        "client_match_uuid": f"phase-{phase}",
        "court_id": f"t{tournament_id}-1",
        "player1_name": "Ada Test",
        "player2_name": "Bea Test",
        "status": "in_progress",
        "schedule_id": schedule_id,
        "score": {"sets_history": []},
    }, headers=court_headers(f"t{tournament_id}-1"))

    assert response.status_code == 201
    body = response.get_json()
    assert body["phase"] == phase
    with database.db_conn() as conn:
        row = conn.execute(
            "SELECT stage, draw, round, phase, phase_coded FROM matches WHERE id = ?",
            (body["id"],),
        ).fetchone()
    assert row["phase"] == phase
    assert row["phase_coded"] == phase
    assert (row["stage"], row["draw"], row["round"]) == (stage, draw, round_code)
