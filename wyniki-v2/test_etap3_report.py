import importlib.util
import sqlite3
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).parent / "scripts"


def _load(name):
    sys.path.insert(0, str(SCRIPTS))
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


phases = _load("etap3_phases")
report = _load("etap3_report")
disarm = _load("prodcopy_disarm")


@pytest.mark.parametrize("label, expected", [
    ("Grupowa", ("group", None, None)),
    ("Grupowa — Rewanż", ("group", "REMATCH", None)),
    ("Pucharowa", ("knockout", None, None)),
    ("semifinal", ("knockout", "SF", None)),
    ("B3 Men — 02 Ćwierćfinał", ("knockout", "QF", "B3 Men")),
    ("B1 Men — o 3. miejsce", ("knockout", "P3", "B1 Men")),
    ("B1 Men — 11. miejsce", ("knockout", "P11", "B1 Men")),
    ("B3 Men — 06 Consolation Ćwierćfinał", ("knockout", "CONS_QF", "B3 Men")),
    ("B3 Women — 04 5–8 Runda 1", ("knockout", "P5_8_R1", "B3 Women")),
    ("B1 — Grupa 2. miejsc", ("group", "PG2", "B1")),
    ("B4 - B3 MEN DOUBLES — Quarter-Final", ("knockout", "QF", "B4 - B3 MEN DOUBLES")),
    ("B4 - B3 MEN DOUBLES — 3-4 place", ("knockout", "P3", "B4 - B3 MEN DOUBLES")),
    ("B2 Mężczyźni o 5. miejsce", ("knockout", "P5", "B2 Mężczyźni")),
    ("Game in 3rd", (None, None, None)),
    (None, (None, None, None)),
])
def test_split_phase(label, expected):
    assert phases.split_phase(label) == expected


def test_category_signature_reads_both_spellings():
    assert phases.category_signature("B4 - B3 MEN DOUBLES") == phases.category_signature("B3/B4 Men Doubles")
    assert phases.category_signature("B3 Mężczyźni") == phases.category_signature("B3 Men")
    assert phases.category_signature("B3 Men") != phases.category_signature("B3 Women")
    assert phases.category_signature("Pucharowa") is None


SCHEMA = """
CREATE TABLE tournaments (id INTEGER PRIMARY KEY, name TEXT, start_date TEXT, is_simulation INTEGER, report_email TEXT);
CREATE TABLE players (id INTEGER PRIMARY KEY, tournament_id INT, name TEXT, first_name TEXT, last_name TEXT);
CREATE TABLE global_players (id INTEGER PRIMARY KEY, first_name TEXT, last_name TEXT);
CREATE TABLE tournament_categories (id INTEGER PRIMARY KEY, tournament_id INT, label TEXT);
CREATE TABLE bracket_groups (id INTEGER PRIMARY KEY, tournament_id INT, tournament_category_id INT);
CREATE TABLE bracket_group_players (id INTEGER PRIMARY KEY, group_id INT, player_id INT, team_id INT, player_name TEXT);
CREATE TABLE matches (id INTEGER PRIMARY KEY, tournament_id INT, bracket_group_id INT, phase TEXT,
                      player1_name TEXT, player2_name TEXT, winner_name TEXT);
CREATE TABLE bracket_knockout (id INTEGER PRIMARY KEY, tournament_id INT, phase TEXT,
                               player1_name TEXT, player2_name TEXT, winner_name TEXT);
CREATE TABLE tournament_schedule (id INTEGER PRIMARY KEY, tournament_id INT, bracket_group_id INT, category_name TEXT,
                                  phase TEXT, player1_name TEXT, player2_name TEXT);
CREATE TABLE match_history (id INTEGER PRIMARY KEY, tournament_id INT, match_id INT);
CREATE TABLE app_settings (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE push_subscriptions (id INTEGER PRIMARY KEY);
CREATE TABLE push_subscription_players (id INTEGER PRIMARY KEY);
CREATE TABLE panic_recipients (id INTEGER PRIMARY KEY, enabled INT);
"""


