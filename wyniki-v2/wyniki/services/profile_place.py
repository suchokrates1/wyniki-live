"""Where a player finished in one category: a place, and a medal for the first three.

The category's play system decides the gold. Round robin, once every match is
played: first in the table. Knockout: the winner of the final. A group played
before that final does not award a medal. Winning a match "o 5. miejsce" is 5th
and losing it is 6th. When the semifinals are done and nobody plays for third,
the two semifinal losers take 3rd and 4th from their group table. Places from 5th down
also come from the matches between losers of one round, whatever the label (placement_draws).
"""
from __future__ import annotations

import re

from ..database.table_order import table_order
from .phase_codes import parse_phase
from .place_group_draw import earlier_place_count, ordered_place_group, place_group_rank
from .teams import PLAY_FORMAT_ROUND_ROBIN, normalize_play_format

_MEDAL = {1: "gold", 2: "silver", 3: "bronze"}


def finish_of(bracket: dict, subject, *, pairs: bool = False) -> tuple[str | None, str | None, int | None]:
    """The medal, the round that decided the finish, and the place (1 is first).

    The public profile leaves `pairs` false: a doubles slot is not that person's singles finish.
    """
    medal, phase, place = played_finish(bracket, subject, pairs=pairs)
    if place is None and not _table_decides(bracket, subject):
        from .third_from_table import place_from_semifinal_table
        from_table = place_from_semifinal_table(bracket, subject)
        if from_table:
            return _MEDAL.get(from_table), None, from_table
    return medal, phase, place


def played_finish(bracket: dict, subject, *, pairs: bool = False) -> tuple[str | None, str | None, int | None]:
    """As finish_of, but only a place that matches decided: two semifinal losers who did not
    play for third have none."""
    if _table_decides(bracket, subject):
        place = _table_place(bracket, subject)
        if not place:
            return None, None, None
        return _MEDAL.get(place), None, place
    medal, phase, place = _from_knockout(bracket, subject, pairs=pairs)
    if place is None:
        grouped = _from_place_groups(bracket, subject, pairs=pairs)
        if grouped:
            place, phase = grouped
            medal = _MEDAL.get(place)
    if place is None:
        place = _from_placement_draws(bracket, subject, pairs=pairs)
    return medal, phase, place


def _from_placement_draws(bracket: dict, subject, *, pairs: bool = False) -> int | None:
    from .placement_draws import played_places

    categories = {
        _category_of(phase)
        for phase, slots in (bracket or {}).get("knockout", {}).items()
        if " — " in str(phase)
        and any((pairs or not _is_pair(slot)) and _subject_in_slot(subject, slot) for slot in slots)
    }
    for category in sorted(categories):
        places = played_places(bracket, category)
        for entrant in _entrant_ids(subject):
            if entrant in places:
                return places[entrant]
    return None


def _code(phase: str):
    code = parse_phase(phase)
    return code if code is not None and code.stage == "knockout" else None


def _is_semifinal(phase: str) -> bool:
    code = _code(phase)
    return bool(code and code.round == "SF")


def _is_final(phase: str) -> bool:
    code = _code(phase)
    return bool(code and code.round == "F")


def _is_side_draw(phase: str) -> bool:
    """A consolation or places draw ("Consolation …", "5–8 …"): no medal and no place from it."""
    code = _code(phase)
    return bool(code and code.draw != "main")


def _category_of(label: str) -> str:
    return str(label or "").split(" — ")[0].strip()


def _phase_in_category(phase: str, category: str) -> bool:
    phase = str(phase or "").strip()
    if not category:
        return False
    if " — " in phase:
        return _category_of(phase) == category
    if phase == category:
        return True
    # "B2 Mężczyźni o 5. miejsce" belongs with "B2 Mężczyźni", not with a group named "B2"
    return " " in category and phase.startswith(category + " ")


def _place_of(phase: str, won: bool) -> int | None:
    """The place a match decides: the final 1st/2nd, "o 5. miejsce" (or "5th place") 5th/6th."""
    code = _code(phase)
    if code is None or code.draw != "main":
        return None
    if code.round == "F":
        return 1 if won else 2
    single = re.fullmatch(r"P(\d+)", code.round or "")
    if single:
        number = int(single.group(1))
        return number if won else number + 1
    return None


def _is_pair(slot: dict) -> bool:
    """A doubles slot ("A / B"): the pair's name holds the player's, but it is not their singles finish."""
    return any("/" in str(slot.get(side) or "") for side in ("player1", "player2"))


def _entrant_ids(subject) -> set[int]:
    return {int(item) for item in (getattr(subject, "entrant_ids", None) or ()) if item}


