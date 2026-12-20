"""The public player profile, pinned down before it moved out of the admin module.

One career spread over two public tournaments and one private one: a group, a final
won, a third place won, a fifth place, results stored under the full name and under
the surname alone, a set lost on a tie-break, a knockout match whose phase is only
known from the live match it came from. Every number on the profile follows from
these rows, so a refactor that changes one shows up here.
"""
from __future__ import annotations

import zlib

import pytest


def _eid(name: str) -> int:
    return zlib.adler32(name.encode("utf-8")) or 1


def _stamp(bracket: dict) -> dict:
    """The profile tells people apart by entrant id. These fixtures only had names."""
    for slots in (bracket.get("knockout") or {}).values():
        for slot in slots:
            if slot.get("player1"):
                slot["entrant1_id"] = _eid(slot["player1"])
            if slot.get("player2"):
                slot["entrant2_id"] = _eid(slot["player2"])
            winner = slot.get("winner")
            if winner == slot.get("player1"):
                slot["winner_entrant_id"] = slot.get("entrant1_id")
            elif winner == slot.get("player2"):
                slot["winner_entrant_id"] = slot.get("entrant2_id")
    for group in bracket.get("groups") or []:
        for row in [*(group.get("standings") or []), *(group.get("players") or [])]:
            if isinstance(row, dict) and row.get("name"):
                row["entrant_id"] = _eid(row["name"])
    return bracket


def _finish(bracket, subject):
    from wyniki.services.profile_place import finish_of

    if not getattr(subject, "entrant_ids", None):
        subject.entrant_ids = {_eid(subject.full_name)}
    return finish_of(_stamp(bracket), subject)


def _played(database, tournament_id, ended, a, b, score_a, score_b, **extra):
    """A finished match. The profile reads this row, not a separate copy."""
    import json

    sets = extra.pop("sets_history", None)
    phase = extra.pop("phase", "Grupowa")
    category = extra.pop("category", "B1")
    match_id = extra.pop("match_id", None)
    winner = extra.pop("winner_name", None)
    finish_reason = extra.pop("finish_reason", "normal")
    if sets is None:
        sets = [
            {"player1_games": score_a[i] if i < len(score_a) else 0, "player2_games": score_b[i] if i < len(score_b) else 0}
            for i in range(max(len(score_a), len(score_b)))
        ]
    if winner is None:
        won_a = sum(1 for item in sets if item.get("player1_games", 0) > item.get("player2_games", 0))
        won_b = sum(1 for item in sets if item.get("player2_games", 0) > item.get("player1_games", 0))
        winner = a if won_a > won_b else b if won_b > won_a else None
    payload = json.dumps(sets)
    with database.db_conn() as conn:
        if match_id:
            conn.execute(
                """
                UPDATE matches
                SET winner_name = ?, finish_reason = ?, sets_history = ?, finished_at = ?,
                    updated_at = ?, duration_seconds = ?, category = ?
                WHERE id = ?
                """,
                (winner, finish_reason, payload, ended, ended, 1800, category, match_id),
            )
        else:
            match_id = conn.execute(
                """
                INSERT INTO matches (
                    court_id, player1_name, player2_name, status, tournament_id, phase,
                    finish_reason, winner_name, sets_history, created_at, updated_at,
                    finished_at, duration_seconds, category
                ) VALUES ('k1', ?, ?, 'finished', ?, ?, ?, ?, ?, ?, ?, ?, 1800, ?)
                """,
                (a, b, tournament_id, phase, finish_reason, winner, payload, ended, ended, ended, category),
            ).lastrowid
        conn.commit()
    return int(match_id)


