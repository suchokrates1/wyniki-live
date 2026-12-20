"""Group completion and office corrections read finished matches."""
from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta

import pytest

MAJA = "Maja Orzeł"
HANIA = "Hania Wilk"
ZOSIA = "Zosia Kot"
SETS = json.dumps([
    {"set_number": 1, "player1_games": 6, "player2_games": 1},
    {"set_number": 2, "player1_games": 6, "player2_games": 2},
])


def _cup(database, name: str, end: str = "2026-06-02") -> int:
    return database.insert_tournament(name, "2026-06-01", end, active=True)


def _group(database, tournament_id: int, *names: str) -> int:
    ids = [
        database.insert_player(
            tournament_id, name, "B1", "PL",
            first_name=name.split()[0], last_name=name.split()[-1],
        )
        for name in names
    ]
    assert database.save_bracket_groups(
        tournament_id, [{"name": "B1 — Grupa A", "players": ids}],
    ) is True
    return int(database.fetch_bracket_groups(tournament_id)[0]["id"])


def _finished(database, tournament_id: int, group_id: int, left: str, right: str, *, reason: str = "normal") -> int:
    with database.db_conn() as conn:
        match_id = conn.execute(
            """
            INSERT INTO matches (
                court_id, player1_name, player2_name, status, tournament_id, bracket_group_id, phase,
                player1_sets, player2_sets, finish_reason, winner_name, sets_history,
                created_at, updated_at
            ) VALUES ('c1', ?, ?, 'finished', ?, ?, 'Grupowa', 2, 0, ?, ?, ?,
                      '2026-06-01T10:00:00', '2026-06-01T10:00:00')
            """,
            (left, right, tournament_id, group_id, reason, left if reason != "test" else None, SETS),
        ).lastrowid
        conn.commit()
    return int(match_id)


def _knockout_rows(database, tournament_id: int) -> int:
    with database.db_conn() as conn:
        return int(conn.execute(
            "SELECT COUNT(*) FROM bracket_knockout WHERE tournament_id = ?",
            (tournament_id,),
        ).fetchone()[0])


def test_group_completion_counts_the_finished_match_not_a_stale_history_row(full_app_with_temp_db):
    """A finished match with no history row counts. A history row does not."""
    from wyniki import database

    tournament_id = _cup(database, "Count Cup")
    group_id = _group(database, tournament_id, MAJA, HANIA, ZOSIA)
    _finished(database, tournament_id, group_id, MAJA, HANIA)
    _finished(database, tournament_id, group_id, HANIA, ZOSIA, reason="test")

    assert database.count_finished_group_matches(tournament_id, group_id) == 1
    generated = database.maybe_generate_knockout_from_completed_groups(tournament_id)
    assert generated["reason"] == "group_stage_incomplete"
    assert _knockout_rows(database, tournament_id) == 0


@pytest.mark.tournament_clock
def test_an_archive_only_group_in_a_closed_tournament_does_not_grow_a_knockout(
    full_app_with_temp_db, monkeypatch,
):
    """Archive rows are not finished matches.

    The only production tournament that still has archive rows and no match is
    past the result window. Ignoring those rows does not grow or withhold a
    draw: generation stops at tournament_over before the count is used.
    """
    from wyniki import database

    frozen = datetime(2026, 6, 20, 12, tzinfo=UTC)
    monkeypatch.setattr(
        "wyniki.database.tournament_time._now",
        lambda now=None: frozen if now is None else now,
    )
    end = (date(2026, 6, 20) - timedelta(days=8)).isoformat()
    tournament_id = _cup(database, "Closed Archive Cup", end)
    group_id = _group(database, tournament_id, "Nela Brzeg", "Tosia Polna")

    assert database.count_finished_group_matches(tournament_id, group_id) == 0
    assert database.maybe_generate_knockout_from_completed_groups(tournament_id) == {
        "status": "skipped",
        "reason": "tournament_over",
    }
    assert _knockout_rows(database, tournament_id) == 0


