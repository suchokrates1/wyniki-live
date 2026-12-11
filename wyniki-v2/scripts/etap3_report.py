"""Stage 3.0 report: how much of a Wyniki database can move from names to ids, per tournament.

    python scripts/etap3_report.py COPY.sqlite3 [--details] [--tournament 33]

Reads a copy only (opened read-only). For every side of a match, knockout slot, group row and
plan row it says whether the name hits a player of that tournament exactly, only loosely (case or
accents, reversed order, surname, global register), is a placeholder ("Zwycięzca: Półfinał 1"), or
hits nothing. It also reads every phase label as stage, round and category, and counts results kept
only in match_history. --details lists the names and labels a person has to look at; that list holds
personal names, so it belongs in private notes, not in the repository.
"""
from __future__ import annotations

import argparse
import re
import sqlite3
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from etap3_phases import category_signature, fold, parse_phase  # noqa: E402

PAIR = " / "
PLACEHOLDER = re.compile(
    r"^(zwyci[eę]zca|przegrany|wygrany|winner|loser|bye|wolny los|tbd|do ustalenia|—|-|\?)\b|"
    r"^(zwyci[eę]zca|przegrany|winner|loser)\s*:|^\d+\.?\s*(miejsce|place)\b|^\d+\.\s*B\d|^[A-H]\d$|^\d+[A-H]$",
    re.IGNORECASE,
)
EXACT, LOOSE, PLACE, NONE = "exact", "loose", "placeholder", "none"


class Roster:
    """The players of one tournament, and the global register, as name keys."""

    def __init__(self, players: list[sqlite3.Row], global_names: set[str]):
        self.exact: set[str] = set()
        self.folded: Counter = Counter()
        self.reversed: Counter = Counter()
        self.surnames: Counter = Counter()
        for row in players:
            names = {row["name"], f"{row['first_name'] or ''} {row['last_name'] or ''}"}
            keys = {" ".join(str(name or "").lower().split()) for name in names} - {""}
            self.exact |= keys
            for key in {fold(name) for name in names} - {""}:
                self.folded[key] += 1
                words = key.split()
                self.reversed[" ".join(reversed(words))] += 1
                self.surnames[words[-1]] += 1
        self.global_names = global_names

    def single(self, raw: str) -> tuple[str, str]:
        key = " ".join(raw.lower().split())
        if key in self.exact:
            return (EXACT, "")
        folded = fold(raw)
        if self.folded[folded] == 1:
            return (LOOSE, "case or accents")
        if self.reversed[folded] == 1:
            return (LOOSE, "surname first")
        words = folded.split()
        if words and self.surnames[words[-1]] == 1 and len(words) <= 2:
            return (LOOSE, "surname only")
        if folded in self.global_names:
            return (LOOSE, "global register, not in this tournament")
        return (NONE, "")

    def classify(self, raw: str | None) -> tuple[str, str]:
        value = str(raw or "").strip()
        if not value or PLACEHOLDER.search(value):
            return (PLACE, "")
        if PAIR in value:
            halves = [self.single(part) for part in value.split(PAIR, 1)]
            kinds = {kind for kind, _ in halves}
            if kinds == {EXACT}:
                return (EXACT, "pair of two players")
            if NONE in kinds or PLACE in kinds:
                return (NONE, "pair")
            return (LOOSE, "pair: " + ", ".join(note for _, note in halves if note))
        return self.single(value)


def category_found(label: str | None, signatures: Counter) -> bool:
    """One tournament category fits the label; a category without gender fits either gender."""
    sig = category_signature(label)
    if not sig:
        return False
    if signatures[sig] == 1:
        return True
    loose = [known for known in signatures if known[1] is None and (known[0], known[2], known[3]) == (sig[0], sig[2], sig[3])]
    return len(loose) == 1


SOURCES = {
    "matches": ("SELECT id, player1_name, player2_name, winner_name FROM matches WHERE tournament_id = ?",
                ("player1_name", "player2_name", "winner_name")),
    "bracket_knockout": ("SELECT id, player1_name, player2_name, winner_name FROM bracket_knockout WHERE tournament_id = ?",
                         ("player1_name", "player2_name", "winner_name")),
    "tournament_schedule": ("SELECT id, player1_name, player2_name FROM tournament_schedule WHERE tournament_id = ?",
                            ("player1_name", "player2_name")),
}
PHASES = {
    "matches": "SELECT m.phase, g.tournament_category_id AS group_category FROM matches m "
               "LEFT JOIN bracket_groups g ON g.id = m.bracket_group_id WHERE m.tournament_id = ?",
    "bracket_knockout": "SELECT phase, NULL AS group_category FROM bracket_knockout WHERE tournament_id = ?",
    "tournament_schedule": "SELECT s.phase, COALESCE(g.tournament_category_id, s.category_name) AS group_category "
                           "FROM tournament_schedule s LEFT JOIN bracket_groups g ON g.id = s.bracket_group_id "
                           "WHERE s.tournament_id = ?",
}