@pytest.fixture()
def career(full_app_with_temp_db):
    from wyniki import database
    from wyniki.database.classifications import record_classification_change
    from wyniki.db_models import Match, db

    spring = database.insert_tournament("Spring Open", "2026-05-01", "2026-05-02", active=True)
    winter = database.insert_tournament("Winter Cup", "2025-12-01", "2025-12-02", active=False)
    hidden = database.insert_tournament(
        "Closed Camp", "2026-06-01", "2026-06-02", active=False, is_public=False, stats_enabled=False,
    )

    ada = database.insert_player(spring, "Ada Nowak", "B1", "PL", first_name="Ada", last_name="Nowak", gender="K")
    ewa = database.insert_player(spring, "Ewa Lis", "B1", "PL", first_name="Ewa", last_name="Lis", gender="K")
    ola = database.insert_player(spring, "Ola Kot", "B1", "CZ", first_name="Ola", last_name="Kot", gender="K")
    database.insert_player(spring, "Iza Bak", "B1", "DE", first_name="Iza", last_name="Bak", gender="K")
    database.insert_player(winter, "Ada Nowak", "B2", "PL", first_name="Ada", last_name="Nowak", gender="K")
    hidden_ada = database.insert_player(hidden, "Ada Nowak", "B1", "PL", first_name="Ada", last_name="Nowak", gender="K")

    database.save_bracket_groups(spring, [{"name": "B1 — Grupa A", "players": [ada, ewa, ola]}])
    database.save_bracket_knockout(spring, [
        {"phase": "B1 — Finał", "position": 1, "player1_name": "Ada Nowak", "player2_name": "Iza Bak", "winner_name": "Ada Nowak"},
    ])
    database.save_bracket_knockout(winter, [
        {"phase": "B2 — Półfinał", "position": 1, "player1_name": "Ada Nowak", "player2_name": "Rita Zur", "winner_name": "Rita Zur"},
        {"phase": "B2 — o 3. miejsce", "position": 1, "player1_name": "Ada Nowak", "player2_name": "Kim Lee", "winner_name": "Ada Nowak"},
    ])

    with full_app_with_temp_db.app_context():
        final = Match(
            court_id="k1", player1_name="Ada Nowak", player2_name="Iza Bak", status="finished",
            tournament_id=spring, phase="B1 — Finał", player1_sets=2, player2_sets=1,
            created_at="2026-05-02T15:00:00Z", updated_at="2026-05-02T16:00:00Z",
        )
        db.session.add(final)
        db.session.commit()
        final_id = final.id

    first_id = _played(database, spring, "2026-05-01T10:00:00Z", "Ada Nowak", "Ewa Lis", [4, 4], [1, 2], phase="Grupowa")
    # Ada is second, so her score has to be flipped
    _played(
        database, spring, "2026-05-01T12:00:00Z", "Ola Kot", "Ada Nowak", [4, 2, 10], [2, 4, 8], phase="Grupowa",
        sets_history=[
            {"player1_games": 4, "player2_games": 2},
            {"player1_games": 4, "player2_games": 5, "tiebreak_loser_points": 3},
            {"player1_games": 10, "player2_games": 8, "is_super_tiebreak": True},
        ],
    )
    _played(
        database, spring, "2026-05-02T16:00:00Z", "Ada Nowak", "Iza Bak", [4, 2, 10], [1, 4, 6],
        phase="Pucharowa", match_id=final_id,
    )
    _played(database, winter, "2025-12-02T11:00:00Z", "Rita Zur", "Ada Nowak", [4, 4], [0, 1], phase="B2 — Półfinał")
    _played(database, winter, "2025-12-02T14:00:00Z", "Ada Nowak", "Kim Lee", [4, 4], [3, 3], phase="B2 — o 3. miejsce")
    _played(database, hidden, "2026-06-01T10:00:00Z", "Ada Nowak", "Secret Rival", [4, 4], [0, 0], phase="Grupowa")
    career_ids = {"first": first_id, "final": final_id}

    entry = next(p for p in database.fetch_players(spring) if p["id"] == ada)
    gid = entry["global_player_id"]
    record_classification_change(gid, "B2", source="tournament", tournament_id=winter)
    record_classification_change(gid, "B1", source="tournament", tournament_id=hidden)
    return {
        "client": full_app_with_temp_db.test_client(), "entry": ada, "global": gid,
        "hidden_entry": hidden_ada, "matches": career_ids,
    }


def _score(sets):
    return " ".join(f"{s['g1']}:{s['g2']}" + (f"({s['tb']})" if s["tb"] is not None else "") + ("s" if s["stb"] else "") for s in sets)


