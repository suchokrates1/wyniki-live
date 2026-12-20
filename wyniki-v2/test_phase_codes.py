"""Stage 3.2: every phase label seen in production (2026-12-09 copy) reads as codes."""
from __future__ import annotations

import pytest

from wyniki.services.phase_codes import PhaseCode, category_signature, label_category, parse_phase

K, G = "knockout", "group"

SEEN = {
    "Grupowa": (G, "main", None),
    "Grupowa — Rewanż": (G, "main", "RM"),
    "Rewanż": (G, "main", "RM"),
    "Grupa 1. miejsc": (G, "place_group", "PG1"),
    "Grupa 3. miejsc": (G, "place_group", "PG3"),
    "Finał": (K, "main", "F"),
    "Final": (K, "main", "F"),
    "final": (K, "main", "F"),
    "Półfinał": (K, "main", "SF"),
    "semifinal": (K, "main", "SF"),
    "Semi-Final": (K, "main", "SF"),
    "Ćwierćfinał": (K, "main", "QF"),
    "Quarter-Final": (K, "main", "QF"),
    "o 3. miejsce": (K, "main", "P3"),
    "third_place": (K, "main", "P3"),
    "Game in 3rd": (K, "main", "P3"),
    "3-4 place": (K, "main", "P3"),
    "o 5. miejsce": (K, "main", "P5"),
    "o 7. miejsce": (K, "main", "P7"),
    "7. miejsce": (K, "main", "P7"),
    "7th place": (K, "main", "P7"),
    "11. miejsce": (K, "main", "P11"),
    "11th place": (K, "main", "P11"),
    "Pucharowa": (K, "main", None),
    "Runda 1": (K, "main", "RD1"),
    "Runda 3": (K, "main", "RD3"),
    "R2": (K, "main", "RD2"),
    "01 Runda 1": (K, "main", "RD1"),
    "02 Ćwierćfinał": (K, "main", "QF"),
    "03 Półfinał": (K, "main", "SF"),
    "04 5–8 Runda 1": (K, "P5_8", "RD1"),
    "04 5–8 Runda 2": (K, "P5_8", "RD2"),
    "05 7. miejsce": (K, "main", "P7"),
    "06 Consolation Ćwierćfinał": (K, "consolation", "QF"),
    "07 Consolation Półfinał": (K, "consolation", "SF"),
    "Consolation Finał": (K, "consolation", "F"),
    "Consolation o 3. miejsce": (K, "consolation", "P3"),
    "Consolation Runda 2": (K, "consolation", "RD2"),
    "Consolation 7. miejsce": (K, "consolation", "P7"),
    "08 Consolation 5–8": (K, "consolation", "P5_8"),
    "08 Consolation 5–8 Runda 2": (K, "consolation.P5_8", "RD2"),
    "08 Consolation 7. miejsce": (K, "consolation", "P7"),
    "09 9–16 Runda 1": (K, "P9_16", "RD1"),
    "10 9–16 Półfinał": (K, "P9_16", "SF"),
    "11 13–16 Runda 1": (K, "P13_16", "RD1"),
    # what the draw builder writes today
    "1/8 finału": (K, "main", "R16"),
    "o miejsca 5–8": (K, "main", "P5_8"),
    "Pocieszenie Ćwierćfinał": (K, "consolation", "QF"),
}


@pytest.mark.parametrize("label,codes", SEEN.items())
def test_each_label_seen_in_production_reads_as_codes(label, codes):
    assert parse_phase(label) == PhaseCode(*codes)