def test_an_office_correction_updates_the_match(full_app_with_temp_db):
    """Correcting a finished match updates that match."""
    from wyniki import database
    from wyniki.db_models import Match, db
    from wyniki.services.office_result_edit import _update_office_match

    tournament_id = _cup(database, "Correction Cup")
    group_id = _group(database, tournament_id, MAJA, HANIA, ZOSIA)
    with full_app_with_temp_db.app_context():
        match = Match(
            court_id="c1",
            player1_name=MAJA,
            player2_name=HANIA,
            status="finished",
            tournament_id=tournament_id,
            bracket_group_id=group_id,
            phase="Grupowa",
            player1_sets=0,
            player2_sets=2,
            winner_name=HANIA,
            sets_history=json.dumps([
                {"set_number": 1, "player1_games": 1, "player2_games": 6},
                {"set_number": 2, "player1_games": 2, "player2_games": 6},
            ]),
            created_at="2026-06-01T10:00:00",
            updated_at="2026-06-01T10:00:00",
        )
        db.session.add(match)
        db.session.commit()
        match_id = int(match.id)
        result = _update_office_match(tournament_id, match_id, {
            "sets": [
                {"player1_games": 6, "player2_games": 1},
                {"player1_games": 6, "player2_games": 2},
            ],
        })

    assert result["match"]["source"] == "match"
    assert result["match"]["id"] == match_id
    assert result["match"]["winner_name"] == MAJA
    assert result["knockout_generation"]["reason"] == "group_stage_incomplete"
    with database.db_conn() as conn:
        stored = conn.execute(
            "SELECT player1_sets, player2_sets FROM matches WHERE id = ?", (match_id,),
        ).fetchone()
    assert (stored["player1_sets"], stored["player2_sets"]) == (2, 0)


def test_a_finished_match_blocks_a_second_result_and_an_open_one_does_not(full_app_with_temp_db):
    """A finished match is the result. An open match is not."""
    from wyniki import database
    from wyniki.services.office_values import OfficeWorkflowError
    from wyniki.services.office_result_create import _create_office_group_match

    tournament_id = _cup(database, "Duplicate Cup")
    group_id = _group(database, tournament_id, MAJA, HANIA, ZOSIA)
    with database.db_conn() as conn:
        conn.execute(
            """
            INSERT INTO matches (
                court_id, player1_name, player2_name, status, tournament_id, phase, created_at, updated_at
            ) VALUES ('c1', ?, ?, 'in_progress', ?, 'Grupowa', '2026-06-01T09:00:00', '2026-06-01T09:00:00')
            """,
            (HANIA, ZOSIA, tournament_id),
        )
        conn.execute(
            """
            INSERT INTO matches (
                court_id, player1_name, player2_name, status, tournament_id, bracket_group_id, phase,
                player1_sets, player2_sets, finish_reason, winner_name, sets_history,
                created_at, updated_at
            ) VALUES ('c1', ?, ?, 'finished', ?, ?, 'Grupowa', 2, 0, 'normal', ?, ?,
                      '2026-06-01T10:00:00', '2026-06-01T10:00:00')
            """,
            (MAJA, HANIA, tournament_id, group_id, MAJA, SETS),
        )
        conn.commit()

    fresh = {
        "sets": [
            {"player1_games": 6, "player2_games": 1},
            {"player1_games": 6, "player2_games": 2},
        ],
    }
    with full_app_with_temp_db.app_context():
        with pytest.raises(OfficeWorkflowError) as blocked:
            _create_office_group_match(tournament_id, {
                "group_id": group_id, "player1_name": MAJA, "player2_name": HANIA, **fresh,
            })
        assert blocked.value.status_code == 409
        _payload, status = _create_office_group_match(tournament_id, {
            "group_id": group_id, "player1_name": HANIA, "player2_name": ZOSIA, **fresh,
        })
    assert status == 201
