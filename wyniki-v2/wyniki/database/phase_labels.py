"""Read a phase label ("B3 Men — 02 Ćwierćfinał", "Grupowa", "semifinal") as stage, round and category.

Written for the stage 3.0 report (scripts/etap3_report.py); stage 3.1 reads the category of a
doubles label with it (entrant_pairs.py), and stage 3.2 will turn labels into columns.
"""
from __future__ import annotations

import re
import unicodedata

SEPARATOR = " — "

GENERIC = {
    "grupowa": ("group", None),
    "group": ("group", None),
    "grupowa — rewanz": ("group", "REMATCH"),
    "pucharowa": ("knockout", None),
    "knockout": ("knockout", None),
}
KEYS = {"semifinal": "SF", "final": "F", "third_place": "P3", "quarterfinal": "QF"}
SIMPLE_ROUNDS = {
    "finał": "F", "final": "F", "półfinał": "SF", "semi-final": "SF", "semifinal": "SF",
    "ćwierćfinał": "QF", "quarter-final": "QF", "quarterfinal": "QF",
}
GENDER = {
    "men": "M", "mężczyźni": "M", "man": "M", "kobiety": "K", "women": "K", "woman": "K",
    "mixed": "MIX", "mikst": "MIX",
}


def fold(value: str | None) -> str:
    """Lower case, one space between words, no diacritics (ł → l as well)."""
    text = " ".join(str(value or "").strip().lower().split()).replace("ł", "l")
    return "".join(ch for ch in unicodedata.normalize("NFKD", text) if not unicodedata.combining(ch))


def parse_round(text: str) -> str | None:
    """Round code for the part after the category, or None when it is not understood."""
    value = " ".join(text.strip().lower().split())
    value = re.sub(r"^\d{2} ", "", value)  # "02 Ćwierćfinał": the numbering of the draw
    if value in SIMPLE_ROUNDS:
        return SIMPLE_ROUNDS[value]
    if value in KEYS:
        return KEYS[value]
    match = re.fullmatch(r"(?:o )?(\d+)\. miejsce|(\d+)(?:st|nd|rd|th) place|match for (\d+)(?:st|nd|rd|th)? place|(\d+)[–-]\d+ place", value)
    if match:
        return f"P{next(group for group in match.groups() if group)}"
    match = re.fullmatch(r"(?:runda|round|r) ?(\d+)", value)
    if match:
        return f"R{match.group(1)}"
    match = re.fullmatch(r"round of (\d+)|1/(\d+)", value)
    if match:
        return f"L{next(group for group in match.groups() if group)}"
    match = re.fullmatch(r"grupa (\d)\. miejsc|place group (\d)", value)
    if match:
        return f"PG{next(group for group in match.groups() if group)}"
    match = re.fullmatch(r"(?:consolation|pocieszenia) ?(.*)", value)
    if match:
        inner = parse_round(match.group(1)) if match.group(1) else "C"
        return f"CONS_{inner}" if inner else None
    match = re.fullmatch(r"(\d+)[–-](\d+)(?: (.*))?", value)
    if match:
        band = f"P{match.group(1)}_{match.group(2)}"
        if not match.group(3):
            return band
        inner = parse_round(match.group(3))
        return f"{band}_{inner}" if inner else None
    return None


def category_signature(label: str | None) -> tuple | None:
    """(classes, gender, doubles, plus) — "B4 - B3 MEN DOUBLES" and "B3/B4 Men Doubles" agree."""
    value = fold(label)
    if not value:
        return None
    classes: set[int] = set()
    for first, last in re.findall(r"b(\d)(?:\s*[-/]\s*b?(\d))?", value):
        low, high = sorted((int(first), int(last or first)))
        classes.update(range(low, high + 1))
    if not classes:
        return None
    words = set(re.findall(r"[a-z]+", value))
    gender = next((GENDER[word] for word in GENDER if fold(word) in words), None)
    doubles = bool(words & {"doubles", "debel", "deble", "double"})
    plus = "plus" in words or "+" in value
    return (frozenset(classes), gender, doubles, plus)


def split_phase(label: str | None) -> tuple[str | None, str | None, str | None]:
    """(stage, round, category text). stage is None when the label is not understood."""
    raw = str(label or "").strip()
    if not raw:
        return (None, None, None)
    generic = GENERIC.get(fold(raw))
    if generic:
        return (generic[0], generic[1], None)
    if fold(raw) in KEYS:
        return ("knockout", KEYS[fold(raw)], None)
    if SEPARATOR in raw:
        category, _, rest = raw.partition(SEPARATOR)
        if fold(rest) in {"grupowa", "group"}:
            return ("group", None, category)
        code = parse_round(rest)
        stage = "group" if code and code.startswith("PG") else "knockout"
        return (stage, code, category) if code else (None, None, category)
    code = parse_round(raw)
    if code:
        return ("knockout", code, None)
    # older labels have no dash: "B2 Mężczyźni Finał", "B4 Mężczyźni o 7. miejsce"
    words = raw.split()
    for cut in range(1, len(words)):
        category, rest = " ".join(words[:cut]), " ".join(words[cut:])
        code = parse_round(rest)
        if code and category_signature(category):
            return ("knockout", code, category)
    return (None, None, None)