def test_the_career_adds_up_over_the_public_tournaments_only(career):
    profile = career["client"].get(f"/api/players/{career['global']}/profile?global=1").get_json()

    assert profile["player"] == {
        "id": career["global"], "first_name": "Ada", "last_name": "Nowak", "full_name": "Ada Nowak",
        "gender": "K", "category": "B1", "country": "PL", "photo_url": "", "birth_date": "", "age": None,
        "global_id": career["global"], "name_audio_url": "",
    }
    assert profile["career"] == {
        "tournaments": 2, "matches": 5, "wins": 3, "losses": 2,
        "medals": {"gold": 1, "silver": 0, "bronze": 1},
        "medals_by_category": [
            {"category": "B1", "gold": 1, "silver": 0, "bronze": 0},
            {"category": "B2", "gold": 0, "silver": 0, "bronze": 1},
        ],
        "doubles": {"matches": 0, "wins": 0, "losses": 0},
    }


def test_each_tournament_shows_the_group_the_medal_and_every_match_from_her_side(career):
    profile = career["client"].get(f"/api/players/{career['global']}/profile?global=1").get_json()
    spring, winter = profile["tournaments"]

    summary = ("tournament_name", "player_class", "group_name", "group_position", "group_total",
               "medal", "knockout_phase", "matches_played", "wins", "losses")
    assert [spring[k] for k in summary] == ["Spring Open", "B1", "B1 — Grupa A", 1, 3, "gold", "B1 — Finał", 3, 2, 1]
    assert spring["place"] == 1
    assert [winter[k] for k in summary] == ["Winter Cup", "B2", None, None, None, "bronze", "B2 — o 3. miejsce", 2, 1, 1]
    assert winter["place"] == 3

    assert [(m["opponent"], m["won"], m["phase"], _score(m["score"])) for m in spring["matches"]] == [
        ("Ewa Lis", True, "Grupowa", "4:1 4:2"),
        # stored as "Kot" vs "Nowak": her side first, the tie-break and super tie-break kept
        ("Ola Kot", False, "Grupowa", "2:4 5:4(3) 8:10s"),
        # "Pucharowa" is replaced by the phase of the live match it came from
        ("Iza Bak", True, "B1 — Finał", "4:1 2:4 10:6"),
    ]
    assert [(m["opponent"], m["won"], m["phase"], _score(m["score"])) for m in winter["matches"]] == [
        ("Rita Zur", False, "B2 — Półfinał", "0:4 1:4"),
        ("Kim Lee", True, "B2 — o 3. miejsce", "4:3 4:3"),
    ]
    first = spring["matches"][0]
    assert {k: v for k, v in first.items() if not k.startswith("opponent_")} == {
        "opponent": "Ewa Lis", "score": first["score"], "won": True, "phase": "Grupowa",
        "stage": "group", "draw": "main", "round": None,
        "category": "B1", "date": "2026-05-01T10:00:00Z", "duration": 1800,
        "match_id": career["matches"]["first"],
    }
    # the opponent's global profile and country come along, for a link and a tag
    assert first["opponent_country"] == "PL"
    assert first["opponent_global_id"] is not None
    assert spring["matches"][2]["opponent_country"] == "DE"
    assert spring["city"] is not None


def test_the_class_history_does_not_name_a_private_tournament(career):
    profile = career["client"].get(f"/api/players/{career['global']}/profile?global=1").get_json()
    assert [
        (row["classification"], row["previous_classification"], row["source"], row["tournament_name"])
        for row in profile["classification_history"]
    ] == [("B1", "", "initial", None), ("B2", "B1", "tournament", "Winter Cup"), ("B1", "B2", "tournament", None)]


def test_a_tournament_entry_opens_the_same_career(career):
    client = career["client"]
    by_entry = client.get(f"/api/players/{career['entry']}/profile").get_json()
    by_global = client.get(f"/api/players/{career['global']}/profile?global=1").get_json()
    assert by_entry["player"]["id"] == career["entry"]
    assert {k: v for k, v in by_entry.items() if k != "player"} == {k: v for k, v in by_global.items() if k != "player"}


