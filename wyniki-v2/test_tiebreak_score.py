"""Full tie-break totals: both players, including a tie-break that runs past its target."""
from wyniki.database.bracket_standings import _build_set_detail
from wyniki.services.tiebreak_score import annotate_sets, format_set_score, sets_with_tiebreak_points, tiebreak_pair


def test_a_long_set_tiebreak_keeps_both_totals():
    played = {
        "set_number": 2,
        "player1_games": 4,
        "player2_games": 5,
        "tiebreak_loser_points": 31,
        "is_super_tiebreak": False,
    }
    assert tiebreak_pair(played) == (31, 33)
    assert format_set_score(played) == "4:5(31:33)"
    assert format_set_score(played, flipped=True) == "5:4(33:31)"


def test_a_short_tiebreak_uses_the_match_target_and_does_not_guess():
    played = {"player1_games": 5, "player2_games": 4, "tiebreak_loser_points": 0}
    assert tiebreak_pair(played, tiebreak_to=7) == (7, 0)
    assert format_set_score(played, tiebreak_to=7) == "5:4(7:0)"
    to_ten = {"player1_games": 5, "player2_games": 4, "tiebreak_loser_points": 4}
    assert tiebreak_pair(to_ten, tiebreak_to=10) == (10, 4)
    assert format_set_score(to_ten, tiebreak_to=10) == "5:4(10:4)"
    assert tiebreak_pair(to_ten) is None
    assert format_set_score(to_ten) == "5:4(4)"


def test_stored_points_are_shown_as_saved():
    played = {
        "player1_games": 5,
        "player2_games": 4,
        "tiebreak_loser_points": 4,
        "player1_tiebreak_points": 10,
        "player2_tiebreak_points": 4,
    }
    assert tiebreak_pair(played) == (10, 4)
    assert format_set_score(played) == "5:4(10:4)"


def test_a_super_tiebreak_is_the_points_themselves():
    played = {
        "player1_games": 39,
        "player2_games": 37,
        "tiebreak_loser_points": 37,
        "is_super_tiebreak": True,
    }
    assert tiebreak_pair(played) == (39, 37)
    assert format_set_score(played) == "STB 39:37"
    legacy = {"set_number": 3, "player1_games": 1, "player2_games": 0, "tiebreak_loser_points": 8}
    assert format_set_score(legacy) == "STB 10:8"


def test_a_ten_point_tiebreak_is_not_rewritten_as_seven():
    played = {"player1_games": 5, "player2_games": 4, "tiebreak_loser_points": 4}
    detail = _build_set_detail(played, tiebreak_to=10)
    assert (detail["tb1"], detail["tb2"]) == (10, 4)
    unknown = _build_set_detail(played)
    assert "tb1" not in unknown
    assert unknown["tb"] == 4


def test_an_unfinished_set_has_no_tiebreak_to_invent():
    assert tiebreak_pair({"player1_games": 1, "player2_games": 1, "tiebreak_loser_points": 1}) is None
    assert format_set_score({"player1_games": 4, "player2_games": 2}) == "4:2"


def test_saving_a_result_records_both_tiebreak_totals():
    sets = annotate_sets([
        {"set_number": 1, "player1_games": 4, "player2_games": 5, "tiebreak_loser_points": 13},
        {"set_number": 2, "player1_games": 4, "player2_games": 2},
    ])
    assert sets[0]["player1_tiebreak_points"] == 13
    assert sets[0]["player2_tiebreak_points"] == 15
    assert sets[0]["tiebreak_loser_points"] == 13
    assert "player1_tiebreak_points" not in sets[1]


def test_an_umpire_save_reads_the_target_from_the_match_config():
    saved = sets_with_tiebreak_points(
        {"sets_history": [{"player1_games": 5, "player2_games": 4, "tiebreak_loser_points": 4}]},
        {"tiebreak_points": 10, "super_tiebreak_points": 10},
    )
    assert saved[0]["player1_tiebreak_points"] == 10
    assert saved[0]["player2_tiebreak_points"] == 4
