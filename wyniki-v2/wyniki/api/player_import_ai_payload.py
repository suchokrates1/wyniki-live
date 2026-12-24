"""Build the Gemini payload for unclear import lines. Pure: no HTTP, no logs."""
from __future__ import annotations

import re
from typing import Any

# Warnings about a missing or unsplittable name. Category, gender and country
# warnings stay local: they are not a reason to send a line to Google.
NAME_OR_STRUCTURE_WARNINGS = frozenset({
    'Nie rozpoznano imienia i nazwiska',
    'Jednoczlonowe nazwisko - sprawdz podzial imienia i nazwiska',
})

_EMAIL = re.compile(r'\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b')
_URL = re.compile(r'(?i)\b(?:https?://|www\.)\S+')
_DATE = re.compile(
    r'\b(?:\d{4}[-/.]\d{1,2}[-/.]\d{1,2}|\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4})\b'
)
_PHONE = re.compile(r'(?<!\w)(?:\+?\d[\d\s()./-]{6,}\d)(?!\w)')
_DIGIT_RUN = re.compile(r'\d+')
# Forms the local parser already treats as a start class, plus a spaced "b 2".
_CATEGORY = re.compile(
    r'(?i)(?<![A-Z0-9])B\s*\d{1,2}(?:\s*/\s*\d)?(?:\s*[KMFW])?(?![A-Z0-9])'
)
_SECTION = re.compile(
    r'(?i)\b(?:'
    r'kobiet(?:a|y)?|m[eę][zż]czyzn(?:a|i)?|'
    r'mixed|women|woman|men|man|'
    r'ch[lł]opc(?:y|iec)|dziewczyn(?:y|a)'
    r')\b'
)
_LETTER = re.compile(r'[^\W\d_]', re.UNICODE)


def needs_import_ai_help(player: dict[str, Any]) -> bool:
    """True when the local parser could not settle the person's name."""
    first_name = str(player.get('first_name') or '').strip()
    last_name = str(player.get('last_name') or '').strip()
    if not first_name or not last_name:
        return True
    warnings = player.get('warnings') or []
    return any(str(warning or '').strip() in NAME_OR_STRUCTURE_WARNINGS for warning in warnings)


def country_codes_in_line(line: str) -> set[str]:
    """Two-letter tokens the local parser would accept as a country."""
    codes: set[str] = set()
    for token in str(line or '').replace(',', ' ').replace(';', ' ').replace('|', ' ').split():
        raw = token.strip()
        if len(raw) == 2 and raw.isalpha():
            codes.add(raw.upper())
    return codes


def clean_import_line_for_ai(line: str) -> str:
    """Drop category, contacts, dates and other digit runs from one source line."""
    text = str(line or '')
    text = _URL.sub(' ', text)
    text = _EMAIL.sub(' ', text)
    text = _DATE.sub(' ', text)
    text = _PHONE.sub(' ', text)
    text = _CATEGORY.sub(' ', text)
    text = _SECTION.sub(' ', text)
    text = _DIGIT_RUN.sub(' ', text)
    text = text.replace(';', ' ').replace('|', ' ').replace(',', ' ')
    text = ' '.join(text.split())
    if not _LETTER.search(text):
        return ''
    return text


def build_import_ai_lines(players: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One record per unclear line that still has a name-like remainder."""
    payload: list[dict[str, Any]] = []
    for player in players:
        if not needs_import_ai_help(player):
            continue
        cleaned = clean_import_line_for_ai(str(player.get('raw_line') or ''))
        if not cleaned:
            continue
        payload.append({
            'line_number': int(player.get('line_number') or 0),
            'line': cleaned,
            'first_name': str(player.get('first_name') or '').strip(),
            'last_name': str(player.get('last_name') or '').strip(),
            'gender': str(player.get('gender') or '').strip(),
            'country': str(player.get('country') or '').strip(),
        })
    return payload
