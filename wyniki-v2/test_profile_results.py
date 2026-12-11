import zlib
from types import SimpleNamespace

from wyniki.services.history_results import result_winner
from wyniki.services.profile_place import finish_of


def _eid(name: str) -> int:
    return zlib.adler32(name.encode("utf-8")) or 1


def _row(sets, score_a, score_b):
    return SimpleNamespace(player_a="Rafał Sudoł", player_b="Sławomir Tolak-Ciszewski",
                           sets_history=sets, score_a=score_a, score_b=score_b)


def test_a_super_tiebreak_left_out_of_the_score_arrays_still_decides_the_match():
    # Leszno 2026: score_a / score_b kept two sets, the super tie-break lives only in the set history
    row = _row(
        [
            {"player1_games": 5, "player2_games": 3},
            {"player1_games": 2, "player2_games": 4},
            {"player1_games": 10, "player2_games": 6, "is_super_tiebreak": True},
        ],
        [5, 2],
        [3, 4],
    )
    assert result_winner(row) == "Rafał Sudoł"


def test_without_a_set_history_the_score_arrays_decide():
    assert result_winner(_row(None, [4, 4], [1, 2])) == "Rafał Sudoł"
    assert result_winner(_row(None, [4, 1], [1, 4])) is None


class _Subject:
    def __init__(self, name):
        self.full_name = name
        self.entrant_ids = {_eid(name)}


def _slot(p1, p2, winner):
    entrant1, entrant2 = _eid(p1), _eid(p2)
    winner_id = entrant1 if winner == p1 else entrant2 if winner == p2 else None
    return {
        "player1": p1, "player2": p2, "winner": winner,
        "entrant1_id": entrant1, "entrant2_id": entrant2, "winner_entrant_id": winner_id,
    }


def test_a_consolation_final_is_not_a_medal():
    bracket = {"knockout": {
        "B1 Men — Consolation Finał": [_slot("Luca Parravano", "Rafał Sudoł", "Luca Parravano")],
        "B1 Men — 07 Consolation Półfinał": [_slot("Rafał Sudoł", "Sławomir Tolak-Ciszewski", "Rafał Sudoł")],
    }}
    assert finish_of(bracket, _Subject("Rafał Sudoł"))[:2] == (None, None)


def test_placement_draws_do_not_count_as_the_main_semifinal():
    bracket = {"knockout": {
        "B1 Men — 10 9–16 Półfinał": [_slot("Renzo Del Cont", "Justas Pažarauskas", "Renzo Del Cont")],
    }}
    assert finish_of(bracket, _Subject("Renzo Del Cont"))[:2] == (None, None)


def test_the_main_final_is_still_gold_or_silver():
    bracket = {"knockout": {"B1 Men — Finał": [_slot("Naqi Rizvi", "Jani Kallunki", "Jani Kallunki")]}}
    assert finish_of(bracket, _Subject("Jani Kallunki"))[0] == "gold"
    assert finish_of(bracket, _Subject("Naqi Rizvi"))[0] == "silver"


def test_a_quarterfinal_is_not_a_final_though_it_ends_in_one():
    # Wilno 2026: Sudoł lost the B1 doubles quarterfinal and the profile called it silver
    bracket = {"knockout": {
        "B1 Men Doubles — Ćwierćfinał": [_slot("Rafał Sudoł / Bernd Wiebe", "Renzo Del Cont / Luca Parravano", "Renzo Del Cont / Luca Parravano")],
        "B1 Men Doubles — Quarterfinal": [_slot("Rafał Sudoł / Bernd Wiebe", "X Y / Z W", "X Y / Z W")],
    }}
    assert finish_of(bracket, _Subject("Rafał Sudoł"))[0] is None


def test_a_round_of_sixteen_is_not_the_final():
    lost = {"knockout": {"B1 Men — 1/8 finału": [_slot("Michał Lipski", "Anna A", "Anna A")]}}
    won = {"knockout": {"B1 Men — 1/16 finału": [_slot("Michał Lipski", "Anna A", "Michał Lipski")]}}
    assert finish_of(lost, _Subject("Michał Lipski")) == (None, None, None)
    assert finish_of(won, _Subject("Michał Lipski")) == (None, None, None)


def test_a_slash_in_the_category_name_still_leaves_the_final():
    final = {"knockout": {"B3/4 Mixed — Finał": [_slot("Anna A", "Michał Lipski", "Michał Lipski")]}}
    assert finish_of(final, _Subject("Michał Lipski")) == ("gold", "B3/4 Mixed — Finał", 1)
    early = {"knockout": {"B3/4 Mixed — 1/8 finału": [_slot("Michał Lipski", "Anna A", "Anna A")]}}
    assert finish_of(early, _Subject("Michał Lipski")) == (None, None, None)
