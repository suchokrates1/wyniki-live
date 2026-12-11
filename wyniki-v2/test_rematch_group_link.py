"""Correcting a rematch links the plan row of that group, not another group with the same label."""
import pytest


@pytest.fixture()
def app(tmp_path, monkeypatch):
    db_path = tmp_path / "wyniki.sqlite3"
    monkeypatch.setenv("DATABASE_PATH", str(db_path))
    from wyniki.config import settings

    settings.database_path = str(db_path)
    from flask import Flask
    from wyniki import database
    from wyniki.db_models import db

    database.init_db()
    app = Flask(__name__)
    app.config["TESTING"] = True
    app.config["SQLALCHEMY_DATABASE_URI"] = f"sqlite:///{db_path}"
    app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
    db.init_app(app)
    return app


def test_a_rematch_correction_uses_the_match_group(app):
    from wyniki import database
    from wyniki.db_models import Match, MatchHistory, db
    from wyniki.services.office_workflow import _update_office_match
    from wyniki.services.phase_codes import GROUP_REMATCH_PHASE

    tournament_id = database.insert_tournament("Rematch Cup", "2026-06-01", "2026-06-02", active=True)
    ada = database.insert_player(tournament_id, "Ada Test", "B1", "PL", first_name="Ada", last_name="Test")
    bea = database.insert_player(tournament_id, "Bea Test", "B1", "PL", first_name="Bea", last_name="Test")
    database.save_bracket_groups(tournament_id, [
        {"name": "B1 — Grupa A", "players": [ada, bea]},
        {"name": "B1 — Grupa B", "players": [ada, bea]},
    ])
    groups = {group["name"]: int(group["id"]) for group in database.fetch_bracket_groups(tournament_id)}
    with database.db_conn() as conn:
        for name in ("B1 — Grupa A", "B1 — Grupa B"):
            conn.execute(
                "INSERT INTO tournament_schedule (tournament_id, day_date, phase, player1_name, player2_name, "
                "bracket_group_id, source_type) VALUES (?, '2026-06-02', ?, 'Ada Test', 'Bea Test', ?, 'group_rematch')",
                (tournament_id, GROUP_REMATCH_PHASE, groups[name]),
            )
        conn.commit()

    with app.app_context():
        match = Match(
            court_id="t1-1",
            player1_name="Ada Test",
            player2_name="Bea Test",
            status="finished",
            tournament_id=tournament_id,
            bracket_group_id=groups["B1 — Grupa B"],
            phase=GROUP_REMATCH_PHASE,
            player1_sets=2,
            player2_sets=0,
            sets_history="[]",
        )
        history = MatchHistory(
            kort_id="office",
            ended_ts="2026-06-02T12:00:00",
            duration_seconds=0,
            player_a="Ada Test",
            player_b="Bea Test",
            phase=GROUP_REMATCH_PHASE,
            tournament_id=tournament_id,
            finish_reason="normal",
            winner_name="Ada Test",
        )
        db.session.add(match)
        db.session.flush()
        history.match_id = match.id
        db.session.add(history)
        db.session.commit()
        history_id = history.id
        _update_office_match(tournament_id, history_id, {
            "source": "history",
            "sets": [{"player1_games": 6, "player2_games": 0}, {"player1_games": 6, "player2_games": 0}],
        })

    with database.db_conn() as conn:
        rows = conn.execute(
            "SELECT bracket_group_id, match_id FROM tournament_schedule WHERE tournament_id = ? ORDER BY id",
            (tournament_id,),
        ).fetchall()
    linked = {int(row["bracket_group_id"]): row["match_id"] for row in rows}
    assert linked[groups["B1 — Grupa A"]] is None
    assert linked[groups["B1 — Grupa B"]] is not None
