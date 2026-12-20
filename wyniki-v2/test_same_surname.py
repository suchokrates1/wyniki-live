"""Two players with one surname in one category stay two players.

Anna Nowak and Ewa Nowak. A surname match would give Ewa Anna's final, Anna's
group win, or Ewa's decided slot. The entrant id is what each read returns.
On main the profile still decides by the surname, so Ewa is given the gold.
"""
from __future__ import annotations

import sqlite3

import pytest

TOURNAMENT = 11


@pytest.fixture()
def conn(tmp_path, monkeypatch):
    path = tmp_path / "same-surname.sqlite3"
    monkeypatch.setenv("DATABASE_PATH", str(path))
    from wyniki.config import settings

    settings.database_path = str(path)
    from wyniki import database

    database.init_db()
    connection = sqlite3.connect(str(path), isolation_level=None)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute(
        "INSERT INTO tournaments (id, name, start_date, end_date, is_public, stats_enabled) "
        "VALUES (?, 'Cup', '2026-06-01', '2026-06-02', 1, 1)",
        (TOURNAMENT,),
    )
    yield connection
    connection.close()


def _person(conn, first, last):
    name = f"{first} {last}"
    player_id = conn.execute(
        "INSERT INTO players (tournament_id, name, first_name, last_name, category) VALUES (?, ?, ?, ?, 'B1')",
        (TOURNAMENT, name, first, last),
    ).lastrowid
    entrant_id = conn.execute("SELECT id FROM entrants WHERE player_id = ?", (player_id,)).fetchone()[0]
    return player_id, entrant_id


class _Person:
    """What the profile asks: the entrant, and the surname the old match used."""

    def __init__(self, entrant_id, first, last):
        self.entrant_ids = {entrant_id}
        self.full_name = f"{first} {last}"
        self.last_name = last

    def named_in(self, label):
        return bool(self.last_name) and self.last_name in (label or "")

    def is_named(self, name):
        return name in (self.full_name, self.last_name)


