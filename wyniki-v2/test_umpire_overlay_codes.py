"""The live overlay carries stage, draw and round as soon as the match starts."""
from wyniki.services.umpire_overlay_meta import _apply_live_overlay_meta


def test_a_phase_with_no_schedule_still_names_its_round():
    court = {}
    _apply_live_overlay_meta(court, phase="Runda 2")
    assert court["history_meta"]["phase"] == "Runda 2"
    assert court["history_meta"]["stage"] == "knockout"
    assert court["history_meta"]["draw"] == "main"
    assert court["history_meta"]["round"] == "RD2"


def test_schedule_codes_win_over_the_phase_string():
    court = {}
    _apply_live_overlay_meta(court, phase="Runda 2", stage="group", draw="main", round_code="RM")
    assert court["history_meta"]["stage"] == "group"
    assert court["history_meta"]["draw"] == "main"
    assert court["history_meta"]["round"] == "RM"