def test_an_entry_in_a_private_tournament_has_no_profile(career):
    client = career["client"]
    assert client.get(f"/api/players/{career['hidden_entry']}/profile").status_code == 404
    assert client.get("/api/players/99999/profile").status_code == 404
    assert client.get("/api/players/99999/profile?global=1").status_code == 404


def _lipski():
    from wyniki.services.profile_subject import ProfileSubject
    return ProfileSubject(
        id=47, full_name="Michał Lipski", first_name="Michał", last_name="Lipski",
        gender="M", category="B2", country="PL", global_id=47,
    )


def test_a_finished_round_robin_gives_gold_to_first_place():
    names = ["Michał Lipski", "Anna A", "Beata B"]
    matches = [
        {"player_a": "Michał Lipski", "player_b": "Anna A", "winner": "Michał Lipski"},
        {"player_a": "Michał Lipski", "player_b": "Beata B", "winner": "Michał Lipski"},
        {"player_a": "Anna A", "player_b": "Beata B", "winner": "Anna A"},
    ]
    bracket = {"groups": [{
        "name": "B2", "play_format": "round_robin",
        "players": [{"name": name} for name in names],
        "standings": [{"name": name} for name in names],
        "matches": matches,
    }], "knockout": {}}
    assert _finish(bracket, _lipski()) == ("gold", None, 1)
    bracket["groups"][0]["matches"] = matches[:1]
    assert _finish(bracket, _lipski()) == (None, None, None)


def test_losing_the_match_for_third_is_fourth_and_a_final_outranks_the_group():
    subject = _lipski()
    lost = {"knockout": {
        "B2 Mężczyźni — Półfinał": [{"player1": "Michał Lipski", "player2": "Emil Stopierzyński", "winner": "Emil Stopierzyński"}],
        "B2 Mężczyźni — o 3. miejsce": [{"player1": "Michał Lipski", "player2": "Marian Wywiórski", "winner": "Marian Wywiórski"}],
    }, "groups": []}
    assert _finish(lost, subject) == (None, "B2 Mężczyźni — o 3. miejsce", 4)
    won_fifth = {"knockout": {
        "B2 Mężczyźni o 5. miejsce": [{"player1": "Mateusz Ciborowski", "player2": "Michał Lipski", "winner": "Michał Lipski"}],
    }, "groups": []}
    assert _finish(won_fifth, subject) == (None, "B2 Mężczyźni o 5. miejsce", 5)
    # first in the group, but the category still has a final: the final decides
    names = ["Michał Lipski", "Anna A", "Beata B"]
    with_final = {"groups": [{
        "name": "B2", "play_format": "round_robin",
        "players": [{"name": name} for name in names],
        "standings": [{"name": name} for name in names],
        "matches": [
            {"player_a": "Michał Lipski", "player_b": "Anna A", "winner": "Michał Lipski"},
            {"player_a": "Michał Lipski", "player_b": "Beata B", "winner": "Michał Lipski"},
            {"player_a": "Anna A", "player_b": "Beata B", "winner": "Anna A"},
        ],
    }], "knockout": {
        "B2 — Finał": [{"player1": "Michał Lipski", "player2": "Anna A", "winner": "Anna A"}],
    }}
    # the groups are marked round robin, but a final was played, so the final decides
    assert _finish(with_final, subject) == ("silver", "B2 — Finał", 2)


def test_the_chosen_system_decides_the_gold():
    subject = _lipski()
    names = ["Michał Lipski", "Anna A", "Beata B"]
    table = {
        "players": [{"name": name} for name in names],
        "standings": [{"name": name} for name in names],
        "matches": [
            {"player_a": "Michał Lipski", "player_b": "Anna A", "winner": "Michał Lipski"},
            {"player_a": "Michał Lipski", "player_b": "Beata B", "winner": "Michał Lipski"},
            {"player_a": "Anna A", "player_b": "Beata B", "winner": "Anna A"},
        ],
    }
    # knockout: first in the group who loses the final is second, not the champion
    cup = {"groups": [{**table, "name": "B2", "play_format": "groups_knockout"}], "knockout": {
        "B2 — Finał": [{"player1": "Michał Lipski", "player2": "Anna A", "winner": "Anna A"}],
    }}
    assert _finish(cup, subject) == ("silver", "B2 — Finał", 2)
    cup["knockout"] = {}
    assert _finish(cup, subject) == (None, None, None)
    # round robin: the table stands, including when a placement match was also stored
    robin = {"groups": [{**table, "name": "B2", "play_format": "round_robin"}], "knockout": {
        "B2 — o 3. miejsce": [{"player1": "Michał Lipski", "player2": "Anna A", "winner": "Anna A"}],
    }}
    assert _finish(robin, subject) == ("gold", None, 1)


