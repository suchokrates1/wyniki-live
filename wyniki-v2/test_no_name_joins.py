"""No SQL finds or connects a row by a player-name column.

Name columns stay a display snapshot. A new comparison in WHERE, ON, AND or OR
fails this test unless the function is on the allow-list. A fallback entry must
also read an entrant id, so the name is not the only key: that is what fails on
the code this change replaced.
"""
from __future__ import annotations

import ast
import re
from pathlib import Path

ROOT = Path(__file__).parent
PACKAGE = ROOT / "wyniki"
COLUMNS = (
    "player1_name", "player2_name", "winner_name", "player_name",
    "player_a", "player_b", "injured_player_name",
)
COLUMN = re.compile(r"\b(" + "|".join(COLUMNS) + r")\b")
COMPARATOR = re.compile(r"^(=|!=|<>|LIKE\b|IN\b|IS\b|GLOB\b|NOT\b)", re.I)
CLAUSE_END = re.compile(r"\b(ORDER\s+BY|GROUP\s+BY|LIMIT|UNION)\b", re.I)
ID_MARK = re.compile(r"\bentrant(?:1_id|2_id|_id)\b")

# (path, qualname) -> reason. needs_id: the function must also mention an entrant id,
# which the name-only version of that function does not.
ALLOW: dict[tuple[str, str], str] = {
    ("wyniki/database/entrant_reads.py", "knockout_slots"):
        "presence: a slot is a candidate when both display names are filled, and undecided when winner_name is empty. Which slot is chosen by entrant id in _pick.",
    ("wyniki/database/schedule.py", "find_suggested_schedule_match"):
        "presence: a plan row can be offered to the umpire only when both display names are filled. It does not identify a person.",
    ("wyniki/database/entrants.py", "delete_junk_matches"):
        "fingerprint: one known junk match, together with its id and the microsecond it was created. The marker makes the delete a no-op on any other database.",
    ("wyniki/database/brackets.py", "_find_group_matches"):
        "name-answer: the old group-table lookup. group_matches in entrant_reads compares it, logs group_matches, and the ids win when every member has an entrant id. A match with a side missing an id is still counted. Production matches get those ids from the trigger; archive match_history is not this table.",
    ("wyniki/services/teams.py", "sql_two_sided_name_match"):
        "name-answer: the name fragment. Callers put entrant ids in front of it and keep it for a row that has none.",
    ("wyniki/database/schedule.py", "_schedule_pair_clause"):
        "name-answer: builds that fragment for the plan. pair_clause_for puts the entrant ids in front of it.",
    ("wyniki/database/brackets.py", "detect_bracket_context._find_explicit_phase"):
        "fallback: the phase of a pair. Entrant ids pick the row; the name and surname comparisons stay for a row with none and are logged as bracket_phase.",
    ("wyniki/database/brackets.py", "swap_knockout_players"):
        "fallback: whether either player already has a decided knockout. winner_name IS NOT NULL means the slot was decided. Who played it is the entrant id; the name IN stays when a side has no id and is logged as knockout_played.",
    ("wyniki/database/brackets.py", "_detect_knockout_result"):
        "fallback: the finished match of a knockout slot. Entrant ids pick it; names, including the surname form, stay when the slot or the match has none and are logged as knockout_result.",
    ("wyniki/database/brackets.py", "_detect_knockout_result._fetch_finished_match"):
        "fallback: the same read, the query that carries the name comparison.",
    ("wyniki/database/schedule_forecast.py", "measured_matches_for_model"):
        "fallback: a timed match's player, for the duration model. The entrant id joins the entry; the name joins only when that id is missing or as the check logged as forecast_player. Two entries with one name do not both attach.",
    ("wyniki/database/players.py", "_sync_player_name_across_tournament"):
        "fallback: a renamed entry's display snapshot. Rows are found by player id or entrant id. The old name updates only a row whose id is missing, and a namesake that already has an id is left and logged as rename_group or rename_schedule.",
    ("wyniki/database/orm_rows.py", "finished_pair_match"):
        "fallback: the office's 'this pair already has a result'. Entrant ids pick the match; the name comparison stays when the caller has no ids and is logged as office_pair.",
    ("wyniki/database/entrant_office.py", "finished_group_pair"):
        "fallback: which group members the office named. Passed entrant ids win. player_name IN remains only when the caller has no ids, which is how a typed pair is resolved, and the match itself is then read by those ids.",
    ("wyniki/database/public_profiles.py", "counting_history_for"):
        "name-answer: history rows of a public profile. match_history has no entrant id; archive rows (no match behind them) can only be found by player_a and player_b. A linked match is judged by entrant id in the profile and a difference is logged as profile_results.",
    ("wyniki/database/entrant_triggers.py", "_statements"):
        "writer: when a name is stored, the trigger fills the entrant id from the one entrant of that tournament with that name. It does not choose which match a read returns. An ambiguous name stays empty.",
}

