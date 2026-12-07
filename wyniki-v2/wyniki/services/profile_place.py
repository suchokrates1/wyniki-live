"""Where a player finished in one category: a place, and a medal for the first three.

A final or a match "o 5. miejsce" decides the place. Winning that match is 5th,
losing it is 6th. A completed round-robin with no final takes the place from the
table, and the first three there are the medals. A group played before a final
does not.
"""
from __future__ import annotations

import re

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
    medal, phase, place = _from_knockout(bracket, subject)
    if place is None:
        table_place = _round_robin_place(bracket, subject)
        if table_place:
            place = table_place
            medal = _MEDAL.get(table_place)
    return medal, phase, place


def _is_semifinal(phase: str) -> bool:
    phase_lc = str(phase or "").lower()
    return "półfinał" in phase_lc or "semifinal" in phase_lc


def _is_final(phase: str) -> bool:
    # "finał" must start a word: "Ćwierćfinał" and "Półfinał" end in it without being finals
    phase_lc = str(phase or "").lower()
    return bool(re.search(r"(?<![a-ząćęłńóśźż])fina[lł]", phase_lc)) and not _is_semifinal(phase)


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


def _round_robin_place(bracket: dict, subject) -> int | None:
    """The table place when this one group is the whole category and every match is played."""
    groups = (bracket or {}).get("groups") or []
    found = None
    for group in groups:
        for index, row in enumerate(group.get("standings") or []):
            if subject.is_named(row.get("name", "")):
                found = (group, index)
                break
        if found:
            break
    if not found:
        return None
    group, index = found
    if normalize_play_format(group.get("play_format")) != PLAY_FORMAT_ROUND_ROBIN:
        return None
    category = _category_of(group.get("name") or "")
    siblings = [item for item in groups if _category_of(item.get("name") or "") == category]
    if len(siblings) != 1 or _category_has_final(bracket, category) or not _round_robin_complete(group):
        return None
    return index + 1
