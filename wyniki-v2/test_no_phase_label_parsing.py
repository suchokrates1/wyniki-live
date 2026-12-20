"""Comparisons no longer read the stored word for group play.

The word may appear in the phase parser. A row with a stage column is read
from that column. A label with no column is read by the parser. The office
request may still ask for group matches by the word; that is the request,
not the row.

The helpers that parsed a label on their own stay gone, and so does the
phase_labels module. A knockout row is found by its codes. Use parse_phase
for a label, the columns stage, draw, round and category_id for a stored
row, and find_knockout_slot for a knockout slot.
"""
from __future__ import annotations

import ast
import io
import re
import tokenize
from pathlib import Path

from wyniki.database.phase_columns import row_is_group_stage

ROOT = Path(__file__).parent / "wyniki"
WORD = re.compile(r"grupowa", re.IGNORECASE)
PHASE_LOWER = re.compile(r"\bphase\b[^\n]{0,80}\.lower\s*\(")
REMOVED_HELPER = re.compile(
    r"\b(?:_phase_kind|_phase_rank|_split_bracket_label|_slot_phase_matches)\b"
)
PHASE_TEXT = re.compile(r"\bphase\s*=\s*\?")
PHASE_LABELS = re.compile(r"\bphase_labels\b")
IMPORT_START = re.compile(r"^\s*(?:from|import)\b")
IMPORT_MODULE = re.compile(r"""import_module\(\s*['\"][^'\"]*\bphase_labels\b""")

INSTEAD = (
    "Use parse_phase for a label, the columns stage, draw, round and category_id "
    "for a stored row, and find_knockout_slot for a knockout slot."
)

# The one phase parser.
ALLOWED_FILES = {
    "wyniki/services/phase_codes.py",
}
# The office asks for group matches by this word. The row itself is read from its stage.
ALLOWED_LINES = {
    'if {"group", "grupowa", "groups"} & wanted and is_group:',
}

# A bracket_knockout statement may bind the phase text only when the file is
# listed and the statement still contains that snippet. A second lookup in the
# same file, or the same file with the snippet removed, is still reported.
# One file, one reason. Not a directory.
TEXT_LOOKUP_ALLOW = (
    (
        "wyniki/database/knockout_slot_lookup.py",
        "stage IS NULL OR stage = ''",
        "Matches only rows whose phase columns are empty; coded rows use find_knockout_slot.",
    ),
    (
        "wyniki/database/knockout_advance.py",
        "FROM bracket_knockout WHERE tournament_id = ? AND phase = ? AND position = ?",
        "A winner_to or loser_to feed names the target slot by the phase label stored in the feed.",
    ),
    (
        "wyniki/database/entrant_reads.py",
        "CASE WHEN phase = ? THEN 0 ELSE 1 END",
        "Sorts slots so the finished match's phase label comes first; the two players still choose the slot.",
    ),
)


def _rel(path: Path, root: Path) -> str:
    return path.relative_to(root.parent).as_posix()


def _offenders(root: Path | None = None) -> list[str]:
    root = ROOT if root is None else root
    found = []
    for path in sorted(root.rglob("*.py")):
        rel = _rel(path, root)
        if rel in ALLOWED_FILES:
            continue
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            text = line.strip()
            if text in ALLOWED_LINES:
                continue
            if WORD.search(line) or PHASE_LOWER.search(line):
                found.append(f"{rel}:{number}: {text}")
    return found


