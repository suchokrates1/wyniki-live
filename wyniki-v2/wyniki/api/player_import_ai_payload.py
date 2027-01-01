"""Build the Gemini payload for unclear import lines. Pure: no HTTP, no logs."""
from __future__ import annotations

from typing import Any

from .player_import_clean import (
    NAME_OR_STRUCTURE_WARNINGS,
    clean_import_line_for_ai,
    name_looks_unclear,
)

__all__ = [
    'NAME_OR_STRUCTURE_WARNINGS',
    'build_import_ai_lines',
    'clean_import_line_for_ai',
    'country_codes_in_line',
    'needs_import_ai_help',
]


def needs_import_ai_help(player: dict[str, Any]) -> bool:
    """True when the local parser could not settle the person's name."""
    first_name = str(player.get('first_name') or '').strip()
    last_name = str(player.get('last_name') or '').strip()
    if not first_name or not last_name:
        return True
    if name_looks_unclear(first_name, last_name, str(player.get('name') or '')):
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
            'first_name': clean_import_line_for_ai(str(player.get('first_name') or '')),
            'last_name': clean_import_line_for_ai(str(player.get('last_name') or '')),
            'gender': str(player.get('gender') or '').strip(),
            'country': str(player.get('country') or '').strip(),
        })
    return payload
