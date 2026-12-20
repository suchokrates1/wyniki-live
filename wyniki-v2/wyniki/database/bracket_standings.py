"""Group standings from finished match rows."""
import json
from itertools import groupby

from .standing_members import _entrant_id, as_members, field, ident, member_for_side, standing_ident
from .table_order import DEFAULT_TABLE_ORDER

# What splits players level on wins, in turn, for each tournament rule (table_order.py). A
# criterion that splits a block starts the list again on each part, so two players left level
# after "% of sets" in a three-way tie are then split by their own match.
_TIE_BREAKS = {
    "wins_sets_games": ("set_diff", "game_diff"),
    "wins_h2h_sets_games": ("h2h", "set_diff", "game_diff"),
    "itf": ("h2h_pair", "set_pct", "game_pct"),  # ITF: their match for two, percentages for three or more
}


def _share(won: int, lost: int) -> float:
    return won / (won + lost) if won + lost else 0.0


def _row_key(row: dict, key=None):
    """One comparable id per standing row. Callers keyed by name omit `key`."""
    if key is None:
        return row["name"]
    return key(row) if callable(key) else row[key]


def _tie_value(criterion: str, row: dict, level: set, results: list, key=None) -> float:
    ident = _row_key(row, key)
    if criterion in ("h2h", "h2h_pair"):  # wins among the players level with each other
        return sum(1 for r in results
                   if r["winner"] == ident and r["player_a"] in level and r["player_b"] in level)
    if criterion == "set_pct":
        return _share(row["sets_won"], row["sets_lost"])
    if criterion == "game_pct":
        return _share(row["games_won"], row["games_lost"])
    return row[criterion]


def _split_level(block: list, criteria: tuple, results: list, key=None) -> list:
    if len(block) < 2:
        return block
    level = {_row_key(row, key) for row in block}
    for criterion in criteria:
        if criterion == "h2h_pair" and len(block) != 2:
            continue
        values = {_row_key(row, key): _tie_value(criterion, row, level, results, key) for row in block}
        if len(set(values.values())) == 1:
            continue
        ordered = sorted(block, key=lambda row: values[_row_key(row, key)], reverse=True)
        return [row for _, part in groupby(ordered, key=lambda row: values[_row_key(row, key)])
                for row in _split_level(list(part), criteria, results, key)]
    return block


def order_standings(rows: list, results: list, table_order: str = DEFAULT_TABLE_ORDER, key=None) -> list:
    """Wins first, then the tournament's rule for players level on wins.

    `key` names the field, or is a function, that identifies a row and a result side.
    It defaults to the displayed name, which is what place-group and third-place callers pass.
    """
    criteria = _TIE_BREAKS.get(table_order, _TIE_BREAKS[DEFAULT_TABLE_ORDER])
    by_wins = sorted(rows, key=lambda row: row["wins"], reverse=True)
    return [row for _, block in groupby(by_wins, key=lambda row: row["wins"])
            for row in _split_level(list(block), criteria, results, key)]


def _is_stb(s: dict) -> bool:
    """Detect super tiebreak set (set 3+ with low games and TB points)."""
    if s.get("is_super_tiebreak", False):
        return True
    g1, g2 = s.get("player1_games", 0), s.get("player2_games", 0)
    return (s.get("set_number", 0) >= 3 and max(g1, g2) <= 1
            and s.get("tiebreak_loser_points") is not None)

def _is_empty_set(s: dict) -> bool:
    """Skip junk 0:0 sets (app initialised set 3 but match ended in 2)."""
    g1, g2 = s.get("player1_games", 0), s.get("player2_games", 0)
    return g1 == 0 and g2 == 0 and s.get("tiebreak_loser_points") is None

def _build_set_detail(s: dict, flipped: bool = False) -> dict:
    """Build per-set scoreboard data. For STB, use actual TB points."""
    g1, g2 = s.get("player1_games", 0), s.get("player2_games", 0)
    tb = s.get("tiebreak_loser_points")
    stb = _is_stb(s)
    if stb and tb is not None and max(g1, g2) <= 1:
        # Old rows store a super tiebreak as games 1:0 plus the loser's points; the
        # winner's points are rebuilt (to 10, win by two). The umpire app stores the
        # points themselves (7:4 in a super tiebreak to 7), and those are shown as stored.
        winner_pts = max(10, tb + 2)
        if g1 > g2:  # player1 won STB
            g1, g2 = winner_pts, tb
        else:
            g1, g2 = tb, winner_pts
    if stb:
        tb = None  # the set shows the points themselves; no separate tiebreak figure
    if flipped:
        g1, g2 = g2, g1
    return {"g1": g1, "g2": g2, "tb": tb, "stb": stb}


def _winner_from_set_details(sets_detail, p1, p2, fallback=None):
    """Winner from displayed set games so highlight matches the scoreboard."""
    if not sets_detail:
        return fallback
    wins1 = sum(1 for s in sets_detail if (s.get("g1") or 0) > (s.get("g2") or 0))
    wins2 = sum(1 for s in sets_detail if (s.get("g2") or 0) > (s.get("g1") or 0))
    if wins1 > wins2:
        return p1
    if wins2 > wins1:
        return p2
    return fallback

def _format_set_score(s: dict, flipped: bool = False) -> str:
    """Format a single set score string."""
    g1, g2 = s.get("player1_games", 0), s.get("player2_games", 0)
    if flipped:
        g1, g2 = g2, g1
    tb = s.get("tiebreak_loser_points")
    if _is_stb(s):
        return f"STB {g1}:{g2}" if tb is None else f"STB [{g1}:{g2}({tb})]"
    if tb is not None:
        return f"{g1}:{g2}({tb})"
    return f"{g1}:{g2}"

