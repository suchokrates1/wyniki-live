"""The public bracket lists the players of a category that still waits for its draw."""
import pytest


@pytest.fixture()
def db(tmp_path, monkeypatch):
    db_path = tmp_path / "entry-lists.sqlite3"
    monkeypatch.setenv("DATABASE_PATH", str(db_path))

    from wyniki.config import settings

    settings.database_path = str(db_path)

    from wyniki import database

    database.init_db()
    return database


def _tournament(db, *, active=True):
    tid = int(db.insert_tournament("Toruń", "2026-12-04", "2026-12-06", active=active, city="Toruń", country="PL"))
    categories = db.confirm_tournament_categories(tid, [
        {"label": "B1", "hint_bands": ["B1"]},
        {"label": "B1 Plus", "hint_bands": ["B1"]},
        {"label": "B3", "hint_bands": ["B3"]},
        {"label": "B3 Debel", "hint_bands": ["B3"], "is_doubles": True},
    ])
    ids = {row["label"]: row["id"] for row in categories}
    players = {
        name: db.insert_player(tid, name=f"{name} {last}", first_name=name, last_name=last, category=band, country="PL")
        for name, last, band in (("Zoe", "Adamska", "B1"), ("Ola", "Plus", "B1"), ("Ewa", "Nowak", "B3"), ("Jan", "Bąk", "B3"))
    }
    return tid, ids, players


def _names(awaiting):
    return [player["name"] for player in awaiting["players"]]


def _drawn(awaiting):
    return {category["label"]: category["drawn"] for category in awaiting["categories"]}


def test_a_drawn_category_takes_its_players_off_the_list(db):
    tid, ids, players = _tournament(db)
    db.save_bracket_groups(tid, [
        {"name": "B1 Plus", "tournament_category_id": ids["B1 Plus"], "play_format": "round_robin", "players": [players["Ola"]]},
    ])

    awaiting = db.get_full_bracket(tid)["awaiting_draw"]

    assert _drawn(awaiting) == {"B1": False, "B1 Plus": True, "B3": False}
    assert _names(awaiting) == ["Zoe Adamska", "Jan Bąk", "Ewa Nowak"]


def test_empty_groups_made_ready_for_a_draw_do_not_count_as_drawn(db):
    tid, ids, _ = _tournament(db)
    db.save_bracket_groups(tid, [
        {"name": f"B3 — Grupa {letter}", "tournament_category_id": ids["B3"], "players": []} for letter in "AB"
    ])

    awaiting = db.get_full_bracket(tid)["awaiting_draw"]

    assert _drawn(awaiting)["B3"] is False
    assert "Ewa Nowak" in _names(awaiting)


def test_nothing_is_listed_once_every_category_is_drawn(db):
    tid, ids, players = _tournament(db)
    db.save_bracket_groups(tid, [
        {"name": "B1", "tournament_category_id": ids["B1"], "players": [players["Zoe"]]},
        {"name": "B1 Plus", "tournament_category_id": ids["B1 Plus"], "players": [players["Ola"]]},
        {"name": "B3 — Grupa A", "tournament_category_id": ids["B3"], "players": [players["Ewa"]]},
    ])

    assert db.get_full_bracket(tid)["awaiting_draw"] == {"categories": [], "players": [], "mixed_bands": []}


def test_an_inactive_tournament_lists_nobody(db):
    tid, _, _ = _tournament(db, active=False)

    assert db.get_full_bracket(tid)["awaiting_draw"]["players"] == []
