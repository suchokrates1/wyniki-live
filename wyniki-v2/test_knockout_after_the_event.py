"""Automatic knockout generation stops a week after the tournament's last day.

The default format would otherwise invent a final for a category that only
played a round robin. The explicit generate button is a separate action.
"""
import json
from datetime import UTC, date, datetime, timedelta

import pytest

from wyniki import database
from wyniki.database.connection import db_conn
from wyniki.database.tournament_time import today_in, zone

pytestmark = pytest.mark.tournament_clock

# Noon UTC is the same calendar day in UTC, Warsaw and Perth.
TODAY = datetime(2026, 6, 20, 12, 0, tzinfo=UTC)
CATEGORY = "B2 Mężczyźni"
GROUP_A = "B2 Mężczyźni — Grupa A"
GROUP_B = "B2 Mężczyźni — Grupa B"


@pytest.fixture(autouse=True)
def _frozen_today(monkeypatch):
    monkeypatch.setattr("wyniki.database.tournament_time._now", lambda now=None: TODAY if now is None else now)


def _today():
    return date.fromisoformat(today_in(zone(None), TODAY))


def _open(end_date):
    tournament_id = database.insert_tournament(
        "Round Robin Cup", "2026-06-01", end_date or "2026-06-03", active=True,
    )
    if end_date == "":
        with db_conn() as conn:
            conn.execute("UPDATE tournaments SET end_date = '' WHERE id = ?", (tournament_id,))
            conn.commit()
    category = database.insert_tournament_category(tournament_id, label=CATEGORY)
    assert category is not None
    players = {
        "Ada Kol": database.insert_player(tournament_id, "Ada Kol", "B2", "PL", first_name="Ada", last_name="Kol", gender="F"),
        "Ewa Lis": database.insert_player(tournament_id, "Ewa Lis", "B2", "PL", first_name="Ewa", last_name="Lis", gender="F"),
        "Nina Berg": database.insert_player(tournament_id, "Nina Berg", "B2", "PL", first_name="Nina", last_name="Berg", gender="F"),
        "Ola Stern": database.insert_player(tournament_id, "Ola Stern", "B2", "PL", first_name="Ola", last_name="Stern", gender="F"),
    }
    assert database.save_bracket_groups(tournament_id, [
        {"name": GROUP_A, "players": [players["Ada Kol"], players["Ewa Lis"]], "tournament_category_id": category["id"]},
        {"name": GROUP_B, "players": [players["Nina Berg"], players["Ola Stern"]], "tournament_category_id": category["id"]},
    ]) is True
    groups = {group["name"]: group["id"] for group in database.fetch_bracket_groups(tournament_id)}
    _play(tournament_id, groups[GROUP_A], "Ada Kol", "Ewa Lis", "Ada Kol")
    _play(tournament_id, groups[GROUP_B], "Nina Berg", "Ola Stern", "Nina Berg")
    return tournament_id


def _play(tournament_id, group_id, left, right, winner):
    sets = json.dumps([
        {"set_number": 1, "player1_games": 4, "player2_games": 1},
        {"set_number": 2, "player1_games": 4, "player2_games": 2},
    ])
    with db_conn() as conn:
        conn.execute(
            """
            INSERT INTO matches (
                court_id, player1_name, player2_name, status, tournament_id, bracket_group_id, phase,
                player1_sets, player2_sets, winner_name, sets_history, created_at, updated_at
            ) VALUES (?, ?, ?, 'finished', ?, ?, 'Grupowa', 2, 0, ?, ?, ?, ?)
            """,
            (f"t{tournament_id}-1", left, right, tournament_id, group_id, winner, sets, "2026-06-01T09:00:00", "2026-06-01T09:00:00"),
        )
        conn.commit()


def _count(tournament_id):
    with db_conn() as conn:
        return conn.execute(
            "SELECT COUNT(*) FROM bracket_knockout WHERE tournament_id = ?",
            (tournament_id,),
        ).fetchone()[0]


def test_a_tournament_over_for_more_than_a_week_does_not_grow_a_knockout(full_app_with_temp_db):
    tournament_id = _open((_today() - timedelta(days=8)).isoformat())

    generation = database.maybe_generate_knockout_from_completed_groups(tournament_id)

    assert generation == {"status": "skipped", "reason": "tournament_over"}
    assert _count(tournament_id) == 0


def test_a_tournament_inside_the_result_week_is_still_generated(full_app_with_temp_db):
    tournament_id = _open((_today() - timedelta(days=6)).isoformat())

    generation = database.maybe_generate_knockout_from_completed_groups(tournament_id)

    assert generation.get("status") == "ok"
    assert generation.get("inserted") == 4
    assert _count(tournament_id) == 4


def test_a_tournament_without_an_end_date_is_still_generated(full_app_with_temp_db):
    tournament_id = _open("")

    generation = database.maybe_generate_knockout_from_completed_groups(tournament_id)

    assert generation.get("status") == "ok"
    assert _count(tournament_id) == 4


def test_explicit_generation_still_builds_the_draw_after_the_result_week(full_app_with_temp_db):
    tournament_id = _open((_today() - timedelta(days=8)).isoformat())
    assert database.maybe_generate_knockout_from_completed_groups(tournament_id)["reason"] == "tournament_over"

    response = full_app_with_temp_db.test_client().post(
        f"/admin/api/tournaments/{tournament_id}/bracket/knockout/generate",
    )

    assert response.status_code == 200, response.get_json()
    assert response.get_json()["status"] == "ok"
    assert _count(tournament_id) == 4