def test_english_place_labels_still_award_the_medal():
    subject = _lipski()
    third = {"knockout": {
        "B1 — third": [{"player1": "Michał Lipski", "player2": "Anna A", "winner": "Michał Lipski"}],
    }, "groups": []}
    assert _finish(third, subject) == ("bronze", "B1 — third", 3)
    fifth = {"knockout": {
        "B1 — 5th place": [{"player1": "Anna A", "player2": "Michał Lipski", "winner": "Anna A"}],
    }, "groups": []}
    assert _finish(fifth, subject) == (None, "B1 — 5th place", 6)
    # two players who finished third: the winner is 5th, not bronze
    place_group = {"knockout": {
        "B1 — Grupa 3. miejsc": [{"player1": "Michał Lipski", "player2": "Anna A", "winner": "Michał Lipski"}],
    }, "groups": []}
    assert _finish(place_group, subject) == (None, "B1 — Grupa 3. miejsc", 5)


def test_a_smaller_later_place_group_continues_after_the_earlier_players():
    def pair(a, b, winner):
        return {"player1": a, "player2": b, "winner": winner, "sets": [{"g1": 4, "g2": 1}, {"g1": 4, "g2": 2}]}
    bracket = {"knockout": {
        "B1 — Grupa 1. miejsc": [pair("A1", "B1", "A1"), pair("A1", "C1", "A1"), pair("B1", "C1", "B1")],
        "B1 — Grupa 2. miejsc": [pair("A2", "B2", "A2"), pair("A2", "C2", "A2"), pair("B2", "C2", "B2")],
        "B1 — Grupa 3. miejsc": [pair("Michał Lipski", "Anna A", "Michał Lipski")],
    }, "groups": []}
    assert _finish(bracket, _lipski()) == (None, "B1 — Grupa 3. miejsc", 7)


def _person(full_name, last_name):
    from wyniki.services.profile_subject import ProfileSubject
    return ProfileSubject(
        id=1, full_name=full_name, first_name=full_name.split()[0], last_name=last_name,
        gender="", category="B3", country="PL", global_id=1,
    )