def _string_literals(path: Path) -> list[tuple[int, str]] | None:
    """Python string literals, with each f-string's literal pieces joined.

    None when the file cannot be tokenized, so a broken file cannot hide a lookup.
    """
    text = path.read_text(encoding="utf-8")
    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(text).readline))
    except tokenize.TokenError:
        return None
    found: list[tuple[int, str]] = []
    index = 0
    while index < len(tokens):
        tok = tokens[index]
        if tok.type == tokenize.STRING:
            try:
                value = ast.literal_eval(tok.string)
            except (SyntaxError, ValueError):
                value = None
            if isinstance(value, str):
                found.append((tok.start[0], value))
            index += 1
            continue
        if tok.type == tokenize.FSTRING_START:
            line = tok.start[0]
            parts: list[str] = []
            depth = 1
            index += 1
            while index < len(tokens) and depth:
                kind = tokens[index].type
                if kind == tokenize.FSTRING_START:
                    depth += 1
                elif kind == tokenize.FSTRING_END:
                    depth -= 1
                elif kind == tokenize.FSTRING_MIDDLE and depth == 1:
                    parts.append(tokens[index].string)
                index += 1
            found.append((line, "".join(parts)))
            continue
        index += 1
    return found


def _removed_helpers(root: Path | None = None) -> list[str]:
    """Definitions and calls of the helpers stage 3.2 removed."""
    root = ROOT if root is None else root
    found = []
    for path in sorted(root.rglob("*.py")):
        rel = _rel(path, root)
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if REMOVED_HELPER.search(line):
                found.append(f"{rel}:{number}: {line.strip()}")
    return found


def _phase_labels_module(root: Path | None = None) -> list[str]:
    """The phase_labels module: no file under wyniki/, and no import of it."""
    root = ROOT if root is None else root
    found = [f"{_rel(path, root)}: do not bring the phase_labels module back" for path in sorted(root.rglob("phase_labels.py"))]
    for path in sorted(root.rglob("*.py")):
        rel = _rel(path, root)
        pending = False
        depth = 0
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            code = line.split("#", 1)[0]
            if not pending and IMPORT_START.match(code):
                pending = True
                depth = 0
            if pending:
                if PHASE_LABELS.search(code):
                    found.append(f"{rel}:{number}: {line.strip()}")
                depth += code.count("(") - code.count(")")
                if depth <= 0 and not code.rstrip().endswith("\\"):
                    pending = False
            elif IMPORT_MODULE.search(code) or "phase_labels.py" in code:
                found.append(f"{rel}:{number}: {line.strip()}")
    return found


def _compact(sql: str) -> str:
    return " ".join(sql.split())


def _phase_text_lookups(root: Path | None = None) -> list[str]:
    """bracket_knockout statements that bind the phase label with phase = ?."""
    root = ROOT if root is None else root
    found = []
    for path in sorted(root.rglob("*.py")):
        rel = _rel(path, root)
        literals = _string_literals(path)
        if literals is None:
            found.append(f"{rel}: cannot read the file, so a phase = ? lookup would be hidden")
            continue
        for line, value in literals:
            if "bracket_knockout" not in value or not PHASE_TEXT.search(value):
                continue
            compact = _compact(value)
            allowed = any(rel == path_ok and marker in compact for path_ok, marker, _reason in TEXT_LOOKUP_ALLOW)
            if not allowed:
                found.append(f"{rel}:{line}: {compact}")
    return found


def test_the_stored_group_word_is_not_used_to_read_a_row():
    assert _offenders() == []


def test_an_uncoded_final_that_names_a_group_is_not_group_play():
    assert row_is_group_stage({"phase": "B1 Men — Grupa A — Finał"}) is False


def test_the_stage_column_decides_when_the_label_disagrees():
    assert row_is_group_stage({"phase": "Finał", "stage": "group"}) is True


def test_removed_phase_helpers_do_not_return():
    found = _removed_helpers() + _phase_labels_module()
    assert found == [], INSTEAD + "\n" + "\n".join(found)


def test_a_knockout_row_is_not_looked_up_by_its_phase_text():
    found = _phase_text_lookups()
    allowed = "; ".join(f"{path} ({reason})" for path, _marker, reason in TEXT_LOOKUP_ALLOW)
    assert found == [], f"{INSTEAD} Listed lookups: {allowed}\n" + "\n".join(found)
