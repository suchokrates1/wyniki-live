"""An older knockout, stored without the dash, is the draw the generator already has.

"B2 Mężczyźni Finał" with its phase codes is the same slot as "B2 Mężczyźni — Finał".
Completing the groups must not insert a second final, or semis that were never there.
"""
import json
from collections import Counter
from datetime import UTC, datetime

import pytest

from wyniki import database
from wyniki.database.connection import db_conn

CATEGORY = "B2 Mężczyźni"
GROUP_A = "B2 Mężczyźni — Grupa A"
GROUP_B = "B2 Mężczyźni — Grupa B"


@pytest.fixture(autouse=True)
def _today_is_the_last_day_of_the_cup(monkeypatch):
    """The cup's dates are the story. Today is that last day, in any process time zone."""
    moment = datetime(2026, 6, 3, 12, 0, tzinfo=UTC)
    monkeypatch.setattr("wyniki.database.tournament_time._now", lambda now=None: moment if now is None else now)


def _player(tournament_id, name):
    first, last = name.split()
    return database.insert_player(
        tournament_id, name, "B2", "PL", first_name=first, last_name=last, gender="F",
    )


def _open(names_by_group):
    tournament_id = database.insert_tournament("Dashless Cup", "2026-06-01", "2026-06-03", active=True)
    category = database.insert_tournament_category(tournament_id, label=CATEGORY)
    assert category is not None
    assert database.save_bracket_groups(tournament_id, [
        {
            "name": group_name,
            "players": [_player(tournament_id, name) for name in names],
            "tournament_category_id": category["id"],
        }
        for group_name, names in names_by_group.items()
    ]) is True
    groups = {group["name"]: group["id"] for group in database.fetch_bracket_groups(tournament_id)}
    return tournament_id, int(category["id"]), groups


def _play(tournament_id, group_id, left, right, winner, at):
    left_won = winner == left
    sets = (
        [{"set_number": 1, "player1_games": 4, "player2_games": 1},
         {"set_number": 2, "player1_games": 4, "player2_games": 2}]
        if left_won else
        [{"set_number": 1, "player1_games": 1, "player2_games": 4},
         {"set_number": 2, "player1_games": 2, "player2_games": 4}]
    )
    with db_conn() as conn:
        conn.execute(
            """
            INSERT INTO matches (
                court_id, player1_name, player2_name, status, tournament_id, bracket_group_id, phase,
                player1_sets, player2_sets, winner_name, sets_history, created_at, updated_at
            ) VALUES (?, ?, ?, 'finished', ?, ?, 'Grupowa', ?, ?, ?, ?, ?, ?)
            """,
            (
                f"t{tournament_id}-1", left, right, tournament_id, group_id,
                2 if left_won else 0, 0 if left_won else 2, winner,
                json.dumps(sets), at, at,
            ),
        )
        conn.commit()


def _store(tournament_id, category_id, phase, round_code, left, right):
    """An old-format knockout row: dashless label, codes already filled, label left as stored."""
    with db_conn() as conn:
        conn.execute(
            """
            INSERT INTO bracket_knockout (
                tournament_id, phase, position, player1_name, player2_name,
                stage, draw, round, category_id, phase_coded
            ) VALUES (?, ?, 1, ?, ?, 'knockout', 'main', ?, ?, ?)
            """,
            (tournament_id, phase, left, right, round_code, category_id, phase),
        )
        conn.commit()


def _rows(tournament_id):
    with db_conn() as conn:
        return [dict(row) for row in conn.execute(
            """
            SELECT id, phase, position, player1_name, player2_name, round
            FROM bracket_knockout WHERE tournament_id = ? ORDER BY id
            """,
            (tournament_id,),
        )]


def _two_groups(full_app):
    tournament_id, category_id, groups = _open({
        GROUP_A: ["Ada Kol", "Ewa Lis"],
        GROUP_B: ["Nina Berg", "Ola Stern"],
    })
    _play(tournament_id, groups[GROUP_A], "Ada Kol", "Ewa Lis", "Ada Kol", "2026-06-01T09:00:00")
    _play(tournament_id, groups[GROUP_B], "Nina Berg", "Ola Stern", "Nina Berg", "2026-06-01T10:00:00")
    return tournament_id, category_id


def test_dashless_knockout_is_not_generated_again(full_app_with_temp_db):
    tournament_id, category_id = _two_groups(full_app_with_temp_db)
    _store(tournament_id, category_id, "B2 Mężczyźni Finał", "F", "Ada Kol", "Nina Berg")
    _store(tournament_id, category_id, "B2 Mężczyźni o 7. miejsce", "P7", "Ewa Lis", "Ola Stern")

    generation = database.maybe_generate_knockout_from_completed_groups(tournament_id)

    assert generation.get("error") is None
    assert generation.get("inserted", 0) == 0
    rows = _rows(tournament_id)
    assert [row["phase"] for row in rows] == ["B2 Mężczyźni Finał", "B2 Mężczyźni o 7. miejsce"]
    assert {(row["player1_name"], row["player2_name"]) for row in rows} == {
        ("Ada Kol", "Nina Berg"),
        ("Ewa Lis", "Ola Stern"),
    }
    assert not any("—" in row["phase"] or "Półfinał" in row["phase"] for row in rows)


def test_dashless_slot_with_empty_names_is_filled_in_place(full_app_with_temp_db):
    tournament_id, category_id, groups = _open({
        GROUP_A: ["Ada Kol", "Ewa Lis", "Nina Berg"],
    })
    _play(tournament_id, groups[GROUP_A], "Ada Kol", "Ewa Lis", "Ada Kol", "2026-06-01T09:00:00")
    _play(tournament_id, groups[GROUP_A], "Ada Kol", "Nina Berg", "Ada Kol", "2026-06-01T10:00:00")
    _play(tournament_id, groups[GROUP_A], "Ewa Lis", "Nina Berg", "Ewa Lis", "2026-06-01T11:00:00")
    _store(tournament_id, category_id, "B2 Mężczyźni Grupa A Finał", "F", None, None)

    generation = database.maybe_generate_knockout_from_completed_groups(tournament_id)

    assert generation.get("error") is None
    assert generation.get("inserted", 0) == 0
    rows = _rows(tournament_id)
    assert len(rows) == 1
    assert rows[0]["phase"] == "B2 Mężczyźni Grupa A Finał"
    assert rows[0]["player1_name"] == "Ada Kol"
    assert rows[0]["player2_name"] == "Ewa Lis"


def test_a_new_tournament_with_no_knockout_is_generated(full_app_with_temp_db):
    tournament_id, _category_id = _two_groups(full_app_with_temp_db)

    generation = database.maybe_generate_knockout_from_completed_groups(tournament_id)

    assert generation.get("status") == "ok"
    assert generation.get("inserted") == 4
    rows = _rows(tournament_id)
    assert Counter(row["phase"] for row in rows) == Counter({
        "B2 Mężczyźni — Półfinał": 2,
        "B2 Mężczyźni — Finał": 1,
        "B2 Mężczyźni — o 3. miejsce": 1,
    })
    semis = {
        (row["position"], row["player1_name"], row["player2_name"])
        for row in rows if row["phase"] == "B2 Mężczyźni — Półfinał"
    }
    assert semis == {(1, "Ada Kol", "Ola Stern"), (2, "Nina Berg", "Ewa Lis")}
    again = database.maybe_generate_knockout_from_completed_groups(tournament_id)
    assert again.get("inserted", 0) == 0
    assert len(_rows(tournament_id)) == 4