def test_the_category_comes_off_the_front():
    assert parse_phase("B1 Men — 06 Consolation Ćwierćfinał") == PhaseCode(K, "consolation", "QF", "B1 Men")
    assert parse_phase("B2 Mężczyźni — o 3. miejsce") == PhaseCode(K, "main", "P3", "B2 Mężczyźni")
    # an older import without the dash
    assert parse_phase("B4 Mężczyźni o 7. miejsce") == PhaseCode(K, "main", "P7", "B4 Mężczyźni")
    assert parse_phase("B1 Men Doubles Finał") == PhaseCode(K, "main", "F", "B1 Men Doubles"), "the whole category"
    assert parse_phase("B1 Men Semifinals Extra") is None, "a round word inside a longer text is not a round"
    assert parse_phase("B1 Men — Grupa A — Finał") == PhaseCode(K, "main", "F", "B1 Men — Grupa A")


@pytest.mark.parametrize("label", ["", None, "  ", "2", "Mecz pokazowy"])
def test_a_label_that_does_not_say_gives_none(label):
    assert parse_phase(label) is None


@pytest.mark.parametrize("label,group,first_round", [
    ("Grupowa", True, True),
    ("Grupowa — Rewanż", True, False),
    ("Gruppenphase", True, True),
    ("poule", True, True),
    ("Grupowa — Rückspiel", True, False),
    ("Dogrywka", True, False),
    ("B1 — Grupa 1. miejsc", False, False),
    ("B1 Men — Finał", False, False),
    ("", False, False),
])
def test_group_play_in_the_office_and_tablet_languages(label, group, first_round):
    """Stage 3.2: is_group_stage_phase and the "== 'Grupowa'" checks read the parser."""
    from wyniki.database.bracket_phase import is_group_stage_phase
    from wyniki.services.phase_codes import is_group_play

    assert is_group_stage_phase(label) is group
    assert is_group_play(label, rematch=False) is first_round


@pytest.mark.parametrize("label,expected", [
    ("B3 Men — 02 Ćwierćfinał", PhaseCode(K, "main", "QF", "B3 Men")),
    ("B1 Men — 11. miejsce", PhaseCode(K, "main", "P11", "B1 Men")),
    ("B3 Women — 04 5–8 Runda 1", PhaseCode(K, "P5_8", "RD1", "B3 Women")),
    ("B1 — Grupa 2. miejsc", PhaseCode(G, "place_group", "PG2", "B1")),
    ("B4 - B3 MEN DOUBLES — Quarter-Final", PhaseCode(K, "main", "QF", "B4 - B3 MEN DOUBLES")),
    ("B4 - B3 MEN DOUBLES — 3-4 place", PhaseCode(K, "main", "P3", "B4 - B3 MEN DOUBLES")),
    ("B2 Mężczyźni o 5. miejsce", PhaseCode(K, "main", "P5", "B2 Mężczyźni")),
    ("Game in 3rd", PhaseCode(K, "main", "P3", "")),
])
def test_labels_the_old_parser_read(label, expected):
    """The stage 3.0 parser's cases, in the one parser's codes."""
    assert parse_phase(label) == expected


def test_category_signature_reads_both_spellings():
    assert category_signature("B4 - B3 MEN DOUBLES") == category_signature("B3/B4 Men Doubles")
    assert category_signature("B3 Mężczyźni") == category_signature("B3 Men")
    assert category_signature("B3 Men") != category_signature("B3 Women")
    assert category_signature("Pucharowa") is None


def test_an_unread_round_still_names_its_category():
    assert label_category("B3/B4 Women Doubles — not a round") == "B3/B4 Women Doubles"
    assert label_category("Grupowa — Rewanż") == ""
    assert label_category("B1 Men — Finał") == "B1 Men"
    assert label_category("B3/B4 Women Doubles — Grupa A — Finał") == "B3/B4 Women Doubles"
    assert label_category("B1 Men — Group B — Semifinal") == "B1 Men"


@pytest.mark.parametrize("label,round_code", [
    ("B1 — third", "P3"), ("B1 — trzecie miejsce", "P3"), ("Match for 3rd place", "P3"),
    ("B1 — fifth", "P5"), ("Match for 7th place", "P7"),
])
def test_worded_place_matches(label, round_code):
    from wyniki.services.phase_codes import parse_phase
    assert parse_phase(label).round == round_code