def test_semifinal_losers_take_third_from_the_group_table_when_nobody_plays_for_it():
    def row(name, wins, set_diff):
        return {"name": name, "wins": wins, "set_diff": set_diff, "game_diff": 0, "sets_won": 0, "sets_lost": 0, "games_won": 0, "games_lost": 0}
    bracket = {
        "tournament": {"table_order": "wins_sets_games"},
        "groups": [
            {"name": "B3 — Grupa A", "standings": [row("Tomasz Błoński", 3, 6), row("Zbigniew Haftka", 2, 2)], "matches": []},
            {"name": "B3 — Grupa B", "standings": [row("Dajana Zgrzebska", 3, 6), row("Andrzej Rybitwa", 1, 0)], "matches": [
                {"player_a": "Dajana Zgrzebska", "player_b": "Andrzej Rybitwa", "winner": "Dajana Zgrzebska"},
            ]},
        ],
        "knockout": {
            "B3 — Półfinał": [
                {"player1": "Tomasz Błoński", "player2": "Andrzej Rybitwa", "winner": "Tomasz Błoński"},
                {"player1": "Dajana Zgrzebska", "player2": "Zbigniew Haftka", "winner": "Zbigniew Haftka"},
            ],
            "B3 — Finał": [{"player1": "Tomasz Błoński", "player2": "Zbigniew Haftka", "winner": "Tomasz Błoński"}],
        },
    }
    assert _finish(bracket, _person("Dajana Zgrzebska", "Zgrzebska")) == ("bronze", None, 3)
    assert _finish(bracket, _person("Andrzej Rybitwa", "Rybitwa")) == (None, None, 4)
    assert _finish(bracket, _person("Tomasz Błoński", "Błoński")) == ("gold", "B3 — Finał", 1)
    # the same wins: the head-to-head rule follows the group match, the default rule follows sets
    level = {
        "tournament": {"table_order": "wins_sets_games"},
        "groups": [{"name": "B3 — Grupa A", "standings": [
            row("Anna A", 1, 0), row("Beata B", 1, 4),
        ], "matches": [{"player_a": "Anna A", "player_b": "Beata B", "winner": "Anna A"}]}],
        "knockout": {"B3 — Półfinał": [
            {"player1": "Cezary C", "player2": "Anna A", "winner": "Cezary C"},
            {"player1": "Beata B", "player2": "Dawid D", "winner": "Dawid D"},
        ]},
    }
    assert _finish(level, _person("Beata B", "Beata")) == ("bronze", None, 3)
    level["tournament"]["table_order"] = "wins_h2h_sets_games"
    assert _finish(level, _person("Anna A", "Anna")) == ("bronze", None, 3)
    assert _finish(level, _person("Beata B", "Beata")) == (None, None, 4)
    # a bronze match that was actually played keeps its result
    bracket["knockout"]["B3 — o 3. miejsce"] = [
        {"player1": "Dajana Zgrzebska", "player2": "Andrzej Rybitwa", "winner": "Andrzej Rybitwa"},
    ]
    assert _finish(bracket, _person("Andrzej Rybitwa", "Rybitwa")) == ("bronze", "B3 — o 3. miejsce", 3)
    assert _finish(bracket, _person("Dajana Zgrzebska", "Zgrzebska")) == (None, "B3 — o 3. miejsce", 4)


def test_place_group_order_follows_the_tournament_table_rule():
    from wyniki.services.place_group_draw import ordered_place_group
    slots = [
        {"player1": "A", "player2": "B", "winner": "A", "sets": [{"g1": 4, "g2": 2}, {"g1": 2, "g2": 4}, {"g1": 4, "g2": 1}]},
        {"player1": "A", "player2": "D", "winner": "A", "sets": [{"g1": 4, "g2": 1}, {"g1": 1, "g2": 4}, {"g1": 4, "g2": 0}]},
        {"player1": "C", "player2": "A", "winner": "C", "sets": [{"g1": 4, "g2": 2}, {"g1": 4, "g2": 2}]},
        {"player1": "B", "player2": "C", "winner": "B", "sets": [{"g1": 4, "g2": 0}, {"g1": 4, "g2": 0}]},
        {"player1": "B", "player2": "D", "winner": "B", "sets": [{"g1": 4, "g2": 0}, {"g1": 4, "g2": 0}]},
        {"player1": "D", "player2": "C", "winner": "D", "sets": [{"g1": 4, "g2": 3}, {"g1": 4, "g2": 3}]},
    ]
    stamped = _stamp({"knockout": {"group": slots}})["knockout"]["group"]
    assert ordered_place_group(stamped)[:2] == ["B", "A"]
    assert ordered_place_group(stamped, "wins_h2h_sets_games")[:2] == ["A", "B"]


def test_the_first_place_group_gives_gold_to_its_winner():
    slots = [
        {"player1": "Michał Lipski", "player2": "Anna A", "winner": "Michał Lipski", "sets": [{"g1": 10, "g2": 7}]},
        {"player1": "Michał Lipski", "player2": "Beata B", "winner": "Michał Lipski", "sets": [{"g1": 10, "g2": 5}]},
        {"player1": "Anna A", "player2": "Beata B", "winner": "Anna A", "sets": [{"g1": 10, "g2": 8}]},
    ]
    bracket = {"knockout": {"B1 — Grupa 1. miejsc": slots}, "groups": []}
    assert _finish(bracket, _lipski()) == ("gold", "B1 — Grupa 1. miejsc", 1)
    slots.pop()
    assert _finish(bracket, _lipski()) == (None, None, None)


def test_a_match_played_on_the_tablet_carries_its_id_for_the_link_to_its_statistics(career):
    profile = career["client"].get(f"/api/players/{career['global']}/profile?global=1").get_json()
    matches = [m for t in profile["tournaments"] for m in t["matches"]]
    assert {m["match_id"] for m in matches} >= {career["matches"]["first"], career["matches"]["final"]}


