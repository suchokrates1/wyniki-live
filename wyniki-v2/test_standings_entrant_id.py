"""Group standings by entrant id: same display name, other spellings, winner id."""
from __future__ import annotations

import json
import sqlite3

import pytest

from wyniki.database.bracket_standings import _compute_standings

RULES = ("wins_sets_games", "wins_h2h_sets_games", "itf")


def _match(match_id, p1, p2, games, winner=None, **ids):
    s1 = sum(1 for a, b in games if a > b)
    s2 = sum(1 for a, b in games if b > a)
    row = {
        "id": match_id,
        "player1_name": p1,
        "player2_name": p2,
        "player1_sets": s1,
        "player2_sets": s2,
        "sets_history": json.dumps([
            {"set_number": n, "player1_games": a, "player2_games": b} for n, (a, b) in enumerate(games, 1)
        ]),
        "winner_name": winner if winner is not None else (p1 if s1 > s2 else p2),
    }
    row.update(ids)
    return row


def _with_ids(names, matches):
    ids = {name: index for index, name in enumerate(names, 1)}
    members = [(name, ids[name]) for name in names]
    stamped = []
    for match in matches:
        row = dict(match)
        row.setdefault("entrant1_id", ids[row["player1_name"]])
        row.setdefault("entrant2_id", ids[row["player2_name"]])
        winner = row.get("winner_name")
        if winner in ids:
            row.setdefault("winner_entrant_id", ids[winner])
        stamped.append(row)
    return members, stamped


def _wins(table):
    return [(row["name"], row.get("entrant_id"), row["wins"], row["played"]) for row in table]


# Two members share a display name. Each beat Mira Sol; they did not play each other.
SAME_NAME_MEMBERS = [("Alex Kim", 11), ("Alex Kim", 12), ("Mira Sol", 13)]
SAME_NAME_MATCHES = [
    _match(1, "Alex Kim", "Mira Sol", [(4, 1), (4, 1)], "Alex Kim",
           entrant1_id=11, entrant2_id=13, winner_entrant_id=11),
    _match(2, "Mira Sol", "Alex Kim", [(1, 4), (1, 4)], "Alex Kim",
           entrant1_id=13, entrant2_id=12, winner_entrant_id=12),
]


def test_two_members_with_the_same_name_keep_separate_rows():
    table, _ = _compute_standings(SAME_NAME_MEMBERS, SAME_NAME_MATCHES)
    assert _wins(table) == [
        ("Alex Kim", 11, 1, 1),
        ("Alex Kim", 12, 1, 1),
        ("Mira Sol", 13, 0, 2),
    ]


def test_a_match_spelt_otherwise_counts_when_the_entrant_ids_are_right():
    members = [("Piotr Wilk", 21), ("Ewa Kot", 22)]
    matches = [_match(1, "P. Wilk", "E. Kot", [(4, 2), (4, 0)], "P. Wilk",
                      entrant1_id=21, entrant2_id=22, winner_entrant_id=21)]
    table, results = _compute_standings(members, matches)
    assert _wins(table) == [("Piotr Wilk", 21, 1, 1), ("Ewa Kot", 22, 0, 1)]
    assert results[0]["player_a"] == "Piotr Wilk"
    assert results[0]["player_b"] == "Ewa Kot"
    assert results[0]["winner"] == "Piotr Wilk"


def test_the_winner_follows_winner_entrant_id_when_two_members_share_a_name():
    members = [("Alex Kim", 11), ("Alex Kim", 12)]
    # Stored names are the shared label, so the name cannot say who won. The id can.
    matches = [_match(1, "Alex Kim", "Alex Kim", [(4, 1), (4, 2)], "Alex Kim",
                      entrant1_id=11, entrant2_id=12, winner_entrant_id=12)]
    table, results = _compute_standings(members, matches)
    by_id = {row["entrant_id"]: row for row in table}
    assert by_id[12]["wins"] == 1
    assert by_id[11]["wins"] == 0
    assert by_id[11]["losses"] == 1
    assert results[0]["winner"] == "Alex Kim"


