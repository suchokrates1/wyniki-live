"""A dashless final belongs to the group it names, and to no other slot in that run.

"B1 Men Grupa A Finał" is group A's final. It is not group B's, and a label
with no group is not a group final either.
"""
from wyniki import database
from wyniki.database.knockout_merge import _merge_bracket_knockout_slots
from wyniki.database.connection import db_conn

CATEGORY = "B1 Men"


def _open():
    tournament_id = database.insert_tournament("Partition Cup", "2026-06-01", "2026-06-03", active=True)
    category = database.insert_tournament_category(tournament_id, label=CATEGORY)
    assert category is not None
    return tournament_id, int(category["id"])


def _store(tournament_id, category_id, phase, left, right):
    with db_conn() as conn:
        conn.execute(
            """
            INSERT INTO bracket_knockout (
                tournament_id, phase, position, player1_name, player2_name,
                stage, draw, round, category_id, phase_coded
            ) VALUES (?, ?, 1, ?, ?, 'knockout', 'main', 'F', ?, ?)
            """,
            (tournament_id, phase, left, right, category_id, phase),
        )
        conn.commit()


def _rows(tournament_id):
    with db_conn() as conn:
        return [dict(row) for row in conn.execute(
            """
            SELECT id, phase, player1_name, player2_name
            FROM bracket_knockout WHERE tournament_id = ? ORDER BY id
            """,
            (tournament_id,),
        )]


def _slots(category_id):
    return [
        {
            "phase": "B1 Men — Grupa A — Finał",
            "position": 1,
            "player1_name": "Nina Berg",
            "player2_name": "Ola Stern",
            "category_id": category_id,
        },
        {
            "phase": "B1 Men — Grupa B — Finał",
            "position": 1,
            "player1_name": "Beata Holm",
            "player2_name": "Inga Vogt",
            "category_id": category_id,
        },
    ]


def test_a_dashless_group_final_stays_with_that_group(full_app_with_temp_db):
    tournament_id, category_id = _open()
    _store(tournament_id, category_id, "B1 Men Grupa A Finał", "Ada Kol", "Ewa Lis")

    _merge_bracket_knockout_slots(tournament_id, _slots(category_id))

    rows = _rows(tournament_id)
    stored = next(row for row in rows if row["phase"] == "B1 Men Grupa A Finał")
    assert (stored["player1_name"], stored["player2_name"]) == ("Ada Kol", "Ewa Lis")
    created = [row for row in rows if row["phase"] == "B1 Men — Grupa B — Finał"]
    assert len(created) == 1
    assert (created[0]["player1_name"], created[0]["player2_name"]) == ("Beata Holm", "Inga Vogt")
    assert len(rows) == 2


def test_a_dashless_category_final_is_not_a_group_final(full_app_with_temp_db):
    tournament_id, category_id = _open()
    _store(tournament_id, category_id, "B1 Men Finał", None, None)

    _merge_bracket_knockout_slots(tournament_id, _slots(category_id))

    rows = _rows(tournament_id)
    stored = next(row for row in rows if row["phase"] == "B1 Men Finał")
    assert stored["player1_name"] in (None, "")
    assert stored["player2_name"] in (None, "")
    assert stored["id"] not in {row["id"] for row in rows if "Grupa" in row["phase"]}