def test_two_nowaks_in_one_category_stay_two_players(conn):
    from wyniki.database.bracket_read import get_full_bracket
    from wyniki.database.knockout_advance import advance_knockout
    from wyniki.database.entrant_office import finished_group_pair
    from wyniki.services.profile_place import finish_of

    _, anna = _person(conn, "Anna", "Nowak")
    _, ewa = _person(conn, "Ewa", "Nowak")
    _, jan = _person(conn, "Jan", "Kowalski")
    group = conn.execute(
        "INSERT INTO bracket_groups (tournament_id, name, play_format) VALUES (?, 'B1', 'round_robin')",
        (TOURNAMENT,),
    ).lastrowid
    for entrant, name in ((anna, "Anna Nowak"), (ewa, "Ewa Nowak"), (jan, "Jan Kowalski")):
        player_id = conn.execute("SELECT player_id FROM entrants WHERE id = ?", (entrant,)).fetchone()[0]
        conn.execute(
            "INSERT INTO bracket_group_players (group_id, player_id, player_name, entrant_id) VALUES (?, ?, ?, ?)",
            (group, player_id, name, entrant),
        )

    # The surname "Nowak" is Anna's match. Ewa is the later Nowak a surname map would credit.
    anna_match = conn.execute(
        "INSERT INTO matches (court_id, tournament_id, status, phase, bracket_group_id, player1_name, player2_name, "
        "player1_sets, player2_sets, winner_name, entrant1_id, entrant2_id, winner_entrant_id, created_at) "
        "VALUES ('c1', ?, 'finished', 'Grupowa', ?, 'Nowak', 'Kowalski', 2, 0, 'Nowak', ?, ?, ?, '2026-06-01T10:00:00')",
        (TOURNAMENT, group, anna, jan, anna),
    ).lastrowid
    ewa_match = conn.execute(
        "INSERT INTO matches (court_id, tournament_id, status, phase, bracket_group_id, player1_name, player2_name, "
        "player1_sets, player2_sets, winner_name, entrant1_id, entrant2_id, winner_entrant_id, created_at) "
        "VALUES ('c1', ?, 'finished', 'Grupowa', ?, 'Ewa Nowak', 'Jan Kowalski', 0, 2, 'Jan Kowalski', ?, ?, ?, '2026-06-01T11:00:00')",
        (TOURNAMENT, group, ewa, jan, jan),
    ).lastrowid

    table = {
        row["name"]: row["wins"]
        for row in next(item for item in get_full_bracket(TOURNAMENT)["groups"] if item["id"] == group)["standings"]
    }
    assert table == {"Anna Nowak": 1, "Jan Kowalski": 1, "Ewa Nowak": 0}

    # The first open slot spells Anna's name but holds Ewa. The match's ids are Anna's.
    decoy = conn.execute(
        "INSERT INTO bracket_knockout (tournament_id, phase, position, player1_name, player2_name) "
        "VALUES (?, 'B1 — Półfinał', 2, 'Anna Nowak', 'Jan Kowalski')",
        (TOURNAMENT,),
    ).lastrowid
    conn.execute("UPDATE bracket_knockout SET entrant1_id = ? WHERE id = ?", (ewa, decoy))
    own = conn.execute(
        "INSERT INTO bracket_knockout (tournament_id, phase, position, player1_name, player2_name, entrant1_id, entrant2_id, winner_to) "
        "VALUES (?, 'B1 — Półfinał', 1, 'Anna Nowak', 'Jan Kowalski', ?, ?, 'B1 — Finał|1|1')",
        (TOURNAMENT, anna, jan),
    ).lastrowid
    conn.execute(
        "INSERT INTO bracket_knockout (tournament_id, phase, position, player1_name, player2_name) "
        "VALUES (?, 'B1 — Finał', 1, NULL, NULL)",
        (TOURNAMENT,),
    )
    mid = conn.execute(
        "INSERT INTO matches (court_id, tournament_id, status, phase, player1_name, player2_name, winner_name, "
        "entrant1_id, entrant2_id, winner_entrant_id) "
        "VALUES ('c1', ?, 'finished', 'B1 — Półfinał', 'Anna Nowak', 'Jan Kowalski', 'Anna Nowak', ?, ?, ?)",
        (TOURNAMENT, anna, jan, anna),
    ).lastrowid

    assert advance_knockout(mid, TOURNAMENT) is True
    decoy_winner = conn.execute("SELECT winner_name FROM bracket_knockout WHERE id = ?", (decoy,)).fetchone()[0]
    own_row = conn.execute("SELECT winner_name, entrant1_id FROM bracket_knockout WHERE id = ?", (own,)).fetchone()
    final = conn.execute("SELECT player1_name, entrant1_id FROM bracket_knockout WHERE phase = 'B1 — Finał'").fetchone()
    assert decoy_winner is None
    assert (own_row["winner_name"], own_row["entrant1_id"]) == ("Anna Nowak", anna)
    assert (final["player1_name"], final["entrant1_id"]) == ("Anna Nowak", anna)

    # The final is Anna's. Ewa's surname is inside that label; it is not her gold.
    conn.execute(
        "UPDATE bracket_knockout SET player1_name = 'Anna Nowak', player2_name = 'Jan Kowalski', "
        "entrant1_id = ?, entrant2_id = ?, winner_name = 'Anna Nowak', winner_entrant_id = ? "
        "WHERE phase = 'B1 — Finał'",
        (anna, jan, anna),
    )
    bracket = get_full_bracket(TOURNAMENT)
    assert finish_of(bracket, _Person(anna, "Anna", "Nowak"))[:3] == ("gold", "B1 — Finał", 1)
    ewa_medal, _ewa_phase, ewa_place = finish_of(bracket, _Person(ewa, "Ewa", "Nowak"))
    assert (ewa_medal, ewa_place) == (None, None)

    # A typed pair resolves to that member. Ewa's result is not Anna's duplicate.
    assert finished_group_pair(TOURNAMENT, "Grupowa", group, "Anna Nowak", "Jan Kowalski") == anna_match
    assert finished_group_pair(
        TOURNAMENT, "Grupowa", group, "Ewa Nowak", "Jan Kowalski", entrant1_id=ewa, entrant2_id=jan,
    ) == ewa_match
