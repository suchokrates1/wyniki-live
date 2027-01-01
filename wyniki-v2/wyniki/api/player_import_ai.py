"""Ask Gemini about unclear import lines, and only when a person requests it."""
from __future__ import annotations

import json
from typing import Any

import requests

from ..config import logger, settings
from ..services.office_values import _normalize_int
from .player_import import (
    _build_import_player_entry,
    _normalize_import_country,
    _normalize_import_gender,
    _parse_import_players_text,
)
from .player_import_ai_payload import (
    build_import_ai_lines,
    country_codes_in_line,
    needs_import_ai_help,
)
from .player_import_clean import clean_import_line_for_ai, name_looks_unclear, name_words_occur_in_line

AI_FAILED_MESSAGE = 'Nie udało się poprawić listy z pomocą AI. Podgląd lokalny został bez zmian.'


def import_ai_available() -> bool:
    return bool(str(settings.import_players_ai_api_key or '').strip())


def parse_use_ai_flag(data: dict[str, Any]) -> tuple[bool, dict[str, str] | None]:
    if 'use_ai' not in data:
        return False, None
    value = data['use_ai']
    if not isinstance(value, bool):
        return False, {'error': 'use_ai must be a boolean'}
    return value, None


def overlay_preview_players(
    parsed: list[dict[str, Any]],
    preview_players: Any,
    mixed_categories: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Keep office edits: overlay matching preview rows onto the local parse."""
    if not isinstance(preview_players, list):
        return parsed
    by_line: dict[int, dict[str, Any]] = {}
    for item in preview_players:
        if not isinstance(item, dict):
            continue
        line_number = _normalize_int(item.get('line_number'), 0)
        if line_number:
            by_line[line_number] = item
    if not by_line:
        return parsed

    overlaid: list[dict[str, Any]] = []
    for player in parsed:
        edit = by_line.get(int(player.get('line_number') or 0))
        if not edit:
            overlaid.append(player)
            continue
        overlaid.append(_build_import_player_entry(
            line_number=int(player.get('line_number') or 0),
            raw_line=player.get('raw_line') or '',
            first_name=edit.get('first_name', player.get('first_name') or ''),
            last_name=edit.get('last_name', player.get('last_name') or ''),
            category=edit.get('category', player.get('category') or ''),
            gender=edit.get('gender', player.get('gender') or ''),
            country=edit.get('country', player.get('country') or ''),
            mixed_categories=mixed_categories,
        ))
    return overlaid


def mark_import_ai_flags(players: list[dict[str, Any]]) -> list[dict[str, Any]]:
    marked: list[dict[str, Any]] = []
    for player in players:
        row = dict(player)
        row['needs_ai'] = needs_import_ai_help(row)
        marked.append(row)
    return marked


def _extract_gemini_json_text(payload: dict[str, Any]) -> str:
    for candidate in payload.get('candidates', []):
        content = candidate.get('content') or {}
        for part in content.get('parts', []):
            text = str(part.get('text') or '').strip()
            if text:
                return text
    return ''


def _prompt_for_lines(lines: list[dict[str, Any]]) -> str:
    return (
        'You correct unclear player names from a tournament start list. '
        'Return only JSON matching this schema: '
        '{"players":[{"line_number":1,"first_name":"","last_name":"","gender":"","country":"","notes":""}]}. '
        'Rules: only return suggestions for the supplied line numbers; '
        'split first name and last name carefully; '
        'use gender only K or M, or an empty string if unknown; '
        'return a country only when that country code already appears in the supplied line; '
        'do not guess a country from a person\'s name; '
        'do not prefer any country; '
        'do not return a category; '
        'leave a field empty when the line does not support a value.\n\n'
        f'Lines:\n{json.dumps(lines, ensure_ascii=False)}'
    )


def _fetch_import_ai_suggestions(lines: list[dict[str, Any]]) -> tuple[dict[int, dict[str, Any]] | None, str, int | None]:
    api_key = str(settings.import_players_ai_api_key or '').strip()
    model = str(settings.import_players_ai_model or 'gemini-2.5-flash').strip()
    if not api_key or not lines:
        return {}, '', None

    request_payload: dict[str, Any] = {
        'contents': [{'parts': [{'text': _prompt_for_lines(lines)}]}],
        'generationConfig': {
            'temperature': 0.1,
            'responseMimeType': 'application/json',
        },
    }
    # The key travels in a header: in the address it would end up in every error text
    # the HTTP library builds, and from there in the logs.
    endpoint = f'https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent'

    try:
        response = requests.post(
            endpoint,
            headers={'x-goog-api-key': api_key},
            json=request_payload,
            timeout=max(5, int(settings.import_players_ai_timeout_seconds or 20)),
        )
        response.raise_for_status()
        json_text = _extract_gemini_json_text(response.json())
        if not json_text:
            return None, 'EmptyResponse', getattr(response, 'status_code', None)
        parsed = json.loads(json_text)
    except Exception as exc:
        return None, type(exc).__name__, getattr(getattr(exc, 'response', None), 'status_code', None)

    if not isinstance(parsed, dict) or not isinstance(parsed.get('players'), list):
        return None, 'InvalidPlayers', None

    suggestions: dict[int, dict[str, Any]] = {}
    for item in parsed.get('players', []):
        if not isinstance(item, dict):
            continue
        line_number = _normalize_int(item.get('line_number'), 0)
        if not line_number:
            continue
        suggestions[line_number] = {
            'first_name': str(item.get('first_name') or '').strip(),
            'last_name': str(item.get('last_name') or '').strip(),
            'gender': _normalize_import_gender(item.get('gender') or ''),
            'country': _normalize_import_country(item.get('country') or ''),
            'notes': str(item.get('notes') or '').strip(),
        }
    return suggestions, '', None


def _apply_import_ai_suggestions(
    players: list[dict[str, Any]],
    suggestions: dict[int, dict[str, Any]],
    mixed_categories: list[str] | None = None,
) -> tuple[list[dict[str, Any]], int]:
    enriched: list[dict[str, Any]] = []
    changed = 0
    for player in players:
        suggestion = suggestions.get(int(player.get('line_number') or 0)) or {}
        first_name = str(player.get('first_name') or '').strip()
        last_name = str(player.get('last_name') or '').strip()
        gender = str(player.get('gender') or '').strip()
        country = str(player.get('country') or '').strip()
        category = str(player.get('category') or '').strip()
        cleaned_line = clean_import_line_for_ai(str(player.get('raw_line') or ''))
        dirty = name_looks_unclear(first_name, last_name, str(player.get('name') or ''))
        suggested_first = str(suggestion.get('first_name') or '').strip()
        suggested_last = str(suggestion.get('last_name') or '').strip()
        can_replace_names = dirty or not first_name or not last_name
        if can_replace_names and name_words_occur_in_line(suggested_first, suggested_last, cleaned_line):
            first_name = suggested_first
            last_name = suggested_last
        if not gender:
            gender = str(suggestion.get('gender') or '').strip()
        if not country:
            suggested_country = _normalize_import_country(suggestion.get('country') or '')
            if suggested_country and suggested_country in country_codes_in_line(str(player.get('raw_line') or '')):
                country = suggested_country

        applied = (
            first_name != str(player.get('first_name') or '').strip()
            or last_name != str(player.get('last_name') or '').strip()
            or gender != str(player.get('gender') or '').strip()
            or country != str(player.get('country') or '').strip()
        )
        if applied:
            changed += 1
        enriched.append(_build_import_player_entry(
            line_number=int(player.get('line_number') or 0),
            raw_line=player.get('raw_line') or '',
            first_name=first_name,
            last_name=last_name,
            category=category,
            gender=gender,
            country=country,
            ai_assisted=applied,
            ai_notes=str(suggestion.get('notes') or '').strip() if applied else '',
            mixed_categories=mixed_categories,
        ))
    return enriched, changed


def improve_import_players_with_ai(
    players: list[dict[str, Any]],
    mixed_categories: list[str] | None = None,
) -> tuple[list[dict[str, Any]], str, int]:
    """Return improved players, or the local list plus an error message."""
    lines = build_import_ai_lines(players)
    if not lines:
        logger.info('import_players_ai', lines_sent=0, success=True)
        return players, '', 0

    suggestions, error_type, status = _fetch_import_ai_suggestions(lines)
    if suggestions is None:
        logger.info(
            'import_players_ai',
            lines_sent=len(lines),
            success=False,
            error=error_type,
            status=status,
        )
        return players, AI_FAILED_MESSAGE, 0

    logger.info('import_players_ai', lines_sent=len(lines), success=True)
    if not suggestions:
        return players, '', 0
    improved, changed = _apply_import_ai_suggestions(players, suggestions, mixed_categories)
    return improved, '', changed


def parse_import_players(
    text: str,
    mixed_categories: list[str] | None = None,
    *,
    use_ai: bool = False,
    preview_players: Any = None,
) -> tuple[list[dict[str, Any]], list[int], str, int]:
    players, skipped = _parse_import_players_text(text, mixed_categories)
    if use_ai:
        players = overlay_preview_players(players, preview_players, mixed_categories)
        players, error, changed = improve_import_players_with_ai(players, mixed_categories)
        return mark_import_ai_flags(players), skipped, error, changed
    return mark_import_ai_flags(players), skipped, '', 0
