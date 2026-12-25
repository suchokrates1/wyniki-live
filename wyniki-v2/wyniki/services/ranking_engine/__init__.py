"""General ranking engine: one set of functions, every series supplies its own rules."""
from __future__ import annotations

from .compute import compute_ranking
from .rules import parse_rules
from .types import Finish, PlayerResult, RankingOutcome, RulesError

__all__ = [
    "Finish",
    "PlayerResult",
    "RankingOutcome",
    "RulesError",
    "compute_ranking",
    "parse_rules",
]
