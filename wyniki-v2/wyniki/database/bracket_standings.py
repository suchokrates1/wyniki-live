"""Group standings from finished match rows."""
import json
from itertools import groupby

from ..services.tiebreak_score import format_set_score, tiebreak_pair, tiebreak_target_from_config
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


def _tie_value(criterion: str, row: dict, level: set, results: list) -> float:
    if criterion in ("h2h", "h2h_pair"):  # wins among the players level with each other
        return sum(1 for r in results
                   if r["winner"] == row["name"] and r["player_a"] in level and r["player_b"] in level)
    if criterion == "set_pct":
        return _share(row["sets_won"], row["sets_lost"])
    if criterion == "game_pct":
        return _share(row["games_won"], row["games_lost"])
    return row[criterion]


def _split_level(block: list, criteria: tuple, results: list) -> list:
    if len(block) < 2:
        return block
    level = {row["name"] for row in block}
    for criterion in criteria:
        if criterion == "h2h_pair" and len(block) != 2:
            continue
        values = {row["name"]: _tie_value(criterion, row, level, results) for row in block}
        if len(set(values.values())) == 1:
            continue
        ordered = sorted(block, key=lambda row: values[row["name"]], reverse=True)
        return [row for _, part in groupby(ordered, key=lambda row: values[row["name"]])
                for row in _split_level(list(part), criteria, results)]
    return block


def order_standings(rows: list, results: list, table_order: str = DEFAULT_TABLE_ORDER) -> list:
    """Wins first, then the tournament's rule for players level on wins."""
    criteria = _TIE_BREAKS.get(table_order, _TIE_BREAKS[DEFAULT_TABLE_ORDER])
    by_wins = sorted(rows, key=lambda row: row["wins"], reverse=True)
    return [row for _, block in groupby(by_wins, key=lambda row: row["wins"])
            for row in _split_level(list(block), criteria, results)]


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

def _tiebreak_target(match) -> int | None:
    try:
        raw = match["match_config"]
    except Exception:
        raw = None
    return tiebreak_target_from_config(raw)


def _build_set_detail(s: dict, flipped: bool = False, tiebreak_to: int | None = None) -> dict:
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
    pair = None if stb else tiebreak_pair(s, tiebreak_to=tiebreak_to)
    if flipped:
        g1, g2 = g2, g1
        if pair:
            pair = (pair[1], pair[0])
    detail = {"g1": g1, "g2": g2, "tb": tb, "stb": stb}
    if pair:
        detail["tb1"], detail["tb2"] = pair
    return detail


def _winner_from_set_details(sets_detail, p1: str, p2: str, fallback=None):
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

def _format_set_score(s: dict, flipped: bool = False, tiebreak_to: int | None = None) -> str:
    """One set, with both tie-break totals when the set went to a tie-break."""
    return format_set_score(s, flipped=flipped, tiebreak_to=tiebreak_to)

def _finish_reason(m) -> str:
    try:
        return str(m["finish_reason"] or "normal").strip().lower()
    except (KeyError, IndexError):
        return "normal"


def _counted_sets(reason: str, winner, p1: str, p2: str, s1: int, s2: int) -> tuple[int, int, bool]:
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


def _compute_standings(player_names: list[str], matches, table_order: str = DEFAULT_TABLE_ORDER) -> tuple:
    """Compute standings from a list of matches. Returns (standings, match_results)."""
    stats = {name: {"wins": 0, "losses": 0, "sets_won": 0, "sets_lost": 0,
                     "games_won": 0, "games_lost": 0, "played": 0}
             for name in player_names}

    match_results = []
    for m in matches:
        p1, p2 = m["player1_name"], m["player2_name"]
        s1, s2 = m["player1_sets"], m["player2_sets"]
        sh = json.loads(m["sets_history"]) if m["sets_history"] else []
        sh = [s for s in sh if not _is_empty_set(s)]

        if p1 not in stats or p2 not in stats:
            continue

        # Official winner_name is source of truth (tennis.lt). Set games are only a fallback.
        tiebreak_to = _tiebreak_target(m)
        sets_detail = [_build_set_detail(s, tiebreak_to=tiebreak_to) for s in sh]
        try:
            stored_winner = m["winner_name"]
        except Exception:
            stored_winner = None
        winner = stored_winner if stored_winner in (p1, p2) else _winner_from_set_details(sets_detail, p1, p2, stored_winner)
        if winner not in (p1, p2):
            if s1 > s2:
                winner = p1
            elif s2 > s1:
                winner = p2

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

        # Build score string
        score_parts = []
        for s in sh:
            score_parts.append(_format_set_score(s, tiebreak_to=tiebreak_to))

        match_results.append({
            "match_id": m["id"],
            "player_a": p1,
            "player_b": p2,
            "score": "  ".join(score_parts),
            "sets": sets_detail,
            "winner": winner,
            "sets_a": s1,
            "sets_b": s2,
            "finish_reason": m.get("finish_reason") if isinstance(m, dict) else None,
            "result_note": m.get("result_note") if isinstance(m, dict) else None,
        })

    standings = []
    for name, s in stats.items():
        standings.append({
            "name": name,
            **s,
            "set_diff": s["sets_won"] - s["sets_lost"],
            "game_diff": s["games_won"] - s["games_lost"],
        })
    return order_standings(standings, match_results, table_order), match_results
