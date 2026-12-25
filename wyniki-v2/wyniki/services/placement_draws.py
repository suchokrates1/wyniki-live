"""Rounds reached and places played off, read from who met whom.

Labels alone do not say it: one office calls the match for 5th "5–8 Runda 2", another
"Runda 2", and "Runda 1" may be the round before the quarterfinals. So the main rounds are
told by who went on to the next one, and every later match between two losers of the same
round narrows the places those two can still take. A place is given only when the matches
leave one, and only to a player who played for it. Consolation draws give no place.
"""
from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass

from .phase_codes import parse_phase

ROUNDS = ("R64", "R32", "R16", "QF", "SF", "F")
#: Places the losers of a round share until they play for them. 3rd has its own rules.
_LOSER_PLACES = {"R64": (33, 64), "R32": (17, 32), "R16": (9, 16), "QF": (5, 8)}
_RANGE = re.compile(r"P(\d+)_(\d+)")
_NUMBERED = re.compile(r"RD(\d+)")
_PLACE = re.compile(r"P(\d+)")


@dataclass(frozen=True)
class _Match:
    winner: int
    loser: int
    draw: str
    round: str


def _in_category(phase: str, category: str) -> bool:
    from .profile_place import _phase_in_category

    return _phase_in_category(phase, category)


def _read(bracket: dict, category: str) -> tuple[list[_Match], set[str]]:
    """The category's decided matches, and the round codes that still have a match to play."""
    matches: list[_Match] = []
    still_open: set[str] = set()
    for phase, slots in ((bracket or {}).get("knockout") or {}).items():
        code = parse_phase(phase)
        if code is None or code.stage != "knockout" or not _in_category(phase, category):
            continue
        if code.draw.startswith("consolation"):
            continue
        for slot in slots:
            sides = [int(slot[key]) for key in ("entrant1_id", "entrant2_id") if slot.get(key)]
            winner = slot.get("winner_entrant_id")
            if len(sides) != 2 or not winner or int(winner) not in sides:
                still_open.add(code.round or "")
                continue
            loser = sides[1] if int(winner) == sides[0] else sides[0]
            matches.append(_Match(int(winner), loser, code.draw, code.round or ""))
    return matches, still_open


def _main_rounds(matches: list[_Match]) -> dict[str, tuple[str, list[_Match]]]:
    """Round -> (its code on the label, its matches). A numbered round belongs to the main draw
    when its winners, and none of its losers, played the round after it."""
    main = [match for match in matches if match.draw == "main"]
    rounds = {name: (name, [m for m in main if m.round == name]) for name in ROUNDS}
    rounds = {name: item for name, item in rounds.items() if item[1]}
    if not rounds:
        return {}
    first = min(ROUNDS.index(name) for name in rounds)
    ahead = {player for m in rounds[ROUNDS[first]][1] for player in (m.winner, m.loser)}
    numbers = sorted({int(found.group(1)) for m in main if (found := _NUMBERED.fullmatch(m.round))}, reverse=True)
    for number in numbers:
        code = f"RD{number}"
        group = [m for m in main if m.round == code and m.winner in ahead and m.loser not in ahead]
        if not group or first == 0:
            continue
        first -= 1
        rounds[ROUNDS[first]] = (code, group)
        ahead |= {player for m in group for player in (m.winner, m.loser)}
    return rounds


def rounds_reached(bracket: dict, category: str) -> dict[int, str]:
    """Entrant -> the furthest main round they played; "W" for the winner of the final."""
    matches, _still_open = _read(bracket, category)
    rounds = _main_rounds(matches)
    reached: dict[int, str] = {}
    for name in ROUNDS:
        for match in rounds.get(name, ("", []))[1]:
            reached[match.loser] = name
            reached[match.winner] = "W" if name == "F" else name
    return reached


def _order(match: _Match) -> tuple[int, int]:
    """Placement draws first, the widest first and round by round; then the loose matches."""
    span = _RANGE.fullmatch(match.draw) or _RANGE.fullmatch(match.round)
    if not span:
        return (0, 0)
    numbered = _NUMBERED.fullmatch(match.round)
    step = int(numbered.group(1)) if numbered else {"QF": 1, "SF": 8, "F": 9}.get(match.round, 0)
    return (int(span.group(1)) - int(span.group(2)), step)


def _named_places(match: _Match) -> set[int] | None:
    """The places a label puts at stake, or None when it names none."""
    single = _PLACE.fullmatch(match.round)
    if single:
        return {int(single.group(1)), int(single.group(1)) + 1}
    span = _RANGE.fullmatch(match.draw) or _RANGE.fullmatch(match.round)
    if not span:
        return None
    low, high = int(span.group(1)), int(span.group(2))
    if match.round == "SF":
        high = min(high, low + 3)
    elif match.round == "F":
        high = low + 1
    return set(range(low, high + 1))


def _narrow(match: _Match, options: dict[int, set[int]]) -> bool:
    shared = options[match.winner] & options[match.loser]
    named = _named_places(match)
    if named is not None and shared & named:
        shared &= named
    if len(shared) < 2 or len(shared) % 2 or (named is None and len(shared) != 2):
        return False
    ordered = sorted(shared)
    half = len(ordered) // 2
    options[match.winner], options[match.loser] = set(ordered[:half]), set(ordered[half:])
    return True


def _without_taken(options: dict[int, set[int]]) -> None:
    """A place one player holds is not open to anyone else."""
    changed = True
    while changed:
        changed = False
        for player, places in options.items():
            taken = {next(iter(other)) for who, other in options.items() if who != player and len(other) == 1}
            if len(places) > 1 and places & taken and places - taken:
                options[player] = places - taken
                changed = True


def _pool_places(pool: set[int], low: int, high: int, matches: Iterable[_Match], complete: bool) -> dict[int, int]:
    options = {player: set(range(low, high + 1)) for player in pool}
    played: set[int] = set()
    for match in matches:
        if match.winner in pool and match.loser in pool and _narrow(match, options):
            played |= {match.winner, match.loser}
    _without_taken(options)
    found: dict[int, int] = {}
    for player in played:
        places = options[player]
        others = [other for who, other in options.items() if who != player]
        if len(places) == 1:
            found[player] = next(iter(places))
        elif complete and not any(places & other for other in others):
            # fewer players than places: 13th to 14th and 15th to 16th are two people, 13th and 14th
            found[player] = low + sum(max(other) < min(places) for other in others)
    return found


def played_places(bracket: dict, category: str) -> dict[int, int]:
    """Entrant -> a place from 5th down that matches between losers of one round decided."""
    matches, still_open = _read(bracket, category)
    rounds = _main_rounds(matches)
    main = {match for _code, group in rounds.values() for match in group}
    later = sorted((match for match in matches if match not in main), key=_order)
    # a loose match counts after the draws that say who may play it
    later = [m for m in later if _order(m) != (0, 0)] + [m for m in later if _order(m) == (0, 0)]
    places: dict[int, int] = {}
    for name, (low, high) in _LOSER_PLACES.items():
        code, group = rounds.get(name, ("", []))
        pool = {match.loser for match in group}
        places.update(_pool_places(pool, low, high, later, code not in still_open))
    return places