def test_a_side_without_an_id_joins_nothing():
    members = [("Mira Sol", 1), ("Olek Dar", 2)]
    matches = [_match(1, "Mira Sol", "Olek Dar", [(4, 1), (4, 0)], "Mira Sol",
                      entrant1_id=1)]
    table, results = _compute_standings(members, matches)
    assert [(row["name"], row["played"], row["wins"]) for row in table] == [
        ("Mira Sol", 0, 0),
        ("Olek Dar", 0, 0),
    ]
    assert results == []


def test_a_member_without_an_id_joins_nothing():
    matches = [_match(1, "Mira Sol", "Olek Dar", [(4, 1), (4, 0)], "Mira Sol",
                      entrant1_id=1, entrant2_id=2, winner_entrant_id=1)]
    table, results = _compute_standings(["Mira Sol", "Olek Dar"], matches)
    assert [(row["name"], row["played"], row["wins"]) for row in table] == [
        ("Mira Sol", 0, 0),
        ("Olek Dar", 0, 0),
    ]
    assert results == []


def test_a_stored_winner_name_that_disagrees_with_the_sets_is_ignored():
    members = [("Mira Sol", 1), ("Olek Dar", 2)]
    matches = [_match(1, "Mira Sol", "Olek Dar", [(4, 1), (4, 0)], "Olek Dar",
                      entrant1_id=1, entrant2_id=2)]
    table, results = _compute_standings(members, matches)
    by_id = {row["entrant_id"]: row for row in table}
    assert by_id[1]["wins"] == 1
    assert by_id[2]["losses"] == 1
    assert results[0]["winner"] == "Mira Sol"


# A and B both win twice; A beat B, but B has the better set difference.
TWO_LEVEL = [
    _match(1, "A", "B", [(4, 2), (2, 4), (4, 1)]),
    _match(2, "A", "D", [(4, 1), (1, 4), (4, 0)]),
    _match(3, "C", "A", [(4, 2), (4, 2)]),
    _match(4, "B", "C", [(4, 0), (4, 0)]),
    _match(5, "B", "D", [(4, 0), (4, 0)]),
    _match(6, "D", "C", [(4, 3), (4, 3)]),
]

# A, B and C each have two wins. Among them the cycle is C beat A, A beat B, B beat C.
THREE_LEVEL = [
    _match(1, "A", "B", [(4, 1), (4, 1)]),
    _match(2, "B", "C", [(4, 2), (2, 4), (4, 2)]),
    _match(3, "C", "A", [(4, 0), (4, 0)]),
    _match(4, "A", "D", [(4, 3), (4, 3)]),
    _match(5, "B", "D", [(4, 3), (4, 3)]),
    _match(6, "C", "D", [(4, 3), (4, 3)]),
]

TWO_LEVEL_ORDER = {
    "wins_sets_games": ["B", "A", "D", "C"],
    "wins_h2h_sets_games": ["A", "B", "D", "C"],
    "itf": ["A", "B", "D", "C"],
}
THREE_LEVEL_ORDER = {
    "wins_sets_games": ["C", "A", "B", "D"],
    "wins_h2h_sets_games": ["C", "A", "B", "D"],
    "itf": ["C", "A", "B", "D"],
}


@pytest.mark.parametrize("rule", RULES)
def test_a_two_way_tie_keeps_the_rule_order(rule):
    members, matches = _with_ids(["A", "B", "C", "D"], TWO_LEVEL)
    table, _ = _compute_standings(members, matches, rule)
    assert [row["name"] for row in table] == TWO_LEVEL_ORDER[rule]


@pytest.mark.parametrize("rule", RULES)
def test_a_three_way_tie_keeps_the_rule_order(rule):
    members, matches = _with_ids(["A", "B", "C", "D"], THREE_LEVEL)
    table, _ = _compute_standings(members, matches, rule)
    assert [row["name"] for row in table] == THREE_LEVEL_ORDER[rule]


