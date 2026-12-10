"""Phase labels as codes (stage 3.2): what part of a tournament a match belongs to.

A phase is stored as text: "B1 Men — Półfinał", "Grupowa", "06 Consolation Ćwierćfinał",
"04 5–8 Runda 1", "Grupa 1. miejsc", "third_place". Every reader used to parse that text on its
own. Here it is parsed once into codes:

- ``stage``: ``group`` (round robin, including rematches and place groups) or ``knockout``;
- ``draw``: which draw a knockout match is in: ``main``, ``consolation``, a placement draw such
  as ``P5_8``, or both (``consolation.P5_8``); ``place_group`` for the groups of 1st places, etc.;
- ``round``: ``F``, ``SF``, ``QF``, ``R16``/``R32`` (by players left), ``RD1``… (a numbered round),
  ``P3``, ``P5``… (the match for that place), ``P5_8`` (the round for places 5–8), ``RM``
  (a group rematch), ``PG1``… (the group of 1st places); None when the label does not say;
- ``category``: the category the label starts with ("B1 Men"), or "".

A label the parser cannot read gives None, and goes to a list for a person to decide.
"""
from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class PhaseCode:
    stage: str
    draw: str
    round: str | None
    category: str = ""


_ORDER = re.compile(r"^\d{2}\s+")
_SUB_DRAW = re.compile(r"^(\d+)\s*[–-]\s*(\d+)(?:\s+|$)")
# an older import wrote "B2 Mężczyźni Finał": the category, then a whole round name, no dash
_DASHLESS_ROUND = re.compile(r"^(?:finał|final|półfinał|semifinal|ćwierćfinał|quarterfinal|o \d+\. miejsce)$", re.IGNORECASE)
_PLACE = re.compile(r"(?:o\s+)?(\d+)\s*(?:\.|st|nd|rd|th)?\s*(?:-\s*\d+\s*)?(?:miejsce|place)")

# The label a new group row stores, and the label a tablet sends. Readers use the stage column.
GROUP_PHASE = "Grupowa"
GROUP_REMATCH_PHASE = "Grupowa — Rewanż"


def _knockout_round(text: str) -> str | None:
    """The round a knockout label names, from the part after the category and draw.

    Each form has to be the whole text: "semi" inside a longer name is not a semifinal."""
    if text == "pucharowa":
        return ""  # a knockout match whose round the label does not say
    if re.fullmatch(r"ćwierćfinał|cwiercfinal|quarter[- ]?finals?", text):
        return "QF"
    if re.fullmatch(r"półfinał|polfinal|semi[- ]?finals?", text):
        return "SF"
    places = re.fullmatch(r"o miejsca (\d+)\s*[–-]\s*(\d+)", text)
    if places:
        return f"P{places.group(1)}_{places.group(2)}"
    if text in ("third_place", "game in 3rd"):
        return "P3"
    worded = re.fullmatch(r"(?:match for )?(third|3rd|trzecie|fifth|5th|piąte|piate)(?: (?:place|miejsce))?", text)
    if worded:
        return "P3" if worded.group(1) in ("third", "3rd", "trzecie") else "P5"
    match_for = re.fullmatch(r"match for (\d+)(?:st|nd|rd|th)? place", text)
    if match_for:
        return f"P{int(match_for.group(1))}"
    place = _PLACE.fullmatch(text)
    if place:
        return f"P{int(place.group(1))}"
    numbered = re.fullmatch(r"(?:runda|round|r)\s*(\d+)", text)
    if numbered:
        return f"RD{int(numbered.group(1))}"
    fraction = re.fullmatch(r"1/(\d+) finału", text)
    if fraction:
        return f"R{int(fraction.group(1)) * 2}"
    if re.fullmatch(r"finał|final|finals", text):
        return "F"
    return None


# group play as the office and the tablet name it in their languages
_GROUP_WORDS = ("grupowa", "group", "group stage", "gruppenphase", "girone", "grupos", "poule")
# a group rematch, anywhere in the label: "Rewanż", "Grupowa — Rückspiel", "Dogrywka"
_REMATCH = re.compile(r"rewanż|rewanz|rematch|rückspiel|revanch|ritorno|revancha|replay|dogryw")


def _group(text: str) -> PhaseCode | None:
    if text in _GROUP_WORDS or re.match(r"^grupa [a-z]$", text):
        return PhaseCode("group", "main", None)
    if _REMATCH.search(text):
        return PhaseCode("group", "main", "RM")
    place_group = re.match(r"^grupa (\d+)\.\s*miejsc", text)
    if place_group:
        return PhaseCode("group", "place_group", f"PG{int(place_group.group(1))}")
    return None


def parse_phase(label: str | None) -> PhaseCode | None:
    """The codes of a phase label, or None when the label does not say (or cannot be read)."""
    text = " ".join((label or "").split())
    if not text:
        return None
    category, _, suffix = text.rpartition(" — ")
    if category.lower() in ("grupowa", "group"):  # "Grupowa — Rewanż"
        category, suffix = "", f"grupowa {suffix}"
    if not category and re.match(r"^B\d", suffix, re.IGNORECASE):
        words = suffix.split()
        for split in range(1, len(words)):
            if _DASHLESS_ROUND.match(" ".join(words[split:])):
                category, suffix = " ".join(words[:split]), " ".join(words[split:])
                break
    rest = _ORDER.sub("", suffix.strip().lower())
    group = _group(rest)
    if group:
        return PhaseCode(group.stage, group.draw, group.round, category)
    draws = []
    for word in ("consolation ", "pocieszenie "):
        if rest.startswith(word) or rest == word.strip():
            draws.append("consolation")
            rest = rest[len(word):].strip()
    sub = _SUB_DRAW.match(rest)
    if sub and rest[sub.end():].strip() in ("place", "miejsce"):  # "3-4 place": the match for 3rd
        return PhaseCode("knockout", ".".join(draws) or "main", f"P{int(sub.group(1))}", category)
    if sub:
        code = f"P{sub.group(1)}_{sub.group(2)}"
        rest = rest[sub.end():].strip()
        if not rest:  # "Consolation 5–8": the round for those places
            return PhaseCode("knockout", ".".join(draws) or "main", code, category)
        draws.append(code)
    round_code = _knockout_round(rest)
    if round_code is None:
        return None
    return PhaseCode("knockout", ".".join(draws) or "main", round_code or None, category)


def phase_fields(label: str | None, columns: dict | None = None) -> dict:
    """stage, draw, round and category for an API row. Columns win; the label fills gaps."""
    code = parse_phase(label)
    source = columns or {}

    def pick(name: str, fallback: str | None) -> str | None:
        value = source.get(name)
        return fallback if value in (None, "") else value

    return {
        "stage": pick("stage", code.stage if code else None),
        "draw": pick("draw", code.draw if code else None),
        "round": pick("round", code.round if code else None),
        "category_id": source.get("category_id"),
    }


def is_group_play(label: str | None, *, rematch: bool = True) -> bool:
    """Round-robin group play (not the place groups); with rematch=False only the first round."""
    code = parse_phase(label)
    if code is None or code.stage != "group" or code.draw != "main":
        return False
    return rematch or code.round is None