@pytest.fixture()
def copy(tmp_path):
    path = tmp_path / "copy.sqlite3"
    db = sqlite3.connect(path)
    db.executescript(SCHEMA)
    db.executescript("""
    INSERT INTO tournaments VALUES (1, 'Cup', '2026-12-04', 0, 'org@example.test');
    INSERT INTO players (tournament_id, name, first_name, last_name) VALUES
      (1, 'Anna Kowalska', 'Anna', 'Kowalska'), (1, 'Jan Nowak', 'Jan', 'Nowak'), (1, 'Ewa Zając', 'Ewa', 'Zając');
    INSERT INTO global_players (first_name, last_name) VALUES ('Piotr', 'Inny');
    INSERT INTO tournament_categories VALUES (5, 1, 'B1 Kobiety');
    INSERT INTO bracket_groups VALUES (7, 1, 5);
    INSERT INTO bracket_group_players (group_id, player_id, player_name) VALUES (7, 1, 'Anna Kowalska'), (7, NULL, 'Ewa Zajac');
    INSERT INTO matches VALUES (1, 1, 7, 'Grupowa', 'Anna Kowalska', 'ewa zając', 'Anna Kowalska');
    INSERT INTO matches VALUES (2, 1, NULL, 'B1 Kobiety — Finał', 'Nowak Jan', 'Nieznany Gracz', NULL);
    INSERT INTO bracket_knockout VALUES (1, 1, 'B1 Kobiety — Finał', 'Zwycięzca: Półfinał 1', 'Kowalska', NULL);
    INSERT INTO tournament_schedule VALUES (1, 1, NULL, 'B2 Men', 'Game in 3rd', 'Piotr Inny', 'Anna Kowalska / Jan Nowak');
    INSERT INTO match_history VALUES (1, 1, 1), (2, 1, NULL), (3, 1, 99);
    INSERT INTO app_settings VALUES ('smtp_host', 'smtp.example.test'), ('smtp_password', 'x'), ('overlay_settings', '{}');
    INSERT INTO push_subscriptions VALUES (1); INSERT INTO push_subscription_players VALUES (1);
    INSERT INTO panic_recipients VALUES (1, 1);
    """)
    db.commit()
    db.close()
    return path


def _report(path):
    db = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    return report.tournament_report(db, 1, {"piotr inny"})


def test_names_are_sorted_into_exact_loose_placeholder_and_none(copy):
    names = _report(copy)["names"]
    assert names["matches"] == {"exact": 3, "loose": 1, "none": 1}
    assert names["bracket_knockout"] == {"placeholder": 1, "loose": 1}
    assert names["tournament_schedule"] == {"loose": 1, "exact": 1}
    assert names["bracket_group_players"] == {"id": 1, "loose": 1}


def test_phases_and_history(copy):
    result = _report(copy)
    assert result["phases"]["matches"] == {"stage, round, category": 2}
    assert result["phases"]["bracket_knockout"] == {"stage, round, category": 1}
    assert result["phases"]["tournament_schedule"] == {"not understood": 1}
    assert result["history"] == {"total": 3, "no_match": 1, "dangling": 1}


def test_report_opens_the_copy_read_only(copy, capsys):
    before = copy.read_bytes()
    assert report.main([str(copy), "--details"]) == 0
    out = capsys.readouterr().out
    assert "## Nazwy" in out and "Nieznany Gracz" in out
    assert copy.read_bytes() == before


def test_disarm_clears_everything_that_reaches_people(copy):
    done = dict(disarm.disarm(copy))
    assert done == {"SMTP settings": 2, "report addresses": 1, "push subscriptions (players)": 1,
                    "push subscriptions": 1, "WhatsApp panic recipients": 1}
    db = sqlite3.connect(copy)
    assert db.execute("SELECT key FROM app_settings").fetchall() == [("overlay_settings",)]
    assert db.execute("SELECT enabled FROM panic_recipients").fetchone() == (0,)


def test_disarm_refuses_the_live_file_name(tmp_path):
    with pytest.raises(SystemExit):
        disarm.disarm(tmp_path / "wyniki.sqlite3")