NEEDS_ID = {
    ("wyniki/database/brackets.py", "detect_bracket_context._find_explicit_phase"),
    ("wyniki/database/brackets.py", "swap_knockout_players"),
    ("wyniki/database/brackets.py", "_detect_knockout_result"),
    ("wyniki/database/brackets.py", "_detect_knockout_result._fetch_finished_match"),
    ("wyniki/database/schedule_forecast.py", "measured_matches_for_model"),
    ("wyniki/database/players.py", "_sync_player_name_across_tournament"),
    ("wyniki/database/orm_rows.py", "finished_pair_match"),
}

# The name answer lives in another function. That function must be the one that reads by id.
ID_READER = {
    ("wyniki/database/brackets.py", "_find_group_matches"): ("wyniki/database/entrant_reads.py", "group_matches"),
}


def _modules():
    for path in PACKAGE.rglob("*.py"):
        if "__pycache__" in path.parts or "static" in path.parts:
            continue
        yield path.relative_to(ROOT).as_posix(), path


def _functions(tree: ast.AST) -> list[tuple[ast.AST, str]]:
    found: list[tuple[ast.AST, str]] = []

    class Visitor(ast.NodeVisitor):
        def __init__(self) -> None:
            self.stack: list[str] = []

        def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
            self.stack.append(node.name)
            found.append((node, ".".join(self.stack)))
            self.generic_visit(node)
            self.stack.pop()

        visit_AsyncFunctionDef = visit_FunctionDef  # type: ignore[assignment]

    Visitor().visit(tree)
    return found


def _owner(functions: list[tuple[ast.AST, str]], line: int) -> str:
    owner = "<module>"
    for node, name in functions:
        start = getattr(node, "lineno", 0)
        end = getattr(node, "end_lineno", 0) or start
        if start <= line <= end:
            owner = name
    return owner


def _string_text(node: ast.AST) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        parts = []
        for value in node.values:
            if isinstance(value, ast.Constant) and isinstance(value.value, str):
                parts.append(value.value)
            elif isinstance(value, ast.FormattedValue):
                parts.append("{" + ast.unparse(value.value) + "}")
            else:
                parts.append("{expr}")
        return "".join(parts)
    return None


SQLISH = re.compile(r"\b(SELECT|UPDATE|DELETE|INSERT|FROM|WHERE|JOIN|WHEN)\b", re.I)
DEFINITION = re.compile(r"^\s*(TEXT|INTEGER|REAL|BLOB|NUMERIC|PRIMARY|NOT|DEFAULT|REFERENCES)\b", re.I)


def _sqlish(sql: str) -> bool:
    return bool(SQLISH.search(sql))


def _predicate(sql: str) -> str:
    """Drop SET assignments so `SET player1_name = ? WHERE id = ?` is not a name filter."""
    return re.sub(r"\bSET\b.*?\bWHERE\b", "WHERE", sql, count=1, flags=re.I | re.S)


def _regions(sql: str) -> list[str]:
    regions = []
    stripped = sql.lstrip()
    # a fragment joined into a WHERE later. A bare `column = ?` is an assignment, not a filter.
    if re.match(r"(AND|OR)\b", stripped, re.I) or _filter_fragment(stripped):
        regions.append(sql)
    body = _predicate(sql)
    for match in re.finditer(r"\b(WHERE|ON|HAVING)\b", body, re.I):
        rest = body[match.end():]
        end = CLAUSE_END.search(rest)
        regions.append(rest[: end.start()] if end else rest)
    # a trigger's WHEN ( ... ) is a row filter. CASE WHEN is not.
    for match in re.finditer(r"\bWHEN\b", sql, re.I):
        rest = sql[match.end():]
        if not re.match(r"\s*\(", rest):
            continue
        end = re.search(r"\bBEGIN\b", rest, re.I)
        regions.append(rest[: end.start()] if end else rest)
    return regions


def _filter_fragment(text: str) -> bool:
    """`player1_name LIKE ?` or `player1_name IN (...)`, not `winner_name = ?` (an assignment)."""
    match = COLUMN.match(text.lstrip())
    if not match:
        return False
    rest = text.lstrip()[match.end():].lstrip()
    return bool(re.match(r"(!=|<>|LIKE\b|IN\b|IS\b|GLOB\b)", rest, re.I))


