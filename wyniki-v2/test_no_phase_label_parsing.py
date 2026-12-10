"""Comparisons no longer read the stored word for group play.

The word may appear in the phase parser and in the old parser (removed in the
next step). A row with a stage column is read from that column. A label with
no column is read by the parser. The office request may still ask for group
matches by the word; that is the request, not the row.
"""
from __future__ import annotations

import re
from pathlib import Path

from wyniki.database.phase_columns import row_is_group_stage

ROOT = Path(__file__).parent / "wyniki"
WORD = re.compile(r"grupowa", re.IGNORECASE)
PHASE_LOWER = re.compile(r"\bphase\b[^\n]{0,80}\.lower\s*\(")

# The parser, and the old parser that the next step deletes.
ALLOWED_FILES = {
    "wyniki/services/phase_codes.py",
    "wyniki/database/phase_labels.py",
}
# The office asks for group matches by this word. The row itself is read from its stage.
ALLOWED_LINES = {
    'if {"group", "grupowa", "groups"} & wanted and is_group:',
}


def _offenders() -> list[str]:
    found = []
    for path in sorted(ROOT.rglob("*.py")):
        rel = path.relative_to(ROOT.parent).as_posix()
        if rel in ALLOWED_FILES:
            continue
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            text = line.strip()
            if text in ALLOWED_LINES:
                continue
            if WORD.search(line) or PHASE_LOWER.search(line):
                found.append(f"{rel}:{number}: {text}")
    return found


def test_the_stored_group_word_is_not_used_to_read_a_row():
    assert _offenders() == []


def test_an_uncoded_final_that_names_a_group_is_not_group_play():
    assert row_is_group_stage({"phase": "B1 Men — Grupa A — Finał"}) is False


def test_the_stage_column_decides_when_the_label_disagrees():
    assert row_is_group_stage({"phase": "Finał", "stage": "group"}) is True