@pytest.fixture()
def conn(tmp_path, monkeypatch):
    db_path = tmp_path / "standings-entrant.sqlite3"
    monkeypatch.setenv("DATABASE_PATH", str(db_path))
    from wyniki.config import settings

    settings.database_path = str(db_path)
    from wyniki import database

    database.init_db()
    connection = sqlite3.connect(str(db_path), isolation_level=None)
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute(
        "INSERT INTO tournaments (id, name, start_date, end_date) VALUES (50, 'Cup', '2026-01-01', '2026-01-02')"
    )
    yield connection
    connection.close()


def _group(conn, *names):
    group = conn.execute("INSERT INTO bracket_groups (tournament_id, name) VALUES (50, 'A')").lastrowid
    ids = []
    for name in names:
        pid = conn.execute(
            "INSERT INTO players (tournament_id, name, category) VALUES (50, ?, 'B2')", (name,)
        ).lastrowid
        conn.execute(
            "INSERT INTO bracket_group_players (group_id, player_id, player_name) VALUES (?, ?, ?)",
            (group, pid, name),
        )
        ids.append(conn.execute("SELECT id FROM entrants WHERE player_id = ?", (pid,)).fetchone()[0])
    return group, ids


def _played(conn, p1, p2, winner, sets=(2, 0), **ids):
    columns = [
        "court_id", "tournament_id", "phase", "status", "player1_name", "player2_name", "winner_name",
        "player1_sets", "player2_sets", *ids,
    ]
    values = ["c1", 50, "Grupowa", "finished", p1, p2, winner, *sets, *ids.values()]
    return conn.execute(
        f"INSERT INTO matches ({', '.join(columns)}) VALUES ({', '.join('?' * len(values))})", values
    ).lastrowid


def _bracket_table(group_id):
    from wyniki.database.bracket_read import get_full_bracket

    group = next(g for g in get_full_bracket(50)["groups"] if g["id"] == group_id)
    return group


def test_the_bracket_keeps_two_same_name_members_apart(conn):
    group, (first, second, mira) = _group(conn, "Alex Kim", "Alex Kim", "Mira Sol")
    _played(conn, "Alex Kim", "Mira Sol", "Alex Kim", entrant1_id=first, entrant2_id=mira, winner_entrant_id=first)
    _played(conn, "Mira Sol", "Alex Kim", "Alex Kim", (0, 2),
            entrant1_id=mira, entrant2_id=second, winner_entrant_id=second)

    table = _bracket_table(group)
    rows = [(row["name"], row["entrant_id"], row["wins"], row["played"]) for row in table["standings"]]
    assert rows == [
        ("Alex Kim", first, 1, 1),
        ("Alex Kim", second, 1, 1),
        ("Mira Sol", mira, 0, 2),
    ]
    assert {frozenset((m["player_a"], m["player_b"])) for m in table["matches"]} == {
        frozenset(("Alex Kim", "Mira Sol")),
    }


def test_the_bracket_counts_a_match_whose_stored_spelling_differs(conn):
    group, (piotr, ewa) = _group(conn, "Piotr Wilk", "Ewa Kot")
    _played(conn, "P. Wilk", "E. Kot", "P. Wilk",
            entrant1_id=piotr, entrant2_id=ewa, winner_entrant_id=piotr)

    table = _bracket_table(group)
    assert [(row["name"], row["wins"], row["played"]) for row in table["standings"]] == [
        ("Piotr Wilk", 1, 1),
        ("Ewa Kot", 0, 1),
    ]
    assert table["matches"][0]["player_a"] == "Piotr Wilk"
    assert table["matches"][0]["winner"] == "Piotr Wilk"


def test_the_bracket_winner_follows_winner_entrant_id_for_same_name_members(conn):
    group, (first, second) = _group(conn, "Alex Kim", "Alex Kim")
    _played(conn, "Alex Kim", "Alex Kim", "Alex Kim",
            entrant1_id=first, entrant2_id=second, winner_entrant_id=second)

    table = _bracket_table(group)
    by_id = {row["entrant_id"]: row for row in table["standings"]}
    assert by_id[second]["wins"] == 1
    assert by_id[first]["losses"] == 1
    assert table["standings"][0]["entrant_id"] == second