def _hits_in(sql: str) -> list[str]:
    if not _sqlish(sql) and not _filter_fragment(sql.lstrip()):
        return []
    found = []
    for region in _regions(sql):
        for match in COLUMN.finditer(region):
            rest = region[match.end():].lstrip()
            before = region[max(0, match.start() - 40):match.start()]
            if DEFINITION.match(rest):
                continue
            compared_after = bool(COMPARATOR.match(rest))
            compared_before = bool(re.search(r"(=|<>|!=|LIKE|IN\s*\()\s*[\w.]*$", before, re.I))
            if compared_after or compared_before:
                found.append(match.group(1))
        if re.search(r"\{(?:p1_column|p2_column|column|name)\}(?:\s|,|\)|<>|!=|=|LIKE|IN|IS)", region, re.I):
            found.append("{column}")
    return found


def _orm_columns(node: ast.Compare) -> list[str]:
    """Match.player1_name == ..., not a local variable that happens to be called that."""
    found = []
    for child in ast.walk(node):
        if isinstance(child, ast.Attribute) and child.attr in COLUMNS and isinstance(child.value, ast.Name):
            if child.value.id[:1].isupper():
                found.append(child.attr)
    return found


def name_comparisons() -> list[str]:
    """file:line function — column, for every name column used to filter or join."""
    hits: list[str] = []
    sources: dict[tuple[str, str], str] = {}
    for relative, path in _modules():
        text = path.read_text(encoding="utf-8")
        try:
            tree = ast.parse(text)
        except SyntaxError:
            continue
        functions = _functions(tree)
        for node, qual in functions:
            segment = ast.get_source_segment(text, node) or ""
            sources[(relative, qual)] = segment
        for node in ast.walk(tree):
            statement = _string_text(node)
            if statement is None or not _hits_in(statement):
                continue
            line = getattr(node, "lineno", 0)
            owner = _owner(functions, line)
            if owner == "<module>":
                # a module constant is part of the function that executes it
                for function, qual in functions:
                    if isinstance(node, ast.AST) and _constant_name(tree, node) and _constant_name(tree, node) in (ast.get_source_segment(text, function) or ""):
                        owner = qual
                        break
            columns = sorted(set(_hits_in(statement)))
            if columns == ["{column}"] and not COLUMN.search(sources.get((relative, owner), "")):
                continue  # {column} is some other column interpolated into SQL
            hits.append(f"{relative}:{line} {owner} — {', '.join(columns)}")
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "sql_two_sided_name_match":
                owner = _owner(functions, node.lineno)
                hits.append(f"{relative}:{node.lineno} {owner} — sql_two_sided_name_match")
            if isinstance(node, ast.Compare):
                columns = sorted(set(_orm_columns(node)))
                if columns:
                    owner = _owner(functions, node.lineno)
                    hits.append(f"{relative}:{node.lineno} {owner} — {', '.join(columns)}")
    # attach sources for the id check via a side channel the test reads
    name_comparisons.sources = sources  # type: ignore[attr-defined]
    return hits


def _constant_name(tree: ast.AST, node: ast.AST) -> str | None:
    for parent in ast.walk(tree):
        if isinstance(parent, ast.Assign):
            for target in parent.targets:
                if isinstance(target, ast.Name) and parent.value is node:
                    return target.id
    return None


def _key(hit: str) -> tuple[str, str]:
    path, rest = hit.split(" ", 1)
    path = path.split(":", 1)[0]
    function = rest.split(" — ", 1)[0]
    return path, function


def test_sql_does_not_find_rows_by_a_player_name():
    hits = name_comparisons()
    sources = name_comparisons.sources  # type: ignore[attr-defined]
    unknown = []
    for hit in hits:
        key = _key(hit)
        if key not in ALLOW:
            unknown.append(hit)
            continue
        if key in NEEDS_ID and not ID_MARK.search(sources.get(key, "")):
            unknown.append(hit + " (the name comparison is not beside an entrant id)")
        reader = ID_READER.get(key)
        if reader and not ID_MARK.search(sources.get(reader, "")):
            unknown.append(hit + f" (the id read {reader[1]} does not use an entrant id)")
    assert unknown == [], (
        "A name column is used to find or connect a row. Use the entrant id, "
        "and keep the name only as the fallback inside that read. "
        + " | ".join(unknown)
    )