def _slot_entrant_ids(slot: dict) -> set[int]:
    return {int(slot[key]) for key in ("entrant1_id", "entrant2_id") if slot.get(key)}


def _subject_in_slot(subject, slot: dict) -> bool:
    return bool(_entrant_ids(subject) & _slot_entrant_ids(slot))


def _subject_won(subject, slot: dict) -> bool:
    return bool(slot.get("winner")) and slot.get("winner_entrant_id") in _entrant_ids(subject)


def _entrant_of_name(slots: list[dict]) -> dict[str, int]:
    """Display name on these slots -> the entrant that name is, first one wins."""
    found: dict[str, int] = {}
    for slot in slots:
        for side, key in (("player1", "entrant1_id"), ("player2", "entrant2_id")):
            name, entrant = slot.get(side) or "", slot.get(key)
            if name and entrant and name not in found:
                found[name] = int(entrant)
    return found


def _from_place_groups(bracket: dict, subject, *, pairs: bool = False) -> tuple[int, str] | None:
    """The place from a finished "Grupa N. miejsc". First of the first group is 1st."""
    for phase, slots in (bracket or {}).get("knockout", {}).items():
        rank = place_group_rank(phase)
        if not rank:
            continue
        if not any((pairs or not _is_pair(slot)) and _subject_in_slot(subject, slot) for slot in slots):
            continue
        ordered = ordered_place_group(slots, table_order((bracket.get("tournament") or {}).get("table_order")))
        if not ordered:
            continue
        earlier = earlier_place_count(bracket.get("knockout") or {}, phase)
        base = earlier if earlier is not None else (rank - 1) * len(ordered)
        entrant_of = _entrant_of_name(slots)
        for index, name in enumerate(ordered):
            if entrant_of.get(name) in _entrant_ids(subject):
                return base + index + 1, phase
    return None


def _from_knockout(bracket: dict, subject, *, pairs: bool = False) -> tuple[str | None, str | None, int | None]:
    medal = None
    phase_found = None
    place = None
    for phase, slots in (bracket or {}).get("knockout", {}).items():
        if _is_side_draw(phase):
            continue
        for slot in slots:
            if not pairs and _is_pair(slot):
                continue
            if not _subject_in_slot(subject, slot):
                continue
            winner = slot.get("winner") or ""
            won = _subject_won(subject, slot)
            slot_place = _place_of(phase, won) if winner else None
            if slot_place:
                place = slot_place
                medal = _MEDAL.get(slot_place)
                phase_found = phase
            elif _is_semifinal(phase):
                phase_found = phase_found or phase
            elif _is_final(phase):
                phase_found = phase
    return medal, phase_found, place


def _round_robin_complete(group: dict) -> bool:
    names = [player.get("name") for player in group.get("players") or [] if player.get("name")]
    expected = len(names) * (len(names) - 1) // 2
    if expected < 1:
        return False
    played = set()
    for match in group.get("matches") or []:
        left, right = match.get("player_a"), match.get("player_b")
        winner = match.get("winner")
        if not left or not right or winner not in (left, right):
            continue
        played.add(tuple(sorted((left, right))))
    return len(played) >= expected


def _category_has_final(bracket: dict, category: str) -> bool:
    for phase in (bracket or {}).get("knockout", {}):
        if _phase_in_category(phase, category) and _is_final(phase) and not _is_side_draw(phase):
            return True
    return False


def _player_group(bracket: dict, subject):
    for group in (bracket or {}).get("groups") or []:
        for index, row in enumerate(group.get("standings") or []):
            if row.get("entrant_id") in _entrant_ids(subject):
                return group, index
    return None


def _table_decides(bracket: dict, subject) -> bool:
    """Round robin with one table and no final. A final means the category was a knockout.

    Some imported draws mark their groups round robin even though a final was played.
    The final is the system then, and its winner takes the gold.
    """
    found = _player_group(bracket, subject)
    if not found:
        return False
    group, _index = found
    if normalize_play_format(group.get("play_format")) != PLAY_FORMAT_ROUND_ROBIN:
        return False
    category = _category_of(group.get("name") or "")
    siblings = [item for item in (bracket or {}).get("groups") or [] if _category_of(item.get("name") or "") == category]
    if len(siblings) != 1 or _category_has_final(bracket, category):
        return False
    return all(normalize_play_format(item.get("play_format")) == PLAY_FORMAT_ROUND_ROBIN for item in siblings)


def _table_place(bracket: dict, subject) -> int | None:
    """The place in the one finished round-robin table."""
    found = _player_group(bracket, subject)
    if not found:
        return None
    group, index = found
    if not _round_robin_complete(group):
        return None
    return index + 1