def tournament_report(db: sqlite3.Connection, tid: int, global_names: set[str]) -> dict:
    roster = Roster(db.execute("SELECT * FROM players WHERE tournament_id = ?", (tid,)).fetchall(), global_names)
    names: dict[str, Counter] = {}
    misses: Counter = Counter()
    loose: Counter = Counter()
    for table, (sql, columns) in SOURCES.items():
        tally: Counter = Counter()
        for row in db.execute(sql, (tid,)):
            for column in columns:
                if column == "winner_name" and not row[column]:
                    continue
                kind, note = roster.classify(row[column])
                tally[kind] += 1
                if kind == NONE:
                    misses[(table, row[column])] += 1
                elif kind == LOOSE:
                    loose[(table, row[column], note)] += 1
        names[table] = tally
    group_tally: Counter = Counter()
    for row in db.execute(
        "SELECT gp.player_id, gp.team_id, gp.player_name FROM bracket_group_players gp "
        "JOIN bracket_groups g ON g.id = gp.group_id WHERE g.tournament_id = ?", (tid,)
    ):
        if row["player_id"] or row["team_id"]:
            group_tally["id"] += 1
            continue
        kind, note = roster.classify(row["player_name"])
        group_tally[kind] += 1
        if kind == NONE:
            misses[("bracket_group_players", row["player_name"])] += 1
    names["bracket_group_players"] = group_tally

    categories = {row["id"]: category_signature(row["label"]) for row in db.execute(
        "SELECT id, label FROM tournament_categories WHERE tournament_id = ?", (tid,))}
    signatures = Counter(sig for sig in categories.values() if sig)
    phases: dict[str, Counter] = {}
    phase_misses: Counter = Counter()
    for table, sql in PHASES.items():
        tally = Counter()
        for row in db.execute(sql, (tid,)):
            parsed = parse_phase(row["phase"])
            if parsed is None:
                tally["not understood"] += 1
                phase_misses[(table, row["phase"])] += 1
                continue
            stage, code, category = parsed.stage, parsed.round, parsed.category or None
            hint = row["group_category"]
            if isinstance(hint, int) and hint in categories:
                found = True
            else:
                found = category_found(category or (hint if isinstance(hint, str) else None), signatures)
            if stage == "knockout" and code is None:
                tally["stage only (no round)"] += 1
            elif found:
                tally["stage, round, category"] += 1
            else:
                tally["category not found"] += 1
                phase_misses[(table, f"{row['phase']} | {hint or ''}")] += 1
        phases[table] = tally

    has_history = db.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'match_history'"
    ).fetchone()
    if has_history is None:
        history = {"total": 0, "no_match": 0, "dangling": 0}
    else:
        history = dict(db.execute(
            "SELECT COUNT(*) AS total, SUM(h.match_id IS NULL) AS no_match, "
            "SUM(h.match_id IS NOT NULL AND m.id IS NULL) AS dangling "
            "FROM match_history h LEFT JOIN matches m ON m.id = h.match_id WHERE h.tournament_id = ?", (tid,)
        ).fetchone())
    return {"names": names, "phases": phases, "history": history, "misses": misses,
            "categories": len(categories), "loose": loose, "phase_misses": phase_misses}


def render(db: sqlite3.Connection, tournaments: list[sqlite3.Row], details: bool) -> str:
    global_names = {fold(f"{row['first_name'] or ''} {row['last_name'] or ''}") for row in db.execute(
        "SELECT first_name, last_name FROM global_players")}
    out = ["| Turniej | Strony / sloty | dokładnie | luźno | zastępcze | brak | id w grupie |",
           "| --- | --- | ---: | ---: | ---: | ---: | ---: |"]
    phase_lines = ["| Turniej | Kategorii | Etykiety faz | etap+runda+kategoria | bez kategorii | tylko etap | nie rozumiem |",
                   "| --- | ---: | --- | ---: | ---: | ---: | ---: |"]
    history_lines = ["| Turniej | match_history | bez match_id | match_id bez meczu |", "| --- | ---: | ---: | ---: |"]
    extra: list[str] = []
    for t in tournaments:
        report = tournament_report(db, t["id"], global_names)
        label = f"{t['id']} {t['name']}" + (" (symulacja)" if t["is_simulation"] else "")
        for table, tally in report["names"].items():
            out.append(f"| {label} | {table} | {tally[EXACT]} | {tally[LOOSE]} | {tally[PLACE]} | {tally[NONE]} | {tally['id']} |")
        for table, tally in report["phases"].items():
            phase_lines.append(f"| {label} | {report['categories']} | {table} | {tally['stage, round, category']} | {tally['category not found']} "
                               f"| {tally['stage only (no round)']} | {tally['not understood']} |")
        h = report["history"]
        history_lines.append(f"| {label} | {h['total'] or 0} | {h['no_match'] or 0} | {h['dangling'] or 0} |")
        if details and (report["misses"] or report["loose"] or report["phase_misses"]):
            extra.append(f"\n### {label}")
            extra += [f"- brak: {table}: `{name}` ×{count}" for (table, name), count in report["misses"].most_common()]
            extra += [f"- luźno ({note}): {table}: `{name}` ×{count}" for (table, name, note), count in report["loose"].most_common()]
            extra += [f"- faza: {table}: `{phase}` ×{count}" for (table, phase), count in report["phase_misses"].most_common()]
    parts = ["## Nazwy", *out, "", "## Fazy", *phase_lines, "", "## Wynik tylko w historii", *history_lines]
    if details:
        parts += ["", "## Do obejrzenia", *extra]
    return "\n".join(parts) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("database")
    parser.add_argument("--details", action="store_true")
    parser.add_argument("--tournament", type=int)
    args = parser.parse_args(argv)
    db = sqlite3.connect(f"file:{Path(args.database).resolve().as_posix()}?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    query = "SELECT id, name, is_simulation FROM tournaments"
    params: tuple = ()
    if args.tournament:
        query, params = query + " WHERE id = ?", (args.tournament,)
    sys.stdout.write(render(db, db.execute(query + " ORDER BY start_date, id", params).fetchall(), args.details))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
