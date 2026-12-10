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
_DASHLESS_CATEGORY = re.compile(r"^(B\d\S*\s+\S+)\s+(.+)$", re.IGNORECASE)
_PLACE = re.compile(r"(?<!\d)(\d+)\s*(?:\.|st|nd|rd|th)?\s*(?:-\s*\d+\s*)?(?:miejsc|place)")


def _knockout_round(text: str) -> str | None:
    """The round a knockout label names, from the part after the category and draw."""
    if text == "pucharowa":
        return ""  # a knockout match whose round the label does not say
    if "ćwierć" in text or "cwierc" in text or "quarter" in text:
        return "QF"
    if "półfina" in text or "polfina" in text or "semi" in text:
        return "SF"
    places = re.match(r"^o miejsca (\d+)\s*[–-]\s*(\d+)$", text)
    if places:
        return f"P{places.group(1)}_{places.group(2)}"
    if text in ("third_place", "game in 3rd"):
        return "P3"
    place = _PLACE.search(text)
    if place:
        return f"P{int(place.group(1))}"
    numbered = re.match(r"^(?:runda|round|r)\s*(\d+)$", text)
    if numbered:
        return f"RD{int(numbered.group(1))}"
    fraction = re.match(r"^1/(\d+) finału$", text)
    if fraction:
        return f"R{int(fraction.group(1)) * 2}"
    if "finał" in text or "final" in text:
        return "F"
    return None


def _group(text: str) -> PhaseCode | None:
    if text in ("grupowa", "group", "group stage") or re.match(r"^grupa [a-z]$", text):
        return PhaseCode("group", "main", None)
    if text in ("rewanż", "rewanz", "rematch", "grupowa rewanż"):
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
    if not category:
        dashless = _DASHLESS_CATEGORY.match(suffix)
        if dashless and parse_phase(dashless.group(2)) is not None:
            category, suffix = dashless.group(1), dashless.group(2)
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
