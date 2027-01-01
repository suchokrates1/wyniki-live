"""Places from 5th down, and the round reached, from who met whom."""
from __future__ import annotations

from types import SimpleNamespace

from wyniki.services.placement_draws import played_places, rounds_reached
from wyniki.services.profile_place import finish_of, played_finish


def _m(winner, loser):
    """The winner is written second on purpose: the order of a slot says nothing."""
    return {
        "player1": f"P{loser}", "player2": f"P{winner}", "winner": f"P{winner}",
        "entrant1_id": loser, "entrant2_id": winner, "winner_entrant_id": winner,
    }


def _open(left, right):
    return {**_m(left, right), "winner": None, "winner_entrant_id": None}


def _bracket(**phases):
    return {"knockout": {f"B1 — {name}": slots for name, slots in phases.items()}}


QF = [_m(1, 5), _m(2, 6), _m(3, 7), _m(4, 8)]


def test_the_match_for_fifth_counts_whatever_its_label():
    for label in ("5–8 Runda 2", "Runda 2"):
        bracket = _bracket(**{
            label: [_m(5, 7)], "7. miejsce": [_m(8, 6)], "Ćwierćfinał": QF, "5–8 Runda 1": [_m(5, 6), _m(7, 8)],
        })
        assert played_places(bracket, "B1") == {5: 5, 7: 6, 8: 7, 6: 8}


def test_a_free_pass_in_the_places_draw_still_leaves_a_match_for_fifth():
    # 8 withdrew and 7 had no first match: 5th and 6th are played, 7th and 8th are not
    bracket = _bracket(**{"Ćwierćfinał": QF, "5–8 Runda 1": [_m(5, 6)], "Runda 2": [_m(5, 7)]})
    assert played_places(bracket, "B1") == {5: 5, 7: 6}


def test_quarterfinal_losers_who_play_no_more_have_no_place():
    assert played_places(_bracket(Ćwierćfinał=QF), "B1") == {}


def test_only_the_first_places_round_leaves_the_places_open():
    bracket = _bracket(**{"Ćwierćfinał": QF, "5–8 Runda 1": [_m(5, 6), _m(7, 8)]})
    assert played_places(bracket, "B1") == {}


def test_six_losers_of_the_first_round_take_ninth_to_fourteenth():
    first = [_m(5, 9), _m(6, 10), _m(7, 11), _m(8, 12), _m(1, 13), _m(2, 14)]
    phases = {
        "Runda 1": first, "Ćwierćfinał": QF,
        "9–16 Runda 1": [_m(11, 13), _m(12, 14)], "9–16 Półfinał": [_m(9, 11), _m(10, 12)],
        "Runda 3": [_m(9, 10)], "11. miejsce": [_m(12, 11)], "13–16 Runda 1": [_m(14, 13)],
    }
    assert played_places(_bracket(**phases), "B1") == {9: 9, 10: 10, 12: 11, 11: 12, 14: 13, 13: 14}
    # while a first-round match is still open nobody can count the players behind
    phases["Runda 1"] = [*first[:-1], _open(2, 14)]
    assert 14 not in played_places(_bracket(**phases), "B1")


def test_a_consolation_draw_gives_no_place():
    bracket = _bracket(**{
        "Ćwierćfinał": QF, "Consolation Półfinał": [_m(5, 6), _m(7, 8)], "Consolation Finał": [_m(5, 7)],
        "Consolation 7. miejsce": [_m(6, 8)],
    })
    assert played_places(bracket, "B1") == {}


def test_the_round_reached_knows_a_numbered_first_round_from_a_places_match():
    bracket = _bracket(**{
        "Runda 1": [_m(5, 9), _m(6, 10)], "Ćwierćfinał": QF, "Półfinał": [_m(1, 2), _m(3, 4)],
        "Finał": [_m(1, 3)], "Runda 2": [_m(5, 6)], "Runda 3": [_m(9, 10)],
    })
    assert rounds_reached(bracket, "B1") == {
        1: "W", 3: "F", 2: "SF", 4: "SF", 5: "QF", 6: "QF", 7: "QF", 8: "QF", 9: "R16", 10: "R16",
    }


def test_another_category_does_not_mix_in():
    bracket = _bracket(**{"Ćwierćfinał": QF, "5–8 Runda 1": [_m(5, 6), _m(7, 8)]})
    bracket["knockout"]["B2 — Runda 2"] = [_m(5, 7)]
    assert played_places(bracket, "B1") == {}


def test_the_profile_shows_fifth_without_a_medal():
    bracket = _bracket(**{"Ćwierćfinał": QF, "5–8 Runda 1": [_m(5, 6), _m(7, 8)], "5–8 Runda 2": [_m(5, 7)]})
    medal, _phase, place = finish_of(bracket, SimpleNamespace(full_name="P5", entrant_ids={5}))
    assert (medal, place) == (None, 5)


def test_third_from_the_group_table_is_not_a_played_place():
    def row(entrant, wins):
        return {"name": f"P{entrant}", "entrant_id": entrant, "wins": wins, "sets_won": wins, "sets_lost": 0}

    bracket = _bracket(Półfinał=[_m(1, 2), _m(3, 4)], Finał=[_m(1, 3)])
    bracket["groups"] = [{"name": "B1 — Grupa A", "play_format": "groups_knockout", "matches": [],
                          "standings": [row(1, 3), row(2, 2), row(3, 1), row(4, 0)]}]
    loser = SimpleNamespace(full_name="P2", entrant_ids={2})
    assert finish_of(bracket, loser)[2] == 3
    assert played_finish(bracket, loser)[2] is None