def test_a_namesakes_match_saved_under_the_surname_stays_off_the_profile(career, full_app_with_temp_db):
    """Stage 3.1: the ids tell two Nowaks apart, where the surname alone could not."""
    from wyniki import database
    from wyniki.db_models import Match, db

    spring = next(t["id"] for t in database.fetch_tournaments() if t["name"] == "Spring Open")
    database.insert_player(spring, "Piotr Nowak", "B1", "PL", first_name="Piotr", last_name="Nowak", gender="M")
    with full_app_with_temp_db.app_context():
        match = Match(court_id="k2", player1_name="Piotr Nowak", player2_name="Ewa Lis", status="finished",
                      tournament_id=spring, phase="Grupowa", player1_sets=2, player2_sets=0,
                      created_at="2026-05-01T17:00:00Z", updated_at="2026-05-01T18:00:00Z")
        db.session.add(match)
        db.session.commit()
        match_id = match.id
    _played(database, spring, "2026-05-01T18:00:00Z", "Piotr Nowak", "Ewa Lis", [4, 4], [0, 0], phase="Grupowa", match_id=match_id)

    profile = career["client"].get(f"/api/players/{career['global']}/profile?global=1").get_json()
    matches = [m for t in profile["tournaments"] for m in t["matches"]]
    assert match_id not in {m["match_id"] for m in matches}, "Piotr's match is not on Ada's profile"
    assert profile["career"]["matches"] == 5, "Ada's own five public results stay"


def test_doubles_are_shown_apart_from_singles_with_their_own_record(career, full_app_with_temp_db):
    """A pair she played in brings its matches to the profile, in their own list and sums."""
    from wyniki import database
    from wyniki.database.connection import db_conn
    from wyniki.db_models import Match, db

    spring = next(t["id"] for t in database.fetch_tournaments() if t["name"] == "Spring Open")
    ewa = next(p["id"] for p in database.fetch_players(spring) if p["name"] == "Ewa Lis")
    with db_conn() as conn:
        category = conn.execute("INSERT INTO tournament_categories (tournament_id, label, is_doubles) VALUES (?, 'Debel', 1)",
                                (spring,)).lastrowid
        for first, second, label in ((career["entry"], ewa, "Ada Nowak / Ewa Lis"), (None, None, "Ola Kot / Iza Bak")):
            if first is None:
                first, second = (next(p["id"] for p in database.fetch_players(spring) if p["name"] == n) for n in ("Ola Kot", "Iza Bak"))
            conn.execute("INSERT INTO tournament_teams (tournament_id, category_id, player1_id, player2_id, display_name, pair_key) "
                         "VALUES (?, ?, ?, ?, ?, ?)", (spring, category, first, second, label, f"{first}:{second}"))
        conn.commit()
    with full_app_with_temp_db.app_context():
        match = Match(court_id="k3", player1_name="Ola Kot / Iza Bak", player2_name="Ada Nowak / Ewa Lis",
                      status="finished", tournament_id=spring, phase="Debel — Finał", player1_sets=0, player2_sets=2,
                      created_at="2026-05-02T10:00:00Z", updated_at="2026-05-02T11:00:00Z")
        db.session.add(match)
        db.session.commit()
        match_id = match.id
    _played(database, spring, "2026-05-02T11:00:00Z", "Ola Kot / Iza Bak", "Ada Nowak / Ewa Lis", [1, 2], [4, 4],
            phase="Debel — Finał", match_id=match_id)
    with full_app_with_temp_db.app_context():
        walkover = Match(court_id="k3", player1_name="Ada Nowak / Ewa Lis", player2_name="Ola Kot / Iza Bak",
                         status="finished", tournament_id=spring, phase="Grupowa",
                         created_at="2026-05-01T10:00:00Z", updated_at="2026-05-01T10:05:00Z")
        db.session.add(walkover)
        db.session.commit()
        walkover_id = walkover.id
    _played(database, spring, "2026-05-01T10:05:00Z", "Ada Nowak / Ewa Lis", "Ola Kot / Iza Bak", [], [],
            phase="Grupowa", match_id=walkover_id, finish_reason="walkover", winner_name="Ada Nowak / Ewa Lis")

    profile = career["client"].get(f"/api/players/{career['global']}/profile?global=1").get_json()
    assert profile["career"]["matches"] == 5, "singles numbers do not change"
    assert profile["career"]["doubles"] == {"matches": 2, "wins": 2, "losses": 0}, "the walkover counts as won"
    played = next(t for t in profile["tournaments"] if t["tournament_id"] == spring)
    assert match_id not in {m["match_id"] for m in played["matches"]}
    walkover_row, pair_match = played["doubles"]
    assert walkover_row["side"] == "Ada Nowak / Ewa Lis" and walkover_row["won"]
    assert pair_match["side"] == "Ada Nowak / Ewa Lis" and pair_match["opponent"] == "Ola Kot / Iza Bak"
    assert pair_match["won"] and pair_match["score"][0]["g1"] == 4, "told from her pair's side"


