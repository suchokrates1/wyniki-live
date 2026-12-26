"""Shared cleaning for pasted start-list lines and the AI payload."""
from __future__ import annotations

import re
from collections import Counter
from typing import Any

_EMAIL = re.compile(r'\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b')
_URL = re.compile(r'(?i)\b(?:https?://|www\.)\S+')
_DATE = re.compile(
    r'\b(?:\d{4}[-/.]\d{1,2}[-/.]\d{1,2}|\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4})\b'
)
_PHONE = re.compile(r'(?<!\w)(?:\+?\d[\d\s()./-]{6,}\d)(?!\w)')
_LABELLED_NOISE = re.compile(
    r'(?i)\b(?:'
    r'tel(?:efon)?\.?|phone|e-?mail|mail|'
    r'ur\.?|urodz(?:ony|ona|enia)?\.?|born|birth(?:\s*date)?|dob'
    r')\s*[:.]?\s*'
    r'(?:'
    r'[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}|'
    r'(?:https?://|www\.)\S+|'
    r'\+?\d[\d\s()./-]{6,}\d|'
    r'\d{4}[-/.]\d{1,2}[-/.]\d{1,2}|'
    r'\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}|'
    r'\d{4}'
    r')'
)
_BIRTH_YEAR = re.compile(
    r'(?i)\b(?:ur\.?|urodz(?:ony|ona|enia)?\.?|born|birth(?:\s*date)?|dob)\s*[:.]?\s*\d{4}\b'
)
_ORDINAL = re.compile(r'^\s*(?:\d+[.)]\s*|\d{1,3}\s+(?=[^\W\d_]))')
_CATEGORY_LABEL = re.compile(r'(?i)\b(?:kat(?:egoria)?|klasa|category|class)\s*[.:]?\s*(?=B\s*\d)')
_WORD_BREAK = re.compile(r'[\s/():\[\],;]+')
_DIGIT_RUN = re.compile(r'\d+')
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
_FIELD_TOKEN = re.compile(
    r'(?i)^(?:'
    r'B\s*\d{1,2}(?:\s*/\s*\d)?[KMFW]?|'
    r'[KMFW]|'
    r'kobiet(?:a|y)?|m[eę][zż]czyzn(?:a|i)?|'
    r'mixed|women|woman|men|man|'
    r'[A-Za-z]{2}'
    r')$'
)
_DIRTY_NAME = re.compile(r'[\d@/():\[\]]')

UNCLEAR_NAME_WARNING = 'Niepewne imie lub nazwisko - sprawdz znaki lub liczbe slow'
NAME_OR_STRUCTURE_WARNINGS = frozenset({
    'Nie rozpoznano imienia i nazwiska',
    'Jednoczlonowe nazwisko - sprawdz podzial imienia i nazwiska',
    UNCLEAR_NAME_WARNING,
})


def strip_import_noise(line: str) -> str:
    """Remove contacts, dates, birth years with labels, and a leading ordinal."""
    text = str(line or '')
    text = _ORDINAL.sub('', text)
    text = _CATEGORY_LABEL.sub(' ', text)
    text = _LABELLED_NOISE.sub(' ', text)  # before the bare forms, or the label stays behind
    text = _URL.sub(' ', text)
    text = _EMAIL.sub(' ', text)
    text = _BIRTH_YEAR.sub(' ', text)
    text = _DATE.sub(' ', text)
    text = _PHONE.sub(' ', text)
    return ' '.join(text.split())


def _is_field_token(token: str) -> bool:
    compact = ''.join(ch for ch in token if ch.isalnum() or ch in '/.')
    return bool(_FIELD_TOKEN.match(compact) or _FIELD_TOKEN.match(token.strip('.,;|')))


def _join_or_separate_dashes(text: str) -> str:
    parts = re.split(r'(\s+[–—-]\s+)', text)
    if len(parts) == 1:
        return text
    out = [parts[0]]
    index = 1
    while index < len(parts):
        separator, right = parts[index], parts[index + 1] if index + 1 < len(parts) else ''
        left_token = out[-1].split()[-1] if out[-1].split() else ''
        right_token = right.split()[0] if right.split() else ''
        if _is_field_token(left_token) or _is_field_token(right_token):
            out.append(' ')
        else:
            out.append('-')
        out.append(right)
        index += 2
        del separator
    return ''.join(out)


def clean_import_line_text(line: str) -> str:
    """Parser cleaning: drop noise, keep surname dashes, split field dashes."""
    text = strip_import_noise(line)
    text = _join_or_separate_dashes(text)
    text = text.replace(';', ' ').replace('|', ' ').replace(',', ' ')
    return ' '.join(text.split())


def clean_import_line_for_ai(line: str) -> str:
    """Drop category, contacts, dates and other digit runs from one source line."""
    text = clean_import_line_text(line)
    text = _CATEGORY.sub(' ', text)
    text = _SECTION.sub(' ', text)
    text = _DIGIT_RUN.sub(' ', text)
    text = ' '.join(text.split())
    if not _LETTER.search(text):
        return ''
    return text


def line_has_category_token(line: str) -> bool:
    return bool(_CATEGORY.search(str(line or '')))


def name_looks_unclear(first_name: str, last_name: str, name: str = '') -> bool:
    combined = ' '.join(part for part in (first_name, last_name) if part).strip() or str(name or '').strip()
    if not combined:
        return False
    if _DIRTY_NAME.search(combined):
        return True
    return len(combined.split()) > 4


def name_words_occur_in_line(first_name: str, last_name: str, cleaned_line: str) -> bool:
    first_name = str(first_name or '').strip()
    last_name = str(last_name or '').strip()
    if not first_name or not last_name:
        return False
    line_words = Counter(word.casefold() for word in _WORD_BREAK.split(str(cleaned_line or '')) if word)
    name_words = Counter(word.casefold() for word in _WORD_BREAK.split(first_name + ' ' + last_name) if word)
    return all(count <= line_words[word] for word, count in name_words.items())


def normalize_import_gender(value: Any) -> str:
    raw = str(value or '').strip().lower()
    if not raw:
        return ''
    mapping = {
        'k': 'K',
        'kobieta': 'K',
        'kobiety': 'K',
        'kobiet': 'K',
        'dziewczyna': 'K',
        'dziewczyny': 'K',
        'f': 'K',
        'female': 'K',
        'woman': 'K',
        'women': 'K',
        'm': 'M',
        'mezczyzna': 'M',
        'mężczyzna': 'M',
        'mezczyzn': 'M',
        'mężczyzn': 'M',
        'mezczyzni': 'M',
        'mężczyźni': 'M',
        'chlopiec': 'M',
        'chłopiec': 'M',
        'chlopcy': 'M',
        'chłopcy': 'M',
        'male': 'M',
        'man': 'M',
        'men': 'M',
    }
    return mapping.get(
        raw,
        # Whole word stems: a surname may start with the same three letters.
        'K' if raw.startswith('kobiet') or raw.rstrip('.') == 'kob'
        else 'M' if raw.startswith(('mężcz', 'mezcz', 'meżcz', 'męzcz')) or raw.rstrip('.') in {'męż', 'mez'}
        else '',
    )


def country_token_index(tokens: list[str]) -> int | None:
    """The last two-letter code, capitals first: "Li" and "de" can be parts of a name."""
    codes = [index for index, token in enumerate(tokens) if len(token) == 2 and token.isalpha()]
    capitals = [index for index in codes if tokens[index].isupper()]
    found = capitals or [index for index in codes if tokens[index].islower()]
    return found[-1] if found else None
