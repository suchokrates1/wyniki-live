"""Where a player finished in one category: a place, and a medal for the first three.

The category's play system decides the gold. Round robin, once every match is
played: first in the table. Knockout: the winner of the final. A group played
before that final does not award a medal. Winning a match "o 5. miejsce" is 5th
and losing it is 6th. When the semifinals are done and nobody plays for third,
the two semifinal losers take 3rd and 4th from their group table.
"""
from __future__ import annotations

import re

from ..database.table_order import table_order
from .place_group_draw import earlier_place_count, ordered_place_group, place_group_rank
from .teams import PLAY_FORMAT_ROUND_ROBIN, normalize_play_format

_PLACE = re.compile(r"o\s+(\d+)\.\s*miejsce", re.IGNORECASE)
# English and Polish words for the same matches. A bare "3." is not one of them:
# "Grupa 3. miejsc" is a place group, not the match for third.
_NAMED_PLACE = (
    (3, ("third", "3rd", "trzecie")),
    (5, ("fifth", "5th", "piąte", "piate")),
)
_MEDAL = {1: "gold", 2: "silver", 3: "bronze"}


def finish_of(bracket: dict, subject) -> tuple[str | None, str | None, int | None]:
    """The medal, the round that decided the finish, and the place (1 is first)."""
    if _table_decides(bracket, subject):
        place = _table_place(bracket, subject)
        if not place:
            return None, None, None
        return _MEDAL.get(place), None, place
    medal, phase, place = _from_knockout(bracket, subject)
    if place is None:
        grouped = _from_place_groups(bracket, subject)
        if grouped:
            place, phase = grouped
            medal = _MEDAL.get(place)
    if place is None:
        from .third_from_table import place_from_semifinal_table
        from_table = place_from_semifinal_table(bracket, subject)
        if from_table:
            return _MEDAL.get(from_table), None, from_table
    return medal, phase, place


def _is_semifinal(phase: str) -> bool:
    phase_lc = str(phase or "").lower()
    return "półfinał" in phase_lc or "semifinal" in phase_lc


def _round_name(phase: str) -> str:
    text = str(phase or "").strip().lower()
    if " — " in text:
        return text.split(" — ")[-1].strip()
    return text


def _is_final(phase: str) -> bool:
    # The final is the round name itself. "Ćwierćfinał" and "1/8 finału" only contain the word.
    # A slash in the category, as in "B3/4 Mixed — Finał", is not a round of 16.
    name = _round_name(phase)
    if _is_semifinal(name) or re.search(r"\d+\s*/\s*\d+", name):
        return False
    return bool(re.search(r"(?<![a-ząćęłńóśźż])fina[lł](?![a-ząćęłńóśźż])", name))


def _is_side_draw(phase: str) -> bool:
    phase_lc = str(phase or "").lower()
    return "consolation" in phase_lc or "pocieszeni" in phase_lc or bool(re.search(r"\d+\s*[-–]\s*\d+", phase_lc))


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


def _named_place(phase: str) -> int | None:
    text = str(phase or "").lower()
    for number, words in _NAMED_PLACE:
        for word in words:
            if re.search(rf"(?<![a-z0-9]){re.escape(word)}(?![a-z0-9])", text):
                return number
    return None


def _place_of(phase: str, won: bool) -> int | None:
    if _is_side_draw(phase):
        return None
    found = _PLACE.search(str(phase or ""))
    number = int(found.group(1)) if found else _named_place(phase)
    if number:
        return number if won else number + 1
    if _is_final(phase):
        return 1 if won else 2
    return None


def _from_place_groups(bracket: dict, subject) -> tuple[int, str] | None:
    """The place from a finished "Grupa N. miejsc". First of the first group is 1st."""
    for phase, slots in (bracket or {}).get("knockout", {}).items():
        rank = place_group_rank(phase)
        if not rank:
            continue
        if not any(subject.named_in(slot.get("player1") or "") or subject.named_in(slot.get("player2") or "") for slot in slots):
            continue
        ordered = ordered_place_group(slots, table_order((bracket.get("tournament") or {}).get("table_order")))
        if not ordered:
            continue
        earlier = earlier_place_count(bracket.get("knockout") or {}, phase)
        base = earlier if earlier is not None else (rank - 1) * len(ordered)
        for index, name in enumerate(ordered):
            if subject.named_in(name):
                return base + index + 1, phase
    return None


def _from_knockout(bracket: dict, subject) -> tuple[str | None, str | None, int | None]:
    medal = None
    phase_found = None
    place = None
    for phase, slots in (bracket or {}).get("knockout", {}).items():
        if _is_side_draw(phase):
            continue
        for slot in slots:
            if not (subject.named_in(slot.get("player1") or "") or subject.named_in(slot.get("player2") or "")):
                continue
            winner = slot.get("winner") or ""
            won = bool(winner) and subject.named_in(winner)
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
            if subject.is_named(row.get("name", "")):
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