def test_an_opponent_saved_under_her_surname_does_not_flip_her_side(career, full_app_with_temp_db):
    from wyniki import database
    from wyniki.db_models import Match, db

    spring = next(t["id"] for t in database.fetch_tournaments() if t["name"] == "Spring Open")
    database.insert_player(spring, "Piotr Nowak", "B1", "PL", first_name="Piotr", last_name="Nowak", gender="M")
    with full_app_with_temp_db.app_context():
        match = Match(court_id="k4", player1_name="Ada Nowak", player2_name="Piotr Nowak", status="finished",
                      tournament_id=spring, phase="Grupowa", player1_sets=0, player2_sets=2,
                      created_at="2026-05-01T19:00:00Z", updated_at="2026-05-01T20:00:00Z")
        db.session.add(match)
        db.session.commit()
        match_id = match.id
    _played(
        database, spring, "2026-05-01T20:00:00Z", "Ada Nowak", "Piotr Nowak", [1, 2], [4, 4],
        phase="Grupowa", match_id=match_id,
    )

    profile = career["client"].get(f"/api/players/{career['global']}/profile?global=1").get_json()
    [row] = [m for t in profile["tournaments"] for m in t["matches"] if m["match_id"] == match_id]
    assert row["opponent"] == "Piotr Nowak" and row["won"] is False
    assert _score(row["score"]) == "1:4 2:4"


def test_place_labels_read_by_the_phase_parser():
    """Stage 3.2: "7. miejsce" without "o", "11th place" and "3-4 place" decide the place too."""
    subject = _lipski()
    def one(phase, winner):
        return {"knockout": {phase: [{"player1": "Michał Lipski", "player2": "Anna A", "winner": winner}]}, "groups": []}
    assert _finish(one("B1 Men — 7. miejsce", "Michał Lipski"), subject) == (None, "B1 Men — 7. miejsce", 7)
    assert _finish(one("B1 MEN — 11th place", "Anna A"), subject) == (None, "B1 MEN — 11th place", 12)
    assert _finish(one("B4 - B3 MEN — 3-4 place", "Michał Lipski"), subject) == ("bronze", "B4 - B3 MEN — 3-4 place", 3)
    # a consolation draw's places are not the player's finish
    assert _finish(one("B1 Men — Consolation o 3. miejsce", "Michał Lipski"), subject) == (None, None, None)


def test_a_doubles_final_is_not_the_singles_finish():
    """The pair's name holds the player's; before, a doubles gold showed as the singles 1st."""
    bracket = {"knockout": {
        "B1 Men Doubles — Finał": [{"player1": "Michał Lipski / Jan B", "player2": "Anna A / Ewa C", "winner": "Michał Lipski / Jan B"}],
        "B1 Men — 7. miejsce": [{"player1": "Anna A", "player2": "Michał Lipski", "winner": "Anna A"}],
    }, "groups": []}
    assert _finish(bracket, _lipski()) == (None, "B1 Men — 7. miejsce", 8)
    only_doubles = {"knockout": {k: v for k, v in bracket["knockout"].items() if "Doubles" in k}, "groups": []}
    assert _finish(only_doubles, _lipski()) == (None, None, None)
