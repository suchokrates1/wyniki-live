"""Both sides of a tie-break, not only the lower one.

A set tie-break is won by reaching the target (7, or 10 when the match says so)
with a lead of two points, so 31 stored for the loser is 33:31. A super tie-break
already keeps both totals in the games; those are the score, with no extra figure.
"""
from __future__ import annotations

import json
from typing import Any


def _whole(value: Any) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def targets_from_config(config: Any) -> tuple[int, int]:
    """Tie-break and super tie-break targets from a match config, else 7 and 10."""
    if isinstance(config, str):
        try:
            config = json.loads(config)
        except (TypeError, ValueError):
            config = None
    if not isinstance(config, dict):
        config = {}
    tiebreak = _whole(config.get("tiebreak_points")) or 7
    super_tiebreak = _whole(config.get("super_tiebreak_points")) or 10
    return max(1, tiebreak), max(1, super_tiebreak)


def is_super_tiebreak_set(set_score: dict) -> bool:
    if set_score.get("is_super_tiebreak"):
        return True
    games_a = _whole(set_score.get("player1_games")) or 0
    games_b = _whole(set_score.get("player2_games")) or 0
    return (
        (_whole(set_score.get("set_number")) or 0) >= 3
        and max(games_a, games_b) <= 1
        and set_score.get("tiebreak_loser_points") is not None
    )


def tiebreak_pair(
    set_score: dict,
    *,
    tiebreak_to: int = 7,
    super_to: int = 10,
) -> tuple[int, int] | None:
    """Player 1 and player 2 tie-break points, or None when the set has none.

    Stored points win. Otherwise the loser's points plus the rule that closed
    the tie-break: first to the target, ahead by two.
    """
    if not isinstance(set_score, dict):
        return None
    stored_a = _whole(set_score.get("player1_tiebreak_points"))
    stored_b = _whole(set_score.get("player2_tiebreak_points"))
    if stored_a is not None and stored_b is not None:
        return stored_a, stored_b
    games_a = _whole(set_score.get("player1_games")) or 0
    games_b = _whole(set_score.get("player2_games")) or 0
    if games_a == games_b:
        return None
    super_set = is_super_tiebreak_set(set_score)
    if super_set and max(games_a, games_b) > 1:
        return games_a, games_b
    loser = _whole(set_score.get("tiebreak_loser_points"))
    if loser is None:
        return None
    winner = max(super_to if super_set else tiebreak_to, loser + 2)
    if games_a > games_b:
        return winner, loser
    return loser, winner


def annotate_sets(
    sets: Any,
    *,
    tiebreak_to: int = 7,
    super_to: int = 10,
) -> list:
    """Copy each set and record both tie-break totals beside the loser-only figure."""
    if not isinstance(sets, list):
        return []
    annotated = []
    for item in sets:
        if not isinstance(item, dict):
            annotated.append(item)
            continue
        pair = tiebreak_pair(item, tiebreak_to=tiebreak_to, super_to=super_to)
        if pair is None:
            annotated.append(dict(item))
            continue
        annotated.append({
            **item,
            "player1_tiebreak_points": pair[0],
            "player2_tiebreak_points": pair[1],
        })
    return annotated


def format_set_score(
    set_score: dict,
    *,
    flipped: bool = False,
    tiebreak_to: int = 7,
    super_to: int = 10,
) -> str:
    """One set: `4:2`, a tie-break as `4:5(31:33)`, a super tie-break as `STB 39:37`."""
    if not isinstance(set_score, dict):
        return ""
    games_a = _whole(set_score.get("player1_games")) or 0
    games_b = _whole(set_score.get("player2_games")) or 0
    pair = tiebreak_pair(set_score, tiebreak_to=tiebreak_to, super_to=super_to)
    if flipped:
        games_a, games_b = games_b, games_a
        if pair:
            pair = (pair[1], pair[0])
    if is_super_tiebreak_set(set_score):
        if pair and max(_whole(set_score.get("player1_games")) or 0, _whole(set_score.get("player2_games")) or 0) <= 1:
            games_a, games_b = pair
        return f"STB {games_a}:{games_b}"
    if pair:
        return f"{games_a}:{games_b}({pair[0]}:{pair[1]})"
    return f"{games_a}:{games_b}"
