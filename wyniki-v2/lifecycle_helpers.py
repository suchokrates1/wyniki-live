import json
import pytest
from werkzeug.security import generate_password_hash


def _public_result(database, tournament_id, player_a, player_b, ended, kort_id="court"):
    sets = json.dumps([
        {"set_number": 1, "player1_games": 4, "player2_games": 1},
        {"set_number": 2, "player1_games": 4, "player2_games": 2},
    ])
    with database.db_conn() as conn:
        conn.execute(
            """
            INSERT INTO matches (
                court_id, player1_name, player2_name, status, tournament_id, phase,
                finish_reason, winner_name, sets_history, player1_sets, player2_sets,
                created_at, updated_at, finished_at, duration_seconds
            ) VALUES (?, ?, ?, 'finished', ?, 'Grupowa', 'normal', ?, ?, 2, 0, ?, ?, ?, 1200)
            """,
            (kort_id, player_a, player_b, tournament_id, player_a, sets, ended, ended, ended),
        )
        conn.commit()


@pytest.fixture()
def app_with_temp_db(tmp_path, monkeypatch):
    db_path = tmp_path / "wyniki.sqlite3"
    monkeypatch.setenv("DATABASE_PATH", str(db_path))

    from wyniki.config import settings

    settings.database_path = str(db_path)

    from flask import Flask
    from wyniki import database
    from wyniki.api import admin
    from wyniki.api.admin_tournaments import blueprint as tournaments_blueprint

    database.init_db()

    app = Flask(__name__)
    app.config["TESTING"] = True
    app.register_blueprint(admin.blueprint)
    app.register_blueprint(tournaments_blueprint)
    return app


@pytest.fixture()
def umpire_app_with_temp_db(tmp_path, monkeypatch):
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


def _count_table(database, table_name: str, where_clause: str = "", params=()):
    with database.db_conn() as conn:
        cursor = conn.cursor()
        cursor.execute(f"SELECT COUNT(*) AS count FROM {table_name} {where_clause}", params)
        return cursor.fetchone()["count"]


def _planner_cup(database, name, password, *, players=6, courts=2, start="2026-07-18", end="2026-07-19"):
    tournament_id = database.insert_tournament(
        name, start, end, active=True, office_password_hash=generate_password_hash(password),
    )
    database.create_tournament_courts(tournament_id, courts)
    ids = [
        database.insert_player(tournament_id, f"P{i}", "B2", "PL", first_name="P", last_name=str(i), gender="M")
        for i in range(1, players + 1)
    ]
    database.save_bracket_groups(
        tournament_id,
        [{"name": "B2 Mężczyźni — Grupa A", "play_format": "round_robin", "players": ids}],
    )
    return tournament_id


def _office_headers(client, password):
    auth = client.post("/api/office/1/auth", json={"password": password})
    assert auth.status_code == 200
    return {"Authorization": f"Bearer {auth.get_json()['token']}"}
