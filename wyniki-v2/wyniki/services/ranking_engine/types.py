"""Typed values the ranking engine reads and returns. Frozen so a caller cannot edit a result."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any, Literal

WindowType = Literal["rolling", "seasons"]
OutsideClass = Literal["none", "own_category"]
UnscoredFinishers = Literal["keep_places", "close_up"]
ClassChange = Literal["separate", "carry"]
SourceName = Literal["place", "round", "place_as_round", "group_place"]
TieBreakName = Literal["best_result", "more_tournaments", "fewer_tournaments", "latest_result"]

ROUNDS = ("W", "F", "SF", "QF", "R16", "R32", "R64", "Q")
SIGHT_CLASSES = ("B1", "B2", "B3", "B4")
GENDERS = ("K", "M")
CATEGORY_CODES = tuple(f"{sight}{gender}" for sight in SIGHT_CLASSES for gender in GENDERS)
SOURCE_NAMES = ("place", "round", "place_as_round", "group_place")
TIE_BREAK_NAMES = ("best_result", "more_tournaments", "fewer_tournaments", "latest_result")


class RulesError(ValueError):
    """The rules document cannot be used. ``problems`` names every fault and its path."""

    def __init__(self, problems: list[str]):
        super().__init__("; ".join(problems))
        self.problems = list(problems)


@dataclass(frozen=True)
class Finish:
    """How far a player got. Any field may be missing; that is normal, not an error."""

    place: int | None
    round: str | None
    group_place: int | None


@dataclass(frozen=True)
class MatchRecord:
    """What the player's matches in one draw say. A walkover is a match nobody played."""

    played: bool
    won: bool
    walkover_won: bool


@dataclass(frozen=True)
class PlayerResult:
    """One player in one draw of one tournament, as the ranking engine reads it."""

    global_player_id: int
    tournament_key: str
    tournament_id: int | None
    name: str
    date: date
    tier: str
    draw: str
    draw_classes: tuple[str, ...]
    player_class: str
    gender: str
    class_confirmed: bool
    finish: Finish
    country: str = ""  # of the player
    host_country: str = ""  # of the tournament
    draw_size: int | None = None  # players drawn; None: as many as there are results
    record: MatchRecord | None = None  # None: only the finish is known


@dataclass(frozen=True)
class Window:
    """Which tournament dates belong to the ranking on a given as_of day."""

    type: WindowType
    weeks: int | None
    count: int | None


@dataclass(frozen=True)
class NoWin:
    """Fixed points for a player who won no match, whatever round they lost in."""

    points: Decimal
    without_play: Decimal
    walkover_wins: bool


@dataclass(frozen=True)
class Tier:
    """Points and limits for one invented tier code from the rules document."""

    code: str
    label: str
    round_points: Mapping[str, Decimal] | None
    place_points: tuple[Decimal, ...] | None
    best: int | None
    sources: tuple[str, ...] | None
    best_per_year: int | None = None
    home_best_per_year: int | None = None
    events_per_country_year: int | None = None
    min_entries: int | None = None
    no_win: NoWin | None = None
    beyond_total: bool = False


@dataclass(frozen=True)
class Rules:
    """A checked rules document. The engine never fills a missing choice."""

    format_version: int
    window: Window
    tiers: Mapping[str, Tier]
    sources: tuple[str, ...]
    group_places: Mapping[int, int] | None
    best_total: int | None
    require_confirmed_class: bool
    outside_class: OutsideClass
    unscored_finishers: UnscoredFinishers
    class_change: ClassChange
    tie_break: tuple[str, ...]


@dataclass(frozen=True, order=True)
class Problem:
    """Something that could not be scored. As text it is a sentence for a person; a page can
    build its own sentence, in its own language, from the parts."""

    code: str
    tournament: str = ""
    draw: str = ""
    player_id: int | None = None
    player: str = ""
    value: str = ""

    def __str__(self) -> str:
        who = self.player or f"player {self.player_id}"
        return {
            "duplicate": f"{who} is listed twice in {self.tournament} draw {self.draw}",
            "unknown_tier": f"tournament {self.tournament} has unknown tier {self.value}",
            "unknown_class": f"{who} has unknown class {self.value}",
            "unknown_gender": f"{who} has unknown gender {self.value}",
            "no_source": f"{who} in {self.tournament} draw {self.draw} has no scoring source",
            "no_newest_category": f"{who} has no single newest category",
            "no_date": f"tournament {self.tournament} has no date",
            "too_many_events": f"too many tournaments of one country in a year, {self.value}: {self.tournament}",
            "no_host_country": f"tournament {self.tournament} has no country, so its results count as home results",
            "no_player_country": f"{who} has no country in {self.tournament}, so the result counts as a home result",
            "no_matches": f"tournament {self.tournament} has no matches, so nobody is known to have won none",
            "not_linked": f"{who} in {self.tournament} is not linked to the player database",
        }[self.code]


@dataclass(frozen=True)
class RankingOutcome:
    """The payload the ranking page draws, plus what could not be scored."""

    payload: dict[str, Any]
    problems: list[Problem]
