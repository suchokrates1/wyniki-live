"""A ranking worked out from the stored results, before anyone publishes it."""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import date
from typing import Any

from ..database.published_rankings import previous_real_ranking
from ..database.ranking_inputs import counting_tournament_ids, provisional_player_ids
from ..database.series_export import load_series_export
from .ranking_engine import Problem, compute_ranking
from .ranking_engine.types import Rules
from .ranking_results import results_of_series


@dataclass(frozen=True)
class Draft:
    """``document`` is a ranking file; ``fingerprint`` changes with anything in it."""

    document: dict[str, Any]
    problems: list[Problem]
    result_count: int
    fingerprint: str


def draft_ranking(series_id: int, rules: Rules, as_of: date, *, is_sample: bool = False) -> Draft | None:
    """The ranking of a day, or None when the series does not exist.

    Movement is measured against the last real publication before that day. A sample is measured
    against nothing, and a corrected ranking of the same day not against its own mistake."""
    loaded = load_series_export(series_id)
    if loaded is None:
        return None
    results, unread = results_of_series(loaded, counting_tournament_ids(series_id), provisional_player_ids())
    previous = None if is_sample else previous_real_ranking(series_id, as_of.isoformat())
    outcome = compute_ranking(results, rules, as_of, previous)
    document = {"as_of": as_of.isoformat(), "is_sample": is_sample, **outcome.payload}
    text = json.dumps(document, ensure_ascii=False, sort_keys=True)
    return Draft(document, [*unread, *outcome.problems], len(results), hashlib.sha256(text.encode()).hexdigest()[:16])
