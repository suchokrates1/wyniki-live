"""A shared display name must not pick the other person's row.

Each test calls a read that used to join on the name. Two entrants are shown as
the same name; the entrant id is what selects the row.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import date, timedelta

import pytest

TOURNAMENT = 7
ANNA = "Anna Nowak"
EWA = "Ewa Lis"


@pytest.fixture()
def db_path(tmp_path, monkeypatch):
    path = tmp_path / "name-reads.sqlite3"
    monkeypatch.setenv("DATABASE_PATH", str(path))
    from wyniki.config import settings

    settings.database_path = str(path)
    from wyniki import database

    database.init_db()
    return path


@pytest.fixture()
def conn(db_path):
    connection = sqlite3.connect(str(db_path), isolation_level=None)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute(
        "INSERT INTO tournaments (id, name, start_date, end_date) VALUES (?, 'Cup', '2026-06-01', '2026-06-02')",
        (TOURNAMENT,),
    )
    yield connection
    connection.close()


def _global(conn, gid, first, last):
    conn.execute(
        "INSERT INTO global_players (id, first_name, last_name) VALUES (?, ?, ?)",
        (gid, first, last),
    )


def _person(conn, name, category="B1", gid=None):
    player_id = conn.execute(
        "INSERT INTO players (tournament_id, name, category, global_player_id) VALUES (?, ?, ?, ?)",
        (TOURNAMENT, name, category, gid),
    ).lastrowid
    entrant_id = conn.execute("SELECT id FROM entrants WHERE player_id = ?", (player_id,)).fetchone()[0]
    return player_id, entrant_id


def test_the_phase_is_the_entrants_row_not_the_later_namesake(conn):
    from wyniki.database.bracket_phase import detect_bracket_context

    _, anna = _person(conn, ANNA)
    _, ewa = _person(conn, EWA)
    _, other_anna = _person(conn, ANNA)
    _, other_ewa = _person(conn, EWA)
    conn.execute(
        "INSERT INTO tournament_schedule (tournament_id, day_date, phase, player1_name, player2_name, entrant1_id, entrant2_id) "
        "VALUES (?, '2026-06-01', 'B1 — Finał', ?, ?, ?, ?)",
        (TOURNAMENT, ANNA, EWA, anna, ewa),
    )
    conn.execute(
        "INSERT INTO tournament_schedule (tournament_id, day_date, phase, player1_name, player2_name, entrant1_id, entrant2_id) "
        "VALUES (?, '2026-06-01', 'B2 — Finał', ?, ?, ?, ?)",
        (TOURNAMENT, ANNA, EWA, other_anna, other_ewa),
    )

    found = detect_bracket_context(ANNA, EWA, TOURNAMENT, entrant1_id=anna, entrant2_id=ewa)

    assert found["phase"] == "B1 — Finał"


def test_a_namesake_who_already_played_does_not_block_the_swap(conn):
    from wyniki.database.knockout_correct import swap_knockout_players

    _, anna = _person(conn, ANNA)
    _, ewa = _person(conn, EWA)
    _, other = _person(conn, ANNA)
    _, jan = _person(conn, "Jan Kowalski")
    _, iga = _person(conn, "Iga Berg")

    def slot(phase, p1, p2, e1, e2, winner=None):
        return conn.execute(
            "INSERT INTO bracket_knockout (tournament_id, phase, position, player1_name, player2_name, "
            "entrant1_id, entrant2_id, winner_name) VALUES (?, ?, 1, ?, ?, ?, ?, ?)",
            (TOURNAMENT, phase, p1, p2, e1, e2, winner),
        ).lastrowid

    moving = slot("B1 — Finał", ANNA, EWA, anna, ewa)
    landing = slot("B1 — Półfinał", "Jan Kowalski", "Ola Mak", jan, None)
    slot("B1 — Ćwierćfinał", ANNA, "Iga Berg", other, iga, winner=ANNA)

    assert swap_knockout_players(TOURNAMENT, {"slot_id": moving, "side": 1}, {"slot_id": landing, "side": 1}) is None
    moved = conn.execute("SELECT player1_name, entrant1_id FROM bracket_knockout WHERE id = ?", (moving,)).fetchone()
    assert (moved["player1_name"], moved["entrant1_id"]) == ("Jan Kowalski", jan)


def test_a_decided_slot_without_ids_does_not_block_the_swap(conn):
    from wyniki.database.knockout_correct import swap_knockout_players

    _, anna = _person(conn, ANNA)
    _, ewa = _person(conn, EWA)
    _, other_anna = _person(conn, ANNA)
    _, other_ewa = _person(conn, EWA)
    _, jan = _person(conn, "Jan Kowalski")
    _, ola = _person(conn, "Ola Mak")

    def slot(phase, p1, p2, e1, e2, winner=None):
        return conn.execute(
            "INSERT INTO bracket_knockout (tournament_id, phase, position, player1_name, player2_name, "
            "entrant1_id, entrant2_id, winner_name) VALUES (?, ?, 1, ?, ?, ?, ?, ?)",
            (TOURNAMENT, phase, p1, p2, e1, e2, winner),
        ).lastrowid

    # The namesake is inserted first, so a one-row name lookup stops on it.
    slot("B1 — Ćwierćfinał", ANNA, EWA, other_anna, other_ewa, winner=ANNA)
    slot("B1 — Półfinał", ANNA, EWA, None, None, winner=EWA)
    moving = slot("B1 — Finał", ANNA, "Jan Kowalski", anna, jan)
    landing = slot("B1 — Mecz o 3. miejsce", "Ola Mak", EWA, ola, ewa)

    assert swap_knockout_players(
        TOURNAMENT, {"slot_id": moving, "side": 1}, {"slot_id": landing, "side": 1},
    ) is None


def test_knockout_sets_come_from_the_entrants_match(conn):
    from wyniki.database.bracket_read import get_full_bracket

    _, anna = _person(conn, ANNA)
    _, ewa = _person(conn, EWA)
    _, other_anna = _person(conn, ANNA)
    _, other_ewa = _person(conn, EWA)
    conn.execute(
        "INSERT INTO bracket_knockout (tournament_id, phase, position, player1_name, player2_name, entrant1_id, entrant2_id) "
        "VALUES (?, 'B1 — Finał', 1, ?, ?, ?, ?)",
        (TOURNAMENT, ANNA, EWA, anna, ewa),
    )

    def played(e1, e2, games, at):
        conn.execute(
            "INSERT INTO matches (court_id, tournament_id, status, phase, player1_name, player2_name, "
            "player1_sets, player2_sets, sets_history, created_at, entrant1_id, entrant2_id) "
            "VALUES ('c1', ?, 'finished', 'B1 — Finał', ?, ?, ?, ?, ?, ?, ?, ?)",
            (TOURNAMENT, ANNA, EWA, games[0], games[1], json.dumps([{"player1_games": games[0], "player2_games": games[1]}]), at, e1, e2),
        )

    played(anna, ewa, (6, 1), "2026-06-01T10:00:00")
    played(other_anna, other_ewa, (0, 6), "2026-06-01T18:00:00")

    slot = get_full_bracket(TOURNAMENT)["knockout"]["B1 — Finał"][0]
    assert slot["score"] == "6:1"


def test_upsert_updates_the_entrants_plan_row(conn):
    from wyniki.database.schedule_write import upsert_tournament_schedule_entries

    _, anna = _person(conn, ANNA)
    _, ewa = _person(conn, EWA)
    _, other_anna = _person(conn, ANNA)
    _, other_ewa = _person(conn, EWA)

    def plan(e1, e2, court):
        return conn.execute(
            "INSERT INTO tournament_schedule (tournament_id, day_date, phase, player1_name, player2_name, "
            "court_id, scheduled_time, entrant1_id, entrant2_id) "
            "VALUES (?, '2026-06-01', 'B1 — Finał', ?, ?, ?, '10:00', ?, ?)",
            (TOURNAMENT, ANNA, EWA, court, e1, e2),
        ).lastrowid

    namesake = plan(other_anna, other_ewa, "c1")
    own = plan(anna, ewa, "c2")
    upsert_tournament_schedule_entries(TOURNAMENT, [{
        "phase": "B1 — Finał",
        "player1_name": ANNA,
        "player2_name": EWA,
        "entrant1_id": anna,
        "entrant2_id": ewa,
        "court_id": "c9",
        "day_date": "2026-06-01",
    }])

    courts = {
        row["id"]: row["court_id"]
        for row in conn.execute("SELECT id, court_id FROM tournament_schedule")
    }
    assert courts[own] == "c9"
    assert courts[namesake] == "c1"


def test_a_group_fixture_is_not_the_namesakes_row(conn):
    from wyniki.database.schedule_group import ensure_group_schedule_entries

    anna_id, anna = _person(conn, ANNA)
    ewa_id, ewa = _person(conn, EWA)
    _, other_anna = _person(conn, ANNA)
    _, other_ewa = _person(conn, EWA)
    group = conn.execute(
        "INSERT INTO bracket_groups (tournament_id, name) VALUES (?, 'B1 — Grupa A')",
        (TOURNAMENT,),
    ).lastrowid
    for player_id, name, entrant in ((anna_id, ANNA, anna), (ewa_id, EWA, ewa)):
        conn.execute(
            "INSERT INTO bracket_group_players (group_id, player_id, player_name, entrant_id) VALUES (?, ?, ?, ?)",
            (group, player_id, name, entrant),
        )
    conn.execute(
        "INSERT INTO tournament_schedule (tournament_id, day_date, phase, player1_name, player2_name, "
        "entrant1_id, entrant2_id, bracket_group_id) VALUES (?, '2026-06-01', 'Grupowa', ?, ?, ?, ?, ?)",
        (TOURNAMENT, ANNA, EWA, other_anna, other_ewa, group),
    )

    ensure_group_schedule_entries(TOURNAMENT)

    own = conn.execute(
        "SELECT id FROM tournament_schedule WHERE entrant1_id = ? AND entrant2_id = ?",
        (anna, ewa),
    ).fetchone()
    assert own is not None


def test_a_timed_match_uses_the_entrants_player(conn):
    from wyniki.database.schedule_forecast import measured_matches_for_model

    _global(conn, 10, "Anna", "Nowak")
    _global(conn, 11, "Anna", "Nowak")
    _, anna_b1 = _person(conn, ANNA, category="B1", gid=10)
    _person(conn, ANNA, category="B2", gid=11)
    _, ewa = _person(conn, EWA, gid=None)
    match = conn.execute(
        "INSERT INTO matches (court_id, tournament_id, status, finish_reason, player1_name, player2_name, "
        "entrant1_id, entrant2_id) VALUES ('c1', ?, 'finished', 'normal', ?, ?, ?, ?)",
        (TOURNAMENT, ANNA, EWA, anna_b1, ewa),
    ).lastrowid
    conn.execute(
        "INSERT INTO match_statistics (match_id, match_duration_ms) VALUES (?, 1200000)",
        (match,),
    )

    rows = measured_matches_for_model()

    assert [(row["gid1"], row["category"]) for row in rows] == [(10, "B1")]


def test_a_shared_display_name_is_not_one_global_player(conn):
    from wyniki.database.schedule_forecast import global_player_ids

    _global(conn, 10, "Anna", "Nowak")
    _global(conn, 11, "Anna", "Nowak")
    _global(conn, 12, "Ewa", "Lis")
    _, anna_b1 = _person(conn, ANNA, gid=10)
    _person(conn, ANNA, gid=11)
    _person(conn, EWA, gid=12)

    assert global_player_ids(TOURNAMENT, [ANNA, EWA]) == {EWA: 12}
    from wyniki.database.schedule_forecast import globals_by_entrant

    assert globals_by_entrant(TOURNAMENT, [anna_b1]) == {anna_b1: 10}


def test_an_unlinked_namesake_gets_no_history_ratio(conn, monkeypatch):
    import math

    from wyniki.database.schedule_forecast import global_player_ids
    from wyniki.services import duration_model
    from wyniki.services.duration_model import _fixture_gid, predict_fixtures, predict_minutes

    _global(conn, 10, "Anna", "Nowak")
    _person(conn, ANNA, category="B1", gid=10)
    _, unlinked = _person(conn, ANNA, category="B1", gid=None)
    _, ewa = _person(conn, EWA, category="B1")
    # Five logged matches make the linked player's ratio sit away from 1.
    trained = {
        "overall_minutes": 40.0,
        "overall_pace": None,
        "category_minutes": {"B1": 40.0},
        "category_pace": {},
        "category_p75": {},
        "player_log_ratio": {10: (math.log(2.0) * 5, 5)},
        "samples": 5,
    }
    monkeypatch.setattr(duration_model, "model", lambda: trained)
    plain = int(round(predict_minutes("B1", None, None, trained)))
    with_history = int(round(predict_minutes("B1", 10, None, trained)))

    assert ANNA not in global_player_ids(TOURNAMENT, [ANNA])
    assert _fixture_gid(ANNA, unlinked, {ANNA: 10}, {}) is None
    assert plain != with_history
    assert predict_fixtures(TOURNAMENT, [{
        "id": 7,
        "category_name": "B1",
        "player1_name": ANNA,
        "player2_name": EWA,
        "entrant1_id": unlinked,
        "entrant2_id": ewa,
    }])[7] == plain


def test_renaming_one_entry_leaves_the_namesake_on_the_plan(conn):
    from wyniki.database.players import update_player

    anna_id, anna = _person(conn, ANNA)
    _, other = _person(conn, ANNA)
    own = conn.execute(
        "INSERT INTO tournament_schedule (tournament_id, day_date, phase, player1_name, player2_name, entrant1_id) "
        "VALUES (?, '2026-06-01', 'Grupowa', ?, ?, ?)",
        (TOURNAMENT, ANNA, EWA, anna),
    ).lastrowid
    namesake = conn.execute(
        "INSERT INTO tournament_schedule (tournament_id, day_date, phase, player1_name, player2_name, entrant1_id) "
        "VALUES (?, '2026-06-01', 'Grupowa', ?, ?, ?)",
        (TOURNAMENT, ANNA, EWA, other),
    ).lastrowid

    assert update_player(anna_id, "Anna Kowalska", "B1", "PL", tournament_id=TOURNAMENT)

    names = {row["id"]: row["player1_name"] for row in conn.execute("SELECT id, player1_name FROM tournament_schedule")}
    assert names[own] == "Anna Kowalska"
    assert names[namesake] == ANNA


def test_finished_pair_match_returns_the_entrants_match(db_path, conn):
    from flask import Flask

    from wyniki.database.orm_rows import finished_pair_match
    from wyniki.db_models import db

    _, anna = _person(conn, ANNA)
    _, ewa = _person(conn, EWA)
    _, other_anna = _person(conn, ANNA)
    _, other_ewa = _person(conn, EWA)

    def played(e1, e2):
        return conn.execute(
            "INSERT INTO matches (court_id, tournament_id, status, phase, player1_name, player2_name, entrant1_id, entrant2_id) "
            "VALUES ('c1', ?, 'finished', 'B1 — Finał', ?, ?, ?, ?)",
            (TOURNAMENT, ANNA, EWA, e1, e2),
        ).lastrowid

    namesake = played(other_anna, other_ewa)
    own = played(anna, ewa)
    app = Flask(__name__)
    app.config["SQLALCHEMY_DATABASE_URI"] = f"sqlite:///{db_path}"
    app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
    db.init_app(app)
    with app.app_context():
        found = finished_pair_match(
            TOURNAMENT, "B1 — Finał", ANNA, EWA, entrant1_id=anna, entrant2_id=ewa,
        )

    assert found is not None and found.id == own
    del namesake


def test_finished_group_pair_returns_the_entrants_match(conn):
    from wyniki.database.entrant_office import finished_group_pair

    anna_id, anna = _person(conn, ANNA)
    _, other = _person(conn, ANNA)
    ewa_id, ewa = _person(conn, EWA)
    group = conn.execute(
        "INSERT INTO bracket_groups (tournament_id, name) VALUES (?, 'A')",
        (TOURNAMENT,),
    ).lastrowid
    other_player = conn.execute("SELECT player_id FROM entrants WHERE id = ?", (other,)).fetchone()[0]
    for player_id, name, entrant in ((anna_id, ANNA, anna), (ewa_id, EWA, ewa), (other_player, ANNA, other)):
        conn.execute(
            "INSERT INTO bracket_group_players (group_id, player_id, player_name, entrant_id) VALUES (?, ?, ?, ?)",
            (group, player_id, name, entrant),
        )
    own = conn.execute(
        "INSERT INTO matches (court_id, tournament_id, status, phase, bracket_group_id, player1_name, player2_name, "
        "entrant1_id, entrant2_id) VALUES ('c1', ?, 'finished', 'Grupowa', ?, ?, ?, ?, ?)",
        (TOURNAMENT, group, ANNA, EWA, anna, ewa),
    ).lastrowid

    assert finished_group_pair(TOURNAMENT, "Grupowa", group, ANNA, EWA, entrant1_id=anna, entrant2_id=ewa) == own


def test_an_office_knockout_result_keeps_the_slots_entrants(full_app_with_temp_db):
    from wyniki import database
    from wyniki.services.office_result_create import _create_office_knockout_match

    app = full_app_with_temp_db
    with app.app_context():
        today = date.today()
        tournament_id = database.insert_tournament(
            "Namesake Cup",
            (today - timedelta(days=1)).isoformat(),
            (today + timedelta(days=1)).isoformat(),
            active=True,
        )

        def person(name):
            player_id = database.insert_player(tournament_id, name, "B1", "PL")
            with database.db_conn() as conn:
                return conn.execute("SELECT id FROM entrants WHERE player_id = ?", (player_id,)).fetchone()[0]

        anna, other_anna = person(ANNA), person(ANNA)
        ewa, other_ewa = person(EWA), person(EWA)
        with database.db_conn() as conn:
            def slot(position, first, second):
                return conn.execute(
                    "INSERT INTO bracket_knockout (tournament_id, phase, position, player1_name, player2_name, "
                    "entrant1_id, entrant2_id) VALUES (?, 'B1 — Finał', ?, ?, ?, ?, ?)",
                    (tournament_id, position, ANNA, EWA, first, second),
                ).lastrowid

            own = slot(1, anna, ewa)
            slot(2, other_anna, other_ewa)
            conn.commit()
        _create_office_knockout_match(tournament_id, {
            "knockout_slot_id": own,
            "player1_name": ANNA,
            "player2_name": EWA,
            "phase": "B1 — Finał",
            "sets": [{"player1_games": 4, "player2_games": 1}, {"player1_games": 4, "player2_games": 2}],
        })
        with database.db_conn() as conn:
            saved = conn.execute(
                "SELECT entrant1_id, entrant2_id, winner_entrant_id FROM matches WHERE tournament_id = ?",
                (tournament_id,),
            ).fetchone()
        shown = {
            item["position"]: item["score"]
            for item in database.get_full_bracket(tournament_id)["knockout"]["B1 — Finał"]
        }

    assert tuple(saved) == (anna, ewa, anna)
    assert shown[1] == "4:1  4:2"
    assert shown[2] is None


def test_a_rename_onto_a_shared_name_keeps_the_plan_rows_entrant(conn):
    from wyniki.database.players import update_player

    anna_id, anna = _person(conn, ANNA)
    _person(conn, "Anna Kowalska")
    group = conn.execute(
        "INSERT INTO bracket_groups (tournament_id, name) VALUES (?, 'A')", (TOURNAMENT,),
    ).lastrowid
    member = conn.execute(
        "INSERT INTO bracket_group_players (group_id, player_id, player_name, entrant_id) VALUES (?, ?, ?, ?)",
        (group, anna_id, ANNA, anna),
    ).lastrowid
    plan = conn.execute(
        "INSERT INTO tournament_schedule (tournament_id, day_date, phase, player1_name, player2_name, entrant1_id) "
        "VALUES (?, '2026-06-01', 'Grupowa', ?, ?, ?)",
        (TOURNAMENT, ANNA, EWA, anna),
    ).lastrowid

    assert update_player(anna_id, "Anna Kowalska", "B1", "PL", tournament_id=TOURNAMENT)

    row = conn.execute(
        "SELECT player1_name, entrant1_id FROM tournament_schedule WHERE id = ?", (plan,),
    ).fetchone()
    group_row = conn.execute(
        "SELECT player_name, entrant_id FROM bracket_group_players WHERE id = ?", (member,),
    ).fetchone()
    assert (row["player1_name"], row["entrant1_id"]) == ("Anna Kowalska", anna)
    assert (group_row["player_name"], group_row["entrant_id"]) == ("Anna Kowalska", anna)


def test_upsert_does_not_attach_ids_to_a_row_that_has_none(conn):
    from wyniki.database.schedule_write import upsert_tournament_schedule_entries

    _, anna = _person(conn, ANNA)
    _, ewa = _person(conn, EWA)
    plan = conn.execute(
        "INSERT INTO tournament_schedule (tournament_id, day_date, phase, player1_name, player2_name) "
        "VALUES (?, '2026-06-01', 'B1 — Finał', ?, ?)",
        (TOURNAMENT, ANNA, EWA),
    ).lastrowid
    conn.execute(
        "UPDATE tournament_schedule SET entrant1_id = NULL, entrant2_id = NULL WHERE id = ?", (plan,),
    )

    upsert_tournament_schedule_entries(TOURNAMENT, [{
        "phase": "B1 — Finał",
        "player1_name": ANNA,
        "player2_name": EWA,
        "entrant1_id": anna,
        "entrant2_id": ewa,
        "court_id": "c9",
        "day_date": "2026-06-01",
    }])

    old = conn.execute(
        "SELECT court_id, entrant1_id, entrant2_id FROM tournament_schedule WHERE id = ?", (plan,),
    ).fetchone()
    fresh = conn.execute(
        "SELECT court_id, entrant1_id, entrant2_id FROM tournament_schedule WHERE id != ?", (plan,),
    ).fetchone()
    assert not old["court_id"]
    assert (old["entrant1_id"], old["entrant2_id"]) == (None, None)
    assert (fresh["court_id"], fresh["entrant1_id"], fresh["entrant2_id"]) == ("c9", anna, ewa)