def _finish_reason(m) -> str:
    try:
        return str(m["finish_reason"] or "normal").strip().lower()
    except (KeyError, IndexError):
        return "normal"


def _counted_sets(reason: str, winner, p1, p2, s1: int, s2: int) -> tuple[int, int, bool]:
    """Sets for each side and whether the games count, as the professional tours count them.

    ATP Rulebook 2026, chapter IV (ATP Finals and United Cup round robin):
    - a retirement or default "shall count as a straight-set win or loss", and games of
      that match "shall not be counted in the percentage of games won" (so nobody gains
      by retiring once a set is won);
    - a walkover is a win, and "does not count towards ... percentage of sets or
      percentage of games won": nothing was played.
    The match still counts as won, lost and played. Only what breaks a tie changes.
    """
    s1, s2 = int(s1 or 0), int(s2 or 0)
    if reason == "walkover":
        return 0, 0, False
    if reason == "retirement" and winner in (p1, p2):
        straight = max(2, s1, s2)
        return (straight, 0, False) if winner == p1 else (0, straight, False)
    return s1, s2, True


def _winner_member(match, first, second, sets_detail, s1, s2):
    winner_id = _entrant_id(field(match, "winner_entrant_id"))
    if winner_id and first[1] == winner_id:
        return first
    if winner_id and second[1] == winner_id:
        return second
    stored = field(match, "winner_name")
    side1, side2 = field(match, "player1_name"), field(match, "player2_name")
    if stored == side1 and stored != side2:
        return first
    if stored == side2 and stored != side1:
        return second
    if stored == first[0] and stored != second[0]:
        return first
    if stored == second[0] and stored != first[0]:
        return second
    named = _winner_from_set_details(sets_detail, first, second, None)
    if named in (first, second):
        return named
    if s1 > s2:
        return first
    if s2 > s1:
        return second
    return None


def _compute_standings(player_names: list, matches, table_order: str = DEFAULT_TABLE_ORDER) -> tuple:
    """Compute standings from a list of matches. Returns (standings, match_results).

    Members are names, or (name, entrant_id) pairs. A match side with an id joins the
    member with that id; a side or a member without an id still joins by the exact name.
    """
    members = as_members(player_names)
    stats = {}
    shown = {}
    for name, entrant_id in members:
        key = ident(name, entrant_id)
        if key in stats:
            continue
        stats[key] = {"wins": 0, "losses": 0, "sets_won": 0, "sets_lost": 0,
                      "games_won": 0, "games_lost": 0, "played": 0}
        shown[key] = (name, entrant_id)

    keyed_results = []
    match_results = []
    for m in matches:
        first, second = member_for_side(members, m, 1), member_for_side(members, m, 2)
        if first is None or second is None:
            continue
        p1, p2 = ident(*first), ident(*second)
        if p1 not in stats or p2 not in stats or p1 == p2:
            continue
        s1, s2 = m["player1_sets"], m["player2_sets"]
        sh = json.loads(m["sets_history"]) if m["sets_history"] else []
        sh = [s for s in sh if not _is_empty_set(s)]

        # winner_entrant_id first, then stored winner_name, then the sets.
        sets_detail = [_build_set_detail(s) for s in sh]
        won = _winner_member(m, first, second, sets_detail, s1, s2)
        winner = ident(*won) if won else None

        stats[p1]["played"] += 1
        stats[p2]["played"] += 1

        if winner == p1:
            stats[p1]["wins"] += 1
            stats[p2]["losses"] += 1
        elif winner == p2:
            stats[p2]["wins"] += 1
            stats[p1]["losses"] += 1

        counted_s1, counted_s2, games_count = _counted_sets(_finish_reason(m), winner, p1, p2, s1, s2)
        stats[p1]["sets_won"] += counted_s1
        stats[p1]["sets_lost"] += counted_s2
        stats[p2]["sets_won"] += counted_s2
        stats[p2]["sets_lost"] += counted_s1

        for s in sh if games_count else ():
            if not _is_stb(s):
                stats[p1]["games_won"] += s.get("player1_games", 0)
                stats[p1]["games_lost"] += s.get("player2_games", 0)
                stats[p2]["games_won"] += s.get("player2_games", 0)
                stats[p2]["games_lost"] += s.get("player1_games", 0)

        score_parts = [_format_set_score(s) for s in sh]
        keyed_results.append({
            "player_a": p1, "player_b": p2, "winner": winner,
        })
        match_results.append({
            "match_id": m["id"],
            "player_a": first[0],
            "player_b": second[0],
            "score": "  ".join(score_parts),
            "sets": sets_detail,
            "winner": won[0] if won else field(m, "winner_name"),
            "sets_a": s1,
            "sets_b": s2,
            "finish_reason": m.get("finish_reason") if isinstance(m, dict) else None,
            "result_note": m.get("result_note") if isinstance(m, dict) else None,
        })

    standings = []
    for key, s in stats.items():
        name, entrant_id = shown[key]
        standings.append({
            "name": name,
            "entrant_id": entrant_id,
            **s,
            "set_diff": s["sets_won"] - s["sets_lost"],
            "game_diff": s["games_won"] - s["games_lost"],
        })
    return order_standings(standings, keyed_results, table_order, standing_ident), match_results
