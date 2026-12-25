"""The results of a series as the ranking engine reads them: one finish per player and draw.

Singles only. A place is passed on only when matches decided it, so the rules of the series
choose what an unplayed place is worth.
"""
from __future__ import annotations

from collections import Counter
from collections.abc import Collection
from datetime import date
from typing import Any

from ..database.classifications import classes_in_label, normalize_class, normalize_gender
from .match_records import match_records
from .placement_draws import rounds_reached
from .profile_place import _category_of, played_finish
from .ranking_engine import Finish, MatchRecord, PlayerResult, Problem
from .series_export import _country, _restricted_ids
from .series_export_placings import _category_for_entrant, _entrant_of_player, _labels, _subject, bracket_for


def group_places(bracket: dict[str, Any], category: str, advanced: Collection[int]) -> dict[int, int]:
    """Entrant -> place in their group. Whoever went on to the main draw stood ahead of whoever
    did not, also where a tie was settled outside the table."""
    places: dict[int, int] = {}
    for group in bracket.get("groups") or []:
        name = str(group.get("name") or "")
        if _category_of(name) != category or "consolation" in name.lower():
            continue
        order = [int(row["entrant_id"]) for row in group.get("standings") or [] if row.get("entrant_id")]
        order.sort(key=lambda entrant: entrant not in advanced)
        for index, entrant in enumerate(order):
            places.setdefault(entrant, index + 1)
    return places


def country_code(value: Any) -> str:
    """A two-letter code. Anything else says nothing certain, so it counts as not filled in."""
    text = str(value or "").strip().upper()
    return text if len(text) == 2 and text.isascii() and text.isalpha() else ""


def _day(tournament: dict[str, Any]) -> date | None:
    try:
        return date.fromisoformat(str(tournament.get("end_date") or tournament.get("start_date") or "")[:10])
    except ValueError:
        return None


def _held_class(entry: dict[str, Any], classes: list[str]) -> str:
    """The class of the entry; a draw for one class says it when the entry does not."""
    return normalize_class(entry.get("category")) or (classes[0] if len(classes) == 1 else "")


def results_of_series(
    loaded: dict[str, Any], counting: Collection[int], provisional: Collection[int] = (),
) -> tuple[list[PlayerResult], list[Problem]]:
    """Every finish of the counting tournaments, and what could not be read."""
    results: list[PlayerResult] = []
    problems: list[Problem] = []
    restricted = _restricted_ids(loaded)
    for tournament in loaded["tournaments"]:
        tid = int(tournament["id"])
        if tid not in counting:
            continue
        name = str(tournament.get("name") or "")
        day = _day(tournament)
        if day is None:
            problems.append(Problem("no_date", name))
            continue
        for entry, category, finish, size, record in _finishes(tournament, loaded):
            player = entry.get("global_player_id")
            if not player:
                problems.append(Problem("not_linked", name, category, player=str(entry.get("name") or "")))
                continue
            classes = sorted(classes_in_label(category))
            results.append(PlayerResult(
                global_player_id=int(player),
                tournament_key=str(tid),
                tournament_id=tid,
                name=name,
                date=day,
                tier=str(tournament.get("tier") or ""),
                draw=category,
                draw_classes=tuple(classes),
                player_class=_held_class(entry, classes),
                gender=normalize_gender(entry.get("gender")),
                class_confirmed=int(player) not in provisional,
                finish=finish,
                country=country_code(_country(entry, restricted)),
                host_country=country_code(tournament.get("country")),
                draw_size=size,
                record=record,
            ))
    return results, problems


def _finishes(
    tournament: dict[str, Any], loaded: dict[str, Any],
) -> list[tuple[dict[str, Any], str, Finish, int, MatchRecord | None]]:
    """Each entry with a finish: its category, how many were drawn there, and what its matches say."""
    tid = int(tournament["id"])
    entries = [row for row in loaded["entries"] if int(row["tournament_id"]) == tid]
    labels = _labels(tid, loaded)
    if int(tournament.get("results_external") or 0) == 1:
        bands = {int(row["player_id"]): str(row["band"] or "") for row in loaded["placings"] if int(row["tournament_id"]) == tid}
        placed = [(entry, _category(tid, loaded, entry, labels)) for entry in entries if bands.get(int(entry["id"]))]
        sizes = Counter(category for _entry, category in placed)
        return [(entry, category, Finish(None, bands[int(entry["id"])], None), sizes[category], None) for entry, category in placed]
    bracket = bracket_for(tournament, loaded)
    known: dict[str, tuple[dict[int, str], dict[int, int], dict[int, MatchRecord]]] = {}
    drawn = []
    for entry in entries:
        entrant = _entrant_of_player(loaded, int(entry["id"]))
        category = _category(tid, loaded, entry, labels)
        if entrant and category:  # otherwise entered, but never drawn into a singles category
            drawn.append((entry, entrant, category))
    sizes = Counter(category for _entry, _entrant, category in drawn)
    found: list[tuple[dict[str, Any], str, Finish, int, MatchRecord | None]] = []
    for entry, entrant, category in drawn:
        if category not in known:
            reached = rounds_reached(bracket, category)
            known[category] = (reached, group_places(bracket, category, reached), match_records(bracket, category))
        rounds, in_group, records = known[category]
        _medal, _phase, place = played_finish(bracket, _subject(entry, {entrant}, category))
        finish = Finish(place, rounds.get(entrant), in_group.get(entrant))
        if finish != Finish(None, None, None):
            found.append((entry, category, finish, sizes[category], records.get(entrant, MatchRecord(False, False, False))))
    return found


def _category(tid: int, loaded: dict[str, Any], entry: dict[str, Any], labels: dict[int, str]) -> str:
    entrant = _entrant_of_player(loaded, int(entry["id"]))
    return _category_for_entrant(tid, loaded, entrant, labels) or str(entry.get("category") or "")
